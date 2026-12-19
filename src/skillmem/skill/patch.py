"""apply_patch: the only way a style rule changes.

Both memory paths send small edits here: the instant path (the user's own
"remember" and "forget" commands) and the session-end learner. One file lock
covers the whole read-change-write. Every change saves a copy of the previous
version, and every outcome gets one line in changelog.md.
"""
import copy
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from filelock import FileLock

from skillmem import config
from skillmem.files import atomic_write_text
from skillmem.privacy.redact import contains_pii, redact
from skillmem.skill import meta, store
from skillmem.skill.store import Rule, StyleFile

OPS = ("ADD", "EDIT", "DELETE")
SOURCES = ("instant", "session_end")
# Explicit rules come only from the user's own commands (design rule 6).
ADD_SECTIONS = {"instant": ("explicit",), "session_end": ("learned", "avoid")}
MAX_QUOTES = 6
RULE_ID = re.compile(r"[ELA]\d+")
# Presidio writes tags such as <PERSON> where it removed personal data.
REDACTION_TAG = re.compile(r"<[A-Z][A-Z_]*>")
# Tag-like text such as </style_rules> could close the style block of the
# answer prompt. A lone ">" stays allowed: Wix help text writes menu paths with it.
MARKUP = re.compile(r"<\s*/?\s*[A-Za-z][^<>]*>")


@dataclass
class PatchResult:
    applied: list = field(default_factory=list)
    pending: list = field(default_factory=list)
    rejected: list = field(default_factory=list)   # {"edit": ..., "reason": ...}
    evicted: list = field(default_factory=list)
    expired: list = field(default_factory=list)
    version: int = 0
    learner_failed: bool = False   # set only by end_session


@dataclass
class _State:
    user_id: str
    source: str
    session_id: str | None
    session_num: int | None
    limits: dict
    sf: StyleFile
    meta: dict
    pending: list
    result: PatchResult = field(default_factory=PatchResult)
    log: list = field(default_factory=list)   # (op, id, text, outcome)
    rules_changed: bool = False
    meta_changed: bool = False
    pending_changed: bool = False


def apply_patch(user_id: str, edits: list[dict], source: str,
                session_id: str | None = None) -> PatchResult:
    if source not in SOURCES:
        raise ValueError(f"Unknown source: {source!r}")
    session_num = meta.session_number(session_id) if source == "session_end" else None
    folder = store.user_dir(user_id)   # also rejects unsafe user IDs
    folder.mkdir(parents=True, exist_ok=True)
    limits = config.load_config()["style"]

    with FileLock(str(folder / ".lock"), timeout=10):
        st = _State(user_id, source, session_id, session_num, limits, store.load_style_file(user_id),
                    meta.load_meta(user_id), meta.load_pending(user_id))
        cleaned = []
        for edit in edits:
            clean = _clean(edit, limits["max_rule_chars"])
            if clean is None:
                _reject(st, edit, "invalid")
            else:
                cleaned.append(clean)
        # Deletes first, so a learner that deletes a rule to make room can add one in the same patch.
        for op, handler in (("DELETE", _delete), ("EDIT", _edit), ("ADD", _add)):
            for edit in (e for e in cleaned if e["op"] == op):
                handler(st, edit)
        if source == "session_end":
            _expire(st)
        _write(st)
        return st.result


