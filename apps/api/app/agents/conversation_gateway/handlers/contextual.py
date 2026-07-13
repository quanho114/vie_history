"""Answer from previous evidence when policy is reuse_previous_evidence."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from app.agents.conversation_gateway.handlers.result import GatewayHandlerResult
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext

LLMGenerate = Callable[..., Awaitable[str]]


async def handle_contextual(
    query: str,
    classification: ChatClassification,
    session_ctx: SessionContext,
    *,
    llm_generate: LLMGenerate | None = None,
) -> GatewayHandlerResult | None:
    """Return result, or None to escalate to history_pipeline."""
    if not session_ctx.has_previous_answer:
        return None
    if not session_ctx.has_previous_evidence and classification.task_type not in {
        "citation_explanation",
        "summarize",
    }:
        # citation questions can still use previous answer text
        if not session_ctx.last_citations and not session_ctx.last_assistant_answer:
            return None

    if not session_ctx.has_previous_evidence and classification.answer_policy == "reuse_previous_evidence":
        # Plan test: missing evidence → escalate
        if not session_ctx.last_citations:
            return None

    previous = session_ctx.last_assistant_answer or ""
    cites = session_ctx.last_citations or []
    evidence = session_ctx.last_evidence_refs or cites

    if llm_generate is None:
        answer = (
            "Dựa trên câu trả lời và nguồn lượt trước: "
            + previous[:1200]
        )
        llm_called = False
    else:
        ev_text = "\n".join(
            f"- [{e.get('citation_key') or i}] {(e.get('content') or '')[:400]}"
            for i, e in enumerate(evidence[:6], start=1)
        )
        prompt = (
            f"Câu hỏi follow-up: {query}\n"
            f"Resolved: {classification.resolved_query}\n"
            f"Câu trả lời trước:\n{previous}\n\n"
            f"Evidence/citations:\n{ev_text}\n\n"
            "Trả lời dựa trên evidence/câu trả lời trước. Không bịa nguồn mới."
        )
        answer = (
            await llm_generate(
                prompt,
                system="Bạn là HistoriAI. Tái sử dụng evidence phiên trước.",
            )
        ).strip()
        llm_called = True

    return GatewayHandlerResult(
        answer=answer,
        citations=list(cites),
        mode="gateway",
        intent=classification.task_type,
        trace={
            "workflow": "gateway_contextual_answer",
            "gateway": {
                "classification": classification.model_dump(),
                "workflow": "contextual_answer",
                "raw_query": query,
                "effective_query": classification.resolved_query or query,
            },
            "cache_hit": False,
            "synthesis": {"llm_called": llm_called, "used_llm": llm_called},
            "agent_trace": [
                {
                    "agent": "Intent Gateway",
                    "action": "Contextual answer reusing previous evidence.",
                    "status": "success",
                }
            ],
        },
    )
