"""Lightweight lexical reranking fallback when cross-encoder is unavailable."""

from __future__ import annotations

import re
from typing import Any


class LexicalReranker:
    """Rerank chunks by token overlap and original retrieval score."""

    def rerank(self, query: str, chunks: list[dict[str, Any]], top_k: int = 8) -> list[dict[str, Any]]:
        query_terms = self._tokenize(query)
        if not query_terms:
            return chunks[:top_k]

        scored: list[dict[str, Any]] = []
        for chunk in chunks:
            content_terms = self._tokenize(str(chunk.get("content", "")))
            overlap = len(query_terms & content_terms) / max(len(query_terms), 1)
            source_score = float(chunk.get("score") or 0.0)
            rerank_score = (overlap * 0.7) + (source_score * 0.3)
            scored.append({**chunk, "rerank_score": rerank_score})

        return sorted(scored, key=lambda item: item["rerank_score"], reverse=True)[:top_k]

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        return {token for token in re.findall(r"\w+", text.lower()) if len(token) >= 2}
