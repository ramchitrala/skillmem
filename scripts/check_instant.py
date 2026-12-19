"""Check: "remember" changes the next answer in the same session, and "forget" undoes it.

It uses a throwaway users folder, the real index, the local model for answers
and Claude Haiku for the memory check (a few calls, well under US$0.01).
Run it from the project folder:  python scripts/check_instant.py
"""
import os
import tempfile

os.environ["SKILLMEM_USERS_DIR"] = tempfile.mkdtemp(prefix="skillmem-check-")

from skillmem import chat  # noqa: E402  (after the folder is set)
from skillmem.skill import store  # noqa: E402

U, S = "user-a", "s001"
QUESTION = "How do I connect a domain that I bought from another company?"
history: list[dict] = []


def rules() -> list[str]:
    return [f"[{r.id}] {r.text}" for r in store.all_rules(store.load_style_file(U))]


def say(message: str):
    result = chat.answer_turn(U, S, message, history, "local")
    history.extend([{"role": "user", "content": message}, {"role": "assistant", "content": result.reply}])
    print(f"\n>>> {message}\n{result.reply}\n    rules now: {rules() or 'none'}")
    return result


def bullet_lines(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.strip().startswith(("-", "*", "•")))


def main() -> None:
    before = say(QUESTION)
    saved = say("remember: always use bullet points")
    rules_with_rule = rules()
    with_rule = say(QUESTION)
    removed = say("forget the bullet point rule")
    rules_after_forget = rules()
    say(QUESTION)
    version_before = store.load_style_file(U).version
    never = say("Why does my site never show up on Google?")

    # Each check also needs the step before it to have worked, so a PASS cannot
    # come from a rule that was never saved or from a command check that never ran.
    bullets_before, bullets_after = bullet_lines(before.reply), bullet_lines(with_rule.reply)
    print()
    print("PASS" if (saved.notice or "").startswith("Saved:") and rules_with_rule
          and bullets_after >= 2 and bullets_after > bullets_before else "FAIL",
          f"- 'remember' saved the rule, and the next answer uses more bullet points "
          f"({bullets_before} bullet lines before, {bullets_after} after)")
    print("PASS" if rules_with_rule and (removed.notice or "").startswith("Removed:")
          and not rules_after_forget else "FAIL", "- 'forget' removed the saved rule")
    print("PASS" if never.notice is None and never.reply.strip()
          and store.load_style_file(U).version == version_before else "FAIL",
          "- the 'never' question got an answer with no command notice, and nothing changed")


if __name__ == "__main__":
    main()
