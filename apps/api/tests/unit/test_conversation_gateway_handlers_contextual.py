import pytest

from app.agents.conversation_gateway.handlers.contextual import handle_contextual
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext


@pytest.mark.asyncio
async def test_contextual_answers_from_previous_evidence() -> None:
    async def gen(prompt, system=None, **kwargs):
        return "Theo câu trả lời trước, nguồn S1 nêu..."

    ctx = SessionContext(
        has_previous_answer=True,
        has_previous_evidence=True,
        last_assistant_answer="Nội dung chính... [S1]",
        last_citations=[{"citation_key": "S1"}],
        last_evidence_refs=[{"citation_key": "S1", "content": "..."}],
    )
    c = ChatClassification(
        intent_family="follow_up",
        task_type="citation_explanation",
        context_relation="refers_previous_source",
        answer_policy="reuse_previous_evidence",
        confidence=0.9,
        reason_code="SOURCE_FOLLOWUP",
        source="rule",
    )
    res = await handle_contextual("nguồn của ý đầu là gì?", c, ctx, llm_generate=gen)
    assert res is not None
    assert res.trace["gateway"]["workflow"] == "contextual_answer"


@pytest.mark.asyncio
async def test_contextual_returns_none_when_evidence_missing() -> None:
    ctx = SessionContext(has_previous_answer=True, has_previous_evidence=False)
    c = ChatClassification(
        intent_family="follow_up",
        task_type="causal",
        context_relation="follow_up",
        resolved_query="Nguyên nhân Hiệp định Genève 1954?",
        answer_policy="reuse_previous_evidence",
        confidence=0.8,
        reason_code="X",
        source="llm",
    )
    res = await handle_contextual("còn nguyên nhân?", c, ctx, llm_generate=None)
    assert res is None
