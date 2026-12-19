import pytest

from skillmem.rag import ingest, retrieve

CHUNKS = [
    {"chunk_id": "a#c0", "article_id": "a", "title": "Connect a domain", "url": "u1",
     "text": "To connect a domain, open Domains and click Connect a Domain You Own."},
    {"chunk_id": "b#c0", "article_id": "b", "title": "Wix Payments", "url": "u2",
     "text": "Wix Payments lets you accept credit cards on your site."},
    {"chunk_id": "c#c0", "article_id": "c", "title": "Events", "url": "u3",
     "text": "Guests register for events on the Event Details page."},
    {"chunk_id": "d#c0", "article_id": "d", "title": "Blog", "url": "u4",
     "text": "Write a blog post from the Blog Manager and publish it."},
    {"chunk_id": "e#c0", "article_id": "e", "title": "Store", "url": "u5",
     "text": "Add products to your online store from the Store Products page."},
]


def test_retrieve_ranks_matching_chunk_first():
    ingest.write_index(CHUNKS)
    got = retrieve.retrieve("How do I connect my own domain?", k=2)
    assert len(got) == 2 and got[0].chunk_id == "a#c0"
    assert (got[0].article_id, got[0].title, got[0].url) == ("a", "Connect a domain", "u1")
    assert got[0].text == CHUNKS[0]["text"]
    assert got[0].score >= got[1].score and -1.0 <= got[1].score <= 1.0


def test_retrieve_default_k_comes_from_config():
    ingest.write_index(CHUNKS)
    assert len(retrieve.retrieve("How do I sell products?")) == 4


def test_missing_index_gives_a_plain_message():
    # The test folders start empty, so no index has been built here.
    with pytest.raises(retrieve.IndexMissing, match="python -m skillmem.rag.ingest"):
        retrieve.retrieve("How do I add a page?")
