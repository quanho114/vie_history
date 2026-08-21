"""Answer from previous evidence when policy is reuse_previous_evidence.

All user-facing wording is produced by the LLM when available; session memory
only supplies facts (prior question, topic, answer, citations). Templates are
fallback if the provider is unavailable.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from app.agents.conversation_gateway.handlers.result import GatewayHandlerResult
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext

LLMGenerate = Callable[..., Awaitable[str]]

_SYSTEM = (
    "Bạn là HistoriAI — trợ lý lịch sử Việt Nam thân thiện, trung thực, tự nhiên. "
    "Chỉ dùng bối cảnh phiên được cung cấp; không bịa nguồn hay sự kiện mới. "
    "Giọng ấm, gần gũi, không sáo rỗng, không máy móc."
)


def _format_sources(session_ctx: SessionContext) -> str:
    cites = session_ctx.last_citations or []
    lines: list[str] = []
    seen: set[str] = set()
    for i, c in enumerate(cites, start=1):
        if not isinstance(c, dict):
            continue
        title = str(c.get("document_title") or c.get("title") or "").strip()
        url = str(c.get("source_url") or c.get("url") or "").strip()
        key = title.casefold() or url or str(i)
        if key in seen:
            continue
        seen.add(key)
        label = title or f"Nguồn {i}"
        if url:
            lines.append(f"{len(lines) + 1}. {label} — {url}")
        else:
            lines.append(f"{len(lines) + 1}. {label}")
    if not lines and session_ctx.last_evidence_refs:
        for i, e in enumerate(session_ctx.last_evidence_refs[:6], start=1):
            if not isinstance(e, dict):
                continue
            title = str(e.get("document_title") or e.get("citation_key") or f"Đoạn {i}").strip()
            snippet = str(e.get("content") or "")[:120].replace("\n", " ").strip()
            if snippet:
                lines.append(f"{i}. {title} — «{snippet}…»")
            else:
                lines.append(f"{i}. {title}")
    return "\n".join(lines) if lines else "(chưa có danh sách nguồn trong phiên)"


def _prev_research_question(session_ctx: SessionContext) -> str:
    for q in session_ctx.last_user_queries or []:
        if q and len(q.strip()) >= 4:
            return q.strip()
    return (session_ctx.active_topic or "").strip()


def _fallback_meta_recall(session_ctx: SessionContext) -> str:
    prev = _prev_research_question(session_ctx)
    topic = (session_ctx.active_topic or "").strip()
    if not prev and not topic:
        return (
            "Mình chưa ghi nhận câu hỏi lịch sử nào trong phiên này. "
            "Bạn hỏi lại sự kiện hoặc nhân vật bạn quan tâm nhé."
        )
    focus = prev or topic
    return (
        f"Bạn vừa hỏi về: {focus}. "
        "Mình có thể tóm tắt lại, đào sâu thêm, hoặc liệt kê nguồn nếu bạn muốn."
    )


def _fallback_meta_sources(session_ctx: SessionContext) -> str:
    sources = _format_sources(session_ctx)
    topic = (session_ctx.active_topic or "").strip()
    if sources and "chưa có" not in sources:
        head = f"Các nguồn liên quan đến {topic}: " if topic else "Các nguồn vừa dùng: "
        return head + sources.replace("\n", "; ")
    if topic:
        return (
            f"Chủ đề đang bàn là {topic}, nhưng phiên chưa lưu danh sách nguồn chi tiết. "
            "Bạn hỏi lại chủ đề đó để mình lấy nguồn rõ hơn nhé."
        )
    return "Phiên này chưa có nguồn. Hãy hỏi một sự kiện lịch sử để mình tìm tư liệu."


def _session_memory_block(session_ctx: SessionContext) -> str:
    prev_q = _prev_research_question(session_ctx)
    topic = (session_ctx.active_topic or "").strip()
    previous = (session_ctx.last_assistant_answer or session_ctx.last_assistant_summary or "").strip()
    if len(previous) > 1800:
        previous = previous[:1800].rstrip() + "…"
    sources = _format_sources(session_ctx)
    return (
        f"- Câu hỏi nghiên cứu gần nhất của user: {prev_q or '(trống)'}\n"
        f"- Chủ đề phiên: {topic or '(trống)'}\n"
        f"- Câu trả lời trước của bạn:\n{previous or '(trống)'}\n"
        f"- Nguồn / citations đã dùng:\n{sources}\n"
    )


async def _llm_or_fallback(
    llm_generate: LLMGenerate | None,
    *,
    prompt: str,
    fallback: str,
) -> tuple[str, bool]:
    if llm_generate is None:
        return fallback, False
    try:
        text = (await llm_generate(prompt, system=_SYSTEM) or "").strip()
        if len(text) >= 20:
            return text, True
    except Exception:
        pass
    return fallback, False


def _result(
    *,
    answer: str,
    citations: list,
    intent: str,
    query: str,
    classification: ChatClassification,
    llm_called: bool,
    meta: str,
    action: str,
) -> GatewayHandlerResult:
    return GatewayHandlerResult(
        answer=answer,
        citations=list(citations or []),
        mode="gateway",
        intent=intent,
        trace={
            "workflow": "gateway_contextual_answer",
            "gateway": {
                "classification": classification.model_dump(),
                "workflow": "contextual_answer",
                "raw_query": query,
                "effective_query": classification.resolved_query or query,
                "meta": meta,
            },
            "cache_hit": False,
            "synthesis": {"llm_called": llm_called, "used_llm": llm_called},
            "agent_trace": [
                {
                    "agent": "Intent Gateway",
                    "action": action,
                    "status": "success",
                }
            ],
        },
    )


def _is_meta_recall(query: str, classification: ChatClassification) -> bool:
    reason = str(classification.reason_code or "")
    if reason == "META_RECALL_PREVIOUS_QUESTION":
        return True
    return (
        classification.task_type == "other"
        and classification.answer_policy == "reuse_previous_evidence"
        and any(k in query.lower() for k in ("hỏi", "nãy", "vừa rồi", "câu hỏi"))
    )


def _is_meta_sources(classification: ChatClassification) -> bool:
    reason = str(classification.reason_code or "")
    return reason == "META_RECALL_PREVIOUS_SOURCES" or classification.task_type == "citation_explanation"


async def handle_contextual(
    query: str,
    classification: ChatClassification,
    session_ctx: SessionContext,
    *,
    llm_generate: LLMGenerate | None = None,
) -> GatewayHandlerResult | None:
    """Return result, or None to escalate to history_pipeline."""

    # ── Meta: what did I ask? (LLM wording + session facts) ────────────────
    if _is_meta_recall(query, classification):
        if not session_ctx.has_previous_answer and not session_ctx.last_user_queries:
            return None
        memory = _session_memory_block(session_ctx)
        prompt = (
            f"Người dùng vừa nhắn (meta về hội thoại): «{query}»\n\n"
            f"Bối cảnh phiên đã có sẵn (không được bịa thêm):\n{memory}\n"
            "Nhiệm vụ: trả lời tự nhiên bằng tiếng Việt — nhắc lại câu họ vừa hỏi, "
            "có thể tóm tắt rất ngắn những gì bạn đã trả lời, và mời họ bước tiếp "
            "(tóm tắt lại / đào sâu / liệt kê nguồn). "
            "Không nói «mới bắt đầu trò chuyện» nếu đã có câu hỏi/nguồn ở trên. "
            "Không retrieve, không bịa nguồn."
        )
        answer, llm_called = await _llm_or_fallback(
            llm_generate,
            prompt=prompt,
            fallback=_fallback_meta_recall(session_ctx),
        )
        return _result(
            answer=answer,
            citations=session_ctx.last_citations or [],
            intent="meta_recall",
            query=query,
            classification=classification,
            llm_called=llm_called,
            meta="recall_previous_question",
            action="LLM meta-recall of previous user question (session memory).",
        )

    # ── Meta: which sources? (LLM wording + session citations) ─────────────
    if _is_meta_sources(classification):
        memory = _session_memory_block(session_ctx)
        prompt = (
            f"Người dùng vừa nhắn (hỏi nguồn/tài liệu vừa dùng): «{query}»\n\n"
            f"Bối cảnh phiên đã có sẵn (không được bịa thêm):\n{memory}\n"
            "Nhiệm vụ: trả lời tự nhiên bằng tiếng Việt — nêu rõ các nguồn/tài liệu "
            "đã dùng trong lượt research trước (theo danh sách trên). "
            "Nếu danh sách trống, nói thật và gợi ý họ hỏi lại chủ đề để lấy nguồn. "
            "Không bịa URL hay tên tài liệu không có trong list. Không retrieve lại."
        )
        answer, llm_called = await _llm_or_fallback(
            llm_generate,
            prompt=prompt,
            fallback=_fallback_meta_sources(session_ctx),
        )
        return _result(
            answer=answer,
            citations=session_ctx.last_citations or [],
            intent="meta_sources",
            query=query,
            classification=classification,
            llm_called=llm_called,
            meta="recall_previous_sources",
            action="LLM meta-recall of previous citations/sources (session memory).",
        )

    if not session_ctx.has_previous_answer:
        return None
    if not session_ctx.has_previous_evidence and classification.task_type not in {
        "citation_explanation",
        "summarize",
    }:
        if not session_ctx.last_citations and not session_ctx.last_assistant_answer:
            return None

    if not session_ctx.has_previous_evidence and classification.answer_policy == "reuse_previous_evidence":
        if not session_ctx.last_citations:
            return None

    previous = session_ctx.last_assistant_answer or ""
    cites = session_ctx.last_citations or []
    evidence = session_ctx.last_evidence_refs or cites

    if llm_generate is None:
        answer = "Dựa trên câu trả lời và nguồn lượt trước: " + previous[:1200]
        llm_called = False
    else:
        ev_text = "\n".join(
            f"- [{e.get('citation_key') or i}] {(e.get('content') or '')[:400]}"
            for i, e in enumerate(evidence[:6], start=1)
        )
        topic = session_ctx.active_topic or ""
        prompt = (
            f"Câu hỏi follow-up của người dùng: {query}\n"
            f"Resolved: {classification.resolved_query}\n"
            f"Chủ đề phiên: {topic}\n"
            f"Câu trả lời trước:\n{previous}\n\n"
            f"Evidence/citations:\n{ev_text}\n\n"
            "Trả lời thân thiện, rõ ràng bằng tiếng Việt, bám sát evidence/câu trả lời trước. "
            "Không bịa nguồn mới. Nếu thiếu dữ liệu, nói thẳng và gợi ý câu hỏi cụ thể hơn."
        )
        answer, llm_called = await _llm_or_fallback(
            llm_generate,
            prompt=prompt,
            fallback="Dựa trên câu trả lời và nguồn lượt trước: " + previous[:1200],
        )

    return _result(
        answer=answer,
        citations=cites,
        intent=classification.task_type,
        query=query,
        classification=classification,
        llm_called=llm_called,
        meta="reuse_previous_evidence",
        action="LLM contextual answer reusing previous evidence.",
    )
