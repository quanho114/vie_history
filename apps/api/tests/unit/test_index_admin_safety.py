"""Administrative retrieval scripts must fail closed."""

import argparse
from pathlib import Path
import sys

import pytest


sys.path.append(str(Path(__file__).resolve().parents[4]))

from scripts.cleanup_data_store import validate_args as validate_cleanup_args
from scripts.rebuild_retrieval_corpus import (
    build_full_corpus_report,
    readiness_from_run,
)
from scripts.reset_search_indexes import validate_args as validate_reset_args


def test_cleanup_execute_requires_reindex() -> None:
    args = argparse.Namespace(execute=True, reindex=False, reset_indexes=False)

    with pytest.raises(ValueError, match="--reindex"):
        validate_cleanup_args(args)


def test_reset_reindex_requires_both_indexes() -> None:
    args = argparse.Namespace(qdrant=False, qdrant_embed=True, meili=False)

    with pytest.raises(ValueError, match="both"):
        validate_reset_args(args)


def test_partial_rebuild_can_never_publish_ready() -> None:
    ready, failed_jobs = readiness_from_run(
        requested_document_ids=["doc-1"],
        document_ids=["doc-1"],
        results=[
            {
                "job_status": "completed",
                "document_status": "approved",
                "reconciliation_status": "reconciled",
            }
        ],
        max_chunk_tokens=450,
        chunk_limit=450,
    )

    assert ready is False
    assert failed_jobs == []


def test_failed_job_prevents_full_corpus_readiness() -> None:
    results = [
        {
            "document_id": f"doc-{index}",
            "job_status": "completed",
            "document_status": "approved",
            "reconciliation_status": "reconciled",
        }
        for index in range(5)
    ]
    results[3]["job_status"] = "failed"
    results[3]["error"] = "index failure"

    ready, failed_jobs = readiness_from_run(
        requested_document_ids=None,
        document_ids=[f"doc-{index}" for index in range(5)],
        results=results,
        max_chunk_tokens=450,
        chunk_limit=450,
    )

    assert ready is False
    assert failed_jobs == [results[3]]


def test_full_corpus_report_has_deterministic_activation_bindings() -> None:
    report = build_full_corpus_report(
        embedding={
            "backend": "sentence_transformers",
            "model_id": "AITeamVN/Vietnamese_Embedding_v2",
            "dimension": 1024,
            "normalize": True,
            "version": "v1",
            "collection": "candidate",
        },
        document_ids=["d2", "d1", "d3", "d4", "d5"],
        chunk_ids=["c2", "c1"],
        qdrant={"collection": "candidate", "points_count": 2, "dimension": 1024},
        bm25={"documents_count": 2},
        results=[],
        max_chunk_tokens=450,
        ready=True,
        failed_jobs=[],
    )

    assert report["scope"] == {"type": "full_corpus", "expected_documents": 5}
    assert report["corpus"]["documents"] == 5
    assert report["corpus"]["chunks"] == 2
    assert report["corpus"]["document_ids_sha256"]
    assert report["corpus"]["chunk_ids_sha256"]
    assert report["qdrant"]["points_count"] == 2
    assert report["bm25"]["documents_count"] == 2
