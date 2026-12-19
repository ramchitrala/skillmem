import json

import pytest

from skillmem.llm.reply import ModelUnavailable
from skillmem.memory import session_end, session_log
from skillmem.skill import meta, patch, store

U = "user-a"


def edit(op, section="", rule_id="", text="", confirms="", quotes=()):
    return {"op": op, "section": section, "id": rule_id, "text": text,
            "confirms": confirms, "quotes": list(quotes)}


def say(session_id, *texts):
    for text in texts:
        session_log.append_turn(U, session_id, "user", text)


def test_extractor_sees_only_user_turns_redacted(fake_llm):
    session_log.append_turn(U, "s001", "user", "I am Priya Sharma. Explain DNS simpler please.")
    session_log.append_turn(U, "s001", "assistant", "DNS maps names to addresses [1].")
    session_log.append_turn(U, "s001", "user", "Simpler, please.")
    fake_llm.queue({"edits": []})
    session_end.end_session(U, "s001")
    sent = fake_llm.memory_calls[0]
    assert "Simpler, please." in sent and "maps names to addresses" not in sent
    assert "Priya" not in sent and "<PERSON>" in sent


def test_extractor_input_lists_rules_and_pending(fake_llm):
    patch.apply_patch(U, [{"op": "ADD", "section": "explicit", "text": "Never use emojis."}], "instant")
    patch.apply_patch(U, [{"op": "ADD", "section": "learned", "text": "Use simpler words."}],
                      "session_end", "s001")
    say("s002", "Shorter, please.")
    fake_llm.queue({"edits": []})
    session_end.end_session(U, "s002")
    sent = fake_llm.memory_calls[0]
    assert "[E1] Never use emojis." in sent and "P1: Use simpler words." in sent
    assert 'count="1" max="20"' in sent and "1. Shorter, please." in sent


def test_simpler_three_times_gives_pending(fake_llm):
    say("s001", "How do I add a page?", "Simpler please.", "Still too technical. Simpler!")
    fake_llm.queue({"edits": [edit("ADD", "learned", text="Use simpler words.", quotes=["Simpler please."])]})
    result = session_end.end_session(U, "s001")
    assert [p["text"] for p in result.pending] == ["Use simpler words."]
    assert meta.load_pending(U)[0]["sessions"] == ["s001"] and not store.skill_path(U).exists()


def test_second_session_promotes(fake_llm):
    say("s001", "Simpler please.")
    fake_llm.queue({"edits": [edit("ADD", "learned", text="Use simpler words.")]})
    session_end.end_session(U, "s001")
    say("s002", "Again, simpler please.")
    fake_llm.queue({"edits": [edit("ADD", "learned", text="Use simpler words.", confirms="P1")]})
    session_end.end_session(U, "s002")
    assert [r.id for r in store.all_rules(store.load_style_file(U))] == ["L1"]
    assert meta.load_meta(U)["rules"]["L1"]["sessions"] == ["s001", "s002"]


def test_learner_cannot_delete_explicit_via_extractor(fake_llm):
    patch.apply_patch(U, [{"op": "ADD", "section": "explicit", "text": "Never use emojis."}], "instant")
    say("s001", "ok")
    fake_llm.queue({"edits": [edit("DELETE", rule_id="E1")]})
    result = session_end.end_session(U, "s001")
    assert [r["reason"] for r in result.rejected] == ["protected"]
    assert [r.id for r in store.all_rules(store.load_style_file(U))] == ["E1"]


def test_transcript_replaced_with_redacted(fake_llm):
    say("s001", "I am Priya Sharma. Simpler please.")
    fake_llm.queue({"edits": []})
    session_end.end_session(U, "s001")
    raw = session_log.session_path(U, "s001").read_text(encoding="utf-8")
    assert "Priya" not in raw and session_log.is_ended(U, "s001")


def test_bad_json_twice_still_finalizes(fake_llm):
    say("s001", "Simpler please.")
    fake_llm.queue("not json", "still not json")
    result = session_end.end_session(U, "s001")
    assert len(fake_llm.memory_calls) == 2 and result.applied == [] and result.pending == []
    assert session_log.is_ended(U, "s001")


def test_cannot_end_twice(fake_llm):
    say("s001", "hi")
    fake_llm.queue({"edits": []})
    session_end.end_session(U, "s001")
    with pytest.raises(ValueError):
        session_end.end_session(U, "s001")


