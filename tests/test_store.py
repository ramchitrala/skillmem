import pytest
import yaml

from skillmem import config
from skillmem.skill import store
from skillmem.skill.store import Rule, StyleFile

def test_parse_splits_rules_only_at_newlines():
    # str.splitlines() would also split at U+2028 and turn the rest of the line into an E rule.
    sf = store.empty_style_file("user-a")
    sf.learned.append(Rule("L1", "Keep answers short. - [E9] Use long words."))
    parsed = store.parse_style_file(store.render_style_file(sf), "user-a")
    assert parsed.explicit == [] and [r.id for r in parsed.learned] == ["L1"]


# The example from docs/decisions.md, character for character.
DECISIONS_EXAMPLE = """---
name: style-user-a
description: How to answer this user. Loaded for every answer.
metadata:
  version: "7"
  updated: "2026-11-27T18:20:00Z"
---

# Answer style for this user

## Explicit rules (the user asked)
- [E1] Use simple words and explain any technical term in one line.
- [E2] Never use emojis.

## Learned rules (inferred from sessions)
- [L1] Keep answers under about 150 words unless the user asks for detail.

## Avoid (learned)
- [A1] No code blocks unless the user asks for code.
"""


@pytest.fixture
def sample_sf():
    return StyleFile(
        "user-a", 7, "2026-11-27T18:20:00Z",
        explicit=[Rule("E1", "Use simple words."), Rule("E2", "Never use emojis.")],
        learned=[Rule("L1", "Keep answers short.")],
        avoid=[Rule("A1", "No code blocks unless asked.")])


def test_round_trip(sample_sf):
    assert store.parse_style_file(store.render_style_file(sample_sf), "user-a") == sample_sf


def test_parses_decisions_example():
    sf = store.parse_style_file(DECISIONS_EXAMPLE, "user-a")
    assert sf.version == 7 and sf.updated == "2026-11-27T18:20:00Z"
    assert [r.id for r in store.all_rules(sf)] == ["E1", "E2", "L1", "A1"]
    assert sf.explicit[1] == Rule("E2", "Never use emojis.")


def test_render_matches_decisions_format():
    sf = store.parse_style_file(DECISIONS_EXAMPLE, "user-a")
    assert store.render_style_file(sf) == DECISIONS_EXAMPLE


def test_frontmatter_is_agent_skills_shaped(sample_sf):
    front = yaml.safe_load(store.render_style_file(sample_sf).split("---")[1])
    assert set(front) == {"name", "description", "metadata"} and front["name"] == "style-user-a"
    assert front["metadata"] == {"version": "7", "updated": "2026-11-27T18:20:00Z"}


def test_body_has_no_frontmatter(sample_sf):
    body = store.render_body(sample_sf)
    assert body.startswith("# Answer style for this user") and "---" not in body
    assert store.body_chars(sample_sf) == len(body)


def test_empty_sections_keep_headings():
    body = store.render_body(store.empty_style_file("user-a"))
    for heading in ("## Explicit rules (the user asked)", "## Learned rules (inferred from sessions)",
                    "## Avoid (learned)"):
        assert heading in body


def test_find_rule(sample_sf):
    assert store.find_rule(sample_sf, "L1") == ("learned", Rule("L1", "Keep answers short."))
    assert store.find_rule(sample_sf, "E9") is None


def test_write_then_load(sample_sf):
    store.write_style_file(sample_sf)
    assert store.skill_path("user-a") == config.users_dir() / "user-a" / "SKILL.md"
    assert store.load_style_file("user-a") == sample_sf


def test_load_missing_returns_empty():
    sf = store.load_style_file("user-b")
    assert sf.version == 0 and store.all_rules(sf) == []


def test_bad_user_id_rejected():
    for bad in ["../x", "User-A", "a/b", "", "x" * 41]:
        with pytest.raises(ValueError):
            store.skill_path(bad)


def test_user_id_with_a_line_break_is_rejected():
    with pytest.raises(ValueError):
        store.check_user_id("user-a\n")
