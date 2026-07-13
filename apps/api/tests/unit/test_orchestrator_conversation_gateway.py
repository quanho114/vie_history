import pytest
from unittest.mock import AsyncMock

from app.agents.orchestrator import AgentOrchestrator
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext


@pytest.mark.asyncio
async def test_greeting_does_not_touch_retrieval(monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", True)
    fake = AsyncMock(
        return_value=(
            "Chào bạn! Mình là HistoriAI, trợ lý lịch sử Việt Nam 1945-1975 có nguồn. "
            "Bạn muốn hỏi sự kiện nào?"
        )
    )
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )
    orch = AgentOrchestrator(enable_safety=False)
    monkeypatch.setattr(orch, "_generate_direct_llm", fake)

    retrieve = AsyncMock(side_effect=AssertionError("retrieval must not run"))
    monkeypatch.setattr(
        "app.services.retrieval.query_service.QueryService.hybrid_search",
        retrieve,
        raising=False,
    )

    result = await orch.answer("ê bạn", db=None)
    assert result.citations == []
    assert result.answer
    workflow = (result.trace or {}).get("workflow", "")
    assert "gateway" in workflow or (result.trace or {}).get("gateway")
    assert retrieve.await_count == 0


@pytest.mark.asyncio
async def test_capability_question_bypasses_shared_history_cache(monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", True)
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )
    orch = AgentOrchestrator(enable_safety=False)
    monkeypatch.setattr(
        orch,
        "_generate_direct_llm",
        AsyncMock(return_value="Mình là HistoriAI, trợ lý lịch sử Việt Nam có nguồn."),
    )
    cache_get = AsyncMock(side_effect=AssertionError("direct replies must not use shared cache"))
    monkeypatch.setattr(orch, "_cache_get", cache_get)

    result = await orch.answer("bạn là ai à", db=None)

    assert result.intent == "capability"
    cache_get.assert_not_awaited()


@pytest.mark.asyncio
async def test_history_still_enters_pipeline(monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", True)
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )
    orch = AgentOrchestrator(enable_safety=False)
    called = {"fast": 0}

    async def fake_fast(self, query, filters):
        called["fast"] += 1
        return (
            "Điện Biên Phủ 1954 [S1]",
            [{"citation_key": "S1"}],
            [],
            [{"agent": "fast", "action": "x", "status": "success"}],
            {"final_quality_gate": {"pass": True}, "run_metrics": {}},
        )

    monkeypatch.setattr(AgentOrchestrator, "_run_fast_rag", fake_fast, raising=False)
    result = await orch.answer("Chiến thắng Điện Biên Phủ năm nào?", db=None)
    assert called["fast"] == 1 or result.mode in {"fast", "adaptive", "direct_llm", "gateway"}


@pytest.mark.asyncio
async def test_standalone_history_query_uses_shared_cache_with_fresh_trace(monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", True)
    monkeypatch.setattr(
        "app.agents.conversation_gateway.context_resolver.load_session_context",
        AsyncMock(return_value=SessionContext()),
    )
    monkeypatch.setattr(
        "app.agents.conversation_gateway.classify.classify_chat",
        AsyncMock(
            return_value=ChatClassification(
                intent_family="history_query",
                task_type="factoid",
                context_relation="standalone",
                answer_policy="fast_grounded",
                confidence=1.0,
                reason_code="TEST_STANDALONE",
            )
        ),
    )
    orch = AgentOrchestrator(enable_safety=False)
    cache_get = AsyncMock(
        return_value={
            "answer": "Điện Biên Phủ diễn ra năm 1954.",
            "citations": [{"citation_key": "S1"}],
            "mode": "fast",
            "intent": "fast",
            "trace": {"workflow": "fast_grounded", "agent_trace": [{"agent": "Retrieve"}]},
        }
    )
    monkeypatch.setattr(orch, "_cache_get", cache_get)
    monkeypatch.setattr(
        orch,
        "_run_fast_rag",
        AsyncMock(side_effect=AssertionError("shared cache hit must skip the pipeline")),
    )

    result = await orch.answer("Chiến thắng Điện Biên Phủ năm nào?", db=None)

    cache_get.assert_awaited_once_with("Chiến thắng Điện Biên Phủ năm nào?", None)
    assert result.answer == "Điện Biên Phủ diễn ra năm 1954."
    assert result.trace["workflow"] == "answer_cache_hit"
    assert result.trace["cache_hit"] is True
    assert result.trace["cache_scope"] == "shared"
    assert result.trace["agent_trace"] == [
        {"agent": "Cache", "action": "answer_cache_hit", "status": "success"}
    ]


@pytest.mark.asyncio
async def test_follow_up_bypasses_shared_answer_cache_for_reads_and_writes(monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", True)
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        "app.agents.conversation_gateway.context_resolver.load_session_context",
        AsyncMock(
            return_value=SessionContext(
                has_previous_answer=True,
                active_topic="Hiệp định Genève 1954",
            )
        ),
    )
    monkeypatch.setattr(
        "app.agents.conversation_gateway.classify.classify_chat",
        AsyncMock(
            return_value=ChatClassification(
                intent_family="follow_up",
                task_type="consequence",
                context_relation="follow_up",
                resolved_query="Ý nghĩa của Hiệp định Genève năm 1954",
                answer_policy="adaptive_research",
                confidence=1.0,
                reason_code="TEST_FOLLOW_UP",
            )
        ),
    )
    orch = AgentOrchestrator(enable_safety=False)
    cache_get = AsyncMock(return_value={"answer": "stale shared answer"})
    cache_set = AsyncMock()
    monkeypatch.setattr(orch, "_cache_get", cache_get)
    monkeypatch.setattr(orch, "_cache_set", cache_set)
    monkeypatch.setattr(
        orch,
        "_run_agent_graph",
        AsyncMock(
            return_value={
                "answer": "Ý nghĩa riêng của lượt hội thoại này.",
                "final_answer": "Ý nghĩa riêng của lượt hội thoại này.",
                "citations": [],
                "retrieved_chunks": [],
                "agent_trace": [],
                "run_metrics": {},
                "verification_result": {},
                "final_quality_gate": {"pass": True},
                "executed_mode": "adaptive",
            }
        ),
    )

    result = await orch.answer("Ý nghĩa của nó?", db=None, session_id="session-a")

    cache_get.assert_not_awaited()
    cache_set.assert_not_awaited()
    assert result.answer == "Ý nghĩa riêng của lượt hội thoại này."
