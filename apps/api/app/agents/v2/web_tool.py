"""Conditional web_search tool for Adaptive/Deep when internal grade is Incorrect."""

from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("v2_web_tool")


async def web_search_tool(arguments: dict[str, Any]) -> list[dict[str, Any]]:
    """Wrap WebSearchService; always tags source_type=external_web."""
    if not settings.ENABLE_WEB_SEARCH_FALLBACK:
        return []
    query = str(arguments.get("query") or "")
    max_results = int(arguments.get("max_results") or settings.WEB_SEARCH_MAX_RESULTS)
    try:
        from app.services.retrieval.web_search import WebSearchService

        service = WebSearchService()
        results = await service.search(query, max_results=max_results)
        out: list[dict[str, Any]] = []
        for item in results or []:
            chunk = dict(item)
            chunk["source_type"] = "external_web"
            chunk["external"] = True
            out.append(chunk)
        logger.info("web_search_tool_ok", query=query[:80], count=len(out))
        return out
    except Exception as exc:
        logger.warning("web_search_tool_failed", error=str(exc))
        return []
