#!/usr/bin/env python3
"""Reproducible document-level retrieval benchmark for HistoriAI.

This benchmark deliberately keeps the existing ``golden_dataset_v2.json`` as
the dataset source, but evaluates source titles at document level instead of
matching arbitrary substrings inside chunks.  The current qrels are therefore
*silver title qrels*: promote them to human-reviewed document IDs before using
the results as a paper-quality claim.

Examples:
    python scripts/eval_retrieval_v3.py
    python scripts/eval_retrieval_v3.py --rerank --output /tmp/retrieval.json
    python scripts/eval_retrieval_v3.py --include-ungrounded --limit 20
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import platform
import random
import re
import statistics
import sys
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "apps" / "api"))

DEFAULT_DATASET = PROJECT_ROOT / "evals" / "golden_dataset_v2.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "evals" / "results" / "retrieval_benchmark_v3.json"
K_VALUES = (1, 3, 5, 10)


@dataclass(frozen=True)
class QueryCase:
    query_id: str
    question: str
    expected_sources: tuple[str, ...]
    category: str
    difficulty: str
    corpus_grounded: bool

    @property
    def qrels(self) -> frozenset[str]:
        return frozenset(normalize_title(source) for source in self.expected_sources if source)


def normalize_title(value: str) -> str:
    """Normalize title spelling without fuzzy/substring matching."""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold().strip()
    text = re.sub(r"^(?:wikipedia|sgk\s*\d+)\s*:\s*", "", text)
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def load_dataset(path: Path, include_ungrounded: bool = False) -> list[QueryCase]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    cases: list[QueryCase] = []
    for item in payload.get("questions", []):
        grounded = bool(item.get("corpus_grounded", True))
        if not include_ungrounded and not grounded:
            continue
        expected = item.get("expected_sources") or []
        if isinstance(expected, str):
            expected = [expected]
        cases.append(
            QueryCase(
                query_id=str(item.get("id", "unknown")),
                question=str(item.get("question", "")),
                expected_sources=tuple(str(source) for source in expected),
                category=str(item.get("category", "unknown")),
                difficulty=str(item.get("difficulty", "unknown")),
                corpus_grounded=grounded,
            )
        )
    return cases


def _payload(item: dict[str, Any]) -> dict[str, Any]:
    value = item.get("payload")
    return value if isinstance(value, dict) else {}


def document_id(item: dict[str, Any]) -> str:
    """Return a stable document key, never a chunk key when available."""
    payload = _payload(item)
    for key in ("document_id", "source_document_id"):
        value = item.get(key) or payload.get(key)
        if value:
            return f"id:{value}"

    title = item.get("document_title") or payload.get("document_title") or ""
    source_url = item.get("source_url") or payload.get("source_url") or ""
    if title or source_url:
        return f"title:{normalize_title(str(title))}|url:{str(source_url).strip()}"

    content = str(item.get("content") or "")
    return f"content:{hashlib.sha256(content.encode('utf-8')).hexdigest()}"


def document_title(item: dict[str, Any]) -> str:
    payload = _payload(item)
    return str(item.get("document_title") or payload.get("document_title") or "")


def deduplicate_documents(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the first ranked chunk for each document."""
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for result in results:
        key = document_id(result)
        if key in seen:
            continue
        seen.add(key)
        unique.append(result)
    return unique


def relevance_labels(case: QueryCase, results: list[dict[str, Any]]) -> list[int]:
    """Create binary document-level labels using exact normalized titles."""
    return [1 if normalize_title(document_title(result)) in case.qrels else 0 for result in results]


def dcg(labels: list[int], k: int | None = None) -> float:
    values = labels[:k] if k is not None else labels
    return sum((2**label - 1) / math.log2(index + 2) for index, label in enumerate(values))


def ndcg_at_k(labels: list[int], qrel_count: int, k: int) -> float:
    if qrel_count <= 0:
        return 0.0
    ideal = [1] * min(qrel_count, k)
    ideal_dcg = dcg(ideal, k)
    return dcg(labels, k) / ideal_dcg if ideal_dcg else 0.0


def reciprocal_rank_at_k(labels: list[int], k: int) -> float:
    for index, label in enumerate(labels[:k], start=1):
        if label:
            return 1.0 / index
    return 0.0


def average_precision_at_k(labels: list[int], qrel_count: int, k: int) -> float:
    if qrel_count <= 0:
        return 0.0
    hits = 0
    precision_sum = 0.0
    for index, label in enumerate(labels[:k], start=1):
        if label:
            hits += 1
            precision_sum += hits / index
    return precision_sum / min(qrel_count, k)


