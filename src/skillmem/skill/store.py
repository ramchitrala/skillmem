"""The per-user style file, users/<user_id>/SKILL.md.

The file uses the Agent Skills format: YAML frontmatter (name, description,
metadata), then the rules in Markdown. The first letter of a rule ID says who
wrote it: E = the user asked, L = learned, A = learned avoidance.
Only patch.py writes this file.
"""
import re
from dataclasses import dataclass, field

import yaml

from skillmem import config
from skillmem.files import atomic_write_text

SECTION_PREFIX = {"explicit": "E", "learned": "L", "avoid": "A"}
PREFIX_SECTION = {prefix: section for section, prefix in SECTION_PREFIX.items()}
HEADINGS = {
    "explicit": "## Explicit rules (the user asked)",
    "learned": "## Learned rules (inferred from sessions)",
    "avoid": "## Avoid (learned)",
}
TITLE = "# Answer style for this user"
DESCRIPTION = "How to answer this user. Loaded for every answer."

_USER_ID = re.compile(r"[a-z0-9-]{1,40}")
_RULE_LINE = re.compile(r"^- \[([ELA]\d+)\] (.+)$")


@dataclass
class Rule:
    id: str
    text: str


@dataclass
class StyleFile:
    user_id: str
    version: int
    updated: str
    explicit: list[Rule] = field(default_factory=list)
    learned: list[Rule] = field(default_factory=list)
    avoid: list[Rule] = field(default_factory=list)


def check_user_id(user_id: str) -> None:
    # The ID becomes a folder name and part of the skill name, so only
    # lowercase letters, digits and hyphens pass (no "../" tricks).
    if not isinstance(user_id, str) or not _USER_ID.fullmatch(user_id):
        raise ValueError(f"Invalid user ID: {user_id!r}")


def user_dir(user_id: str):
    check_user_id(user_id)
    return config.users_dir() / user_id


def skill_path(user_id: str):
    return user_dir(user_id) / "SKILL.md"


def empty_style_file(user_id: str) -> StyleFile:
    check_user_id(user_id)
    return StyleFile(user_id, 0, "")


def parse_style_file(text: str, user_id: str) -> StyleFile:
    if not text.startswith("---\n"):
        raise ValueError("SKILL.md must start with YAML frontmatter")
    end = text.index("\n---\n", 4)
    front = yaml.safe_load(text[4:end]) or {}
    meta = front.get("metadata") or {}
    sf = StyleFile(user_id, int(meta.get("version", 0)), str(meta.get("updated", "")))
    # The ID prefix decides the section, so a moved heading cannot misfile a rule.
    # Split only at "\n": splitlines() also splits at characters such as U+2028.
    for line in text[end + 5:].split("\n"):
        match = _RULE_LINE.match(line.strip())
        if match:
            rule_id, rule_text = match.groups()
            getattr(sf, PREFIX_SECTION[rule_id[0]]).append(Rule(rule_id, rule_text.strip()))
    return sf


def render_body(sf: StyleFile) -> str:
    parts = [TITLE]
    for section in ("explicit", "learned", "avoid"):
        lines = [HEADINGS[section]] + [f"- [{r.id}] {r.text}" for r in getattr(sf, section)]
        parts.append("\n".join(lines))
    return "\n\n".join(parts) + "\n"


def render_style_file(sf: StyleFile) -> str:
    front = (f"---\nname: style-{sf.user_id}\ndescription: {DESCRIPTION}\nmetadata:\n"
             f'  version: "{sf.version}"\n  updated: "{sf.updated}"\n---\n\n')
    return front + render_body(sf)


def all_rules(sf: StyleFile) -> list[Rule]:
    return sf.explicit + sf.learned + sf.avoid


def find_rule(sf: StyleFile, rule_id: str) -> tuple[str, Rule] | None:
    for section in SECTION_PREFIX:
        for rule in getattr(sf, section):
            if rule.id == rule_id:
                return section, rule
    return None


def body_chars(sf: StyleFile) -> int:
    return len(render_body(sf))


def load_style_file(user_id: str) -> StyleFile:
    path = skill_path(user_id)
    if not path.exists():
        return empty_style_file(user_id)
    return parse_style_file(path.read_text(encoding="utf-8"), user_id)


def write_style_file(sf: StyleFile) -> None:
    atomic_write_text(skill_path(sf.user_id), render_style_file(sf))
