"""Shared test setup.

Every test gets its own empty users, index and log folders, so no test can
change the real style files, the real index or the real API spend log.
"""
import json

import pytest

from skillmem.llm.reply import Reply


class FakeLLM:
    """Stands in for skillmem.llm.generate, so unit tests cost nothing.

    Memory calls ("instant", "extract") return the queued JSON in order and
    record the user text they were sent. Answer calls record the system
    prompt and messages and return answer_text.
    """

    def __init__(self):
        self._queue = []
        self.memory_calls = []
        self.systems = []
        self.answer_messages = []
        self.answer_text = "Open Domains and click Connect [1]."
        self.answer_stop_reason = "end_turn"

    def queue(self, *values):
        self._queue.extend(values)   # a dict becomes JSON text; a str is sent as is

    def __call__(self, backend, purpose, system, messages, json_schema=None):
        if purpose == "answer":
            self.systems.append(system)
            self.answer_messages.append(messages)
            return Reply(self.answer_text, "fake-model", 100, 20, 0.01, self.answer_stop_reason)
        self.memory_calls.append(messages[-1]["content"])
        value = self._queue.pop(0) if self._queue else {}
        text = value if isinstance(value, str) else json.dumps(value)
        return Reply(text, "fake-model", 50, 10, 0.01, "end_turn")


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr("skillmem.llm.generate", fake)
    return fake


@pytest.fixture(autouse=True)
def isolated_folders(tmp_path, monkeypatch, request):
    monkeypatch.setenv("SKILLMEM_USERS_DIR", str(tmp_path / "users"))
    monkeypatch.setenv("SKILLMEM_INDEX_DIR", str(tmp_path / "index"))
    # Live tests spend real money, so their usage must reach the real log,
    # where the budget check can count it.
    if request.node.get_closest_marker("live") is None:
        monkeypatch.setenv("SKILLMEM_LOGS_DIR", str(tmp_path / "logs"))
