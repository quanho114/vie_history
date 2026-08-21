"""Hybrid conversation intent classification: rules → LLM → fallback."""

from __future__ import annotations

import asyncio
import re

from app.agents.conversation_gateway.context_resolver import resolve_classification
from app.agents.conversation_gateway.llm_classifier import classify_with_llm
from app.agents.conversation_gateway.rules import classify_rules
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("conversation_gateway.classify")


def _with_response_preferences(query: str, result: ChatClassification) -> ChatClassification:
    q = query.lower()
    depth = "standard"
    if any(marker in q for marker in ("trả lời ngắn", "tóm tắt", "3 ý", "ngắn gọn")):
        depth = "concise"
    elif any(marker in q for marker in ("nói kỹ", "chi tiết", "phân tích sâu", "đầy đủ")):
        depth = "detailed"
    fmt = "auto"
    if "bảng" in q:
        fmt = "table"
    elif any(marker in q for marker in ("dòng thời gian", "niên biểu", "timeline")):
        fmt = "timeline"
    elif any(marker in q for marker in ("liệt kê", "gạch đầu dòng")):
        fmt = "bullets"
    return result.model_copy(update={"response_depth": depth, "requested_format": fmt})


def fallback_classification(query: str, ctx: SessionContext) -> ChatClassification:
    """Fail closed on retrieval: never blind Adaptive."""
    q = query.lower().strip()
    has_year = bool(re.search(r"\b(19\d{2}|20\d{2})\b", q))
    history_hints = [
        "lịch sử",
        "việt nam",
        "điện biên",
        "hồ chí minh",
        "hiệp định",
        "chiến dịch",
        "cách mạng",
        "mậu thân",
        "kháng chiến",
        "khởi nghĩa",
        "bạch đằng",
        "quang trung",
        "nguyễn huệ",
        "lam sơn",
        "lê lợi",
        "trận",
        "tướng",
        "vua",
        "triều đại",
    ]
    if any(h in q for h in history_hints) or has_year:
        return ChatClassification(
            intent_family="history_query",
            task_type="synthesis",
            context_relation="standalone",
            resolved_query=query.strip(),
            answer_policy="adaptive_research",
            confidence=0.55,
            reason_code="FALLBACK_HISTORY_HINT",
            source="fallback",
        )
    return ChatClassification(
        intent_family="social",
        task_type="chitchat",
        context_relation="standalone",
        resolved_query=query.strip(),
        answer_policy="direct_response",
        confidence=0.45,
        reason_code="FALLBACK_GENERAL_CONVERSATION",
        source="fallback",
    )


async def classify_chat(
    query: str,
    session_ctx: SessionContext | None = None,
) -> ChatClassification:
    ctx = session_ctx or SessionContext()
    ruled = classify_rules(query, ctx)
    if ruled is not None and ruled.confidence >= 0.9:
        return _with_response_preferences(query, resolve_classification(query, ruled, ctx))

    try:
        timeout = float(getattr(settings, "GATEWAY_LLM_TIMEOUT_SECONDS", 2.0))
        llm_res = await asyncio.wait_for(classify_with_llm(query, ctx), timeout=timeout)
        if llm_res.intent_family != "unsafe" and llm_res.confidence < 0.55:
            llm_res = llm_res.model_copy(
                update={
                    "intent_family": "social",
                    "task_type": "chitchat",
                    "answer_policy": "direct_response",
                    "reason_code": "LOW_CONFIDENCE_GENERAL",
                }
            )
        return _with_response_preferences(query, resolve_classification(query, llm_res, ctx))
    except Exception as exc:
        logger.warning("gateway_llm_classify_failed", error=str(exc))
        return _with_response_preferences(query, resolve_classification(query, fallback_classification(query, ctx), ctx))
