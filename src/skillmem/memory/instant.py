"""The instant path: "remember", "from now on", "always", "never", "forget".

A saved rule applies from the very next answer, because the answer prompt
re-reads the style file every turn. Only the user's own message reaches this
module (design rule 3), never a retrieved document or a model answer.
"""
import re
from dataclasses import dataclass
from pathlib import Path

from skillmem.llm.reply import ModelUnavailable
from skillmem.llm.usage import BudgetExceeded
from skillmem.memory.json_call import call_json
from skillmem.privacy.redact import redact
from skillmem.skill import store
from skillmem.skill.patch import apply_patch

# A cheap word check first, so ordinary questions never cost a model call.
COMMAND_PATTERN = re.compile(r"\b(remember|from now on|always|never|stop \w+ing|forget)\b", re.IGNORECASE)

INSTANT_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["add", "delete", "fact", "none"]},
        "rule": {"type": "string"},
        "target_id": {"type": "string"},
        "has_question": {"type": "boolean"},
    },
    "required": ["kind", "rule", "target_id", "has_question"],
    "additionalProperties": False,
}

FACT = "I only save answer-style preferences, not personal details, so I did not save that."
PERSONAL_DATA = "Not saved: that rule would contain personal data."
FULL = "Your style file is full. Say 'forget ...' to remove one first."
UNKNOWN_TARGET = "I could not tell which rule to forget. Your rules are:"
NO_RULES = "You have no saved style rules."
FAILED = "I could not save that rule. Please try again."
# An ordinary question can hold "never" too, so do not call it a rule.
FAILED_QUESTION = "I could not check this message for a style rule, so I saved nothing."


@dataclass
class InstantResult:
    notice: str          # one short line for the chat
    has_question: bool   # the message also needs an answer
    changed: bool        # the style file changed


def looks_like_command(message: str) -> bool:
    return bool(COMMAND_PATTERN.search(message))


def _prompt() -> str:
    return (Path(__file__).parent / "prompts" / "instant.md").read_text(encoding="utf-8")


def _is_valid(value: dict) -> bool:
    return (value.get("kind") in ("add", "delete", "fact", "none")
            and isinstance(value.get("rule"), str) and isinstance(value.get("target_id"), str)
            and isinstance(value.get("has_question"), bool))


def handle_message(user_id: str, message: str) -> InstantResult | None:
    if not looks_like_command(message):
        return None
    sf = store.load_style_file(user_id)
    rules = "\n".join(f"[{r.id}] {r.text}" for r in store.all_rules(sf)) or "(no rules yet)"
    user = f"Current rules:\n{rules}\n\n<message>\n{redact(message)}\n</message>"
    # If the check cannot run, a question mark is the best guess that the
    # message also needs an answer; a bare command does not.
    asks = "?" in message
    try:
        decision = call_json("instant", _prompt(), user, INSTANT_SCHEMA, _is_valid)
    except (BudgetExceeded, ModelUnavailable) as error:
        return InstantResult(str(error), asks, False)
    if decision is None:
        return InstantResult(FAILED_QUESTION if asks else FAILED, asks, False)

    kind, has_question = decision["kind"], decision["has_question"]
    if kind == "none":
        return None
    if kind == "fact":
        return InstantResult(FACT, has_question, False)
    if kind == "add":
        return _add(user_id, sf, decision["rule"].strip(), has_question)
    return _delete(user_id, sf, decision["target_id"].strip(), has_question)


def _add(user_id: str, sf, rule: str, has_question: bool) -> InstantResult:
    before = {r.id: r.text for r in store.all_rules(sf)}
    result = apply_patch(user_id, [{"op": "ADD", "section": "explicit", "text": rule}], "instant")
    if result.applied:
        notice = f"Saved: {result.applied[0]['text']}"
        if result.evicted:
            # The user has no editor, so say plainly which learned rule made room.
            dropped = "; ".join(before.get(rule_id, rule_id) for rule_id in result.evicted)
            notice += f" To make room, I removed the learned rule: {dropped}"
        return InstantResult(notice, has_question, True)
    reason = result.rejected[0]["reason"] if result.rejected else "invalid"
    notice = {"duplicate": f"Already saved: {rule}", "personal_data": PERSONAL_DATA,
              "full": FULL}.get(reason, FAILED)
    return InstantResult(notice, has_question, False)


def _delete(user_id: str, sf, target: str, has_question: bool) -> InstantResult:
    rules = store.all_rules(sf)
    if not rules:
        return InstantResult(NO_RULES, has_question, False)
    if store.find_rule(sf, target) is None:
        listing = "; ".join(f"{r.id}: {r.text}" for r in rules)
        return InstantResult(f"{UNKNOWN_TARGET} {listing}", has_question, False)
    result = apply_patch(user_id, [{"op": "DELETE", "id": target}], "instant")
    if result.applied:
        return InstantResult(f"Removed: {result.applied[0]['text']}", has_question, True)
    return InstantResult(FAILED, has_question, False)
