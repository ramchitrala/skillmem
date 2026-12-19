import json
from types import SimpleNamespace

import anthropic
import ollama
import pytest

from skillmem import config, llm
from skillmem.llm import claude, local, usage
from skillmem.llm.reply import ModelUnavailable, Reply

USER = [{"role": "user", "content": "hi"}]
SCHEMA = {"type": "object", "properties": {"word": {"type": "string"}},
          "required": ["word"], "additionalProperties": False}


class FakeClaude:
    """Stands in for anthropic.Anthropic and records every request it gets."""

    def __init__(self, text="hi there", stop_reason="end_turn", served_by=None):
        self.calls = []   # (endpoint, kwargs)
        self.text, self.stop_reason, self.served_by = text, stop_reason, served_by
        self.messages = SimpleNamespace(create=lambda **kw: self._create("plain", kw))
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: self._create("beta", kw)))

    def _create(self, endpoint, kwargs):
        self.calls.append((endpoint, kwargs))
        # Real replies from these models start with a thinking block.
        content = [SimpleNamespace(type="thinking", thinking="", signature="sig")]
        if self.text:
            content.append(SimpleNamespace(type="text", text=self.text, citations=None))
        return SimpleNamespace(
            id="msg_1", type="message", role="assistant", content=content,
            model=self.served_by or kwargs["model"], stop_reason=self.stop_reason,
            stop_details=None, stop_sequence=None,
            usage=SimpleNamespace(input_tokens=10, output_tokens=5))


@pytest.fixture
def dummy_key(monkeypatch):
    # The client checks for a key before calling, so fakes need a dummy one.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")


@pytest.fixture
def fake_claude(monkeypatch, dummy_key):
    fake = FakeClaude()
    monkeypatch.setattr(claude, "_client", lambda: fake)
    return fake


def usage_lines():
    path = config.logs_dir() / "usage.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_cost_usd():
    assert usage.cost_usd("claude-haiku-5-5", 1_000_000, 1_000_000) == pytest.approx(0.60)
    assert usage.cost_usd("claude-unknown", 1_000_000, 0) == pytest.approx(2.00)   # highest input price


def test_budget_blocks_at_cap(fake_claude):
    usage.record(Reply("x", "claude-sonnet-5-5", 5_000_000, 0, 1.0, "end_turn"), "claude", "answer")  # $10
    with pytest.raises(usage.BudgetExceeded):
        llm.generate("claude", "answer", "sys", USER)
    assert fake_claude.calls == []


def test_claude_answer_call_shape(fake_claude):
    reply = llm.generate("claude", "answer", "sys", USER)
    endpoint, kw = fake_claude.calls[0]
    assert endpoint == "beta" and kw["model"] == "claude-sonnet-5-5"
    assert kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in kw["betas"]
    assert kw["output_config"] == {"effort": "medium"} and kw["max_tokens"] == 16000
    assert kw["system"] == "sys" and kw["messages"] == USER
    assert not {"temperature", "top_p", "top_k"} & kw.keys()
    assert reply.text == "hi there" and (reply.input_tokens, reply.output_tokens) == (10, 5)
    [line] = usage_lines()
    assert line["purpose"] == "answer" and line["cost_usd"] == pytest.approx(10 * 2e-6 + 5 * 10e-6)