def _clean(edit, max_chars: int) -> dict | None:
    """A cleaned copy of a well-formed edit, or None."""
    if not isinstance(edit, dict) or edit.get("op") not in OPS:
        return None
    op, clean = edit["op"], {"op": edit["op"]}
    if op in ("EDIT", "DELETE"):
        if not isinstance(edit.get("id"), str) or not RULE_ID.fullmatch(edit["id"]):
            return None
        clean["id"] = edit["id"]
    if op in ("ADD", "EDIT"):
        text = edit.get("text")
        if not isinstance(text, str):
            return None
        text = text.strip()
        # One line only, by the same test the parser uses: splitlines() also
        # breaks at characters such as U+2028, which could fake a new rule line.
        if not text or len(text) > max_chars or len(text.splitlines()) != 1:
            return None
        # Redaction tags are left for the personal-data check.
        if MARKUP.search(REDACTION_TAG.sub("", text)):
            return None
        clean["text"] = text
    if op == "ADD":
        if not isinstance(edit.get("section"), str):
            return None
        clean["section"] = edit["section"]
        quotes = edit.get("quotes")
        # Quotes come from redacted transcripts already; redacting again costs
        # little and keeps a missed name out of the stored evidence.
        clean["quotes"] = ([redact(q) for q in quotes if isinstance(q, str)]
                           if isinstance(quotes, list) else [])
        if isinstance(edit.get("confirms"), str) and edit["confirms"]:
            clean["confirms"] = edit["confirms"]
    return clean


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize(text: str) -> str:
    # "Use bullet points." and "use bullet  points" are the same rule.
    return re.sub(r"\s+", " ", text).strip().rstrip(".").lower()


def _log(st: _State, op: str, rule_id: str, text: str, outcome: str) -> None:
    # Redact before cutting: a cut could leave half an email that the detector misses.
    st.log.append((op, rule_id or "-", " ".join(redact(text or "").split())[:200], outcome))


def _reject(st: _State, edit, reason: str) -> None:
    st.result.rejected.append({"edit": edit, "reason": reason})
    if isinstance(edit, dict):
        text = edit.get("text") if isinstance(edit.get("text"), str) else ""
        # The learner's edits are model output: log only an op and an ID of the
        # expected form, so a made-up field cannot add personal data or a fake line.
        op = edit.get("op") if edit.get("op") in OPS else "?"
        rule_id = edit.get("id") if isinstance(edit.get("id"), str) and RULE_ID.fullmatch(edit["id"]) else "-"
        _log(st, op, rule_id, text, f"rejected: {reason}")
    else:
        _log(st, "?", "-", "", f"rejected: {reason}")


def _has_personal_data(text: str) -> bool:
    # A redaction tag marks personal data that was removed, so it counts too.
    return bool(REDACTION_TAG.search(text)) or contains_pii(text)


def _is_duplicate(st: _State, text: str, ignore_id: str | None = None) -> bool:
    norm = _normalize(text)
    return any(_normalize(r.text) == norm and r.id != ignore_id for r in store.all_rules(st.sf))


def _twin(st: _State, text: str) -> tuple[str, Rule] | None:
    """The rule with the same text, as (section, rule). Explicit rules are checked first."""
    norm = _normalize(text)
    return next(((section, rule) for section in ("explicit", "learned", "avoid")
                 for rule in getattr(st.sf, section) if _normalize(rule.text) == norm), None)


def _over_cap(sf: StyleFile, limits: dict) -> bool:
    return (len(store.all_rules(sf)) > limits["max_rules"]
            or store.body_chars(sf) > limits["max_body_chars"])


def _strength(st: _State, rule: Rule) -> tuple:
    # Fewest supporting sessions is weakest; ties go to the older rule.
    info = st.meta["rules"].get(rule.id, {})
    return (len(info.get("sessions", [])), info.get("created", ""), int(rule.id[1:]))


def _make_room(st: _State) -> list[Rule] | None:
    """Drop the weakest learned rules until the file fits. None if it cannot fit."""
    if not _over_cap(st.sf, st.limits):
        return []
    trial, dropped = copy.deepcopy(st.sf), []
    while _over_cap(trial, st.limits):
        candidates = trial.learned + trial.avoid
        if not candidates:
            return None   # only explicit rules left; never drop those automatically
        weakest = min(candidates, key=lambda r: _strength(st, r))
        (trial.learned if weakest in trial.learned else trial.avoid).remove(weakest)
        dropped.append(weakest)
    st.sf.learned, st.sf.avoid = trial.learned, trial.avoid
    return dropped