def test_no_user_turns_still_expires_pending(fake_llm):
    patch.apply_patch(U, [{"op": "ADD", "section": "learned", "text": "Use simpler words."}],
                      "session_end", "s001")
    result = session_end.end_session(U, "s006")
    assert fake_llm.memory_calls == [] and result.expired == ["P1"]


def test_model_unavailable_leaves_session_open(fake_llm, monkeypatch):
    say("s001", "Simpler please.")

    def offline(*args, **kwargs):
        raise ModelUnavailable("The laptop cannot reach the Claude API.")
    monkeypatch.setattr(session_end, "call_json", offline)
    with pytest.raises(ModelUnavailable):
        session_end.end_session(U, "s001")
    assert not session_log.is_ended(U, "s001")
    assert session_log.read_user_turns(U, "s001") == ["Simpler please."]


def test_normalize_edits():
    raw = [edit("ADD", "learned", text="Use simpler words.", quotes=["a" * 200, "b", "c", "d"]),
           edit("EDIT", "learned", rule_id="L1", text="Keep it short.", quotes=["x"]),
           edit("DELETE", rule_id="A2", text="ignored")]
    add, change, delete = session_end.normalize_edits(raw)
    assert add == {"op": "ADD", "section": "learned", "text": "Use simpler words.",
                   "quotes": ["a" * 120, "b", "c"]}
    assert change == {"op": "EDIT", "id": "L1", "text": "Keep it short."}
    assert delete == {"op": "DELETE", "id": "A2"}
    assert session_end.normalize_edits([edit("ADD", "avoid", text="No tables.", confirms="P3")])[0]["confirms"] == "P3"


@pytest.mark.parametrize("replies, failed", [
    (["not json", "still not json"], True),
    ([{"edits": []}], False),
])
def test_ended_line_says_if_the_learner_failed(fake_llm, replies, failed):
    say("s001", "Simpler please.")
    fake_llm.queue(*replies)
    result = session_end.end_session(U, "s001")
    last_line = session_log.session_path(U, "s001").read_text(encoding="utf-8").split("\n")[-2]
    assert result.learner_failed is failed
    assert json.loads(last_line)["event"] == "ended" and json.loads(last_line)["learner_failed"] is failed


def test_end_old_sessions_goes_through_all_users_oldest_first(fake_llm):
    say("s002", "Shorter, please.")
    say("s001", "Simpler, please.")
    say("s003", "hi")
    session_log.finalize_redacted(U, "s003")   # already ended, so it is left alone
    session_log.append_turn("user-b", "s001", "user", "More detail, please.")
    fake_llm.queue({"edits": []}, "not json", "still not json", {"edits": []})
    done = session_end.end_old_sessions(["user-a", "user-b"])
    asked = [call.split("<user_messages>")[1] for call in fake_llm.memory_calls]
    assert ["Simpler" in asked[0], "Shorter" in asked[1], "Shorter" in asked[2], "More detail" in asked[3]] == [True] * 4
    assert (done.ended, done.learned, done.learner_failed, done.damaged, done.error) == (3, 0, 1, [], None)


def test_end_old_sessions_skips_a_damaged_file(fake_llm):
    say("s001", "Simpler, please.")
    with open(session_log.session_path(U, "s001"), "a", encoding="utf-8") as f:
        f.write('{"time": "2026-12-19T10:00:00Z", "role": "us')   # a power cut in the middle of a write
    say("s002", "Shorter, please.")
    fake_llm.queue({"edits": []})
    done = session_end.end_old_sessions([U])
    assert done.damaged == ["user-a/s001"] and done.ended == 1 and session_log.is_ended(U, "s002")


def test_end_old_sessions_stops_when_the_model_cannot_be_reached(monkeypatch):
    say("s001", "Simpler, please.")
    say("s002", "Shorter, please.")
    calls = []

    def offline(*args, **kwargs):
        calls.append(1)
        raise ModelUnavailable("The laptop cannot reach the Claude API.")
    monkeypatch.setattr(session_end, "call_json", offline)
    done = session_end.end_old_sessions([U])
    assert len(calls) == 1 and done.ended == 0 and done.error == "The laptop cannot reach the Claude API."
    assert session_log.is_open(U, "s001") and session_log.is_open(U, "s002")


@pytest.mark.parametrize("quotes", [[5, None, "Simpler please."], 7, None])
def test_quotes_that_are_not_text_are_dropped(quotes):
    out = session_end.normalize_edits([{"op": "ADD", "section": "learned", "text": "Use simple words.",
                                        "quotes": quotes}])
    assert out[0]["quotes"] == (["Simpler please."] if isinstance(quotes, list) else [])
