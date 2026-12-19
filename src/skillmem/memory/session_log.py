"""Session files: users/<user_id>/sessions/<session_id>.jsonl, one JSON line per turn.

Turns are saved as typed while a session runs. After the session-end run the
file is rewritten with every text redacted, so only redacted text stays on disk.
"""
import json
import time

from skillmem.files import atomic_write_text
from skillmem.privacy.redact import redact
from skillmem.skill import store
from skillmem.skill.meta import session_number


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _folder(user_id: str):
    return store.user_dir(user_id) / "sessions"


def session_path(user_id: str, session_id: str):
    session_number(session_id)   # rejects anything that is not s001, s002, ...
    return _folder(user_id) / f"{session_id}.jsonl"


def session_ids(user_id: str) -> list[str]:
    """Every session of the user, oldest first."""
    found = []
    folder = _folder(user_id)
    if folder.exists():
        for path in folder.glob("s*.jsonl"):
            try:
                session_number(path.stem)
            except ValueError:
                continue
            found.append(path.stem)
    # By number, because "s1000" sorts before "s999" as text.
    return sorted(found, key=session_number)


def new_session_id(user_id: str) -> str:
    ids = session_ids(user_id)
    return f"s{(session_number(ids[-1]) if ids else 0) + 1:03d}"


def _lines(user_id: str, session_id: str) -> list[dict]:
    path = session_path(user_id, session_id)
    if not path.exists():
        return []
    # Split only at "\n". json.dumps writes characters such as U+2028 as typed,
    # and splitlines() would cut a JSON line in two at them.
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def read_turns(user_id: str, session_id: str) -> list[dict]:
    return [line for line in _lines(user_id, session_id) if "role" in line]


def read_user_turns(user_id: str, session_id: str) -> list[str]:
    # The session-end learner reads only these (design rule 4).
    return [t["text"] for t in read_turns(user_id, session_id) if t["role"] == "user"]


def is_ended(user_id: str, session_id: str) -> bool:
    return any(line.get("event") == "ended" for line in _lines(user_id, session_id))


def is_open(user_id: str, session_id: str) -> bool:
    return bool(read_turns(user_id, session_id)) and not is_ended(user_id, session_id)


def append_turn(user_id: str, session_id: str, role: str, text: str, meta: dict | None = None) -> None:
    if is_ended(user_id, session_id):
        raise ValueError(f"Session {session_id} has already ended.")
    path = session_path(user_id, session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = {"time": _now(), "role": role, "text": text, "meta": meta or {}}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def finalize_redacted(user_id: str, session_id: str, learner_failed: bool = False) -> None:
    lines = [json.dumps({**turn, "text": redact(turn["text"])}, ensure_ascii=False)
             for turn in read_turns(user_id, session_id)]
    lines.append(json.dumps({"event": "ended", "time": _now(), "learner_failed": learner_failed}))
    atomic_write_text(session_path(user_id, session_id), "\n".join(lines) + "\n")
