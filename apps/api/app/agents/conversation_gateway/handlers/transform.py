"""Transform previous answer without retrieval."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.agents.conversation_gateway.handlers.direct import handle_direct
from app.agents.conversation_gateway.handlers.result import GatewayHandlerResult
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext

LLMGenerate = Callable[..., Awaitable[str]]


async def handle_transform(
    query: str,
    classification: ChatClassification,
    session_ctx: SessionContext,
    *,
    llm_generate: LLMGenerate | None = None,
) -> GatewayHandlerResult:
    if not session_ctx.has_previous_answer or not session_ctx.last_assistant_answer:
        return await handle_direct(
            query,
            classification.model_copy(
                update={
                    "intent_family": "unclear",
                    "answer_policy": "ask_clarification",
                    "reason_code": "TRANSFORM_NO_PREVIOUS_ANSWER",
                }
            ),
            "ask_clarification",
        )

    previous = session_ctx.last_assistant_answer
    task = classification.task_type
    instruction = {
        "summarize": "Tóm tắt câu trả lời trước thành tối đa 3 ý chính, giữ tiếng Việt rõ ràng.",
        "expand": "Mở rộng phần người dùng yêu cầu dựa trên câu trả lời trước; không bịa thêm sự kiện.",
        "simplify": "Viết lại dễ hiểu hơn (như cho học sinh) nhưng không thêm claim mới.",
        "reformat": "Đổi định dạng theo yêu cầu người dùng (bảng/timeline/gạch đầu dòng), giữ nội dung.",
    }.get(task, "Biến đổi câu trả lời trước theo yêu cầu người dùng; không thêm sự kiện mới.")

    if llm_generate is None:
        answer = f"{instruction}\n\n(Nội dung gốc đã sẵn; vui lòng cấu hình LLM để biến đổi.)"
        llm_called = False
    else:
        prompt = (
            f"Yêu cầu người dùng: {query}\n"
            f"Nhiệm vụ: {instruction}\n\n"
            f"Câu trả lời trước:\n{previous}\n"
        )
        system = (
            "Bạn là HistoriAI. Chỉ biến đổi câu trả lời đã cho. "
            "Không tra cứu thêm, không bịa sự kiện. Tiếng Việt súc tích."
        )
        answer = (await llm_generate(prompt, system=system)).strip()
        llm_called = True

    citations = list(session_ctx.last_citations or [])
    return GatewayHandlerResult(
        answer=answer,
        citations=citations,
        mode="gateway",
        intent=task,
        trace={
            "workflow": "gateway_transform_previous_answer",
            "gateway": {
                "classification": classification.model_dump(),
                "workflow": "transform_previous_answer",
                "raw_query": query,
                "effective_query": classification.resolved_query,
            },
            "cache_hit": False,
            "synthesis": {"llm_called": llm_called, "used_llm": llm_called},
            "agent_trace": [
                {
                    "agent": "Intent Gateway",
                    "action": "Transform previous answer without retrieval.",
                    "status": "success",
                }
            ],
        },
    )
