from app.agents.conversation_gateway.context_resolver import resolve_classification
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext


def test_resolve_causal_followup_fills_topic() -> None:
    ctx = SessionContext(
        last_user_queries=["Hiệp định Genève có nội dung gì?"],
        last_assistant_answer="Hiệp định Genève 1954 quy định ...",
        last_assistant_summary="Nội dung Hiệp định Genève 1954",
        active_topic="Hiệp định Genève 1954",
        last_entities=["Hiệp định Genève", "1954"],
        has_previous_answer=True,
    )
    raw = ChatClassification(
        intent_family="follow_up",
        task_type="causal",
        context_relation="follow_up",
        resolved_query="Nguyên nhân của sự kiện đang được thảo luận trong lượt trước là gì?",
        answer_policy="adaptive_research",
        confidence=0.88,
        reason_code="CONTEXTUAL_CAUSAL_FOLLOWUP",
        source="llm",
    )
    out = resolve_classification("Còn nguyên nhân?", raw, ctx)
    assert out.resolved_query is not None
    low = out.resolved_query.lower()
    assert "genève" in low or "geneve" in low or "1954" in out.resolved_query


def test_transform_without_previous_becomes_clarification() -> None:
    ctx = SessionContext(has_previous_answer=False)
    raw = ChatClassification(
        intent_family="answer_transform",
        task_type="summarize",
        context_relation="refers_previous_answer",
        answer_policy="transform_previous_answer",
        confidence=0.99,
        reason_code="TRANSFORM_PREVIOUS_ANSWER",
        source="rule",
    )
    out = resolve_classification("viết ngắn lại", raw, ctx)
    assert out.intent_family == "unclear"
    assert out.answer_policy == "ask_clarification"


def test_correction_without_previous_becomes_clarification() -> None:
    ctx = SessionContext(has_previous_answer=False)
    raw = ChatClassification(
        intent_family="correction",
        task_type="verify_again",
        context_relation="refers_previous_answer",
        answer_policy="reuse_previous_evidence",
        confidence=0.98,
        reason_code="USER_DISPUTES_CLAIM",
        source="rule",
    )
    out = resolve_classification("sai rồi kiểm tra lại", raw, ctx)
    assert out.answer_policy == "ask_clarification"


def test_retry_phrase_resolves_to_previous_user_query() -> None:
    ctx = SessionContext(
        last_user_queries=["Chiến thắng Điện Biên Phủ năm nào?"],
        has_previous_answer=True,
        active_topic="Điện Biên Phủ",
    )
    raw = ChatClassification(
        intent_family="follow_up",
        task_type="other",
        context_relation="follow_up",
        answer_policy="adaptive_research",
        confidence=0.7,
        reason_code="RETRY",
        source="rule",
    )
    out = resolve_classification("làm lại", raw, ctx)
    assert out.resolved_query == "Chiến thắng Điện Biên Phủ năm nào?"
