"""Regression tests for safe vector collection activation."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest

sys.path.append(str(Path(__file__).resolve().parents[4]))

from scripts.activate_vector_collection import (
    activate,
    resolve_report_path,
    validate_activation_reports,
)


def test_relative_report_path_is_resolved_from_repository_root(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    resolved = resolve_report_path(Path("storage/reports/smoke.json"))

    assert resolved.is_absolute()
    assert resolved.name == "smoke.json"
    assert resolved.parent.name == "reports"


def _reports(now: datetime) -> tuple[dict, dict]:
    embedding = {
        "backend": "sentence_transformers",
        "model_id": "AITeamVN/Vietnamese_Embedding_v2",
        "dimension": 1024,
        "normalize": True,
        "version": "v1",
    }
    corpus = {
        "documents": 5,
        "chunks": 338,
        "document_ids_sha256": "docs-hash",
        "chunk_ids_sha256": "chunks-hash",
    }
    reconciliation = {
        "generated_at": now.isoformat(),
        "ready": True,
        "scope": {"type": "full_corpus", "expected_documents": 5},
        "embedding": {**embedding, "collection": "candidate"},
        "corpus": dict(corpus),
        "qdrant": {"collection": "candidate", "points_count": 338, "dimension": 1024},
        "bm25": {"documents_count": 338},
        "failed_jobs": [],
    }
    smoke = {
        "timestamp": now.isoformat(),
        "total": 25,
        "target": {"collection": "candidate", "embedding": embedding},
        "corpus": dict(corpus),
        "metrics": {
            "relevant_document_hit_rate_at_5": 0.88,
            "recall_at_5": 0.88,
            "mrr_at_10": 0.85,
        },
        "temporal_gate": {"evaluated": 4, "failed": 0, "passed": True},
    }
    return reconciliation, smoke


def test_activation_reports_are_bound_to_candidate_identity_and_corpus() -> None:
    now = datetime(2026, 7, 13, 12, tzinfo=timezone.utc)
    reconciliation, smoke = _reports(now)

    target = validate_activation_reports(reconciliation, smoke, now=now)

    assert target.collection == "candidate"
    assert target.dimension == 1024
    assert target.points_count == 338


@pytest.mark.parametrize(
    "mutation, message",
    [
        (lambda rec, smoke: smoke["target"].update(collection="other"), "collection"),
        (lambda rec, smoke: smoke["target"]["embedding"].update(normalize=False), "embedding"),
        (lambda rec, smoke: smoke["corpus"].update(chunk_ids_sha256="stale"), "corpus"),
        (lambda rec, smoke: smoke["temporal_gate"].update(passed=False, failed=1), "temporal"),
        (lambda rec, smoke: smoke["metrics"].update(recall_at_5=1.5), "recall_at_5"),
        (lambda rec, smoke: rec.update(failed_jobs=[{"document_id": "d1"}]), "failed"),
    ],
)
def test_activation_rejects_unbound_or_invalid_reports(mutation, message: str) -> None:
    now = datetime(2026, 7, 13, 12, tzinfo=timezone.utc)
    reconciliation, smoke = _reports(now)
    mutation(reconciliation, smoke)

    with pytest.raises(RuntimeError, match=message):
        validate_activation_reports(reconciliation, smoke, now=now)


def test_activation_rejects_stale_reports() -> None:
    now = datetime(2026, 7, 13, 12, tzinfo=timezone.utc)
    reconciliation, smoke = _reports(now - timedelta(days=2))

    with pytest.raises(RuntimeError, match="stale"):
        validate_activation_reports(reconciliation, smoke, now=now)


@pytest.mark.asyncio
async def test_activation_opens_existing_candidate_without_creating_it(tmp_path, monkeypatch) -> None:
    now = datetime.now(timezone.utc)
    reconciliation, smoke = _reports(now)
    reconciliation_path = tmp_path / "reconciliation.json"
    smoke_path = tmp_path / "smoke.json"
    reconciliation_path.write_text(json.dumps(reconciliation), encoding="utf-8")
    smoke_path.write_text(json.dumps(smoke), encoding="utf-8")
    constructed = {}

    class FakeVectorSearch:
        def __init__(self, **kwargs):
            constructed.update(kwargs)
            self.active_alias = "active"
            self.collection_name = kwargs["collection_name"]

        async def describe_collection(self):
            return {"points_count": 338, "dimension": 1024}

        async def swap_active_alias(self):
            constructed["swapped"] = True

    monkeypatch.setattr(
        "scripts.activate_vector_collection.VectorSearch",
        FakeVectorSearch,
    )

    await activate(reconciliation_path, smoke_path)

    assert constructed == {
        "collection_name": "candidate",
        "vector_size": 1024,
        "ensure_collection": False,
        "swapped": True,
    }
