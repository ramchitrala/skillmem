"""The session-end learner: turns one session into small style-rule edits.

It reads only the user's own turns (design rule 4), redacts them before they
leave the laptop, asks the memory model for edits, and sends the edits to
apply_patch. apply_patch holds new learned rules as pending until a second
session confirms them. If the model cannot be reached, the session stays
open, so nothing is lost and the user can try again.
"""
from dataclasses import dataclass, field
from pathlib import Path

from skillmem import config
from skillmem.llm.reply import ModelUnavailable
from skillmem.llm.usage import BudgetExceeded
from skillmem.memory import session_log
from skillmem.memory.json_call import call_json
from skillmem.privacy.redact import redact
from skillmem.skill import meta, store
from skillmem.skill.patch import PatchResult, apply_patch

MAX_QUOTES, MAX_QUOTE_CHARS = 3, 120

_EDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "op": {"type": "string", "enum": ["ADD", "EDIT", "DELETE"]},
        "section": {"type": "string", "enum": ["learned", "avoid", ""]},
        "id": {"type": "string"},
        "text": {"type": "string"},
        "confirms": {"type": "string"},
        "quotes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["op", "section", "id", "text", "confirms", "quotes"],
    "additionalProperties": False,
}
EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {"edits": {"type": "array", "items": _EDIT_SCHEMA}},
    "required": ["edits"],
    "additionalProperties": False,
}


def _prompt() -> str:
    return (Path(__file__).parent / "prompts" / "extractor.md").read_text(encoding="utf-8")


def _is_valid(value: dict) -> bool:
    edits = value.get("edits")
    return isinstance(edits, list) and all(isinstance(e, dict) and "op" in e for e in edits)


def build_extractor_input(sf, pending: list[dict], user_turns: list[str]) -> str:
    rules = store.all_rules(sf)
    max_rules = config.load_config()["style"]["max_rules"]
    rule_lines = "\n".join(f"[{r.id}] {r.text}" for r in rules) or "(none)"
    pending_lines = "\n".join(f"{p['id']}: {p['text']}" for p in pending) or "(none)"
    message_lines = "\n".join(f"{i}. {text}" for i, text in enumerate(user_turns, start=1)) or "(none)"
    return (f'<current_rules count="{len(rules)}" max="{max_rules}">\n{rule_lines}\n</current_rules>\n\n'
            f"<pending_rules>\n{pending_lines}\n</pending_rules>\n\n"
            f"<user_messages>\n{message_lines}\n</user_messages>")


def normalize_edits(raw: list[dict]) -> list[dict]:
    """Keep only the fields each kind of edit uses, and drop empty ones."""
    edits = []
    for item in raw:
        op = item.get("op")
        if op == "ADD":
            quotes = item.get("quotes") if isinstance(item.get("quotes"), list) else []
            edit = {"op": op, "section": item.get("section", ""), "text": item.get("text", ""),
                    "quotes": [q[:MAX_QUOTE_CHARS] for q in quotes if isinstance(q, str) and q][:MAX_QUOTES]}
            if item.get("confirms"):
                edit["confirms"] = item["confirms"]
        elif op == "EDIT":
            edit = {"op": op, "id": item.get("id", ""), "text": item.get("text", "")}
        else:
            edit = {"op": op, "id": item.get("id", "")}
        edits.append(edit)
    return edits


def end_session(user_id: str, session_id: str) -> PatchResult:
    if session_log.is_ended(user_id, session_id):
        raise ValueError(f"Session {session_id} has already ended.")
    turns = [redact(text) for text in session_log.read_user_turns(user_id, session_id)]
    edits, learner_failed = [], False
    if turns:
        sf, pending = store.load_style_file(user_id), meta.load_pending(user_id)
        # A model error here stops before anything is changed, so the session stays open.
        decision = call_json("extract", _prompt(), build_extractor_input(sf, pending, turns),
                             EXTRACT_SCHEMA, _is_valid)
        learner_failed = decision is None   # no usable answer, even after the retry
        edits = normalize_edits(decision["edits"]) if decision else []
    # Always called, even with no edits, so old pending rules can expire.
    result = apply_patch(user_id, edits, "session_end", session_id)
    result.learner_failed = learner_failed
    session_log.finalize_redacted(user_id, session_id, learner_failed)
    return result


@dataclass
class OldSessions:
    ended: int = 0
    learned: int = 0
    learner_failed: int = 0
    damaged: list = field(default_factory=list)   # such as "user-a/s001"
    error: str | None = None


def end_old_sessions(user_ids: list[str]) -> OldSessions:
    """End every session that was left open, oldest first."""
    done = OldSessions()
    for user_id in user_ids:
        for session_id in session_log.session_ids(user_id):
            try:
                if not session_log.is_open(user_id, session_id):
                    continue
                result = end_session(user_id, session_id)
            except ValueError:
                # One damaged file (a power cut during a write) must not stop the app.
                done.damaged.append(f"{user_id}/{session_id}")
                continue
            except (ModelUnavailable, BudgetExceeded) as error:
                done.error = str(error)   # every later call would fail the same way
                return done
            done.ended += 1
            done.learned += sum(1 for e in result.applied if e["op"] == "ADD")
            done.learner_failed += result.learner_failed
    return done
