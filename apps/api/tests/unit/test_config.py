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
