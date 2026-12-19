"""Build the Day-1 document index from a WixQA subset.

Run it once with `python -m skillmem.rag.ingest`. It picks the questions and
articles, cuts each article into overlapping chunks, embeds the chunks and
stores them in a Chroma collection on disk.
"""
import functools
import json
import random

from skillmem import config  # first, so library usage statistics are already off

import chromadb
from chromadb.config import Settings
from chromadb.errors import NotFoundError

QUESTION_FIELDS = ("question", "answer", "article_ids")
ARTICLE_FIELDS = ("id", "title", "url", "contents")


def select_subset(questions: list[dict], articles: list[dict], n_questions: int,
                  n_articles: int, seed: int) -> tuple[list[dict], list[dict]]:
    rng = random.Random(seed)
    by_id = {a["id"]: a for a in articles}
    # A question is only usable if every article that answers it is in the index.
    usable = [q for q in questions if all(i in by_id for i in q["article_ids"])]
    chosen = rng.sample(usable, min(n_questions, len(usable)))

    gold_ids = list(dict.fromkeys(i for q in chosen for i in q["article_ids"]))
    gold_set = set(gold_ids)
    others = [a["id"] for a in articles if a["id"] not in gold_set]
    fill = rng.sample(others, max(0, min(n_articles - len(gold_ids), len(others))))

    picked = [{"question": q["question"], "answer": q["answer"],
               "article_ids": list(q["article_ids"])} for q in chosen]
    kept = [{k: by_id[i][k] for k in ARTICLE_FIELDS} for i in gold_ids + fill]
    return picked, kept


def chunk_text(text: str, tokenizer, chunk_tokens: int, overlap_tokens: int) -> list[str]:
    # Offsets map each token back to the original text. The bge tokenizer
    # lowercases, so decoding tokens would lose the original casing.
    enc = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True, verbose=False)
    offsets = enc["offset_mapping"]
    n = len(offsets)
    # Chunks start and end only where a new word starts, so no word is cut
    # in half and a chunk re-tokenizes to the same length.
    starts_word = [offsets[i][0] == 0 or text[offsets[i][0] - 1].isspace() for i in range(n)]

    def back_to_word_start(i: int, lowest: int) -> int:
        j = i
        while j > lowest and not starts_word[j]:
            j -= 1
        return j if j > lowest else i   # a "word" longer than a chunk: cut it anyway

    chunks, start = [], 0
    while start < n:
        end = min(start + chunk_tokens, n)
        if end < n:
            end = back_to_word_start(end, start)
        chunks.append(text[offsets[start][0]:offsets[end - 1][1]].strip())
        if end == n:
            break
        start = back_to_word_start(max(end - overlap_tokens, start + 1), start)
    return [c for c in chunks if c]


@functools.lru_cache(maxsize=1)
def embedding_model():
    # Imported here because loading torch takes seconds; tests that only
    # pick subsets should not pay for it.
    from sentence_transformers import SentenceTransformer
    name = config.load_config()["embedding"]["model"]
    try:
        # Without this flag, every start asks huggingface.co about a model
        # that is already on disk.
        return SentenceTransformer(name, local_files_only=True)
    except OSError:
        return SentenceTransformer(name)   # first run: download it


def open_client():
    # Every caller must open Chroma with the same settings, or Chroma refuses
    # a second client for the same folder.
    return chromadb.PersistentClient(path=str(config.index_dir()),
                                     settings=Settings(anonymized_telemetry=False))


def write_index(chunks: list[dict]) -> int:
    name = config.load_config()["retrieval"]["collection"]
    client = open_client()
    # Build under a temporary name, so a failure leaves the old index in place.
    building = f"{name}_building"
    _drop(client, building)
    # We always pass our own embeddings, so Chroma needs no embedding function.
    collection = client.create_collection(
        building, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None)
    if chunks:
        _add_chunks(collection, chunks)
    _drop(client, name)
    collection.modify(name=name)
    return len(chunks)


def _drop(client, name: str) -> None:
    try:
        client.delete_collection(name)
    except NotFoundError:
        pass   # nothing to delete


def _add_chunks(collection, chunks: list[dict]) -> None:
    vectors = embedding_model().encode(
        [c["text"] for c in chunks], normalize_embeddings=True, batch_size=32,
        show_progress_bar=len(chunks) > 100)
    batch = 500   # stay well under Chroma's per-call limit
    for i in range(0, len(chunks), batch):
        part = chunks[i:i + batch]
        collection.add(
            ids=[c["chunk_id"] for c in part],
            embeddings=vectors[i:i + batch],
            documents=[c["text"] for c in part],
            metadatas=[{"article_id": c["article_id"], "title": c["title"], "url": c["url"]}
                       for c in part],
        )


def _write_jsonl(path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_index() -> dict:
    from datasets import load_dataset   # slow import, only needed here

    cfg = config.load_config()
    ds, ch = cfg["dataset"], cfg["chunking"]
    qa = list(load_dataset(ds["name"], ds["qa_config"], split="train"))
    kb = list(load_dataset(ds["name"], ds["kb_config"], split="train"))
    questions, articles = select_subset(qa, kb, ds["n_questions"], ds["n_articles"], ds["seed"])

    tokenizer = embedding_model().tokenizer
    chunks = []
    for art in articles:
        for n, text in enumerate(chunk_text(art["contents"], tokenizer,
                                            ch["chunk_tokens"], ch["overlap_tokens"])):
            chunks.append({"chunk_id": f"{art['id']}#c{n}", "article_id": art["id"],
                           "title": art["title"], "url": art["url"], "text": text})

    config.data_dir().mkdir(parents=True, exist_ok=True)
    _write_jsonl(config.data_dir() / "day1_questions.jsonl", questions)
    _write_jsonl(config.data_dir() / "day1_articles.jsonl", articles)
    return {"questions": len(questions), "articles": len(articles), "chunks": write_index(chunks)}


if __name__ == "__main__":
    stats = build_index()
    print(f"questions: {stats['questions']}  articles: {stats['articles']}  chunks: {stats['chunks']}")
