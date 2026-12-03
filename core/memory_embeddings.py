"""Optional local embedding adapter with a strict lexical fallback."""

from __future__ import annotations

import importlib.util
from typing import Any

from .memory_repository import MemoryRepository


class LocalEmbeddingIndex:
    """Use sentence-transformers only when installed and locally available."""

    def __init__(self, repository: MemoryRepository, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.repository = repository
        self.model_name = model_name
        self._model: Any = None

    @property
    def available(self) -> bool:
        return importlib.util.find_spec("sentence_transformers") is not None

    def _load(self) -> Any:
        if self._model is None:
            if not self.available:
                raise RuntimeError("Lokal embedding bağımlılığı kurulu değil; lexical fallback kullanılmalı.")
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def encode(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        return [list(map(float, vector)) for vector in model.encode(texts, normalize_embeddings=True)]

    def rebuild(self, *, vector_version: str = "1") -> int:
        rows = self.repository._db.execute(
            "SELECT id, title, content FROM memories WHERE status='active' AND sensitivity IN ('public','private')"
        ).fetchall()
        if not rows:
            return 0
        vectors = self.encode([f"{row['title']}\n{row['content']}" for row in rows])
        for row, vector in zip(rows, vectors):
            self.repository.save_embedding(row["id"], vector, model_name=self.model_name, vector_version=vector_version)
        return len(vectors)

    @staticmethod
    def similarity(left: list[float], right: list[float]) -> float:
        if not left or len(left) != len(right):
            return 0.0
        return max(-1.0, min(1.0, sum(a * b for a, b in zip(left, right))))

    def search(self, query: str, *, limit: int = 8, **kwargs: Any) -> list[Any]:
        """Hybrid lexical + local-vector search over the full eligible set."""
        kwargs.pop("use_embeddings", None)
        if not str(query).strip():
            return []
        max_chars = int(kwargs.pop("max_chars", 6000))
        kwargs.pop("limit", None)
        candidates = self.repository.candidate_memories(**kwargs)
        if not candidates or not self.available:
            return self.repository.search_memory(query, limit=limit, use_embeddings=False, **kwargs)
        vectors = self.repository.embedding_vectors()
        if not vectors:
            return self.repository.search_memory(query, limit=limit, use_embeddings=False, **kwargs)
        query_vector = self.encode([query])[0]
        terms = [item for item in query.casefold().split() if len(item) > 2]
        ranked = []
        for record in candidates:
            similarity = self.similarity(query_vector, vectors.get(record.id, []))
            haystack = f"{record.title} {record.content}".casefold()
            lexical_hits = sum(1 for term in terms if term in haystack)
            lexical_score = min(1.0, lexical_hits / max(1, len(terms)))
            freshness = self.repository.freshness_score(record.updated_at)
            score = similarity * 0.70 + lexical_score * 0.20 + freshness * 0.10
            ranked.append((score, similarity, freshness, record.updated_at, record))
        ranked.sort(key=lambda item: (item[0], item[1], item[2], item[3]), reverse=True)
        result, used = [], 0
        for _, _, _, _, record in ranked:
            if used + len(record.content) > max_chars:
                continue
            result.append(record)
            used += len(record.content)
            if len(result) >= max(0, limit):
                break
        return result

