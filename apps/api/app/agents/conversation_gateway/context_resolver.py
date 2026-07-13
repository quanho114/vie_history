"""Session context loading and follow-up / post-validation resolution."""

from __future__ import annotations

import re
from typing import Any

from app.agents.conversation_gateway.schema import ChatClassification, SessionContext

_RETRY_MARKERS = {
    "làm lại",
    "lam lai",
    "trả lời lại",
    "tra loi lai",
    "thử lại",
    "thu lai",
    "retry",
    "again",
    "lại đi",
    "lai di",
}

_FOLLOWUP_SEARCH_SIGNALS = [
    "search web",
    "web search",
    "tìm web",
    "tim web",
    "tìm trên web",
    "tim tren web",
    "tra web",
    "tra cứu web",
    "tra cuu web",
    "nguồn ngoài",
    "nguon ngoai",
    "tìm lại",
    "tim lai",
    "lại xem",
    "lai xem",
]

_HISTORY_HINTS = [
    "chiến dịch",
    "hiệp định",
    "cách mạng",
    "sự kiện",
    "lịch sử",
    "việt nam",
    "điện biên",
    "hồ chí minh",
    "geneve",
    "genève",
    "mậu thân",
    "kháng chiến",
    "chiến tranh thế giới",
    "thế chiến",
    "world war",
    "ww1",
    "ww2",
]

_GENERIC_TOPIC_ENTITIES = {
    "chiến dịch",
    "hiệp định",
    "hiệp ước",
    "lịch sử",
    "sự kiện",
    "việt nam",
}


def is_retry_query(query: str) -> bool:
    normalized = " ".join(query.lower().strip(" .,!?:;").split())
    return normalized in _RETRY_MARKERS or normalized in {"làm lại đi", "lam lai di"}


def is_followup_search_query(query: str) -> bool:
    normalized = " ".join(query.lower().strip(" .,!?:;").split())
    if len(normalized.split()) > 12:
        return False
    return any(signal in normalized for signal in _FOLLOWUP_SEARCH_SIGNALS)


def is_retry_or_web_followup(query: str) -> bool:
    return is_retry_query(query) or is_followup_search_query(query)


def _is_reusable_history_query(query: str) -> bool:
    normalized = query.lower().strip()
    if not normalized or is_retry_query(normalized) or is_followup_search_query(normalized):
        return False
    # Short factoids like "Điện Biên Phủ năm nào?" are still reusable topics.
    if len(normalized.split()) < 2:
        return False
    return any(hint in normalized for hint in _HISTORY_HINTS)


def _summarize(text: str, limit: int = 500) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _is_informative_topic_entity(value: Any) -> bool:
    entity = " ".join(str(value or "").strip().split())
    if not entity or re.fullmatch(r"(?:1\d{3}|20\d{2})", entity):
        return False
    return entity.casefold() not in _GENERIC_TOPIC_ENTITIES


def _topic_from_messages(
    last_user_queries: list[str],
    last_classification: dict[str, Any] | None,
    last_assistant_answer: str | None = None,
    last_citations: list[dict[str, Any]] | None = None,
) -> str | None:
    if last_classification:
        entities = [
            str(entity)
            for entity in last_classification.get("referenced_entities") or []
            if _is_informative_topic_entity(entity)
        ]
        if entities:
            return ", ".join(entities[:3])
    # Citation titles are usually the most specific durable topic available.
    for c in last_citations or []:
        if not isinstance(c, dict):
            continue
        title = str(c.get("document_title") or c.get("title") or "").strip()
        if title and title.lower() not in {"unknown", "wikipedia", "tài liệu đính kèm"}:
            return title[:120]
    if last_classification:
        rq = last_classification.get("resolved_query")
        if rq:
            return str(rq)[:120]
        # effective_query from gateway trace if stored on classification wrapper
        eq = last_classification.get("effective_query")
        if eq:
            return str(eq)[:120]
    for q in last_user_queries:
        if _is_reusable_history_query(q):
            return q[:120]
    # Fallback: first informative line / heading of assistant answer
    if last_assistant_answer:
        for line in last_assistant_answer.splitlines():
            cleaned = re.sub(r"^[#*\-\d\.\s]+", "", line).strip()
            if len(cleaned) >= 12 and not cleaned.lower().startswith(
                ("mình ", "tuy nhiên", "nguồn", "lưu ý")
            ):
                # Prefer short noun phrases over long paragraphs
                return cleaned[:120]
    return last_user_queries[0][:120] if last_user_queries else None


