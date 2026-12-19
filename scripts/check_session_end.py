"""A session of "simpler please" gives a pending rule, and a second
similar session turns it into a learned rule.

It writes user turns straight into a throwaway users folder (no answers are
needed) and runs the real session-end learner with Claude Haiku (2 calls,
well under US$0.01). Run it from the project folder:
    python scripts/check_session_end.py
"""
import os
import tempfile

os.environ["SKILLMEM_USERS_DIR"] = tempfile.mkdtemp(prefix="skillmem-check-")

from skillmem.memory import session_end, session_log  # noqa: E402  (after the folder is set)
from skillmem.privacy.redact import contains_pii  # noqa: E402
from skillmem.skill import meta, store  # noqa: E402

U = "user-a"
SESSIONS = {
    "s001": ["How do I connect a domain?", "That is too technical. Simpler please.",
             "What does DNS mean?", "Can you say it more simply?", "Shorter and simpler, please."],
    "s002": ["How do I add a page to my site?", "Too many big words. Simpler please.",
             "What does SEO mean?", "Please keep it simple and short."],
}


def show(session_id: str, result) -> None:
    print(f"\n=== after {session_id}")
    print("applied:", [(e["op"], e.get("id"), e.get("text")) for e in result.applied])
    print("pending:", [(p["id"], p["text"]) for p in meta.load_pending(U)])
    print("rejected:", [(r["edit"].get("op"), r["reason"]) for r in result.rejected])
    print("rules:", [f"[{r.id}] {r.text}" for r in store.all_rules(store.load_style_file(U))])


def main() -> None:
    for session_id, turns in SESSIONS.items():
        for text in turns:
            session_log.append_turn(U, session_id, "user", text)
        result = session_end.end_session(U, session_id)
        show(session_id, result)
        if session_id == "s001":
            pending_after_first = bool(meta.load_pending(U))

    learned = [r for r in store.all_rules(store.load_style_file(U)) if r.id[0] in "LA"]
    folder = store.user_dir(U)
    texts = [p.read_text(encoding="utf-8") for p in folder.glob("*.md")]
    texts += [p["text"] for p in meta.load_pending(U)]
    print()
    print("PASS" if pending_after_first else "FAIL", "- session 1 gave a pending rule")
    print("PASS" if learned else "FAIL", "- session 2 confirmed it into a learned rule")
    print("PASS" if not any(contains_pii(t) for t in texts) else "FAIL", "- no personal data in the files")


if __name__ == "__main__":
    main()
