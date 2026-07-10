import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.agents.orchestrator import AgentOrchestrator
from app.agents.domain_classifier import DomainResult, DomainDecision

@pytest.mark.asyncio
async def test_orchestrator_ambiguous_domain_uses_evidence_gate():
    orchestrator = AgentOrchestrator(enable_safety=False)
    mock_classifier = MagicMock()
    mock_classifier.classify_rules.return_value = None
    db_mock = MagicMock()

    with patch.object(orchestrator, "_cache_get", new_callable=AsyncMock, return_value=None):
        with patch.object(orchestrator, "_retrieve_fast", new_callable=AsyncMock, return_value=[]):
            with patch("app.agents.domain_classifier._classifier", mock_classifier):
                with patch(
                    "app.core.credentials.CredentialValidator.ensure_llm_available",
                    new_callable=AsyncMock,
                ) as validate:
                    result = await orchestrator.answer("truy vấn mơ hồ", db_mock)

    assert result.mode == "degraded"
    assert result.trace["workflow"] == "fast_rag_no_evidence"
    validate.assert_called_once()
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
            return "Hiệp định Genève được ký năm 1954 [S1]."

    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: FakeLLM())
    
    db_mock = MagicMock()
    chunks = [{
        "chunk_id": "c1",
        "document_id": "d1",
        "document_title": "Hiệp định Genève",
        "content": "Hiệp định Genève được ký năm 1954.",
        "rerank_score": 0.9,
    }]
    with patch.object(orchestrator, "_retrieve_fast", new_callable=AsyncMock, return_value=chunks):
        with patch("app.agents.domain_classifier._classifier", mock_classifier):
            with patch("app.core.credentials.CredentialValidator.ensure_llm_available", new_callable=AsyncMock) as mock_validate:
                result = await orchestrator.answer("Geneva", db_mock)
                mock_validate.assert_called_once()
                assert result.trace["synthesis"]["citation_validation_passed"] is True

@pytest.mark.asyncio
async def test_orchestrator_capability_routing(monkeypatch):
    orchestrator = AgentOrchestrator()
    db_mock = MagicMock()

    class FakeLLM:
        async def generate(self, prompt, **kwargs):
            return "Mình là HistoriAI, trợ lý nghiên cứu Lịch sử Việt Nam."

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
                assert res.mode == "direct"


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
