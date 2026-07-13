import pytest

from app.agents.conversation_gateway.classify import classify_chat
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext


@pytest.mark.asyncio
async def test_rules_short_circuit_skips_llm(monkeypatch) -> None:
    called = {"n": 0}

    async def boom(*a, **k):
        called["n"] += 1
        raise AssertionError("LLM should not be called")

    monkeypatch.setattr(
        "app.agents.conversation_gateway.llm_classifier.classify_with_llm",
        boom,
    )
    res = await classify_chat("ê bạn")
    assert res.intent_family == "social"
    assert res.source == "rule"
    assert called["n"] == 0


@pytest.mark.asyncio
async def test_llm_used_when_rules_miss(monkeypatch) -> None:
    async def fake_llm(query, session_ctx=None):
        return ChatClassification(
            intent_family="follow_up",
            task_type="causal",
            context_relation="follow_up",
            resolved_query="placeholder",
            answer_policy="adaptive_research",
            confidence=0.9,
            reason_code="LLM_FOLLOWUP",
            source="llm",
        )

    monkeypatch.setattr(
        "app.agents.conversation_gateway.llm_classifier.classify_with_llm",
        fake_llm,
    )
    ctx = SessionContext(
        active_topic="Hiệp định Genève 1954",
        last_entities=["Hiệp định Genève"],
        has_previous_answer=True,
        last_user_queries=["Hiệp định Genève có nội dung gì?"],
        last_assistant_answer="...",
    )
    res = await classify_chat("còn sau đó thì sao?", session_ctx=ctx)
    assert res.source in {"llm", "rule"}
    assert res.intent_family in {"follow_up", "history_query"}


@pytest.mark.asyncio
async def test_llm_failure_does_not_default_to_blind_history(monkeypatch) -> None:
    async def fail(*a, **k):
        raise RuntimeError("llm down")

    monkeypatch.setattr(
        "app.agents.conversation_gateway.classify.classify_with_llm",
        fail,
    )
    monkeypatch.setattr(
        "app.agents.conversation_gateway.classify.classify_rules",
        lambda q, session_ctx=None: None,
    )
    res = await classify_chat("asdf qwer")
    assert res.intent_family in {"unclear", "social", "out_of_scope"}
    assert res.answer_policy in {"ask_clarification", "direct_response"}
    assert res.source == "fallback"


@pytest.mark.asyncio
async def test_short_general_question_still_gets_direct_response_when_llm_fails(monkeypatch) -> None:
    async def fail(*a, **k):
        raise RuntimeError("llm down")

    monkeypatch.setattr(
        "app.agents.conversation_gateway.classify.classify_with_llm",
        fail,
    )
    monkeypatch.setattr(
        "app.agents.conversation_gateway.classify.classify_rules",
        lambda q, session_ctx=None: None,
    )
    res = await classify_chat("đau")
    assert res.intent_family == "social"
    assert res.task_type == "chitchat"
    assert res.answer_policy == "direct_response"
    assert res.source == "fallback"


@pytest.mark.asyncio
async def test_low_llm_confidence_uses_general_direct_response(monkeypatch) -> None:
    async def low(query, session_ctx=None):
        return ChatClassification(
            intent_family="history_query",
            task_type="other",
            context_relation="standalone",
            answer_policy="adaptive_research",
            confidence=0.2,
            reason_code="LOW",
            source="llm",
        )

    monkeypatch.setattr(
        "app.agents.conversation_gateway.classify.classify_with_llm",
        low,
    )
    monkeypatch.setattr(
        "app.agents.conversation_gateway.classify.classify_rules",
        lambda q, session_ctx=None: None,
    )
    res = await classify_chat("cái đó là gì vậy")
    assert res.intent_family == "social"
    assert res.task_type == "chitchat"
    assert res.answer_policy == "direct_response"