def query_metrics(case: QueryCase, results: list[dict[str, Any]]) -> dict[str, float]:
    labels = relevance_labels(case, results)
    qrel_count = len(case.qrels)
    metrics: dict[str, float] = {}
    for k in K_VALUES:
        hits = sum(labels[:k])
        metrics[f"hit_rate_at_{k}"] = float(hits > 0)
        metrics[f"precision_at_{k}"] = hits / k
        metrics[f"recall_at_{k}"] = hits / qrel_count if qrel_count else 0.0
        metrics[f"ndcg_at_{k}"] = ndcg_at_k(labels, qrel_count, k)
    metrics["mrr_at_10"] = reciprocal_rank_at_k(labels, 10)
    metrics["map_at_10"] = average_precision_at_k(labels, qrel_count, 10)
    return metrics


def percentile(values: list[float], percentage: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    # Nearest-rank is conservative for small benchmark suites: p95 of ten
    # requests is the slowest observed request, never an interpolation that
    # hides the tail.
    rank = max(1, math.ceil(percentage * len(ordered)))
    return ordered[rank - 1]


def mean_metrics(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    keys = [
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
    ]
    return {
        key: round(statistics.mean(float(row[key]) for row in rows), 6) if rows else None
        for key in keys
    }


def bootstrap_confidence_intervals(
    rows: list[dict[str, Any]],
    samples: int = 2000,
    seed: int = 42,
) -> dict[str, dict[str, float]]:
    """Estimate deterministic percentile 95% CIs over per-query metrics."""
    if not rows or samples <= 0:
        return {}

    metric_rows = [
        row["metrics"] if isinstance(row.get("metrics"), dict) else row
        for row in rows
    ]
    rng = random.Random(seed)
    intervals: dict[str, dict[str, float]] = {}
    for key, mean_value in mean_metrics(metric_rows).items():
        values = [float(row[key]) for row in metric_rows]
        bootstrap_means = [
            statistics.mean(rng.choices(values, k=len(values)))
            for _ in range(samples)
        ]
        intervals[key] = {
            "mean": mean_value if mean_value is not None else 0.0,
            "lower_95": round(percentile(bootstrap_means, 0.025) or 0.0, 6),
            "upper_95": round(percentile(bootstrap_means, 0.975) or 0.0, 6),
        }
    return intervals


async def retrieve(
    service: Any,
    case: QueryCase,
    top_k: int,
    rerank: bool,
) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        chunks = await service.hybrid_search(
            case.question,
            top_k=top_k,
            skip_rerank=not rerank,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000
        results = deduplicate_documents(chunks)
        metrics = query_metrics(case, results)
        return {
            "id": case.query_id,
            "question": case.question,
            "category": case.category,
            "difficulty": case.difficulty,
            "expected_sources": list(case.expected_sources),
            "retrieved_documents": [document_title(result) for result in results],
            "retrieved_document_ids": [document_id(result) for result in results],
            "labels": relevance_labels(case, results),
            "metrics": metrics,
            "latency_ms": round(elapsed_ms, 3),
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001 - record each failed case in the report
        elapsed_ms = (time.perf_counter() - started) * 1000
        return {
            "id": case.query_id,
            "question": case.question,
            "category": case.category,
            "difficulty": case.difficulty,
            "expected_sources": list(case.expected_sources),
            "retrieved_documents": [],
            "retrieved_document_ids": [],
            "labels": [],
            "metrics": query_metrics(case, []),
            "latency_ms": round(elapsed_ms, 3),
            "error": f"{type(exc).__name__}: {exc}",
        }


def build_report(
    dataset_path: Path,
    cases: list[QueryCase],
    rows: list[dict[str, Any]],
    top_k: int,
    rerank: bool,
    include_ungrounded: bool,
    bootstrap_samples: int = 2000,
    model_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    successful = [row for row in rows if row["error"] is None]
    latencies = [float(row["latency_ms"]) for row in rows]
    warm_latencies = latencies[1:] if len(latencies) > 1 else []
    categories: dict[str, list[dict[str, Any]]] = {}
    for row in successful:
        categories.setdefault(str(row["category"]), []).append(row["metrics"])

    try:
        dataset_display_path = str(dataset_path.relative_to(PROJECT_ROOT))
    except ValueError:
        dataset_display_path = str(dataset_path)

    return {
        "protocol": "historiai-retrieval-benchmark-v3",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "path": dataset_display_path,
            "sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
            "total_cases": len(cases),
            "grounded_only": not include_ungrounded,
        },
        "qrels": {
            "type": "silver_title_qrels",
            "unit": "document",
            "matching": "exact_normalized_document_title",
            "human_reviewed": False,
        },
        "retrieval": {
            "top_k": top_k,
            "rerank": rerank,
            "hyde": False,
            "document_deduplication": True,
        },
        "models": model_metadata or {},
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "git_commit": os.environ.get("GIT_COMMIT", "unknown"),
        },
        "summary": {
            "total": len(rows),
            "successful": len(successful),
            "errors": len(rows) - len(successful),
            **mean_metrics([row["metrics"] for row in successful]),
            "latency_mean_ms": round(statistics.mean(latencies), 3) if latencies else None,
            "latency_p50_ms": round(percentile(latencies, 0.50), 3) if latencies else None,
            "latency_p95_ms": round(percentile(latencies, 0.95), 3) if latencies else None,
            "latency_cold_start_ms": round(latencies[0], 3) if latencies else None,
            "latency_warm_mean_ms": round(statistics.mean(warm_latencies), 3) if warm_latencies else None,
            "latency_warm_p50_ms": round(percentile(warm_latencies, 0.50), 3) if warm_latencies else None,
            "latency_warm_p95_ms": round(percentile(warm_latencies, 0.95), 3) if warm_latencies else None,
        },
        "uncertainty": {
            "method": "query-level percentile bootstrap",
            "confidence_level": 0.95,
            "samples": bootstrap_samples,
            "seed": 42,
            "metrics": bootstrap_confidence_intervals(
                [row for row in successful],
                samples=bootstrap_samples,
            ),
        },
        "by_category": {
            category: {"count": len(metrics), **mean_metrics(metrics)}
            for category, metrics in sorted(categories.items())
        },
        "errors": [
            {"id": row["id"], "error": row["error"]}
            for row in rows
            if row["error"] is not None
        ],
        "details": rows,
    }


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run the document-level HistoriAI retrieval benchmark")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument("--include-ungrounded", action="store_true")
    parser.add_argument("--bootstrap-samples", type=int, default=2000)
    args = parser.parse_args()

    if args.top_k <= 0:
        parser.error("--top-k must be positive")
    if args.bootstrap_samples < 0:
        parser.error("--bootstrap-samples must be non-negative")

    cases = load_dataset(args.dataset, include_ungrounded=args.include_ungrounded)
    if args.limit is not None:
        cases = cases[: max(args.limit, 0)]
    if not cases:
        print("[ERROR] No benchmark cases selected.", file=sys.stderr)
        return 2

    from app.services.retrieval.query_service import QueryService

    # Disable HyDE for the retrieval baseline: it introduces a hidden LLM
    # dependency and would make a retrieval-only score non-reproducible.
    service = QueryService(final_top_k=args.top_k, use_hyde=False)
    rows: list[dict[str, Any]] = []
    for index, case in enumerate(cases, start=1):
        row = await retrieve(service, case, args.top_k, args.rerank)
        rows.append(row)
        state = "ERROR" if row["error"] else f"Hit@5={row['metrics']['hit_rate_at_5']:.0f}"
        print(f"[{index:03d}/{len(cases):03d}] {case.query_id} {state} ({row['latency_ms']:.1f} ms)")

    report = build_report(
        args.dataset,
        cases,
        rows,
        args.top_k,
        args.rerank,
        args.include_ungrounded,
        bootstrap_samples=args.bootstrap_samples,
        model_metadata={
            "embedding_model": getattr(service.embedder, "model_name", None),
            "embedding_backend": getattr(service.embedder, "backend", None),
            "reranker_model": getattr(service.reranker, "model_name", None),
        },
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = report["summary"]
    print("\n=== HistoriAI Retrieval Benchmark v3 ===")
    print(f"Cases: {summary['successful']}/{summary['total']} successful")
    print(f"Hit@5: {summary['hit_rate_at_5']}")
    print(f"Recall@5: {summary['recall_at_5']}")
    print(f"nDCG@10: {summary['ndcg_at_10']}")
    print(f"MRR@10: {summary['mrr_at_10']}")
    print(f"MAP@10: {summary['map_at_10']}")
    print(f"Latency warm p50/p95: {summary['latency_warm_p50_ms']} / {summary['latency_warm_p95_ms']} ms")
    print(f"Cold start: {summary['latency_cold_start_ms']} ms")
    print(f"Report: {args.output}")

    return 0 if summary["errors"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
