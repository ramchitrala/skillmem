import pytest
from transformers import AutoTokenizer

from skillmem.rag import ingest


@pytest.fixture
def fake_articles():
    return [
        {"id": f"a{i}", "title": f"Article {i}", "url": f"https://example.com/{i}",
         "contents": f"Article {i} text.", "html_content": "<p>raw</p>", "article_type": "article"}
        for i in range(20)
    ]


@pytest.fixture
def fake_questions():
    # Question i cites article i; every third question also cites article i + 10.
    return [
        {"question": f"Question {i}?", "answer": f"Answer {i}.",
         "article_ids": [f"a{i}"] + ([f"a{i + 10}"] if i % 3 == 0 else [])}
        for i in range(10)
    ]


@pytest.fixture(scope="session")
def bge_tokenizer():
    return AutoTokenizer.from_pretrained("BAAI/bge-small-en-v1.5")


def test_select_subset_includes_gold_and_fills(fake_questions, fake_articles):
    qs, arts = ingest.select_subset(fake_questions, fake_articles, 5, 12, seed=13)
    ids = {a["id"] for a in arts}
    assert len(qs) == 5 and len(arts) == 12
    assert all(set(q["article_ids"]) <= ids for q in qs)
    assert ingest.select_subset(fake_questions, fake_articles, 5, 12, seed=13) == (qs, arts)


def test_select_subset_keeps_only_needed_fields(fake_questions, fake_articles):
    qs, arts = ingest.select_subset(fake_questions, fake_articles, 3, 6, seed=13)
    assert all(set(q) == {"question", "answer", "article_ids"} for q in qs)
    assert all(set(a) == {"id", "title", "url", "contents"} for a in arts)


def test_select_subset_skips_missing_gold(fake_articles):
    questions = [{"question": "Bad?", "answer": "-", "article_ids": ["missing-id"]}] + [
        {"question": f"Q{i}?", "answer": "-", "article_ids": [f"a{i}"]} for i in range(3)
    ]
    qs, _ = ingest.select_subset(questions, fake_articles, 4, 5, seed=13)
    assert len(qs) == 3 and all("missing-id" not in q["article_ids"] for q in qs)


def test_chunk_text_limits_and_overlap(bge_tokenizer):
    text = " ".join(f"Word{i}." for i in range(1500))
    chunks = ingest.chunk_text(text, bge_tokenizer, 400, 50)
    lengths = [len(bge_tokenizer(c, add_special_tokens=False)["input_ids"]) for c in chunks]
    assert len(chunks) > 1 and max(lengths) <= 400
    assert text.find(chunks[1][:20]) < text.find(chunks[0][-20:])   # windows overlap
    assert chunks[0][:10] == text[:10] and text.rstrip().endswith(chunks[-1][-10:])


def test_chunk_text_never_splits_a_word(bge_tokenizer):
    text = " ".join(f"Word{i}." for i in range(1500))
    words = set(text.split())
    for chunk in ingest.chunk_text(text, bge_tokenizer, 400, 50):
        assert set(chunk.split()) <= words


def test_chunk_text_short_text_is_one_chunk(bge_tokenizer):
    assert ingest.chunk_text("  Connect a domain.  ", bge_tokenizer, 400, 50) == ["Connect a domain."]


def test_chunk_text_empty_text(bge_tokenizer):
    assert ingest.chunk_text("   ", bge_tokenizer, 400, 50) == []


@pytest.mark.parametrize("on_disk, loads", [
    (True, ["local"]),                 # one load, no network
    (False, ["local", "download"]),    # first run only
])
def test_embedding_model_is_downloaded_only_when_it_is_not_on_disk(monkeypatch, on_disk, loads):
    seen = []

    def fake_model(name, local_files_only=False):
        seen.append("local" if local_files_only else "download")
        if local_files_only and not on_disk:
            raise OSError("not in the cached files")
        return "the model"

    monkeypatch.setattr("sentence_transformers.SentenceTransformer", fake_model)
    ingest.embedding_model.cache_clear()
    try:
        assert ingest.embedding_model() == "the model" and seen == loads
    finally:
        ingest.embedding_model.cache_clear()   # other tests need the real model


def _chunk(text):
    return {"chunk_id": "a#c0", "article_id": "a", "title": "A", "url": "https://example.com", "text": text}


def test_failed_rebuild_keeps_the_old_index(monkeypatch):
    name = ingest.config.load_config()["retrieval"]["collection"]
    ingest.write_index([_chunk("old text")])

    def broken():
        raise OSError("the model cannot be loaded")
    with monkeypatch.context() as m:
        m.setattr(ingest, "embedding_model", broken)
        with pytest.raises(OSError):
            ingest.write_index([_chunk("new text")])
    assert ingest.open_client().get_collection(name).get()["documents"] == ["old text"]
    ingest.write_index([_chunk("new text")])
    assert ingest.open_client().get_collection(name).get()["documents"] == ["new text"]
