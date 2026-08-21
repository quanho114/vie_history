"""Correction re-verification against previous evidence (bounded retrieve optional)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.agents.conversation_gateway.handlers.direct import handle_direct
from app.agents.conversation_gateway.handlers.result import GatewayHandlerResult
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext

LLMGenerate = Callable[..., Awaitable[str]]
BoundedRetrieve = Callable[[str], Awaitable[list[dict[str, Any]]]]


async def handle_reverify(
    query: str,
    classification: ChatClassification,
    session_ctx: SessionContext,
    *,
    llm_generate: LLMGenerate | None = None,
    bounded_retrieve: BoundedRetrieve | None = None,
) -> GatewayHandlerResult:
    if not session_ctx.has_previous_answer:
        return await handle_direct(
            query,
            classification.model_copy(
                update={
                    "intent_family": "unclear",
                    "answer_policy": "ask_clarification",
                    "reason_code": "CORRECTION_NO_PREVIOUS_ANSWER",
                }
            ),
            "ask_clarification",
        )

    evidence = list(session_ctx.last_evidence_refs or session_ctx.last_citations or [])
    retrieved: list[dict[str, Any]] = []
    if not evidence and bounded_retrieve is not None:
        q = classification.resolved_query or session_ctx.active_topic or query
        retrieved = await bounded_retrieve(q)
        evidence = retrieved

    evidence_text = "\n".join(
        f"- [{e.get('citation_key') or i}] {(e.get('content') or e.get('text') or str(e))[:500]}"
        for i, e in enumerate(evidence[:8], start=1)
    ) or "(Không còn evidence trong session.)"

    if llm_generate is None:
        if evidence:
            answer = (
                "Đã nhận yêu cầu kiểm tra lại. Dựa trên evidence phiên trước, "
                "mình sẽ ưu tiên sửa claim sai hoặc thừa nhận nếu chưa đủ bằng chứng."
            )
        else:
            answer = (
                "Mình chưa còn đủ nguồn từ lượt trước để kiểm chứng lại claim đó. "
                "Bạn có thể nêu lại mốc/sự kiện cần kiểm tra không?"
            )
        llm_called = False
    else:
        prompt = (
            f"Người dùng phản hồi: {query}\n"
            f"Resolved: {classification.resolved_query}\n"
            f"Câu trả lời trước:\n{session_ctx.last_assistant_answer}\n\n"
            f"Evidence:\n{evidence_text}\n\n"
            "Nhiệm vụ: kiểm tra claim bị phản hồi. Nếu sai theo evidence thì sửa; "
            "nếu thiếu bằng chứng thì thừa nhận rõ. Không phòng thủ kiểu "
            "'Theo thông tin tôi có…'. Tiếng Việt ngắn gọn."
        )
        system = "Bạn là HistoriAI verifier. Ưu tiên trung thực với nguồn."
        answer = (await llm_generate(prompt, system=system)).strip()
        llm_called = True

    citations = list(session_ctx.last_citations or [])
    if retrieved:
        citations = citations + [r for r in retrieved if isinstance(r, dict)]

    return GatewayHandlerResult(
        answer=answer,
        citations=citations,
        mode="gateway",
        intent="verify_again",
        trace={
            "workflow": "gateway_reverify_previous_answer",
            "gateway": {
                "classification": classification.model_dump(),
                "workflow": "reverify_previous_answer",
                "raw_query": query,
                "effective_query": classification.resolved_query or query,
                "bounded_retrieve_used": bool(retrieved),
            },
            "cache_hit": False,
            "synthesis": {"llm_called": llm_called, "used_llm": llm_called},
            "agent_trace": [
                {
                    "agent": "Intent Gateway",
                    "action": "Re-verify disputed claim against previous evidence.",
                    "status": "success",
                }
            ],
        },
    )
