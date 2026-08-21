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


def _has_history_tokens(query: str) -> bool:
    low = (query or "").casefold()
    return any(
        h in low
        for h in (
            "hiệp định",
            "chiến dịch",
            "chiến tranh",
            "cách mạng",
            "mậu thân",
            "điện biên",
            "hồ chí minh",
            "geneve",
            "genève",
            "giơ-né",
            "paris",
            "kháng chiến",
            "việt nam",
        )
    ) or bool(re.search(r"\b(19\d{2}|20\d{2})\b", query or ""))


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


def _is_social_or_meta_user_turn(text: str) -> bool:
    """True for greetings / meta chat that must not displace research context."""
    q = " ".join(text.lower().strip(" .,!?:;").split())
    if not q:
        return True
    if len(q.split()) <= 3 and any(
        g in q for g in ("chào", "hello", "hi", "ê bạn", "ê", "alo", "ok", "okay", "cảm ơn", "thanks")
    ):
        return True
    meta_markers = (
        "nãy hỏi",
        "vừa hỏi",
        "hỏi bạn cái gì",
        "hỏi gì",
        "câu vừa rồi",
        "tài liệu bạn vừa",
        "nguồn bạn vừa",
        "vừa tìm ra",
        "bạn vừa tìm",
        "mình vừa hỏi",
        "tui vừa hỏi",
        "tao vừa hỏi",
    )
    return any(m in q for m in meta_markers)


def _assistant_is_research_turn(
    content: str,
    citations: list[dict[str, Any]] | None,
    trace: dict[str, Any] | None,
) -> bool:
    """Prefer answers that actually retrieved sources over greeting/chitchat."""
    if citations:
        return True
    if isinstance(trace, dict):
        ledger = trace.get("evidence_ledger") or trace.get("evidence_refs")
        if isinstance(ledger, list) and ledger:
            return True
        mode = str(trace.get("mode") or "").lower()
        if mode in {"fast", "adaptive", "deep", "fast_rag", "agentic"}:
            return True
        workflow = str((trace.get("gateway") or {}).get("workflow") or trace.get("workflow") or "")
        if "history" in workflow or "fast" in workflow or "adaptive" in workflow:
            return True
    # Heuristic: long factual answer with bracket citations
    if content and len(content) > 180 and re.search(r"\[\d+\]|\[S\d+\]", content):
        return True
    return False


def _extract_assistant_bundle(msg: Any) -> dict[str, Any]:
    content = str(getattr(msg, "content", "") or "")
    cites_raw = getattr(msg, "citations", None) or []
    cites = [c for c in cites_raw if isinstance(c, dict)] if isinstance(cites_raw, list) else []
    trace = getattr(msg, "trace", None) or {}
    if not isinstance(trace, dict):
        trace = {}
    last_classification = None
    last_entities: list[str] = []
    last_evidence_refs: list[dict[str, Any]] = []
    gw = trace.get("gateway") or {}
    if isinstance(gw, dict) and isinstance(gw.get("classification"), dict):
        last_classification = gw["classification"]
        ents = last_classification.get("referenced_entities") or []
        last_entities = [str(e) for e in ents]
    ledger = trace.get("evidence_ledger") or trace.get("evidence_refs")
    if isinstance(ledger, list):
        last_evidence_refs = [x for x in ledger if isinstance(x, dict)]
    if not last_evidence_refs and cites:
        last_evidence_refs = list(cites)
    return {
        "content": content,
        "citations": cites,
        "trace": trace,
        "classification": last_classification,
        "entities": last_entities,
        "evidence_refs": last_evidence_refs,
        "is_research": _assistant_is_research_turn(content, cites, trace),
    }