def _delete(st: _State, edit: dict) -> None:
    rule_id = edit["id"]
    if st.source == "session_end" and rule_id.startswith("E"):
        return _reject(st, edit, "protected")
    found = store.find_rule(st.sf, rule_id)
    if found is None:
        return _reject(st, edit, "unknown_id")
    section, rule = found
    getattr(st.sf, section).remove(rule)
    st.meta["rules"].pop(rule_id, None)
    st.rules_changed = st.meta_changed = True
    st.result.applied.append({"op": "DELETE", "id": rule_id, "text": rule.text})
    _log(st, "DELETE", rule_id, rule.text, "applied")


def _edit(st: _State, edit: dict) -> None:
    rule_id, text = edit["id"], edit["text"]
    if st.source == "session_end" and rule_id.startswith("E"):
        return _reject(st, edit, "protected")
    found = store.find_rule(st.sf, rule_id)
    if found is None:
        return _reject(st, edit, "unknown_id")
    if _has_personal_data(text):
        return _reject(st, edit, "personal_data")
    if _is_duplicate(st, text, ignore_id=rule_id):
        return _reject(st, edit, "duplicate")
    _, rule = found
    old_text, rule.text = rule.text, text
    if _over_cap(st.sf, st.limits):   # a longer text can pass the character cap
        rule.text = old_text
        return _reject(st, edit, "full")
    if st.source == "session_end":
        # Editing a learned rule is fresh evidence for it.
        info = st.meta["rules"].setdefault(rule_id, {"source": "session_end", "sessions": [],
                                                     "quotes": [], "created": _now()})
        if st.session_id not in info["sessions"]:
            info["sessions"].append(st.session_id)
    st.rules_changed = st.meta_changed = True
    st.result.applied.append({"op": "EDIT", "id": rule_id, "text": text, "old_text": old_text})
    _log(st, "EDIT", rule_id, text, "applied")


def _add(st: _State, edit: dict) -> None:
    if edit["section"] not in ADD_SECTIONS[st.source]:
        return _reject(st, edit, "section_not_allowed")
    # Checked before the pending list too, so personal data never reaches any file.
    if _has_personal_data(edit["text"]):
        return _reject(st, edit, "personal_data")
    twin = _twin(st, edit["text"])
    if twin is not None and (st.source == "session_end" or twin[0] == "explicit"):
        return _reject(st, edit, "duplicate")
    if twin is not None:
        return _make_explicit(st, edit, *twin)
    if st.source == "instant":
        _add_explicit(st, edit)
    else:
        _add_learned(st, edit)


def _make_explicit(st: _State, edit: dict, section: str, learned: Rule) -> None:
    # The user asked for a rule that the learner already found. Design rule 6:
    # every rule the user asked for has an E ID, so the learner can no longer change it.
    rules = getattr(st.sf, section)
    position = rules.index(learned)
    rules.remove(learned)
    rule = _add_explicit(st, edit, replaces=learned.id)
    if rule is None:
        rules.insert(position, learned)   # no room for the explicit copy: keep the learned rule
        return
    st.meta["rules"].pop(learned.id, None)
    _log(st, "DELETE", learned.id, learned.text, f"replaced by {rule.id}")


def _add_explicit(st: _State, edit: dict, replaces: str | None = None) -> Rule | None:
    """Add the user's rule. Returns the new rule, or None if it was rejected."""
    # Peek, not take: a rejected rule must not use up an ID.
    rule = Rule(meta.peek_id(st.meta, "E"), edit["text"])
    st.sf.explicit.append(rule)
    dropped = _make_room(st)
    if dropped is None:
        st.sf.explicit.remove(rule)
        _reject(st, edit, "full")
        return None
    meta.take_id(st.meta, "E")
    st.meta["rules"][rule.id] = {"source": "instant", "sessions": [], "quotes": [], "created": _now()}
    for gone in dropped:
        st.meta["rules"].pop(gone.id, None)
        st.result.evicted.append(gone.id)
        _log(st, "DELETE", gone.id, gone.text, "evicted")
    st.rules_changed = st.meta_changed = True
    applied = {"op": "ADD", "section": "explicit", "id": rule.id, "text": rule.text}
    if replaces:
        applied["replaces"] = replaces
    st.result.applied.append(applied)
    _log(st, "ADD", rule.id, rule.text, f"applied (replaces {replaces})" if replaces else "applied")
    return rule