def test_claude_memory_uses_json_schema(fake_claude):
    llm.generate("claude", "instant", "sys", USER, json_schema=SCHEMA)
    endpoint, kw = fake_claude.calls[0]
    assert endpoint == "plain" and kw["model"] == "claude-haiku-5-5" and kw["max_tokens"] == 4096
    assert kw["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}}
    assert "fallbacks" not in kw


def test_claude_refusal_reply(monkeypatch, dummy_key):
    monkeypatch.setattr(claude, "_client", lambda: FakeClaude(text="", stop_reason="refusal"))
    reply = llm.generate("claude", "answer", "sys", USER)
    assert reply.text == "" and reply.stop_reason == "refusal"


def test_claude_logs_served_model(monkeypatch, dummy_key):
    monkeypatch.setattr(claude, "_client", lambda: FakeClaude(served_by="claude-sonnet-5"))
    reply = llm.generate("claude", "answer", "sys", USER)
    assert reply.model == "claude-sonnet-5" and usage_lines()[0]["model"] == "claude-sonnet-5"


def test_claude_without_key_raises_model_unavailable(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    fake = FakeClaude()
    monkeypatch.setattr(claude, "_client", lambda: fake)
    with pytest.raises(ModelUnavailable, match="API key is not set"):
        llm.generate("claude", "instant", "sys", USER, json_schema=SCHEMA)
    assert fake.calls == []


class RaisingClaude(FakeClaude):
    def __init__(self, error):
        super().__init__()
        self.error = error

    def _create(self, endpoint, kwargs):
        raise self.error


def _request():
    import httpx2
    return httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def test_claude_offline_raises_model_unavailable(monkeypatch, dummy_key):
    error = anthropic.APIConnectionError(request=_request())
    monkeypatch.setattr(claude, "_client", lambda: RaisingClaude(error))
    with pytest.raises(ModelUnavailable, match="cannot reach the Claude API"):
        llm.generate("claude", "answer", "sys", USER)


def test_claude_wrong_key_raises_model_unavailable(monkeypatch, dummy_key):
    import httpx2
    error = anthropic.AuthenticationError("invalid x-api-key",
                                          response=httpx2.Response(401, request=_request()), body=None)
    monkeypatch.setattr(claude, "_client", lambda: RaisingClaude(error))
    with pytest.raises(ModelUnavailable, match="refused the API key"):
        llm.generate("claude", "answer", "sys", USER)


@pytest.mark.parametrize("error_class, status, message", [
    ("EnforcedSpendLimitReachedError", 429, "spend limit"),
    ("PaymentRequiredError", 402, "spend limit"),
    ("RateLimitError", 429, "is busy"),
    ("OverloadedError", 529, "is busy"),
    ("InternalServerError", 500, "is busy"),
    ("BadRequestError", 400, r"did not accept the request \(error 400\)"),
])
def test_claude_status_errors_give_one_plain_message(monkeypatch, dummy_key, error_class, status, message):
    import httpx2
    error = getattr(anthropic, error_class)("error", response=httpx2.Response(status, request=_request()),
                                            body=None)
    monkeypatch.setattr(claude, "_client", lambda: RaisingClaude(error))
    with pytest.raises(ModelUnavailable, match=message):
        llm.generate("claude", "answer", "sys", USER)


class RaisingOllama:
    def __init__(self, error):
        self.error = error

    def chat(self, **kwargs):
        raise self.error


@pytest.mark.parametrize("status, message", [(404, "ollama pull qwen2.5:3b"),
                                             (500, "Ollama returned an error")])
def test_ollama_errors_give_one_plain_message(monkeypatch, status, message):
    monkeypatch.setattr(local, "_client", lambda: RaisingOllama(ollama.ResponseError("model not found", status)))
    with pytest.raises(ModelUnavailable, match=message):
        llm.generate("local", "answer", "sys", USER)


class FakeOllama:
    def __init__(self):
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            model="qwen2.5:3b", created_at="2026-11-27T00:00:00Z", done=True, done_reason="stop",
            total_duration=1, load_duration=1, prompt_eval_count=12, prompt_eval_duration=1,
            eval_count=3, eval_duration=1, logprobs=None,
            message=SimpleNamespace(role="assistant", content="ok"))


def test_local_call_shape(monkeypatch):
    fake = FakeOllama()
    monkeypatch.setattr(local, "_client", lambda: fake)
    reply = llm.generate("local", "answer", "sys", USER)
    kw = fake.calls[0]
    assert kw["model"] == "qwen2.5:3b" and kw["messages"] == [{"role": "system", "content": "sys"}] + USER
    assert kw["options"] == {"num_ctx": 8192, "temperature": 0, "num_predict": 800}
    assert "format" not in kw
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("ok", 12, 3)
    assert usage_lines()[0]["cost_usd"] == 0


def test_local_unreachable_raises_model_unavailable(monkeypatch):
    monkeypatch.setitem(config.load_config()["ollama"], "host", "http://127.0.0.1:9")
    with pytest.raises(ModelUnavailable, match="Ollama is not running"):
        llm.generate("local", "answer", "sys", USER)


@pytest.mark.live
def test_live_local_ok():
    reply = llm.generate("local", "answer", "Reply with the word OK and nothing else.",
                         [{"role": "user", "content": "Say it."}])
    assert "OK" in reply.text.upper()


@pytest.mark.live
def test_live_haiku_json():
    reply = llm.generate("claude", "instant", "Return JSON that matches the schema.",
                         [{"role": "user", "content": "Put the word blue in the word field."}],
                         json_schema=SCHEMA)
    assert json.loads(reply.text)["word"].lower() == "blue"


def test_spend_total_skips_lines_that_are_not_objects(tmp_path, monkeypatch):
    monkeypatch.setenv("SKILLMEM_LOGS_DIR", str(tmp_path))
    (tmp_path / "usage.jsonl").write_text('[]\n5\n{"cost_usd": null}\n{"cost_usd": 0.5}\n', encoding="utf-8")
    assert usage.total_spent_usd() == 0.5
