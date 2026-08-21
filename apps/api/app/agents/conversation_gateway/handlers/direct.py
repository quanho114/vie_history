"""Direct / scope / refusal / clarification gateway handlers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.agents.conversation_gateway.handlers.result import GatewayHandlerResult
from app.agents.conversation_gateway.schema import ChatClassification, WorkflowId

GenerateDirect = Callable[..., Awaitable[str]]

_CLARIFY = (
    "Mình chưa nắm rõ bạn đang hỏi điều gì. "
    "Bạn có thể nêu cụ thể sự kiện, nhân vật hoặc mốc thời gian lịch sử Việt Nam không? "
    "Ví dụ: \"Hiệp định Genève 1954 có nội dung gì?\""
)

_REFUSAL = (
    "Mình không thể hỗ trợ yêu cầu này vì nó nằm ngoài chính sách an toàn của HistoriAI. "
    "Nếu bạn muốn tìm hiểu lịch sử Việt Nam có nguồn, mình sẵn sàng giúp."
)

_SCOPE = (
    "Câu hỏi này nằm ngoài phạm vi HistoriAI (ưu tiên lịch sử Việt Nam, đặc biệt 1945–1975). "
    "Bạn có thể hỏi về sự kiện, nhân vật, nguyên nhân hoặc so sánh trong giai đoạn này — "
    "ví dụ Điện Biên Phủ, Hiệp định Genève, Tết Mậu Thân."
)

_STOP = "Được rồi, mình dừng tại đây. Khi nào cần tra cứu lịch sử, cứ nhắn mình nhé."
_THANKS = "Không có gì! Nếu bạn còn thắc mắc lịch sử Việt Nam, mình sẵn sàng hỗ trợ."
_ACK = "Ok. Bạn muốn tiếp tục phần nào, hoặc hỏi sự kiện khác?"

# Warm social defaults when LLM is unavailable
_GREETING = (
    "Chào bạn! Mình là HistoriAI — cùng tìm hiểu lịch sử Việt Nam 1945–1975 "
    "với tư liệu có nguồn. Bạn muốn hỏi sự kiện, nhân vật hay hiệp định nào?"
)
_CHITCHAT = (
    "Mình đang lắng nghe đây. Bạn cứ hỏi thẳng sự kiện / nhân vật quan tâm, "
    "hoặc bảo mình nhắc lại câu vừa rồi / liệt kê nguồn nhé."
)


def _gateway_trace(
    query: str,
    classification: ChatClassification,
    workflow: WorkflowId,
    *,
    llm_called: bool,
    action: str,
) -> dict[str, Any]:
    return {
        "workflow": f"gateway_{workflow}",
        "gateway": {
            "classification": classification.model_dump(),
            "workflow": workflow,
            "raw_query": query,
            "effective_query": classification.resolved_query or query,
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
    }


def _map_direct_intent(classification: ChatClassification, workflow: WorkflowId) -> str:
    if workflow == "scope_response" or classification.intent_family == "out_of_scope":
        return "general"
    if classification.task_type in {"capability", "usage_help"}:
        return "capability"
    if classification.task_type == "chitchat":
        return "general"
    return "greeting"


async def handle_direct(
    query: str,
    classification: ChatClassification,
    workflow: WorkflowId,
    *,
    generate_direct_llm: GenerateDirect | None = None,
) -> GatewayHandlerResult:
    if workflow == "safe_refusal" or classification.intent_family == "unsafe":
        return GatewayHandlerResult(
            answer=_REFUSAL,
            citations=[],
            mode="gateway",
            intent="unsafe",
            trace=_gateway_trace(
                query,
                classification,
                "safe_refusal",
                llm_called=False,
                action="Safe refusal (unsafe intent).",
            ),
        )

    if workflow == "ask_clarification" or classification.intent_family == "unclear":
        return GatewayHandlerResult(
            answer=_CLARIFY,
            citations=[],
            mode="gateway",
            intent="unclear",
            trace=_gateway_trace(
                query,
                classification,
                "ask_clarification",
                llm_called=False,
                action="Ask clarification for unclear message.",
            ),
        )

    # Lightweight static for stop/thanks/ack when no generator needed
    if classification.task_type == "stop" and generate_direct_llm is None:
        answer = _STOP
        llm_called = False
    elif classification.task_type == "thanks" and generate_direct_llm is None:
        answer = _THANKS
        llm_called = False
    elif classification.task_type == "acknowledgement" and generate_direct_llm is None:
        answer = _ACK
        llm_called = False
    elif workflow == "scope_response" and generate_direct_llm is None:
        answer = _SCOPE
        llm_called = False
    elif generate_direct_llm is not None:
        intent_key = _map_direct_intent(classification, workflow)
        answer = await generate_direct_llm(query, intent_key)
        llm_called = True
    else:
        # Fallback static by workflow
        if workflow == "scope_response":
            answer = _SCOPE
        elif classification.task_type == "capability":
            answer = (
                "Mình là HistoriAI — hỗ trợ tra cứu lịch sử Việt Nam có nguồn, "
                "giải thích nhân quả, so sánh và niên biểu. Bạn muốn bắt đầu với sự kiện nào?"
            )
        elif classification.task_type == "chitchat":
            answer = _CHITCHAT
        elif classification.task_type == "greeting":
            answer = _GREETING
        else:
            answer = _GREETING
        llm_called = False

    return GatewayHandlerResult(
        answer=answer,
        citations=[],
        mode="direct_llm" if llm_called else "gateway",
        intent=classification.task_type,
        trace=_gateway_trace(
            query,
            classification,
            workflow,
            llm_called=llm_called,
            action=f"Direct response for {classification.intent_family}/{classification.task_type}.",
        ),
    )