def _find_pending(st: _State, edit: dict) -> dict | None:
    for item in st.pending:
        if item["id"] == edit.get("confirms"):
            return item
    norm = _normalize(edit["text"])
    return next((item for item in st.pending if _normalize(item["text"]) == norm), None)


def _add_quotes(item: dict, quotes: list[str]) -> None:
    item["quotes"] = (item["quotes"] + [q for q in quotes if q not in item["quotes"]])[-MAX_QUOTES:]


def _add_learned(st: _State, edit: dict) -> None:
    text, section = edit["text"], edit["section"]
    item = _find_pending(st, edit)
    if item is None:
        # First sighting: hold it until a second session shows the same preference.
        item = {"id": meta.take_id(st.meta, "P"), "section": section, "text": text,
                "sessions": [st.session_id], "quotes": edit["quotes"][-MAX_QUOTES:],
                "first_session": st.session_num}
        st.pending.append(item)
        st.meta_changed = st.pending_changed = True
        st.result.pending.append(item)
        return _log(st, "ADD", item["id"], text, "pending")

    _add_quotes(item, edit["quotes"])
    st.pending_changed = True
    if st.session_id in item["sessions"]:
        st.result.pending.append(item)   # the same session again is still one session of evidence
        return _log(st, "ADD", item["id"], text, "pending")

    prefix = store.SECTION_PREFIX[section]
    rule = Rule(meta.peek_id(st.meta, prefix), text)
    getattr(st.sf, section).append(rule)
    if _over_cap(st.sf, st.limits):
        # The learner must make room itself. Keep the evidence for a later session.
        getattr(st.sf, section).remove(rule)
        item["sessions"].append(st.session_id)
        return _reject(st, edit, "full")
    meta.take_id(st.meta, prefix)
    st.meta["rules"][rule.id] = {"source": "session_end", "sessions": item["sessions"] + [st.session_id],
                                 "quotes": item["quotes"], "created": _now()}
    st.pending.remove(item)
    st.rules_changed = st.meta_changed = True
    st.result.applied.append({"op": "ADD", "section": section, "id": rule.id, "text": text,
                              "confirms": item["id"]})
    _log(st, "ADD", rule.id, text, f"applied (confirms {item['id']})")


def _expire(st: _State) -> None:
    for item in list(st.pending):
        if st.session_num - item["first_session"] >= st.limits["pending_expiry_sessions"]:
            st.pending.remove(item)
            st.pending_changed = True
            st.result.expired.append(item["id"])
            _log(st, "EXPIRE", item["id"], item["text"], "expired")


def _write(st: _State) -> None:
    folder = store.user_dir(st.user_id)
    # The ID counters go first. After a crash between the two files, an ID is
    # skipped. In the other order, the same ID could be given out twice.
    if st.meta_changed:
        meta.save_meta(st.user_id, st.meta)
    if st.rules_changed:
        current = store.skill_path(st.user_id)
        if current.exists():
            # Keep the previous version, so any change can be traced and undone.
            atomic_write_text(folder / "history" / f"v{st.sf.version}.md",
                              current.read_text(encoding="utf-8"))
        st.sf.version += 1
        st.sf.updated = _now()
        store.write_style_file(st.sf)
    if st.pending_changed:
        meta.save_pending(st.user_id, st.pending)
    st.result.version = st.sf.version
    if st.log:
        stamp = _now()
        lines = [f'{stamp} | v{st.sf.version} | {st.source} | {op} {rule_id} | "{text}" | {outcome}'
                 for op, rule_id, text, outcome in st.log]
        with open(folder / "changelog.md", "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
