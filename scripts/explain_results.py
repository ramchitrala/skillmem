"""Measure the Phase 1 demo and show what drives its answers.

Run it from the project folder:  python scripts/explain_results.py
Part 1 finds the rank of the first correct article for all 50 questions.
Part 2 answers 3 questions with the local model, with no style rule and then
with one rule at a time, so any change comes from that rule.
It makes no Claude call. Results go to results/phase1_results.json.
"""
import json
import re
import statistics

from skillmem import config, llm
from skillmem.prompt import build_messages, build_system_prompt, parse_citations
from skillmem.rag.retrieve import retrieve

DEPTH = 10
RULES = {
    "no rule": "",
    "bullets": "## Explicit rules (the user asked)\n- [E1] Always use bullet points.",
    "short": "## Explicit rules (the user asked)\n- [E1] Keep answers under 40 words.",
}


def load_questions() -> list[dict]:
    path = config.data_dir() / "day1_questions.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def measure_retrieval(questions: list[dict]) -> list[dict]:
    rows = []
    for q in questions:
        chunks = retrieve(q["question"], DEPTH)
        ranks = [i for i, c in enumerate(chunks, start=1) if c.article_id in q["article_ids"]]
        rows.append({"question": q["question"], "rank": ranks[0] if ranks else None,
                     "top_score": round(chunks[0].score, 3), "top_title": chunks[0].title,
                     "score_gap_1_to_4": round(chunks[0].score - chunks[3].score, 3)})
    return rows


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", re.sub(r"\[[\d, ]+\]", " ", text.lower()))


def word_overlap(answer: str, chunks) -> float:
    """Share of the answer's longer words that occur in the retrieved chunks.
    A rough signal only: it cannot tell a true sentence from a false one."""
    source = set(words(" ".join(f"{c.title} {c.text}" for c in chunks)))
    longer = [w for w in words(answer) if len(w) > 3]
    return round(sum(w in source for w in longer) / len(longer), 2) if longer else 0.0


def compare_rules(questions: list[dict]) -> list[dict]:
    rows = []
    for q in questions:
        chunks = retrieve(q["question"])
        for name, style in RULES.items():
            reply = llm.generate("local", "answer", build_system_prompt(chunks, style),
                                 build_messages([], q["question"], 6))
            cited = parse_citations(reply.text, len(chunks))
            rows.append({
                "question": q["question"], "rule": name, "words": len(words(reply.text)),
                "bullet_lines": len(re.findall(r"^\s*[-*•] ", reply.text, re.MULTILINE)),
                "cited": cited, "cited_titles": [chunks[n - 1].title for n in cited],
                "cites_correct_article": any(chunks[n - 1].article_id in q["article_ids"] for n in cited),
                "word_overlap": word_overlap(reply.text, chunks),
                "seconds": round(reply.seconds, 1), "answer": reply.text.strip()})
            print({k: rows[-1][k] for k in ("rule", "words", "bullet_lines", "cited",
                                            "cites_correct_article", "word_overlap", "seconds")}, flush=True)
    return rows


def main() -> None:
    questions = load_questions()
    retrieval = measure_retrieval(questions)
    ranks = [r["rank"] for r in retrieval]
    summary = {f"hit_at_{k}": sum(r is not None and r <= k for r in ranks) for k in (1, 2, 4, DEPTH)}
    summary["questions"] = len(questions)
    summary["mrr_at_10"] = round(statistics.mean(1 / r if r else 0 for r in ranks), 3)
    for label, group in (("found", [r for r in retrieval if r["rank"] and r["rank"] <= 4]),
                         ("missed", [r for r in retrieval if not r["rank"] or r["rank"] > 4])):
        for field in ("top_score", "score_gap_1_to_4"):
            summary[f"median_{field}_{label}"] = round(statistics.median(r[field] for r in group), 3)
    print(json.dumps(summary, indent=1), flush=True)
    for r in retrieval:
        if not r["rank"] or r["rank"] > 4:
            print("MISSED:", json.dumps(r, ensure_ascii=False), flush=True)

    folder = config.data_dir().parent / "results"
    folder.mkdir(exist_ok=True)
    result = {"retrieval_summary": summary, "retrieval": retrieval, "rules": compare_rules(questions[:3])}
    (folder / "phase1_results.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
