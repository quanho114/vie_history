"""LLM JSON classifier for ambiguous conversation intents."""

from __future__ import annotations

from app.agents.conversation_gateway.schema import ChatClassification, SessionContext
from app.core.logging import get_logger

logger = get_logger("conversation_gateway.llm")

_SYSTEM = (
    "Bạn là Gateway phân loại hội thoại cho HistoriAI, hệ thống hỗ trợ tra cứu lịch sử Việt Nam. "
    "Chỉ trả JSON hợp lệ theo schema, không markdown."
)

_PROMPT_TEMPLATE = """Bạn phân loại tin nhắn người dùng cho HistoriAI.

NGUYÊN TẮC:
1. Không coi mọi tin nhắn là truy vấn lịch sử.
2. Chào hỏi, cảm ơn, xác nhận, phản hồi và hỏi khả năng hệ thống → direct_response, không retrieval.
3. Câu hỏi sự kiện/nhân vật/thời gian/nguyên nhân/hệ quả/so sánh lịch sử → grounded.
4. Follow-up ("còn nguyên nhân?", "ông ấy là ai?") phải tạo resolved_query đầy đủ từ hội thoại.
5. "viết ngắn hơn", "đổi thành bảng" → transform_previous_answer; không retrieval lại.
6. User nói sai → correction + re-verification.
7. Tiền đề sai → correct_false_premise.
8. Không resolve được → ask_clarification.
9. Không bịa entity/sự kiện.
10. Chỉ JSON.

Session context:
- has_previous_answer: {has_previous_answer}
- has_previous_evidence: {has_previous_evidence}
- active_topic: {active_topic}
- last_entities: {last_entities}
- last_assistant_summary: {last_assistant_summary}
- last_user_queries: {last_user_queries}

User message: {query}

Trả JSON:
{{
  "intent_family": "social|system_help|history_query|source_query|follow_up|answer_transform|correction|feedback|out_of_scope|unsafe|unclear",
  "task_type": "greeting|chitchat|thanks|acknowledgement|stop|capability|usage_help|factoid|definition|timeline|causal|consequence|comparison|synthesis|multi_hop|source_lookup|citation_explanation|summarize|expand|simplify|reformat|verify_again|correct_false_premise|other",
  "context_relation": "standalone|follow_up|refers_previous_answer|refers_previous_source|refers_attachment|topic_switch",
  "resolved_query": string|null,
  "referenced_entities": [string],
  "answer_policy": "direct_response|fast_grounded|adaptive_research|reuse_previous_evidence|transform_previous_answer|ask_clarification|safe_refusal|abstain",
  "confidence": 0.0-1.0,
  "reason_code": "STRING_CODE"
}}
"""


async def classify_with_llm(
    query: str,
    session_ctx: SessionContext | None = None,
) -> ChatClassification:
    ctx = session_ctx or SessionContext()
    from app.services.llm.client import MockLLMClient, get_llm_client
    from app.services.llm.json_parser import parse_llm_json

    llm = get_llm_client()
    if isinstance(llm, MockLLMClient):
        # Conservative mock: treat as unclear unless obvious history words already handled by rules
        return ChatClassification(
            intent_family="unclear",
            task_type="other",
            context_relation="standalone",
            answer_policy="ask_clarification",
            confidence=0.4,
            reason_code="MOCK_LLM_UNCLEAR",
            source="llm",
        )

    prompt = _PROMPT_TEMPLATE.format(
        has_previous_answer=ctx.has_previous_answer,
        has_previous_evidence=ctx.has_previous_evidence,
        active_topic=ctx.active_topic or "",
        last_entities=ctx.last_entities,
        last_assistant_summary=ctx.last_assistant_summary or "",
        last_user_queries=ctx.last_user_queries,
        query=query,
    )
    raw = await llm.generate(prompt, system=_SYSTEM, max_tokens=400)
    parsed = parse_llm_json(raw)
    if not isinstance(parsed, dict):
        raise ValueError("LLM classifier did not return a JSON object")

    return ChatClassification(
        intent_family=parsed.get("intent_family", "unclear"),
        task_type=parsed.get("task_type", "other"),
        context_relation=parsed.get("context_relation", "standalone"),
        resolved_query=parsed.get("resolved_query"),
        referenced_entities=list(parsed.get("referenced_entities") or []),
        answer_policy=parsed.get("answer_policy", "ask_clarification"),
        confidence=float(parsed.get("confidence", 0.5)),
        reason_code=str(parsed.get("reason_code") or "LLM_CLASSIFIED"),
        source="llm",
    )
