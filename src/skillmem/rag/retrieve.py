"""Find the document chunks that best match a question."""
from dataclasses import dataclass

from chromadb.errors import NotFoundError

from skillmem import config
from skillmem.rag.ingest import embedding_model, open_client

NO_INDEX = "The document index is missing. Build it with: python -m skillmem.rag.ingest"


class IndexMissing(Exception):
    """The document index has not been built. The message is written for the user."""


@dataclass
class Chunk:
    chunk_id: str
    article_id: str
    title: str
    url: str
    text: str
    score: float   # cosine similarity: 1 means the same direction as the question


def retrieve(question: str, k: int | None = None) -> list[Chunk]:
    cfg = config.load_config()
    k = k or cfg["retrieval"]["top_k"]
    # Open the index first, so a missing index is reported before the slow model loads.
    try:
        collection = open_client().get_collection(cfg["retrieval"]["collection"], embedding_function=None)
    except NotFoundError as error:
        raise IndexMissing(NO_INDEX) from error
    # bge models match a short question to longer passages better when the
    # question carries this instruction. Passages are stored without it.
    query = cfg["embedding"]["query_prefix"] + question
    vector = embedding_model().encode([query], normalize_embeddings=True)
    res = collection.query(query_embeddings=vector, n_results=k,
                           include=["documents", "metadatas", "distances"])
    # Chroma's cosine distance is 1 - similarity.
    return [
        Chunk(chunk_id, meta["article_id"], meta["title"], meta["url"], text, 1.0 - distance)
        for chunk_id, text, meta, distance in zip(
            res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0])
    ]
