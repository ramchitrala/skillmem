from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from skillmem import chat
from skillmem.chat import TurnResult
from skillmem.llm.reply import ModelUnavailable
from skillmem.llm.usage import BudgetExceeded
from skillmem.memory import session_end, session_log
from skillmem.rag.retrieve import Chunk, IndexMissing
from skillmem.skill import patch
from skillmem.skill.patch import PatchResult

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")
DOMAIN = Chunk("a#c0", "a", "Connect a domain", "https://support.wix.com/a", "Open Domains...", 0.8)
OTHER = Chunk("b#c0", "b", "Wix Payments", "https://support.wix.com/b", "Payments...", 0.4)
ANSWER = "Open Domains and click Connect [1]."


def run_app():
    return AppTest.from_file(APP, default_timeout=60).run()


@pytest.fixture(autouse=True)
def fresh_app_start():
    # The app ends old sessions once per app start. One test run counts as one
    # start, so every test clears that memory first.
    st.cache_resource.clear()


@pytest.fixture
def fake_turn(monkeypatch):
    """Stands in for chat.answer_turn but keeps its side effect: the session file."""
    calls = []

    def answer_turn(user_id, session_id, message, history, backend):
        calls.append({"message": message, "history": list(history), "backend": backend})
        session_log.append_turn(user_id, session_id, "user", message)
        session_log.append_turn(user_id, session_id, "assistant", ANSWER)
        return TurnResult(ANSWER, None, [DOMAIN], [DOMAIN, OTHER], "fake-model", 0.1, 10, 5)

    monkeypatch.setattr(chat, "answer_turn", answer_turn)
    return calls


def all_markdown(at):
    return " ".join(m.value for m in at.markdown)


def test_app_loads_with_controls():
    at = run_app()
    assert not at.exception
    assert at.sidebar.selectbox[0].options == ["user-a", "user-b", "user-c"]
    assert at.sidebar.radio[0].options == ["Local (qwen2.5:3b)", "Claude (Sonnet 5.5)"]
    assert [b.label for b in at.sidebar.button] == ["End session"] and at.sidebar.button[0].disabled
    assert at.sidebar.toggle[0].label == "Developer panel" and at.sidebar.toggle[0].value is False


def test_chat_shows_reply_and_sources(fake_turn):
    at = run_app()
    at.chat_input[0].set_value("How do I connect a domain?").run()
    text = all_markdown(at)
    assert ANSWER in text and "Connect a domain" in text and "Wix Payments" not in text
    assert fake_turn[0]["message"] == "How do I connect a domain?" and fake_turn[0]["backend"] == "local"


def test_chat_avatars_are_neutral_icons(fake_turn):
    # Streamlit's default avatars are red and orange, which do not fit the neutral theme.
    at = run_app()
    at.chat_input[0].set_value("Hi?").run()
    assert [m.avatar for m in at.chat_message] == [":material/person:", ":material/menu_book:"]


def test_history_is_passed_on_the_next_turn(fake_turn):
    at = run_app()
    at.chat_input[0].set_value("First?").run()
    at.chat_input[0].set_value("Second?").run()
    assert [m["content"] for m in fake_turn[1]["history"]] == ["First?", ANSWER]


def test_model_choice_is_used(fake_turn):
    at = run_app()
    at.sidebar.radio[0].set_value("Claude (Sonnet 5.5)").run()
    at.chat_input[0].set_value("Hi?").run()
    assert fake_turn[0]["backend"] == "claude"


@pytest.mark.parametrize("error", [
    ModelUnavailable("Ollama is not running. Start the Ollama app. Then send your message again."),
    BudgetExceeded("The project used all of its US$10 Claude API budget. Select the local model."),
    IndexMissing("The document index is missing. Build it with: python -m skillmem.rag.ingest"),
])
def test_model_errors_show_one_plain_message(monkeypatch, error):
    def fails(*args, **kwargs):
        raise error
    monkeypatch.setattr(chat, "answer_turn", fails)
    at = run_app()
    at.chat_input[0].set_value("Hi?").run()
    assert not at.exception and at.error[0].value == str(error)


def test_user_picker_locked_during_session(fake_turn):
    at = run_app()
    at.chat_input[0].set_value("Hi?").run()
    assert at.sidebar.selectbox[0].disabled and not at.sidebar.button[0].disabled
    assert "End the session to switch user." in [c.value for c in at.sidebar.caption]


