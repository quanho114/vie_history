#!/usr/bin/env python3
"""Activate a reconciled Qdrant collection after retrieval smoke passes."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
sys.path.insert(0, str(API_DIR))

from app.services.retrieval.vector_search import VectorSearch  # noqa: E402


EMBEDDING_FIELDS = ("backend", "model_id", "dimension", "normalize", "version")
MAX_REPORT_AGE = timedelta(hours=24)
MIN_HIT_RATE_AT_5 = 0.80
MIN_RECALL_AT_5 = 0.80
MIN_MRR_AT_10 = 0.70


@dataclass(frozen=True)
class ActivationTarget:
    collection: str
    dimension: int
    points_count: int


def resolve_report_path(path: Path) -> Path:
    """Resolve CLI report paths from the repository root, not process cwd."""
    return path if path.is_absolute() else (ROOT / path).resolve()


def _parse_fresh_timestamp(
    value: object,
    *,
    field: str,
    now: datetime,
) -> datetime:
    if not isinstance(value, str):
        raise RuntimeError(f"Report is missing {field}")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuntimeError(f"Report has invalid {field}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    age = now - parsed.astimezone(timezone.utc)
    if age > MAX_REPORT_AGE:
        raise RuntimeError(f"Report is stale: {field} is {age} old")
    if age < -timedelta(minutes=5):
        raise RuntimeError(f"Report timestamp is in the future: {field}")
    return parsed


def _embedding_identity(value: object, *, field: str) -> dict:
    if not isinstance(value, dict):
        raise RuntimeError(f"Report is missing {field} embedding identity")
    identity = {key: value.get(key) for key in EMBEDDING_FIELDS}
    if any(identity[key] is None for key in EMBEDDING_FIELDS):
        raise RuntimeError(f"Report has incomplete {field} embedding identity")
    if not isinstance(identity["dimension"], int) or identity["dimension"] <= 0:
        raise RuntimeError(f"Report has invalid {field} embedding dimension")
    if not isinstance(identity["normalize"], bool):
        raise RuntimeError(f"Report has invalid {field} embedding normalization")
    return identity


def validate_activation_reports(
    reconciliation: dict,
    smoke: dict,
    *,
    now: datetime | None = None,
) -> ActivationTarget:
    """Validate that both fresh reports describe the exact same candidate corpus."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    _parse_fresh_timestamp(reconciliation.get("generated_at"), field="generated_at", now=now)
    _parse_fresh_timestamp(smoke.get("timestamp"), field="timestamp", now=now)

    if reconciliation.get("ready") is not True:
        raise RuntimeError("Reconciliation report is not ready")
    if reconciliation.get("failed_jobs"):
        raise RuntimeError("Reconciliation report contains failed jobs")
    scope = reconciliation.get("scope") or {}
    if scope.get("type") != "full_corpus" or int(scope.get("expected_documents", 0)) != 5:
        raise RuntimeError("Reconciliation report is not the exact five-document full corpus")

    reconciliation_embedding = reconciliation.get("embedding") or {}
    smoke_target = smoke.get("target") or {}
    collection = reconciliation_embedding.get("collection")
    if not collection or collection != smoke_target.get("collection"):
        raise RuntimeError("Smoke and reconciliation collection bindings differ")
    if collection != (reconciliation.get("qdrant") or {}).get("collection"):
        raise RuntimeError("Reconciliation collection binding is inconsistent")

    expected_embedding = _embedding_identity(reconciliation_embedding, field="reconciliation")
    smoke_embedding = _embedding_identity(smoke_target.get("embedding"), field="smoke")
    if expected_embedding != smoke_embedding:
        raise RuntimeError("Smoke and reconciliation embedding identities differ")

    corpus = reconciliation.get("corpus")
    if not isinstance(corpus, dict) or corpus != smoke.get("corpus"):
        raise RuntimeError("Smoke and reconciliation corpus bindings differ")
    required_corpus_fields = (
        "documents",
        "chunks",
        "document_ids_sha256",
        "chunk_ids_sha256",
    )
    if any(corpus.get(field) in (None, "") for field in required_corpus_fields):
        raise RuntimeError("Reconciliation corpus binding is incomplete")
    if int(corpus["documents"]) != 5 or int(corpus["chunks"]) <= 0:
        raise RuntimeError("Reconciliation corpus count is invalid")

    qdrant = reconciliation.get("qdrant") or {}
    bm25 = reconciliation.get("bm25") or {}
    points_count = int(qdrant.get("points_count", -1))
    dimension = int(qdrant.get("dimension", -1))
    chunks = int(corpus["chunks"])
    if points_count != chunks:
        raise RuntimeError("Qdrant point count does not match the reconciled corpus")
    if int(bm25.get("documents_count", -1)) != chunks:
        raise RuntimeError("BM25 document count does not match the reconciled corpus")
    if dimension != int(expected_embedding["dimension"]):
        raise RuntimeError("Qdrant dimension does not match the embedding identity")

    if int(smoke.get("total", 0)) < 20:
        raise RuntimeError("Retrieval smoke report must contain at least 20 queries")
    metrics = smoke.get("metrics") or {}
    thresholds = {
        "relevant_document_hit_rate_at_5": MIN_HIT_RATE_AT_5,
        "recall_at_5": MIN_RECALL_AT_5,
        "mrr_at_10": MIN_MRR_AT_10,
    }
    for metric, threshold in thresholds.items():
        value = metrics.get(metric)
        if not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
            raise RuntimeError(f"Retrieval smoke report has invalid {metric}")
        if float(value) < threshold:
            raise RuntimeError(f"Retrieval smoke report failed {metric} threshold")

    temporal_gate = smoke.get("temporal_gate") or {}
    if (
        temporal_gate.get("passed") is not True
        or int(temporal_gate.get("evaluated", 0)) <= 0
        or int(temporal_gate.get("failed", -1)) != 0
    ):
        raise RuntimeError("Retrieval smoke temporal gate failed")

    return ActivationTarget(
        collection=str(collection),
        dimension=dimension,
        points_count=points_count,
    )


async def activate(reconciliation_path: Path, smoke_path: Path) -> None:
    reconciliation_path = resolve_report_path(reconciliation_path)
    smoke_path = resolve_report_path(smoke_path)
    reconciliation = json.loads(reconciliation_path.read_text(encoding="utf-8"))
    smoke = json.loads(smoke_path.read_text(encoding="utf-8"))
    target = validate_activation_reports(reconciliation, smoke)
    vector = VectorSearch(
        collection_name=target.collection,
        vector_size=target.dimension,
        ensure_collection=False,
    )
    live = await vector.describe_collection()
    if live["points_count"] != target.points_count:
        raise RuntimeError("Live Qdrant point count changed after reconciliation")
    if live["dimension"] != target.dimension:
        raise RuntimeError("Live Qdrant dimension changed after reconciliation")
    await vector.swap_active_alias()
    print(f"Activated alias {vector.active_alias} -> {vector.collection_name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reconciliation-report", required=True, type=Path)
    parser.add_argument("--smoke-report", required=True, type=Path)
    args = parser.parse_args()
    asyncio.run(activate(args.reconciliation_report, args.smoke_report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
