"""One chat turn: instant command check, retrieval, the answer prompt, the answer.

The app, the check scripts and the smoke test all call answer_turn(), so they
all run exactly the same steps.
"""
from dataclasses import dataclass

from skillmem import config, llm
from skillmem.memory import instant, session_log
from skillmem.prompt import build_messages, build_system_prompt, parse_citations
from skillmem.rag.retrieve import Chunk, retrieve
from skillmem.skill import store

REFUSAL_TEXT = "The model declined to answer this question."
CUT_NOTE = "(This answer was cut because it reached the length limit.)"


@dataclass
class TurnResult:
    reply: str             # what the chat shows
    notice: str | None     # the instant path's one-line note, if any
    cited: list[Chunk]
    retrieved: list[Chunk]
    model: str
    seconds: float
    input_tokens: int
    output_tokens: int


def answer_turn(user_id: str, session_id: str, message: str, history: list[dict],
                backend: str) -> TurnResult:
    # The message is saved only together with its reply. After a failure the
    # app asks the user to send it again, and a copy left from the failed try
    # would look to the session-end learner like a repeated request.

    # Only the user's own message is checked for commands (design rule 3).
    command = instant.handle_message(user_id, message)
    if command is not None and not command.has_question:
        session_log.append_turn(user_id, session_id, "user", message)
        session_log.append_turn(user_id, session_id, "assistant", command.notice, {"kind": "notice"})
        return TurnResult(command.notice, command.notice, [], [], "", 0.0, 0, 0)

    chunks = retrieve(message)
    sf = store.load_style_file(user_id)   # re-read every turn, so a new rule applies now
    style = store.render_body(sf) if store.all_rules(sf) else ""
    messages = build_messages(history, message, config.load_config()["chat"]["history_messages"])
    reply = llm.generate(backend, "answer", build_system_prompt(chunks, style), messages)

    answer = REFUSAL_TEXT if reply.stop_reason == "refusal" else reply.text.strip()
    if reply.stop_reason in ("length", "max_tokens"):   # Ollama and Claude use different words
        answer = f"{answer}\n\n{CUT_NOTE}"
    cited = [chunks[n - 1] for n in parse_citations(answer, len(chunks))]
    notice = command.notice if command else None
    text = f"{notice}\n\n{answer}" if notice else answer
    session_log.append_turn(user_id, session_id, "user", message)
    session_log.append_turn(user_id, session_id, "assistant", text, {
        "model": reply.model, "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
        "seconds": round(reply.seconds, 2), "retrieved": [c.chunk_id for c in chunks],
        "cited": [c.chunk_id for c in cited]})
    return TurnResult(text, notice, cited, chunks, reply.model, reply.seconds,
                      reply.input_tokens, reply.output_tokens)