async def load_session_context(
    session_id: str | None,
    db: Any,
    filters: dict[str, Any] | None = None,
) -> SessionContext:
    """Load recent messages into SessionContext.

    Demo-safe memory:
    - Prefer the last *research* assistant turn (with citations) over greeting/chitchat.
    - Keep reusable history user queries even if later social/meta turns exist.
    """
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
            .limit(24)
        )
        messages = list(result.scalars().all())
    except Exception:
        return SessionContext(**attachment)

    if not messages:
        return SessionContext(**attachment)

    # messages are newest-first
    history_user_queries: list[str] = []
    recent_user_queries: list[str] = []
    research_assistant: dict[str, Any] | None = None
    latest_assistant: dict[str, Any] | None = None

    for msg in messages:
        role = getattr(msg, "role", None)
        content = str(getattr(msg, "content", "") or "").strip()
        if role == "user" and content:
            if len(recent_user_queries) < 5 and content not in recent_user_queries:
                recent_user_queries.append(content)
            # Skip current turn + social/meta when collecting durable research questions
            if _is_social_or_meta_user_turn(content):
                continue
            if _is_reusable_history_query(content) or (
                len(content.split()) >= 4 and not _is_social_or_meta_user_turn(content)
            ):
                if content not in history_user_queries and len(history_user_queries) < 5:
                    history_user_queries.append(content)
        if role == "assistant" and content:
            bundle = _extract_assistant_bundle(msg)
            if latest_assistant is None:
                latest_assistant = bundle
            if research_assistant is None and bundle["is_research"]:
                research_assistant = bundle

    # Prefer research turn for answer/citations/topic; fall back to latest non-empty
    chosen = research_assistant or latest_assistant
    last_assistant_answer = (chosen or {}).get("content") if chosen else None
    last_citations = list((chosen or {}).get("citations") or [])
    last_evidence_refs = list((chosen or {}).get("evidence_refs") or [])
    last_classification = (chosen or {}).get("classification")
    last_entities = list((chosen or {}).get("entities") or [])

    # History queries first (newest research-like), then fill with recent if empty
    if history_user_queries:
        last_user_queries = history_user_queries[:3]
    else:
        last_user_queries = [
            q for q in recent_user_queries if not _is_social_or_meta_user_turn(q)
        ][:3] or recent_user_queries[:3]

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
    # Never let a social/chitchat first line become the durable topic
    if active_topic and (
        active_topic.casefold().startswith(("chào ", "à,", "a,", "mình ", "ok", "không có gì"))
        or "mới bắt đầu" in active_topic.casefold()
        or "chưa tìm" in active_topic.casefold()
    ):
        active_topic = None
        if last_user_queries:
            active_topic = last_user_queries[0][:120]
        elif last_entities:
            active_topic = last_entities[0][:120]
        elif last_citations:
            t = str(last_citations[0].get("document_title") or "").strip()
            active_topic = t[:120] if t else None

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


def is_meta_recall_question(query: str) -> bool:
    """User asking about the conversation itself (what I asked / what you found)."""
    q = " ".join(query.lower().strip(" .,!?:;").split())
    if not q:
        return False
    patterns = (
        r"nãy.{0,12}hỏi",
        r"vừa.{0,12}hỏi",
        r"hỏi.{0,8}(cái gì|gì|gì vậy|gì đó)",
        r"câu (hỏi )?vừa rồi",
        r"(tôi|mình|tui|tao|bạn).{0,8}hỏi gì",
        r"nhắc lại (câu hỏi|câu vừa)",
    )
    return any(re.search(p, q) for p in patterns)


def is_meta_sources_question(query: str) -> bool:
    """User asking which sources/docs were just retrieved (not file attachment)."""
    q = " ".join(query.lower().strip(" .,!?:;").split())
    if not q:
        return False
    # Attachment-only phrasing with explicit file/pdf/đính kèm → not this path
    if any(x in q for x in ("file đính kèm", "pdf đính kèm", "trong file", "file này", "pdf này")):
        return False
    patterns = (
        r"tài liệu (bạn |mình )?vừa",
        r"nguồn (bạn |mình )?vừa",
        r"vừa tìm (ra |được )?",
        r"bạn vừa tìm",
        r"tìm ra (là )?gì",
        r"nguồn (nào|gì|vừa dùng)",
        r"trích từ đâu",
        r"dựa trên (nguồn|tài liệu) nào",
        r"citation",
    )
    return any(re.search(p, q) for p in patterns)


