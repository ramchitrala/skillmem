import json

import pytest

from skillmem.memory import session_log

U = "user-a"


def test_new_session_id_counts_up():
    assert session_log.new_session_id(U) == "s001"
    session_log.append_turn(U, "s001", "user", "hi")
    assert session_log.new_session_id(U) == "s002"


def test_turns_are_read_back_in_order():
    session_log.append_turn(U, "s001", "user", "How do I add a page?")
    session_log.append_turn(U, "s001", "assistant", "Click Add Page [1].", {"model": "m"})
    session_log.append_turn(U, "s001", "user", "Simpler, please.")
    turns = session_log.read_turns(U, "s001")
    assert [t["role"] for t in turns] == ["user", "assistant", "user"]
    assert turns[1]["meta"] == {"model": "m"}
    assert session_log.read_user_turns(U, "s001") == ["How do I add a page?", "Simpler, please."]


def test_finalize_redacted():
    session_log.append_turn(U, "s001", "user", "I am Priya Sharma. Simpler, please.")
    session_log.append_turn(U, "s001", "assistant", "Sure, Priya Sharma.")
    session_log.finalize_redacted(U, "s001")
    raw = session_log.session_path(U, "s001").read_text(encoding="utf-8")
    assert "Priya" not in raw and "<PERSON>" in raw
    assert json.loads(raw.splitlines()[-1])["event"] == "ended" and session_log.is_ended(U, "s001")
    assert session_log.read_user_turns(U, "s001") == ["I am <PERSON>. Simpler, please."]


@pytest.mark.parametrize("separator", [" ", " ", "\x85"])
def test_pasted_line_separator_keeps_the_session_file_readable(separator):
    # Text pasted from web pages can hold U+2028. json.dumps keeps it as typed,
    # and splitlines() would cut the JSON line in two.
    session_log.append_turn(U, "s001", "user", f"Hello{separator}world")
    assert session_log.read_user_turns(U, "s001") == [f"Hello{separator}world"]
    session_log.finalize_redacted(U, "s001")
    assert session_log.is_ended(U, "s001")


def test_append_after_end_refused():
    session_log.append_turn(U, "s001", "user", "hi")
    session_log.finalize_redacted(U, "s001")
    with pytest.raises(ValueError):
        session_log.append_turn(U, "s001", "user", "hello again")


def test_bad_session_id_rejected():
    with pytest.raises(ValueError):
        session_log.session_path(U, "../s001")


def test_missing_session_reads_empty():
    assert session_log.read_turns(U, "s009") == [] and not session_log.is_ended(U, "s009")


def test_session_ids_are_sorted_by_number():
    for session_id in ("s1000", "s002", "s999"):
        session_log.append_turn(U, session_id, "user", "hi")
    assert session_log.session_ids(U) == ["s002", "s999", "s1000"]
    assert session_log.session_ids("user-b") == []


def test_is_open():
    session_log.append_turn(U, "s001", "user", "hi")
    assert session_log.is_open(U, "s001") and not session_log.is_open(U, "s002")
    session_log.finalize_redacted(U, "s001")
    assert not session_log.is_open(U, "s001")
