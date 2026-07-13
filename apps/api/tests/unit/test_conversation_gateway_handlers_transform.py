import pytest

from app.agents.conversation_gateway.handlers.transform import handle_transform
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext


@pytest.mark.asyncio
async def test_transform_summarize_uses_previous_answer_only() -> None:
    calls: dict = {}

    async def gen(prompt, system=None, **kwargs):
        calls["prompt"] = prompt
        return "1. A\n2. B\n3. C"

    ctx = SessionContext(
        has_previous_answer=True,
        last_assistant_answer="Đây là câu trả lời dài về Hiệp định Genève 1954 với nhiều ý...",
        last_citations=[{"citation_key": "S1"}],
    )
    c = ChatClassification(
        intent_family="answer_transform",
        task_type="summarize",
        context_relation="refers_previous_answer",
        answer_policy="transform_previous_answer",
        confidence=0.99,
        reason_code="TRANSFORM_PREVIOUS_ANSWER",
        source="rule",
    )
    res = await handle_transform("viết ngắn lại còn 3 ý", c, ctx, llm_generate=gen)
    assert "Genève" in calls["prompt"] or "câu trả lời" in calls["prompt"].lower() or "Hiệp định" in calls["prompt"]
    assert res.citations == [] or res.citations == ctx.last_citations
    assert res.trace["gateway"]["workflow"] == "transform_previous_answer"
