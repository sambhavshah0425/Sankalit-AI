from collections import OrderedDict
import os
import threading
from typing import Any, Dict, List
from dotenv import load_dotenv
import httpx

load_dotenv()

OLLAMA_URL = os.getenv(
    "OLLAMA_BASE_URL",
    "http://localhost:11434"
)

EMBEDDING_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
EXPECTED_EMBEDDING_DIM = 768
DEFAULT_BATCH_SIZE = 16
QUERY_EMBED_CACHE_MAX = 256

_QUERY_EMBED_CACHE: "OrderedDict[str, List[float]]" = OrderedDict()
_EMBED_CACHE_LOCK = threading.Lock()
_EMBED_HTTP_CLIENT = httpx.Client(timeout=120)


def _get_cached_query_embedding(text: str) -> List[float] | None:
    key = " ".join(text.strip().split()).lower()
    with _EMBED_CACHE_LOCK:
        cached = _QUERY_EMBED_CACHE.get(key)
        if cached is not None:
            _QUERY_EMBED_CACHE.move_to_end(key)
            return list(cached)
    return None


def _store_cached_query_embedding(text: str, embedding: List[float]) -> None:
    key = " ".join(text.strip().split()).lower()
    with _EMBED_CACHE_LOCK:
        _QUERY_EMBED_CACHE[key] = list(embedding)
        _QUERY_EMBED_CACHE.move_to_end(key)
        while len(_QUERY_EMBED_CACHE) > QUERY_EMBED_CACHE_MAX:
            _QUERY_EMBED_CACHE.popitem(last=False)


def generate_embeddings(
    texts: List[str],
    batch_size: int = DEFAULT_BATCH_SIZE
) -> List[List[float]]:
    """
    Generate local embeddings for multiple text inputs using Ollama.
    Uses persistent HTTP pooling, compact embedding context, and LRU query caching.
    """
    if not texts:
        return []

    if any(not isinstance(text, str) or not text.strip() for text in texts):
        raise ValueError("Embedding input cannot contain empty text.")

    if len(texts) == 1:
        cached = _get_cached_query_embedding(texts[0])
        if cached is not None:
            return [cached]

    all_embeddings: List[List[float]] = []

    try:
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            payload: Dict[str, Any] = {
                "model": EMBEDDING_MODEL,
                "input": batch,
                "keep_alive": "24h",
            }
            if len(batch) == 1:
                # Keep single-query embedding memory tiny on CPU so the LLM stays resident in iGPU RAM.
                payload["options"] = {
                    "num_ctx": 512,
                    "num_batch": 512,
                    "num_gpu": 0,
                }
            response = _EMBED_HTTP_CLIENT.post(
                f"{OLLAMA_URL}/api/embed",
                json=payload,
            )
            response.raise_for_status()
            result = response.json()

            batch_embeddings = result.get("embeddings", [])
            if len(batch_embeddings) != len(batch):
                raise ValueError(
                    f"Ollama returned {len(batch_embeddings)} embeddings for batch of {len(batch)}."
                )

            for emb in batch_embeddings:
                if len(emb) != EXPECTED_EMBEDDING_DIM:
                    raise ValueError(
                        f"Embedding dimension mismatch: expected {EXPECTED_EMBEDDING_DIM}, got {len(emb)}."
                    )
                all_embeddings.append(emb)

        if not all_embeddings:
            raise ValueError("Ollama returned no embeddings.")

        if len(texts) == 1 and len(all_embeddings) == 1:
            _store_cached_query_embedding(texts[0], all_embeddings[0])

        return all_embeddings

    except httpx.HTTPError as exc:
        raise RuntimeError(
            f"Ollama embedding request failed: {exc}"
        ) from exc


def generate_single_embedding(text: str) -> List[float]:
    """Generate an embedding for a single query or text string."""
    if not text or not text.strip():
        raise ValueError("Text cannot be empty.")
    embeddings = generate_embeddings([text])
    return embeddings[0]


def embed_chunks(
    chunks: List[Dict[str, Any]],
    batch_size: int = DEFAULT_BATCH_SIZE
) -> List[Dict[str, Any]]:
    """
    Generate embeddings and attach them to their chunks.
    """
    if not chunks:
        return []

    texts = [chunk["text"] for chunk in chunks]
    embeddings = generate_embeddings(texts, batch_size=batch_size)

    embedded_chunks = []
    for chunk, embedding in zip(chunks, embeddings):
        embedded_chunks.append({
            **chunk,
            "embedding": embedding
        })

    return embedded_chunks
