"""Versioned retrieval-result cache (chunks only, not final answers)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("retrieval_cache")


def _retrieval_cache_key(query: str, filters: dict | None, top_k: int) -> str:
    normalized = " ".join((query or "").lower().split())
    filters_str = json.dumps(filters or {}, sort_keys=True, ensure_ascii=False)
    material = "|".join(
        [
            normalized,
            filters_str,
            f"top_k={top_k}",
            f"corpus={settings.CORPUS_REVISION}",
            f"retrieval={settings.RETRIEVAL_VERSION}",
            f"policy={settings.AGENT_POLICY_VERSION}",
        ]
    )
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:20]
    return f"historiai:v2:retrieval:{digest}"


class RetrievalCache:
    def __init__(self, cache) -> None:
        self._cache = cache
        self._ttl = int(settings.RETRIEVAL_CACHE_TTL_SECONDS)

    async def get(self, query: str, filters: dict | None, top_k: int) -> list[dict[str, Any]] | None:
        if not settings.ENABLE_RETRIEVAL_CACHE:
            return None
        try:
            key = _retrieval_cache_key(query, filters, top_k)
            raw = await self._cache.get(key)
            if raw is None:
                return None
            data = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(data, list):
                return data
        except Exception as exc:
            logger.warning("retrieval_cache_get_failed", error=str(exc))
        return None

    async def set(
        self, query: str, filters: dict | None, top_k: int, chunks: list[dict[str, Any]]
    ) -> None:
        if not settings.ENABLE_RETRIEVAL_CACHE or not chunks:
            return
        try:
            key = _retrieval_cache_key(query, filters, top_k)
            await self._cache.set(key, json.dumps(chunks, ensure_ascii=False), ex=self._ttl)
        except Exception as exc:
            logger.warning("retrieval_cache_set_failed", error=str(exc))


async def get_retrieval_cache() -> RetrievalCache | None:
    try:
        from app.core.cache import cache

        return RetrievalCache(cache)
    except Exception:
        return None