def _attachment_fields_from_filters(filters: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(filters, dict):
        return {
            "attached_document_id": None,
            "attached_document_title": None,
            "has_attachment": False,
        }
    doc_id = filters.get("document_id") or filters.get("documentId")
    if not doc_id and isinstance(filters.get("document_ids"), list) and filters["document_ids"]:
        doc_id = filters["document_ids"][0]
    title = filters.get("document_title") or filters.get("filename") or filters.get("file_name")
    doc_id_s = str(doc_id).strip() if doc_id else None
    title_s = str(title).strip() if title else None
    return {
        "attached_document_id": doc_id_s or None,
        "attached_document_title": title_s or None,
        "has_attachment": bool(doc_id_s),
    }


async def load_session_context(
    session_id: str | None,
    db: Any,
    filters: dict[str, Any] | None = None,
) -> SessionContext:
    """Load last 6–12 messages into SessionContext. Empty if no session/db."""
    attachment = _attachment_fields_from_filters(filters)

    if not session_id or db is None:
        return SessionContext(**attachment)

    try:
        from sqlalchemy import select

        from app.models.session import Message

        result = await db.execute(
            select(Message)
            .where(Message.session_id == session_id)
            .order_by(Message.created_at.desc())
            .limit(12)
        )
        messages = list(result.scalars().all())
    except Exception:
        return SessionContext(**attachment)

    if not messages:
        return SessionContext(**attachment)

    # messages are newest-first
    last_user_queries: list[str] = []
    last_assistant_answer: str | None = None
    last_citations: list[dict[str, Any]] = []
    last_evidence_refs: list[dict[str, Any]] = []
    last_classification: dict[str, Any] | None = None
    last_entities: list[str] = []

    for msg in messages:
        role = getattr(msg, "role", None)
        content = str(getattr(msg, "content", "") or "")
        if role == "user" and content.strip():
            if len(last_user_queries) < 3 and _is_reusable_history_query(content):
                last_user_queries.append(content.strip())
            elif len(last_user_queries) < 3 and len(content.split()) >= 2:
                # keep short list of recent user texts if no history-like yet
                if content.strip() not in last_user_queries:
                    last_user_queries.append(content.strip())
        if role == "assistant" and last_assistant_answer is None and content.strip():
            last_assistant_answer = content
            cites = getattr(msg, "citations", None) or []
            if isinstance(cites, list):
                last_citations = [c for c in cites if isinstance(c, dict)]
            trace = getattr(msg, "trace", None) or {}
            if isinstance(trace, dict):
                gw = trace.get("gateway") or {}
                if isinstance(gw, dict) and isinstance(gw.get("classification"), dict):
                    last_classification = gw["classification"]
                    ents = last_classification.get("referenced_entities") or []
                    last_entities = [str(e) for e in ents]
                ledger = trace.get("evidence_ledger") or trace.get("evidence_refs")
                if isinstance(ledger, list):
                    last_evidence_refs = [x for x in ledger if isinstance(x, dict)]
            if not last_evidence_refs and last_citations:
                last_evidence_refs = list(last_citations)

    # Prefer meaningful history queries first in list order (newest meaningful first)
    meaningful = [q for q in last_user_queries if _is_reusable_history_query(q)]
    if meaningful:
        last_user_queries = meaningful[:3]
    else:
        # Keep most recent user turns even if short (needed for follow-up after factoid)
        last_user_queries = last_user_queries[:3]

    # Enrich entities from citation titles when gateway classification missing
    if not last_entities and last_citations:
        for c in last_citations:
            if isinstance(c, dict):
                t = str(c.get("document_title") or "").strip()
                if t and t not in last_entities:
                    last_entities.append(t)

    active_topic = _topic_from_messages(
        last_user_queries,
        last_classification,
        last_assistant_answer=last_assistant_answer,
        last_citations=last_citations,
    )
    has_previous_answer = bool(last_assistant_answer)
    has_previous_evidence = bool(last_evidence_refs or last_citations)

    return SessionContext(
        last_user_queries=last_user_queries,
        last_assistant_answer=last_assistant_answer,
        last_assistant_summary=_summarize(last_assistant_answer or "") if last_assistant_answer else None,
        last_citations=last_citations,
        last_evidence_refs=last_evidence_refs,
        last_entities=last_entities,
        active_topic=active_topic,
        has_previous_answer=has_previous_answer,
        has_previous_evidence=has_previous_evidence,
        last_classification=last_classification,
        **attachment,
    )


def _inject_topic(template: str, topic: str) -> str:
    return template.replace("{topic}", topic)


def _resolve_followup_query(query: str, session_ctx: SessionContext) -> str | None:
    q = query.lower().strip()
    topic = session_ctx.active_topic or (
        session_ctx.last_user_queries[0] if session_ctx.last_user_queries else None
    )
    entity = session_ctx.last_entities[0] if session_ctx.last_entities else topic

    if is_retry_query(query) and session_ctx.last_user_queries:
        return session_ctx.last_user_queries[0]

    if is_followup_search_query(query) and session_ctx.last_user_queries:
        prev = session_ctx.last_user_queries[0]
        return (
            f"{prev}\n\n"
            "Yêu cầu bổ sung: nếu nguồn nội bộ chưa đủ trực tiếp, hãy dùng web_search "
            "để bổ sung nguồn ngoài và ghi rõ citation external_web."
        )

    if not topic:
        return None

    if re.search(r"nguyên nhân|vì sao|tại sao", q):
        return _inject_topic("Nguyên nhân của {topic} là gì?", topic)
    if re.search(r"ý nghĩa|hệ quả|tác động", q):
        return _inject_topic("Ý nghĩa của {topic} là gì?", topic)
    if re.search(r"ông ấy|bà ấy|người đó|ông ta|bà ta", q):
        return f"{entity} là ai?" if entity else None
    if re.search(r"sau đó|tiếp theo|rồi sao|còn gì", q):
        return _inject_topic("Sau {topic} thì điều gì xảy ra tiếp?", topic)
    if re.search(r"khi nào|năm nào", q):
        return _inject_topic("{topic} diễn ra khi nào?", topic)
    # Generic follow-up: attach topic
    return f"{query.strip()} (liên quan: {topic})"


def resolve_classification(
    query: str,
    classification: ChatClassification,
    session_ctx: SessionContext,
) -> ChatClassification:
    """Post-validate classification and fill resolved_query from session context."""
    data = classification.model_dump()

    # Transform / correction need previous answer
    if classification.intent_family == "answer_transform" and not session_ctx.has_previous_answer:
        # If message itself has enough history entities, escalate to history
        from app.agents.conversation_gateway.rules import _has_history_signal

        if _has_history_signal(query.lower()):
            data.update(
                intent_family="history_query",
                task_type="synthesis",
                context_relation="standalone",
                answer_policy="adaptive_research",
                resolved_query=query.strip(),
                reason_code="TRANSFORM_ESCALATED_TO_HISTORY",
            )
            return ChatClassification(**data)
        data.update(
            intent_family="unclear",
            task_type="other",
            answer_policy="ask_clarification",
            reason_code="TRANSFORM_NO_PREVIOUS_ANSWER",
            confidence=min(classification.confidence, 0.9),
        )
        return ChatClassification(**data)

    if classification.intent_family == "correction" and not session_ctx.has_previous_answer:
        data.update(
            intent_family="unclear",
            task_type="other",
            answer_policy="ask_clarification",
            reason_code="CORRECTION_NO_PREVIOUS_ANSWER",
            confidence=min(classification.confidence, 0.9),
        )
        return ChatClassification(**data)

    # Promote short elliptical asks to follow_up when session has topic/answer
    qlow = query.lower().strip()
    looks_like_followup = bool(
        re.search(
            r"ý nghĩa|nguyên nhân|hệ quả|tác động|sau đó|còn |ông ấy|bà ấy|người đó|của nó|của sự kiện",
            qlow,
        )
    ) or (
        len(qlow.split()) <= 8
        and bool(re.search(r"\b(nó|này|đó|vậy|tiếp|thêm)\b", qlow))
    )
    if (
        looks_like_followup
        and session_ctx.has_previous_answer
        and data.get("intent_family") in {"unclear", "social", "feedback", "system_help"}
    ):
        data.update(
            intent_family="follow_up",
            task_type="consequence" if "ý nghĩa" in qlow or "hệ quả" in qlow else "causal" if "nguyên nhân" in qlow or "vì sao" in qlow else "other",
            context_relation="follow_up",
            answer_policy="adaptive_research",
            reason_code="PROMOTED_ELLIPSIS_FOLLOWUP",
            confidence=max(float(data.get("confidence") or 0.5), 0.9),
        )

    should_resolve_followup = data.get("intent_family") == "follow_up" or (
        data.get("intent_family") not in {"answer_transform", "correction"}
        and data.get("context_relation")
        in {"follow_up", "refers_previous_answer", "refers_previous_source"}
    )
    if should_resolve_followup:
        resolved = _resolve_followup_query(query, session_ctx)
        if resolved:
            data["resolved_query"] = resolved
            data["intent_family"] = "follow_up"
            data["context_relation"] = "follow_up"
            if data.get("answer_policy") in {None, "ask_clarification", "direct_response"}:
                data["answer_policy"] = "adaptive_research"
            if session_ctx.last_entities and not data.get("referenced_entities"):
                data["referenced_entities"] = list(session_ctx.last_entities)
            rq = data.get("resolved_query") or ""
            if "sự kiện đang được thảo luận" in rq.lower() and session_ctx.active_topic:
                data["resolved_query"] = _resolve_followup_query(query, session_ctx) or rq
        elif data.get("intent_family") == "follow_up" and not session_ctx.has_previous_answer:
            data.update(
                intent_family="unclear",
                answer_policy="ask_clarification",
                reason_code="FOLLOWUP_NO_ANTECEDENT",
            )

    # Attachment without resolved query but filters present
    if session_ctx.has_attachment and session_ctx.attached_document_id:
        if classification.context_relation == "refers_attachment" or classification.intent_family in {
            "source_query",
            "history_query",
            "follow_up",
            "unclear",
        }:
            # Promote vague attachment asks that slipped through
            from app.agents.conversation_gateway.rules import (
                ATTACHMENT_QUERY_PHRASES,
                _attachment_resolved_query,
                _has_any,
            )

            qlow = query.lower()
            if _has_any(qlow, ATTACHMENT_QUERY_PHRASES) or classification.context_relation == "refers_attachment":
                data.update(
                    intent_family="source_query",
                    task_type="source_lookup",
                    context_relation="refers_attachment",
                    answer_policy="adaptive_research",
                    resolved_query=data.get("resolved_query")
                    or _attachment_resolved_query(query, session_ctx),
                    reason_code=data.get("reason_code") or "ATTACHMENT_CONTEXT_RESOLVED",
                )
                title = session_ctx.attached_document_title
                if title and title not in (data.get("referenced_entities") or []):
                    data["referenced_entities"] = list(data.get("referenced_entities") or []) + [title]

    # Retry phrases misclassified as social/other → follow-up with previous query
    if is_retry_or_web_followup(query) and session_ctx.last_user_queries:
        data["resolved_query"] = _resolve_followup_query(query, session_ctx)
        if data.get("intent_family") in {"social", "unclear", "feedback"}:
            data.update(
                intent_family="follow_up",
                task_type="other",
                context_relation="follow_up",
                answer_policy="adaptive_research",
                reason_code="RETRY_OR_WEB_FOLLOWUP",
            )

    return ChatClassification(**data)
