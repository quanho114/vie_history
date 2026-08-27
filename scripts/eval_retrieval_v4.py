#!/usr/bin/env python3
"""Evaluate retrieval against the frozen document-ID benchmark v4 manifest.

The manifest is intentionally still marked ``draft_silver_qrels`` until a
human reviews multi-hop relevance and unmatched source labels.  This runner
keeps dev/test scoring separate so tuning cannot silently consume the holdout.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "apps" / "api"))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from eval_retrieval_v3 import (
    bootstrap_confidence_intervals,
    deduplicate_documents,
    document_id,
    document_title,
    mean_metrics,
    percentile,
)

DEFAULT_MANIFEST = PROJECT_ROOT / "evals" / "benchmark_v4_manifest.json"


@dataclass(frozen=True)
class ManifestCase:
    query_id: str
    question: str
    category: str
    difficulty: str
    split: str
    qrel_ids: frozenset[str]
    unmatched_sources: tuple[str, ...]


def load_manifest(path: Path, split: str) -> list[ManifestCase]:
    """Load one split while preserving unresolved qrel metadata."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    cases: list[ManifestCase] = []
    for item in payload.get("cases", []):
        if split != "all" and item.get("split") != split:
            continue
        qrels = item.get("qrels") or {}
        cases.append(
            ManifestCase(
                query_id=str(item.get("id", "unknown")),
                question=str(item.get("question", "")),
                category=str(item.get("category", "unknown")),
                difficulty=str(item.get("difficulty", "unknown")),
                split=str(item.get("split", "unknown")),
                qrel_ids=frozenset(str(value) for value in qrels.get("silver_relevant_document_ids", [])),
                unmatched_sources=tuple(str(value) for value in qrels.get("unmatched_expected_sources", [])),
            )
        )
    return cases


def query_metrics(labels: list[int], qrel_count: int) -> dict[str, float]:
    """Compute the same ranking metrics as v3, using document IDs as qrels."""
    import math

    def dcg(values: list[int]) -> float:
        return sum((2**label - 1) / math.log2(index + 2) for index, label in enumerate(values))

    metrics: dict[str, float] = {}
    for k in (1, 3, 5, 10):
        values = labels[:k]
        hits = sum(values)
        ideal = [1] * min(qrel_count, k)
        ideal_dcg = dcg(ideal)
        metrics[f"hit_rate_at_{k}"] = float(hits > 0)
        metrics[f"precision_at_{k}"] = hits / k
        metrics[f"recall_at_{k}"] = hits / qrel_count if qrel_count else 0.0
        metrics[f"ndcg_at_{k}"] = dcg(values) / ideal_dcg if ideal_dcg else 0.0

    metrics["mrr_at_10"] = next(
        (1.0 / index for index, label in enumerate(labels[:10], start=1) if label),
        0.0,
    )
    hits = 0
    precision_sum = 0.0
    for index, label in enumerate(labels[:10], start=1):
        if label:
            hits += 1
            precision_sum += hits / index
    metrics["map_at_10"] = precision_sum / min(qrel_count, 10) if qrel_count else 0.0
    return metrics


async def retrieve(service: Any, case: ManifestCase, top_k: int) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        chunks = await service.hybrid_search(case.question, top_k=top_k, skip_rerank=True)
        elapsed_ms = (time.perf_counter() - started) * 1000
        results = deduplicate_documents(chunks)
        labels = [1 if document_id(result) in case.qrel_ids else 0 for result in results]
        return {
            "id": case.query_id,
            "question": case.question,
            "category": case.category,
            "difficulty": case.difficulty,
            "split": case.split,
            "qrel_count": len(case.qrel_ids),
            "unmatched_expected_sources": list(case.unmatched_sources),
            "retrieved_documents": [document_title(result) for result in results],
            "retrieved_document_ids": [document_id(result) for result in results],
            "labels": labels,
            "metrics": query_metrics(labels, len(case.qrel_ids)),
            "latency_ms": round(elapsed_ms, 3),
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001 - record each failed case
        elapsed_ms = (time.perf_counter() - started) * 1000
        return {
            "id": case.query_id,
            "question": case.question,
            "category": case.category,
            "difficulty": case.difficulty,
            "split": case.split,
            "qrel_count": len(case.qrel_ids),
            "unmatched_expected_sources": list(case.unmatched_sources),
            "retrieved_documents": [],
            "retrieved_document_ids": [],
            "labels": [],
            "metrics": query_metrics([], len(case.qrel_ids)),
            "latency_ms": round(elapsed_ms, 3),
            "error": f"{type(exc).__name__}: {exc}",
        }


def build_report(manifest_path: Path, cases: list[ManifestCase], rows: list[dict[str, Any]], split: str, top_k: int) -> dict[str, Any]:
    successful = [row for row in rows if row["error"] is None and row["qrel_count"] > 0]
    latencies = [float(row["latency_ms"]) for row in rows]
    warm_latencies = latencies[1:] if len(latencies) > 1 else []
    categories: dict[str, list[dict[str, Any]]] = {}
    for row in successful:
        categories.setdefault(row["category"], []).append(row["metrics"])

    return {
        "protocol": "historiai-retrieval-benchmark-v4",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "manifest": {
            "path": str(manifest_path.relative_to(PROJECT_ROOT)),
            "sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            "split": split,
            "qrels_human_reviewed": False,
        },
        "retrieval": {"top_k": top_k, "rerank": False, "hyde": False, "document_deduplication": True},
        "summary": {
            "total": len(rows),
            "successful": len(successful),
            "errors": sum(row["error"] is not None for row in rows),
            "unresolved_qrel_cases": sum(not row["qrel_count"] for row in rows),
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
            "samples": 2000,
            "seed": 42,
            "metrics": bootstrap_confidence_intervals(successful),
        },
        "by_category": {
            category: {"count": len(metrics), **mean_metrics(metrics)}
            for category, metrics in sorted(categories.items())
        },
        "details": rows,
    }


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run HistoriAI retrieval benchmark v4")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--split", choices=("dev", "test", "all"), default="test")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--top-k", type=int, default=10)
    args = parser.parse_args()
    if args.top_k <= 0:
        parser.error("--top-k must be positive")

    cases = load_manifest(args.manifest, args.split)
    if not cases:
        print("[ERROR] No benchmark cases selected.", file=sys.stderr)
        return 2

    from app.services.retrieval.query_service import QueryService

    service = QueryService(final_top_k=args.top_k, use_hyde=False)
    rows: list[dict[str, Any]] = []
    for index, case in enumerate(cases, start=1):
        row = await retrieve(service, case, args.top_k)
        rows.append(row)
        state = "ERROR" if row["error"] else f"Hit@5={row['metrics']['hit_rate_at_5']:.0f}"
        print(f"[{index:03d}/{len(cases):03d}] {case.query_id} {state} ({row['latency_ms']:.1f} ms)")

    report = build_report(args.manifest, cases, rows, args.split, args.top_k)
    output = args.output or PROJECT_ROOT / "evals" / "results" / f"retrieval_benchmark_v4_{args.split}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = report["summary"]
    print(f"\n=== HistoriAI Retrieval Benchmark v4 ({args.split}) ===")
    print(f"Cases: {summary['successful']}/{summary['total']} scored")
    print(f"Hit@5: {summary['hit_rate_at_5']}")
    print(f"Recall@5: {summary['recall_at_5']}")
    print(f"nDCG@10: {summary['ndcg_at_10']}")
    print(f"MRR@10: {summary['mrr_at_10']}")
    print(f"Report: {output}")
    return 0 if summary["errors"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
