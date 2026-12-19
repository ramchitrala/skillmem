"""Bookkeeping files next to SKILL.md.

rules_meta.json records, for each rule, who made it and which sessions support
it (this finds the weakest learned rule when the file is full). It also holds
the ID counters, so a deleted rule's ID is never given out again.
pending.json holds learned rules seen in only one session so far.
"""
import copy
import json
import re

from skillmem.files import atomic_write_text
from skillmem.skill.store import user_dir

EMPTY_META = {"next_id": {"E": 1, "L": 1, "A": 1, "P": 1}, "rules": {}}
_SESSION_ID = re.compile(r"s(\d{3,})")


def _read_json(path, empty):
    if not path.exists():
        return copy.deepcopy(empty)   # a fresh copy, so callers cannot change the template
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path, value) -> None:
    atomic_write_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def load_meta(user_id: str) -> dict:
    return _read_json(user_dir(user_id) / "rules_meta.json", EMPTY_META)


def save_meta(user_id: str, meta: dict) -> None:
    _write_json(user_dir(user_id) / "rules_meta.json", meta)


def load_pending(user_id: str) -> list[dict]:
    return _read_json(user_dir(user_id) / "pending.json", [])


def save_pending(user_id: str, pending: list[dict]) -> None:
    _write_json(user_dir(user_id) / "pending.json", pending)


def peek_id(meta: dict, prefix: str) -> str:
    return f"{prefix}{meta['next_id'][prefix]}"


def take_id(meta: dict, prefix: str) -> str:
    rule_id = peek_id(meta, prefix)
    meta["next_id"][prefix] += 1
    return rule_id


def session_number(session_id: str) -> int:
    match = _SESSION_ID.fullmatch(session_id) if isinstance(session_id, str) else None
    if not match:
        raise ValueError(f"Invalid session ID: {session_id!r}")
    return int(match.group(1))
