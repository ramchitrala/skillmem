import pytest

from skillmem.skill import meta, store


def test_missing_files_give_empty_shapes():
    assert meta.load_meta("user-a") == {"next_id": {"E": 1, "L": 1, "A": 1, "P": 1}, "rules": {}}
    assert meta.load_pending("user-a") == []


def test_empty_shape_is_a_fresh_copy():
    first = meta.load_meta("user-a")
    meta.take_id(first, "E")
    assert meta.load_meta("user-a")["next_id"]["E"] == 1


def test_take_id_never_reuses():
    m = meta.load_meta("user-a")
    assert meta.take_id(m, "E") == "E1" and meta.take_id(m, "E") == "E2"
    m["rules"].pop("E2", None)              # deleting a rule does not free its ID
    assert meta.peek_id(m, "E") == "E3" and m["next_id"]["E"] == 3


def test_save_and_load_round_trip():
    m = meta.load_meta("user-a")
    meta.take_id(m, "L")
    m["rules"]["L1"] = {"source": "session_end", "sessions": ["s001", "s002"],
                        "quotes": ["simpler please"], "created": "2026-11-27T00:00:00Z"}
    meta.save_meta("user-a", m)
    pending = [{"id": "P1", "section": "learned", "text": "Use simpler words.",
                "sessions": ["s001"], "quotes": [], "first_session": 1}]
    meta.save_pending("user-a", pending)
    assert meta.load_meta("user-a") == m and meta.load_pending("user-a") == pending
    assert (store.user_dir("user-a") / "rules_meta.json").exists()
    assert (store.user_dir("user-a") / "pending.json").exists()


def test_session_number():
    assert meta.session_number("s006") == 6 and meta.session_number("s1000") == 1000
    for bad in ["6", "s06", "x006", "s006a", None]:
        with pytest.raises(ValueError):
            meta.session_number(bad)


def test_session_id_with_a_line_break_is_rejected():
    with pytest.raises(ValueError):
        meta.session_number("s001\n")
