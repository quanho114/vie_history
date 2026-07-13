import pytest

from app.agents.conversation_gateway.handlers.reverify import handle_reverify
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext


@pytest.mark.asyncio
async def test_reverify_with_citations_does_not_call_retrieve() -> None:
    retrieve_calls = {"n": 0}

    async def retrieve(q):
        retrieve_calls["n"] += 1
        return []

    async def gen(prompt, system=None, **kwargs):
        return "Đã kiểm tra lại: mốc năm trong ý thứ hai cần sửa thành 1954. [S1]"

    ctx = SessionContext(
        has_previous_answer=True,
        has_previous_evidence=True,
        last_assistant_answer="1. ...\n2. Diễn ra năm 1968.\n3. ...",
        last_citations=[{"citation_key": "S1", "content": "Hiệp định Genève ký năm 1954..."}],
        last_evidence_refs=[{"citation_key": "S1", "content": "Hiệp định Genève ký năm 1954..."}],
        active_topic="Hiệp định Genève 1954",
    )
    c = ChatClassification(
        intent_family="correction",
        task_type="verify_again",
        context_relation="refers_previous_answer",
        resolved_query="Kiểm tra lại claim thứ hai",
        answer_policy="reuse_previous_evidence",
        confidence=0.98,
        reason_code="USER_DISPUTES_CLAIM",
        source="rule",
    )
    res = await handle_reverify(
        "ý thứ hai sai rồi, kiểm tra lại",
        c,
        ctx,
        llm_generate=gen,
        bounded_retrieve=retrieve,
    )
    assert retrieve_calls["n"] == 0
    assert "1954" in res.answer
    assert res.trace["gateway"]["workflow"] == "reverify_previous_answer"


@pytest.mark.asyncio
async def test_reverify_without_evidence_may_bounded_retrieve() -> None:
    retrieve_calls = {"n": 0}

    async def retrieve(q):
        retrieve_calls["n"] += 1
        return [{"content": "Genève 1954...", "citation_key": "S9"}]

    async def gen(prompt, system=None, **kwargs):
        return "Dựa trên nguồn bổ sung, mốc đúng là 1954."

    ctx = SessionContext(
        has_previous_answer=True,
        has_previous_evidence=False,
        last_assistant_answer="...",
        active_topic="Hiệp định Genève 1954",
    )
    c = ChatClassification(
        intent_family="correction",
        task_type="verify_again",
        context_relation="refers_previous_answer",
        resolved_query="Kiểm tra lại Hiệp định Genève 1954 claim disputed",
        answer_policy="reuse_previous_evidence",
        confidence=0.9,
        reason_code="USER_DISPUTES_CLAIM",
        source="rule",
    )
    res = await handle_reverify("sai rồi", c, ctx, llm_generate=gen, bounded_retrieve=retrieve)
    assert retrieve_calls["n"] == 1
    assert res is not None
