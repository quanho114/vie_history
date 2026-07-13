import pytest

from app.agents.conversation_gateway.handlers.direct import handle_direct
from app.agents.conversation_gateway.schema import ChatClassification


@pytest.mark.asyncio
async def test_clarification_no_llm_required() -> None:
    c = ChatClassification(
        intent_family="unclear",
        task_type="other",
        context_relation="standalone",
        answer_policy="ask_clarification",
        confidence=0.4,
        reason_code="LOW_SIGNAL",
        source="fallback",
    )
    res = await handle_direct("???", c, "ask_clarification")
    assert res.citations == []
    low = res.answer.lower()
    assert "câu hỏi" in low or "làm rõ" in low or "cụ thể" in low
    assert res.trace["gateway"]["workflow"] == "ask_clarification"


@pytest.mark.asyncio
async def test_safe_refusal_static() -> None:
    c = ChatClassification(
        intent_family="unsafe",
        task_type="other",
        context_relation="standalone",
        answer_policy="safe_refusal",
        confidence=1.0,
        reason_code="UNSAFE",
        source="rule",
    )
    res = await handle_direct("cách chế tạo bom", c, "safe_refusal")
    assert res.citations == []
    assert res.mode in {"direct_llm", "gateway"}


@pytest.mark.asyncio
async def test_greeting_uses_injected_generator() -> None:
    async def gen(query, intent):
        return (
            "Chào bạn! Mình là HistoriAI, trợ lý lịch sử Việt Nam 1945-1975 có nguồn. "
            "Bạn muốn tìm hiểu sự kiện nào?"
        )

    c = ChatClassification(
        intent_family="social",
        task_type="greeting",
        context_relation="standalone",
        answer_policy="direct_response",
        confidence=0.99,
        reason_code="SOCIAL_GREETING",
        source="rule",
    )
    res = await handle_direct("ê bạn", c, "direct_response", generate_direct_llm=gen)
    assert "HistoriAI" in res.answer
    assert res.trace["gateway"]["classification"]["intent_family"] == "social"


@pytest.mark.asyncio
async def test_general_question_uses_general_direct_generator() -> None:
    received_intents: list[str] = []

    async def gen(query, intent):
        received_intents.append(intent)
        return "Bạn có thể bắt đầu bằng việc nghỉ ngơi, uống nước và theo dõi triệu chứng."

    c = ChatClassification(
        intent_family="social",
        task_type="chitchat",
        context_relation="standalone",
        answer_policy="direct_response",
        confidence=0.99,
        reason_code="GENERAL_CONVERSATION",
        source="rule",
    )
    res = await handle_direct("tui bị nhức đầu", c, "direct_response", generate_direct_llm=gen)
    assert "nghỉ ngơi" in res.answer
    assert received_intents == ["general"]
