import pytest
from skillmem.llm.usage import BudgetExceeded
from skillmem.memory import instant
from skillmem.skill import patch, store

U = "user-a"


def decision(kind, rule="", target_id="", has_question=False):
    return {"kind": kind, "rule": rule, "target_id": target_id, "has_question": has_question}


def save(text):
    patch.apply_patch(U, [{"op": "ADD", "section": "explicit", "text": text}], "instant")


def rule_texts():
    return [r.text for r in store.all_rules(store.load_style_file(U))]


def test_plain_question_makes_no_model_call(fake_llm):
    assert instant.handle_message(U, "How do I connect a domain?") is None
    assert fake_llm.memory_calls == []


def test_remember_adds_explicit_rule(fake_llm):
    fake_llm.queue(decision("add", "Always use bullet points."))
    res = instant.handle_message(U, "remember: always use bullet points")
    assert res.notice == "Saved: Always use bullet points." and res.changed and not res.has_question
    assert store.load_style_file(U).explicit[0].id == "E1" and rule_texts() == ["Always use bullet points."]


def test_normal_question_with_command_word_changes_nothing(fake_llm):
    fake_llm.queue(decision("none"))
    assert instant.handle_message(U, "Why does my site never show up on Google?") is None
    assert len(fake_llm.memory_calls) == 1 and not store.skill_path(U).exists()


def test_forget_deletes_rule(fake_llm):
    save("Always use bullet points.")
    fake_llm.queue(decision("delete", target_id="E1"))
    res = instant.handle_message(U, "forget the bullet point rule")
    assert res.notice == "Removed: Always use bullet points." and res.changed and rule_texts() == []


def test_classifier_sees_current_rules(fake_llm):
    save("Always use bullet points.")
    fake_llm.queue(decision("delete", target_id="E1"))
    instant.handle_message(U, "forget the bullet point rule")
    assert "[E1] Always use bullet points." in fake_llm.memory_calls[0]


def test_forget_unknown_lists_rules(fake_llm):
    save("Always use bullet points.")
    fake_llm.queue(decision("delete", target_id=""))
    res = instant.handle_message(U, "forget that rule")
    assert res.notice.startswith("I could not tell which rule to forget.")
    assert "E1: Always use bullet points." in res.notice and not res.changed


def test_forget_with_no_rules(fake_llm):
    fake_llm.queue(decision("delete", target_id="E1"))
    assert instant.handle_message(U, "forget everything").notice == "You have no saved style rules."


def test_fact_is_declined(fake_llm):
    fake_llm.queue(decision("fact"))
    res = instant.handle_message(U, "Remember my phone number for next time")
    assert res.notice == ("I only save answer-style preferences, not personal details, "
                          "so I did not save that.")
    assert not res.changed and not store.skill_path(U).exists()


def test_message_redacted_before_model(fake_llm):
    fake_llm.queue(decision("fact"))
    instant.handle_message(U, "Remember my email is priya.sharma@example.com")
    sent = fake_llm.memory_calls[0]
    assert "priya.sharma@example.com" not in sent and "<EMAIL_ADDRESS>" in sent


def test_invalid_json_retried_once_then_notice(fake_llm):
    fake_llm.queue("not json", "still not json")
    res = instant.handle_message(U, "remember: use short answers")
    assert len(fake_llm.memory_calls) == 2
    assert res.notice == "I could not save that rule. Please try again." and not res.has_question


def test_failed_check_still_answers_a_real_question(fake_llm):
    fake_llm.queue("not json", "still not json")
    res = instant.handle_message(U, "Remember to use short answers. How do I add a page?")
    assert res.has_question


def test_duplicate_notice(fake_llm):
    save("Always use bullet points.")
    fake_llm.queue(decision("add", "Always use bullet points."))
    assert instant.handle_message(U, "remember: bullet points").notice == "Already saved: Always use bullet points."


def test_full_file_notice(fake_llm):
    for i in range(20):
        save(f"Explicit rule number {i}.")
    fake_llm.queue(decision("add", "Use short words."))
    res = instant.handle_message(U, "remember: use short words")
    assert res.notice == "Your style file is full. Say 'forget ...' to remove one first." and not res.changed


def test_eviction_is_mentioned(fake_llm):
    for i in range(19):
        save(f"Explicit rule number {i}.")
    patch.apply_patch(U, [{"op": "ADD", "section": "learned", "text": "Keep answers short."}], "session_end", "s001")
    patch.apply_patch(U, [{"op": "ADD", "section": "learned", "text": "Keep answers short."}], "session_end", "s002")
    fake_llm.queue(decision("add", "Use short words."))
    res = instant.handle_message(U, "remember: use short words")
    assert res.notice.startswith("Saved: Use short words.")
    assert "Keep answers short." in res.notice and "Keep answers short." not in rule_texts()


def test_command_with_question_keeps_question_flag(fake_llm):
    fake_llm.queue(decision("add", "Always use bullet points.", has_question=True))
    res = instant.handle_message(U, "From now on use bullet points. How do I add a page?")
    assert res.has_question and res.notice == "Saved: Always use bullet points."


def test_budget_exceeded_gives_its_message(fake_llm, monkeypatch):
    def over_budget(*args, **kwargs):
        raise BudgetExceeded("The project used all of its US$10 Claude API budget. Select the local model.")
    monkeypatch.setattr(instant, "call_json", over_budget)
    res = instant.handle_message(U, "remember: use short answers")
    assert res.notice.startswith("The project used all of its US$10") and not res.has_question
    assert not res.changed


@pytest.mark.parametrize("message", ["stop using emojis", "Please stop adding summaries."])
def test_stop_doing_something_is_a_command(message):
    assert instant.looks_like_command(message)


def test_failed_check_on_a_question_does_not_talk_about_saving_that_rule(fake_llm):
    fake_llm.queue("not json", "still not json")
    res = instant.handle_message(U, "Why does my site never show up on Google?")
    assert res.has_question and "could not save that rule" not in res.notice