def test_end_session_shows_summary_and_starts_a_new_session(fake_turn, monkeypatch):
    monkeypatch.setattr(session_end, "end_session", lambda user_id, session_id: PatchResult(
        applied=[{"op": "ADD", "section": "learned", "id": "L1", "text": "Use simpler words."}],
        pending=[{"id": "P2"}], rejected=[], version=1))
    at = run_app()
    at.chat_input[0].set_value("Hi?").run()
    first = at.session_state["session_id"]
    at.sidebar.button[0].click().run()
    assert at.session_state["session_id"] != first and at.session_state["history"] == []
    assert at.success[0].value == "Session ended. New learned rules: 1. Pending rules: 1. Rejected edits: 0."


def test_end_session_error_keeps_the_session(fake_turn, monkeypatch):
    def offline(user_id, session_id):
        raise ModelUnavailable("The laptop cannot reach the Claude API.")
    monkeypatch.setattr(session_end, "end_session", offline)
    at = run_app()
    at.chat_input[0].set_value("Hi?").run()
    first = at.session_state["session_id"]
    at.sidebar.button[0].click().run()
    assert at.error[0].value == "The laptop cannot reach the Claude API."
    assert at.session_state["session_id"] == first and len(at.session_state["history"]) == 2


def test_developer_panel_hides_uncited_heading_when_nothing_is_uncited(monkeypatch):
    monkeypatch.setattr(chat, "answer_turn", lambda *args: TurnResult(
        "Saved: Use bullet points.", "Saved: Use bullet points.", [], [], "", 0.0, 0, 0))
    at = run_app()
    at.chat_input[0].set_value("remember: use bullet points").run()
    at.sidebar.toggle[0].set_value(True).run()
    assert not any("not cited" in c.value for c in at.caption)


def test_developer_panel_shows_style_file_and_uncited_chunks(fake_turn):
    patch.apply_patch("user-a", [{"op": "ADD", "section": "explicit", "text": "Never use emojis."}], "instant")
    at = run_app()
    at.chat_input[0].set_value("Hi?").run()
    at.sidebar.toggle[0].set_value(True).run()
    code = " ".join(c.value for c in at.code)
    assert "[E1] Never use emojis." in code and 'ADD E1 | "Never use emojis." | applied' in code
    assert "Wix Payments" in all_markdown(at)   # retrieved but not cited


def test_end_session_says_when_the_learner_failed(fake_turn, monkeypatch):
    monkeypatch.setattr(session_end, "end_session",
                        lambda user_id, session_id: PatchResult(learner_failed=True))
    at = run_app()
    at.chat_input[0].set_value("Hi?").run()
    at.sidebar.button[0].click().run()
    assert at.warning[0].value == ("Session ended, but the learner gave no usable answer, "
                                   "so nothing was learned from this session.")
    assert not at.success


def test_app_start_ends_old_sessions(fake_llm):
    session_log.append_turn("user-a", "s001", "user", "I am Priya Sharma. Simpler please.")
    session_log.append_turn("user-b", "s004", "user", "Shorter, please.")
    fake_llm.queue({"edits": []}, {"edits": []})
    at = run_app()
    assert at.success[0].value == "Ended 2 old sessions. New learned rules: 0."
    assert session_log.is_ended("user-a", "s001") and session_log.is_ended("user-b", "s004")
    assert "Priya" not in session_log.session_path("user-a", "s001").read_text(encoding="utf-8")
    assert at.session_state["session_id"] == "s002"
    assert not run_app().success   # the note shows once, not in every new tab


def test_second_tab_does_not_end_the_open_session(fake_turn, fake_llm):
    first = run_app()
    first.chat_input[0].set_value("Hi?").run()
    run_app()   # a second browser tab
    assert fake_llm.memory_calls == [] and session_log.is_open("user-a", "s001")
    first.chat_input[0].set_value("Still here?").run()
    assert not first.exception and len(fake_turn) == 2


def test_app_opens_when_old_sessions_cannot_be_ended(monkeypatch):
    session_log.append_turn("user-a", "s001", "user", "Simpler please.")

    def offline(*args, **kwargs):
        raise ModelUnavailable("The laptop cannot reach the Claude API.")
    monkeypatch.setattr(session_end, "call_json", offline)
    at = run_app()
    assert not at.exception and session_log.is_open("user-a", "s001")
    assert at.warning[0].value == "Some old sessions are still open. The laptop cannot reach the Claude API."
