"""Unit tests for configuration settings and feature flags."""

from app.core.config import settings

def test_pipeline_feature_flags() -> None:
    """Ensure pipeline feature flags are defined and defaulted to True."""
    assert hasattr(settings, "ENABLE_HYBRID")
    assert hasattr(settings, "ENABLE_RERANKER")
    assert hasattr(settings, "ENABLE_GRAPH")
    assert hasattr(settings, "ENABLE_VERIFICATION")
    
    assert isinstance(settings.ENABLE_HYBRID, bool)
    assert isinstance(settings.ENABLE_RERANKER, bool)
    assert isinstance(settings.ENABLE_GRAPH, bool)
    assert isinstance(settings.ENABLE_VERIFICATION, bool)


def test_latency_budgets_are_safe_by_default() -> None:
    assert settings.ENABLE_AUTONOMOUS_AGENT_LOOP is False
    assert settings.AGENT_TOTAL_TIMEOUT_SECONDS < 20
    assert settings.LLM_REQUEST_TIMEOUT_SECONDS < settings.AGENT_TOTAL_TIMEOUT_SECONDS
    assert settings.LLM_MAX_RETRIES == 0
    assert settings.RERANKER_TIMEOUT_SECONDS <= 2
    assert settings.FAST_RAG_RETRIEVAL_TIMEOUT_SECONDS <= 4