def _resolve_followup_query(query: str, session_ctx: SessionContext) -> str | None:
    q = query.lower().strip()
    topic = session_ctx.active_topic or (
        session_ctx.last_user_queries[0] if session_ctx.last_user_queries else None
    )
    # Drop unusable topics (social / chitchat debris)
    if topic and (
        _is_social_or_meta_user_turn(topic)
        or topic.casefold().startswith(("chào ", "à,", "mình "))
        or "mới bắt đầu" in topic.casefold()
    ):
        topic = session_ctx.last_user_queries[0] if session_ctx.last_user_queries else None
        if topic and _is_social_or_meta_user_turn(topic):
            topic = next(
                (u for u in session_ctx.last_user_queries if not _is_social_or_meta_user_turn(u)),
                None,
            )
    entity = session_ctx.last_entities[0] if session_ctx.last_entities else topic

    if is_meta_recall_question(query):
        prev = next(
            (u for u in session_ctx.last_user_queries if not _is_social_or_meta_user_turn(u)),
            session_ctx.last_user_queries[0] if session_ctx.last_user_queries else None,
        )
        return prev or topic

    if is_meta_sources_question(query):
        if topic:
            return f"Nguồn / tài liệu liên quan đến: {topic}"
        return query.strip()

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

    # Promote short elliptical asks to follow_up when session has topic/answer.
    # Never promote a full standalone history question (entity+year / long factoid).
    from app.agents.common.no_hard_block import is_full_history_question, should_keep_original_query

    qlow = query.lower().strip()
    looks_like_followup = (not is_full_history_question(query)) and (
        bool(
            re.search(
                r"ý nghĩa của nó|nguyên nhân của nó|hệ quả|sau đó|còn |ông ấy|bà ấy|người đó|của nó|của sự kiện",
                qlow,
            )
        )
        or (
            len(qlow.split()) <= 8
            and bool(re.search(r"\b(nó|này|đó|vậy|tiếp|thêm)\b", qlow))
        )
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

    # Full history questions: always search with user wording (no template rewrite).
    if is_full_history_question(query) and data.get("intent_family") in {
        "history_query",
        "source_query",
        "follow_up",
    }:
        data["resolved_query"] = query.strip()
        if data.get("intent_family") == "follow_up" and _has_history_tokens(query):
            data["intent_family"] = "history_query"
            data["context_relation"] = "standalone"
            data["reason_code"] = data.get("reason_code") or "FULL_HISTORY_KEEP_ORIGINAL"

    should_resolve_followup = data.get("intent_family") == "follow_up" or (
        data.get("intent_family") not in {"answer_transform", "correction", "history_query"}
        and data.get("context_relation")
        in {"follow_up", "refers_previous_answer", "refers_previous_source"}
    )
    if should_resolve_followup and not is_full_history_question(query):
        resolved = _resolve_followup_query(query, session_ctx)
        if resolved and should_keep_original_query(query, resolved):
            resolved = query.strip()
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

    # Meta recall/sources misclassified as social/general → force contextual reuse
    has_mem = bool(
        session_ctx.has_previous_answer
        or session_ctx.last_user_queries
        or session_ctx.active_topic
        or session_ctx.last_citations
    )
    if has_mem and is_meta_recall_question(query):
        prev = next(
            (u for u in session_ctx.last_user_queries if not _is_social_or_meta_user_turn(u)),
            session_ctx.last_user_queries[0] if session_ctx.last_user_queries else None,
        )
        data.update(
            intent_family="follow_up",
            task_type="other",
            context_relation="refers_previous_answer",
            answer_policy="reuse_previous_evidence",
            resolved_query=prev or session_ctx.active_topic or data.get("resolved_query"),
            reason_code="META_RECALL_PREVIOUS_QUESTION",
            confidence=max(float(data.get("confidence") or 0.5), 0.95),
        )
    elif has_mem and is_meta_sources_question(query) and not session_ctx.has_attachment:
        topic = session_ctx.active_topic or ""
        data.update(
            intent_family="follow_up",
            task_type="citation_explanation",
            context_relation="refers_previous_source",
            answer_policy="reuse_previous_evidence",
            resolved_query=f"Nguồn / tài liệu liên quan đến: {topic}" if topic else query.strip(),
            reason_code="META_RECALL_PREVIOUS_SOURCES",
            confidence=max(float(data.get("confidence") or 0.5), 0.95),
        )

    return ChatClassification(**data)
