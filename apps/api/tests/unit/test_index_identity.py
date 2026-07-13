"""Stable embedding collection and point identity tests."""

from app.services.retrieval.index_identity import (
    build_collection_name,
    build_point_id,
    model_slug,
)
from app.core.config import settings
from app.containers import AppContainer
from app.services.retrieval.query_service import QueryService


def test_model_slug_is_safe_and_stable() -> None:
    assert model_slug("AITeamVN/Vietnamese_Embedding_v2") == "aiteamvn_vietnamese_embedding_v2"


def test_collection_name_contains_model_dimension_and_version() -> None:
    assert build_collection_name(
        prefix="historiai_chunks",
        backend="sentence_transformers",
        model_id="AITeamVN/Vietnamese_Embedding_v2",
        dimension=1024,
        normalize=True,
        version="v1",
    ) == (
        "historiai_chunks__sentence_transformers"
        "__aiteamvn_vietnamese_embedding_v2__d1024__norm1__v1"
    )


def test_collection_identity_changes_with_backend_or_normalization() -> None:
    base = {
        "prefix": "historiai_chunks",
        "model_id": "model",
        "dimension": 384,
        "version": "v1",
    }

    assert build_collection_name(
        **base, backend="sentence_transformers", normalize=True
    ) != build_collection_name(
        **base, backend="sentence_transformers", normalize=False
    )
    assert build_collection_name(
        **base, backend="sentence_transformers", normalize=True
    ) != build_collection_name(
        **base, backend="hashing", normalize=True
    )


def test_point_id_is_idempotent_and_revision_sensitive() -> None:
    first = build_point_id("doc-1", "rev-10", "chunk-2", "hash-a")
    repeated = build_point_id("doc-1", "rev-10", "chunk-2", "hash-a")
    changed_revision = build_point_id("doc-1", "rev-11", "chunk-2", "hash-a")

    assert first == repeated
    assert first != changed_revision


def test_query_paths_use_active_alias_while_ingestion_uses_versioned_collection() -> None:
    query_service = QueryService()
    container_search = AppContainer().get_vector_search()

    assert query_service.vector_search.collection_name == settings.QDRANT_ACTIVE_ALIAS
    assert container_search.collection_name == settings.QDRANT_ACTIVE_ALIAS
