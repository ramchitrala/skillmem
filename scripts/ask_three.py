"""Answer 3 benchmark questions with the local model and show citations.

Run it from the project folder:  python scripts/ask_three.py
It also reports how often the right article is among the retrieved chunks
for all 50 questions, which needs no model call.
"""
import json
import time

from skillmem import config, llm
from skillmem.prompt import build_messages, build_system_prompt, parse_citations
from skillmem.rag.retrieve import retrieve


def load_questions() -> list[dict]:
    path = config.data_dir() / "day1_questions.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def main() -> None:
    questions = load_questions()

    hits = sum(
        any(c.article_id in q["article_ids"] for c in retrieve(q["question"]))
        for q in questions)
    print(f"Retrieval: a correct article is in the top 4 for {hits} of {len(questions)} questions.\n")

    for number, q in enumerate(questions[:3], start=1):
        chunks = retrieve(q["question"])
        system = build_system_prompt(chunks, "")
        start = time.perf_counter()
        reply = llm.generate("local", "answer", system, build_messages([], q["question"], 6))
        seconds = time.perf_counter() - start
        cited = parse_citations(reply.text, len(chunks))
        found = any(c.article_id in q["article_ids"] for c in chunks)

        print(f"=== Question {number}: {q['question']}")
        print(reply.text.strip())
        print("Cited:", ", ".join(f"[{n}] {chunks[n - 1].title}" for n in cited) or "nothing")
        print(f"Correct article retrieved: {'yes' if found else 'no'}  |  {seconds:.0f} s\n")


if __name__ == "__main__":
    main()
