import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.agents.orchestrator import AgentOrchestrator
from app.core.exceptions import ServiceUnavailableError
from app.agents.domain_classifier import DomainResult, DomainDecision

@pytest.mark.asyncio
async def test_orchestrator_unknown_domain_raises_service_unavailable(monkeypatch):
    orchestrator = AgentOrchestrator()
    mock_classifier = MagicMock()
    mock_classifier.classify_rules.return_value = None
    mock_classifier.classify_llm = AsyncMock(return_value=DomainResult(
        decision=DomainDecision.UNKNOWN,
        confidence=0.0,
        source="fallback",
        reason="LLM timeout"
    ))
    
    db_mock = MagicMock()
    with patch("app.core.credentials.CredentialValidator.ensure_llm_available", new_callable=AsyncMock) as mock_validate:
        with patch("app.agents.domain_classifier._classifier", mock_classifier):
            with pytest.raises(ServiceUnavailableError):
                await orchestrator.answer("truy vấn mơ hồ", db_mock)

@pytest.mark.asyncio
async def test_orchestrator_credential_checking_caching(monkeypatch):
    orchestrator = AgentOrchestrator()
    mock_classifier = MagicMock()
    mock_classifier.classify_rules.return_value = DomainResult(
        decision=DomainDecision.IN_SCOPE,
        confidence=1.0,
        source="rule",
        reason="historical keyword"
    )
    
    class FakeLLM:
        async def generate(self, prompt, **kwargs):
            return "Geneva Accord was signed in 1954."

    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: FakeLLM())
    
    db_mock = MagicMock()
    monkeypatch.setattr(orchestrator, "_classify_complexity", lambda _query: ("agentic", "factual"))
    with patch.object(orchestrator, "_run_agent_graph", new_callable=AsyncMock) as mock_run:
        mock_run.return_value = {
            "answer": "Geneva Accord was signed in 1954.",
            "citations": [],
            "retrieved_chunks": []
        }
        with patch("app.agents.domain_classifier._classifier", mock_classifier):
            with patch("app.core.credentials.CredentialValidator.ensure_llm_available", new_callable=AsyncMock) as mock_validate:
                await orchestrator.answer("Geneva", db_mock)
                # Since rules resolved in-scope and no LLM is needed for rule-classification,
                # but Agentic RAG requires LLM, the orchestrator should check LLM once for the RAG step.
                mock_validate.assert_called_once()

@pytest.mark.asyncio
async def test_orchestrator_capability_routing(monkeypatch):
    orchestrator = AgentOrchestrator()
    db_mock = MagicMock()

    class FakeLLM:
        async def generate(self, prompt, **kwargs):
            return (
                "Mình là HistoriAI, trợ lý nghiên cứu Lịch sử Việt Nam giai đoạn 1945-1975. "
                "Mình có thể tra cứu tư liệu có nguồn, giải thích nguyên nhân và hệ quả, "
                "so sánh sự kiện, xây dựng niên biểu và kiểm tra citation. Bạn muốn thử chủ đề nào?"
            )

    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: FakeLLM())

    with patch.object(orchestrator, "_cache_get", new_callable=AsyncMock, return_value=None):
        with patch.object(orchestrator, "_cache_set", new_callable=AsyncMock):
            with patch(
                "app.core.credentials.CredentialValidator.ensure_llm_available",
                new_callable=AsyncMock,
            ):
                res = await orchestrator.answer("bạn có khả năng gì?", db_mock)
                assert "HistoriAI" in res.answer
                assert "Lịch sử Việt Nam" in res.answer
                assert res.intent == "capability"
                assert res.mode == "direct_llm"


@pytest.mark.asyncio
async def test_orchestrator_does_not_cache_safe_fallback_answer():
    orchestrator = AgentOrchestrator()
    answer = "Mình chưa tìm thấy đủ bằng chứng đã kiểm chứng để trả lời chắc chắn câu hỏi này."

    with patch("app.services.cache.get_query_cache") as get_query_cache:
        cache = MagicMock()
        cache.set = AsyncMock()
        get_query_cache.return_value = cache

        await orchestrator._cache_set(
            "chiến dịch hồ chí minh có những sự kiện gì",
            None,
            {"answer": answer, "citations": [], "trace": {}},
        )

        cache.set.assert_not_called()


@pytest.mark.asyncio
async def test_orchestrator_does_not_cache_insufficient_source_answer():
    orchestrator = AgentOrchestrator()
    answer = (
        "Dữ liệu được cung cấp không có nguồn trực tiếp về Chiến tranh thế giới thứ nhất "
        "và Chiến tranh thế giới thứ hai, nên chưa đủ cơ sở evidence để so sánh học thuật đầy đủ."
    )

    with patch("app.services.cache.get_query_cache") as get_query_cache:
        cache = MagicMock()
        cache.set = AsyncMock()
        get_query_cache.return_value = cache

        await orchestrator._cache_set(
            "so sánh chiến tranh thế giới thứ nhất và thứ hai",
            None,
            {"answer": answer, "citations": [], "trace": {}},
        )

        cache.set.assert_not_called()


@pytest.mark.asyncio
async def test_orchestrator_bypasses_cache_for_web_fallback_queries():
    orchestrator = AgentOrchestrator()

    with patch("app.services.cache.get_query_cache") as get_query_cache:
        cache = MagicMock()
        cache.get = AsyncMock(return_value={"answer": "old answer"})
        get_query_cache.return_value = cache

        cached = await orchestrator._cache_get(
            "so sánh chiến tranh thế giới thứ nhất và thứ hai",
            None,
        )

        assert cached is None
        cache.get.assert_not_called()
