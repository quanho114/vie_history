"""Tests for the document-level retrieval benchmark protocol."""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[4]))

import pytest
from scripts.eval_retrieval_v3 import (
    QueryCase,
    average_precision_at_k,
    bootstrap_confidence_intervals,
    deduplicate_documents,
    ndcg_at_k,
    normalize_title,
    percentile,
    query_metrics,
)


def test_title_normalization_removes_source_prefix_without_fuzzy_matching() -> None:
    assert normalize_title("Wikipedia: Cách mạng Tháng Tám") == "cách mạng tháng tám"
    assert normalize_title("Cách mạng Tháng Tám mở rộng") != "cách mạng tháng tám"


def test_document_deduplication_uses_document_id_not_chunk_id() -> None:
    results = [
        {"id": "chunk-1", "document_id": "doc-1", "document_title": "Event"},
        {"id": "chunk-2", "document_id": "doc-1", "document_title": "Event"},
        {"id": "chunk-3", "document_id": "doc-2", "document_title": "Other"},
    ]
    unique = deduplicate_documents(results)
    assert [item["id"] for item in unique] == ["chunk-1", "chunk-3"]


def test_ndcg_does_not_call_two_relevant_results_perfect_when_another_is_missed() -> None:
    assert 0.0 < ndcg_at_k([1, 1, 0, 0, 0], qrel_count=3, k=5) < 1.0


def test_average_precision_uses_all_known_relevant_documents() -> None:
    assert average_precision_at_k([1, 0, 0], qrel_count=2, k=3) == pytest.approx(0.5)


def test_query_metrics_are_document_level() -> None:
    case = QueryCase(
        query_id="q1",
        question="Test",
        expected_sources=("Target",),
        category="fact_lookup",
        difficulty="easy",
        corpus_grounded=True,
    )
    results = [
        {"document_id": "wrong", "document_title": "Target extended"},
        {"document_id": "right", "document_title": "Target"},
    ]
    metrics = query_metrics(case, results)
    assert metrics["hit_rate_at_1"] == 0.0
    assert metrics["hit_rate_at_3"] == 1.0
    assert metrics["mrr_at_10"] == pytest.approx(0.5)


def test_percentile_does_not_hide_small_sample_tail() -> None:
    assert percentile([10.0, 20.0, 30.0, 40.0], 0.95) == 40.0


def test_bootstrap_intervals_are_deterministic_and_cover_mean() -> None:
    metric_keys = (
        "hit_rate_at_1",
        "hit_rate_at_3",
        "hit_rate_at_5",
        "hit_rate_at_10",
        "precision_at_5",
        "precision_at_10",
        "recall_at_5",
        "recall_at_10",
        "ndcg_at_5",
        "ndcg_at_10",
        "mrr_at_10",
        "map_at_10",
    )
    rows = [
        {"metrics": dict.fromkeys(metric_keys, value)}
        for value in (0.0, 1.0, 1.0, 0.0)
    ]
    first = bootstrap_confidence_intervals(rows, samples=100, seed=7)
    second = bootstrap_confidence_intervals(rows, samples=100, seed=7)

    assert first == second
    assert first["hit_rate_at_1"]["mean"] == 0.5
    assert first["hit_rate_at_1"]["lower_95"] <= 0.5 <= first["hit_rate_at_1"]["upper_95"]
