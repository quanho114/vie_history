"""Optional LLM helpers for Adaptive mode (rewrite / decompose) — off by default."""

from __future__ import annotations

import json
import re
from typing import Any

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("v2_llm_policy")


async def llm_rewrite_query(query: str, gap: str | None = None) -> str | None:
    """Short LLM rewrite for Ambiguous retrieval. Returns None if disabled/fails."""
    if not settings.ENABLE_LLM_QUERY_REWRITE:
        return None
    if settings.APP_ENV == "testing":
        return None
    try:
        from app.services.llm.client import get_llm_client

        target = gap or query
        prompt = (
            f"Viết lại thành 1 truy vấn tìm kiếm tư liệu lịch sử Việt Nam (tối đa 20 từ), "
            f"giữ entity/năm quan trọng.\nCâu gốc: {query}\nKhoảng trống: {target}\n"
            f"Chỉ trả về truy vấn, không giải thích."
        )
        text = await get_llm_client().generate(
            prompt,
            system="Bạn là trợ lý tối ưu query retrieval lịch sử. Trả lời ngắn.",
            max_tokens=60,
        )
        cleaned = " ".join(str(text or "").strip().split())
        if cleaned and len(cleaned) > 4 and not cleaned.startswith("["):
            return cleaned[:200]
    except Exception as exc:
        logger.warning("llm_rewrite_failed", error=str(exc))
    return None


async def llm_decompose_subgoals(query: str) -> list[str] | None:
    """Optional JSON subgoal list for hard Adaptive queries. Max 4 items."""
    if not settings.ENABLE_LLM_QUERY_REWRITE:
        return None
    if settings.APP_ENV == "testing":
        return None
    try:
        from app.services.llm.client import get_llm_client
        from app.services.llm.json_parser import parse_llm_json

        prompt = (
            f"Phân rã câu hỏi lịch sử thành 2-4 subgoal tìm kiếm (tiếng Việt).\n"
            f"Câu hỏi: {query}\n"
            f'Trả JSON: {{"subgoals": ["...", "..."]}}'
        )
        text = await get_llm_client().generate(
            prompt,
            system="Output JSON only.",
            max_tokens=200,
        )
        parsed = parse_llm_json(text)
        goals = parsed.get("subgoals") if isinstance(parsed, dict) else None
        if isinstance(goals, list):
            cleaned = [str(g).strip() for g in goals if str(g).strip()][:4]
            if cleaned:
                return cleaned
    except Exception as exc:
        logger.warning("llm_decompose_failed", error=str(exc))
    return None
