"""Open history Q&A policy: users may ask diverse history questions freely.

System-wide rules (not per-question hacks):
1. Prefer RAG on the user's original wording — do not over-gate or over-rewrite.
2. If hybrid returned any chunks → always compose / extractive (never hard-block).
3. Never cache soft-empty or legacy hard-abstain strings.
4. Only pure social / unsafe / clear non-history OOS skip retrieval.
"""

from __future__ import annotations

import re
from typing import Any

# Friendly empty — invite another try, not "system blocked you".
SOFT_EMPTY_ANSWER = (
    "Mình chưa khớp được đoạn tư liệu trong kho chỉ mục với câu này. "
    "Bạn thử thêm tên sự kiện, nhân vật hoặc năm (ưu tiên 1945–1975) — "
    "mình sẽ tìm lại ngay."
)

# Any answer containing these must not be cached and must not be treated as success.
HARD_BLOCK_MARKERS = (
    "mình chưa tìm thấy đủ dữ liệu đáng tin cậy",
    "chưa tìm thấy đủ dữ liệu đáng tin cậy",
    "mình chưa tìm thấy đủ bằng chứng đã kiểm chứng",
    "chưa tìm thấy đủ tư liệu đã được lập chỉ mục",
    "không đủ cơ sở evidence",
    "chưa đủ cơ sở evidence",
)

_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")


def is_hard_block_answer(text: str | None) -> bool:
    low = (text or "").lower()
    return any(m in low for m in HARD_BLOCK_MARKERS)


def soft_empty_answer() -> str:
    return SOFT_EMPTY_ANSWER


def is_deictic_followup(query: str) -> bool:
    """Short follow-ups that need prior-turn topic injection."""
    q = (query or "").strip()
    words = q.split()
    if not q or len(words) > 12:
        return False
    low = q.casefold()
    if re.search(r"\b(này|đó|nó|vậy|ấy)\b", low):
        return True
    if re.search(r"^(còn |ý nghĩa\??$|nguyên nhân\??$|rồi sao|sau đó)", low):
        return True
    return False


def is_full_history_question(query: str) -> bool:
    """True when the query should be searched as written (open history Q&A).

    Broad on purpose: diverse seminar questions must not be rewritten away.
    Short deictic follow-ups return False so session topic can still inject.
    """
    q = (query or "").strip()
    if not q:
        return False
    if is_deictic_followup(q):
        return False
    words = q.split()
    if _YEAR_RE.search(q) and len(words) >= 3:
        return True
    # Any multi-token content question — keep original for hybrid search
    if len(words) >= 5:
        return True
    if len(words) >= 3 and (
        "?" in q
        or any(
            w in q.casefold()
            for w in (
                "là ai",
                "là gì",
                "ở đâu",
                "khi nào",
                "năm nào",
                "tại sao",
                "vì sao",
                "ý nghĩa",
                "nguyên nhân",
                "diễn biến",
                "nội dung",
                "so sánh",
                "tóm tắt",
                "chiến",
                "hiệp định",
                "cách mạng",
                "kháng chiến",
            )
        )
    ):
        return True
    return False


def should_open_rag(query: str) -> bool:
    """Default path for HistoriAI: retrieve+compose unless clearly non-history chat."""
    q = (query or "").strip()
    if not q or len(q.split()) < 2:
        return False
    if is_deictic_followup(q):
        return False
    low = q.casefold()
    # Pure social / capability already handled by rules; still skip here
    social = (
        "chào",
        "hello",
        "cảm ơn",
        "thanks",
        "bạn là ai",
        "bạn làm được gì",
        "ok",
        "okay",
    )
    if len(q.split()) <= 4 and any(s in low for s in social):
        return False
    # Explicit modern non-history
    hard_oos = (
        "python",
        "javascript",
        "viết code",
        "leetcode",
        "bitcoin",
        "thời tiết hôm nay",
        "bóng đá",
        "nấu ăn",
    )
    if any(x in low for x in hard_oos):
        return False
    return True


def should_keep_original_query(original: str, resolved: str | None) -> bool:
    """Prefer original when resolver doubled / diluted a complete history question."""
    if not resolved:
        return True
    o = (original or "").strip()
    r = resolved.strip()
    if not o or r == o:
        return False
    if not is_full_history_question(o):
        return False
    # Destructive patterns from follow-up templates
    if r.lower().startswith("ý nghĩa của ") and "ý nghĩa" in o.lower():
        return True
    if r.lower().startswith("nguyên nhân của ") and any(
        x in o.lower() for x in ("nguyên nhân", "tại sao", "vì sao")
    ):
        return True
    if "bối cảnh lịch sử liên quan" in r.lower():
        return True
    # Resolved is mostly the original wrapped — keep original for retrieval
    if o.casefold() in r.casefold() and len(r) > len(o) + 10:
        return True
    return False


def prefer_compose_action(state: dict[str, Any]) -> str:
    """Map research next_action: never abstain if ledger non-empty."""
    action = str(state.get("next_action") or "abstain")
    if action == "abstain" and state.get("evidence_ledger"):
        return "compose"
    return action


def publish_with_fallback(
    *,
    draft: str | None,
    ledger: list[dict[str, Any]] | None,
    query: str,
    intent: str = "factual",
) -> tuple[str, str]:
    """Return (answer, termination_reason) — never hard-block banner.

    Will not extractive-dump ledger that fails person/entity subject gate.
    """
    draft_s = (draft or "").strip()
    if draft_s and not is_hard_block_answer(draft_s):
        return draft_s, "soft_publish"
    items = list(ledger or [])
    try:
        from app.agents.common.subject_gate import (
            filter_items_by_entity,
            query_requires_entity_evidence,
        )

        entity = query_requires_entity_evidence(query)
        if entity:
            items = filter_items_by_entity(items, entity)
    except Exception:
        pass
    if items:
        from app.agents.synthesizer import build_readable_extractive

        sources = [
            {
                "content": item.get("content") or "",
                "citation_key": item.get("citation_key") or f"S{i}",
                "section_path": item.get("section_path") or [],
            }
            for i, item in enumerate(items, start=1)
        ]
        return (
            build_readable_extractive(query=query, intent=intent, sources=sources),
            "soft_extractive_fallback",
        )
    return soft_empty_answer(), "empty_retrieval_soft"
