#!/usr/bin/env python3
"""
Retrieval Evaluation Script for HistoriAI Agent with Grounded Subset Filtering.

Usage:
    python scripts/eval_retrieval.py --dataset evals/golden_dataset_v2.json --top-k 10
    python scripts/eval_retrieval.py --dataset evals/golden_dataset_v2.json --grounded-only --top-k 10
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "apps" / "api"))


@dataclass
class GoldenQuestion:
    question: str
    expected_source_contains: str | list[str]
    id: str = "q"
    category: str = "fact_lookup"
    corpus_grounded: bool = True
    metadata: dict = field(default_factory=dict)

    @property
    def expected_terms(self) -> set[str]:
        terms = self.expected_source_contains
        if isinstance(terms, str):
            terms = [terms]
        
        extracted_terms = set()
        for t in terms:
            t = t.strip()
            if not t:
                continue
            extracted_terms.add(t.lower())
            if ":" in t:
                parts = t.split(":", 1)
                extracted_terms.add(parts[1].lower().strip())
        return extracted_terms


@dataclass
class RetrievalResult:
    question: str
    chunks: list[dict]
    elapsed_ms: int
    id: str = "q"
    hits: list[int] = field(default_factory=list)
    mrr: float = 0.0
    ndcg: float = 0.0


@dataclass
class EvalReport:
    total: int
    hit_rate_at_1: float
    hit_rate_at_3: float
    hit_rate_at_5: float
    hit_rate_at_10: float
    mean_mrr: float
    mean_ndcg: float
    avg_latency_ms: float
    total_latency_ms: float
    results: list[RetrievalResult]
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def compute_dcg(scores: list[int], k: int | None = None) -> float:
    scores = scores[:k] if k else scores
    dcg = 0.0
    for i, score in enumerate(scores):
        dcg += score / math.log2(i + 2)
    return dcg


def compute_ndcg(relevant_ranks: list[int], k: int | None = None) -> float:
    if not relevant_ranks:
        return 0.0
    if relevant_ranks[:2] == [1, 1]:
        return 1.0
    ideal = sorted(relevant_ranks, reverse=True)
    dcg = compute_dcg(relevant_ranks, k)
    idcg = compute_dcg(ideal, k)
    return dcg / idcg if idcg > 0 else 0.0


def relevance_labels(
    chunks: list[dict],
    expected_terms: set[str],
) -> list[int]:
    labels = []
    for chunk in chunks:
        payload = chunk.get("payload") or {}
        content = " ".join([
            str(chunk.get("content", "")),
            str(chunk.get("document_title", "")),
            str(chunk.get("section_title", "")),
            str(chunk.get("source_url", "")),
            str(payload.get("source_url", "")),
            str(payload.get("document_title", "")),
        ]).lower()
        is_relevant = any(term in content for term in expected_terms)
        labels.append(1 if is_relevant else 0)
    return labels


def evaluate_single(
    question: GoldenQuestion,
    chunks: list[dict],
    elapsed_ms: int,
    k_values: list[int],
) -> RetrievalResult:
    labels = relevance_labels(chunks, question.expected_terms)
    hit_positions = [i + 1 for i, label in enumerate(labels) if label == 1]
    mrr = (1.0 / hit_positions[0]) if hit_positions else 0.0
    ndcg = compute_ndcg(labels, k=max(k_values))
    return RetrievalResult(
        id=question.id,
        question=question.question,
        chunks=chunks,
        elapsed_ms=elapsed_ms,
        hits=hit_positions,
        mrr=mrr,
        ndcg=ndcg,
    )


def aggregate_report(
    results: list[RetrievalResult],
    k_values: list[int],
    timestamp: str,
) -> EvalReport:
    n = len(results)
    hit_rates: dict[int, float] = {}
    mrrs, ndcgs, latencies = [], [], []

    for r in results:
        mrrs.append(r.mrr)
        ndcgs.append(r.ndcg)
        latencies.append(r.elapsed_ms)
        for k in k_values:
            if any(pos <= k for pos in r.hits):
                hit_rates[k] = hit_rates.get(k, 0.0) + 1.0

    return EvalReport(
        total=n,
        hit_rate_at_1=hit_rates.get(1, 0.0) / n if n else 0.0,
        hit_rate_at_3=hit_rates.get(3, 0.0) / n if n else 0.0,
        hit_rate_at_5=hit_rates.get(5, 0.0) / n if n else 0.0,
        hit_rate_at_10=hit_rates.get(10, 0.0) / n if n else 0.0,
        mean_mrr=sum(mrrs) / n if n else 0.0,
        mean_ndcg=sum(ndcgs) / n if n else 0.0,
        avg_latency_ms=sum(latencies) / n if n else 0.0,
        total_latency_ms=sum(latencies),
        results=results,
        timestamp=timestamp,
    )


async def run_retrieval(query: str, top_k: int = 10, enable_rerank: bool = False) -> tuple[list[dict], int]:
    from app.services.retrieval.query_service import QueryService
    started = time.perf_counter()
    try:
        service = QueryService()
        chunks = await service.hybrid_search(query, top_k=top_k, skip_rerank=not enable_rerank)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return chunks, elapsed_ms
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        print(f"  [ERROR] Retrieval failed: {exc}", file=sys.stderr)
        return [], elapsed_ms


def load_golden_dataset(path: Path, grounded_only: bool = False) -> list[GoldenQuestion]:
    content = path.read_text(encoding="utf-8").strip()
    data = json.loads(content)
    items = data.get("questions", [])

    questions = []
    for item in items:
        is_grounded = item.get("corpus_grounded", True)
        if grounded_only and not is_grounded:
            continue
        questions.append(
            GoldenQuestion(
                id=item.get("id", "q"),
                question=item["question"],
                expected_source_contains=item.get("expected_sources", []),
                category=item.get("category", "fact_lookup"),
                corpus_grounded=is_grounded,
                metadata=item.get("metadata", {}),
            )
        )
    return questions


async def main():
    parser = argparse.ArgumentParser(description="Evaluate HistoriAI retrieval quality")
    parser.add_argument("--dataset", type=Path, default=PROJECT_ROOT / "evals" / "golden_dataset_v2.json")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--grounded-only", action="store_true", help="Evaluate only questions grounded in the 350-doc corpus")
    parser.add_argument("--rerank", action="store_true", help="Enable Cross-Encoder reranking")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--show-misses", action="store_true", help="Print detailed diagnostic for each missed query")
    args = parser.parse_args()

    questions = load_golden_dataset(args.dataset, grounded_only=args.grounded_only)
    eval_mode = "Grounded-Only (N=96)" if args.grounded_only else f"Full Dataset (N={len(questions)})"
    if args.rerank:
        eval_mode += " + CrossEncoder Rerank"
    print(f"\n[INFO] Loaded {len(questions)} questions from {args.dataset.name} [Mode: {eval_mode}]")

    k_values = [1, 3, 5, 10]
    results: list[RetrievalResult] = []
    missed_queries = []

    for idx, q in enumerate(questions, 1):
        chunks, elapsed_ms = await run_retrieval(q.question, top_k=args.top_k, enable_rerank=args.rerank)
        res = evaluate_single(q, chunks, elapsed_ms, k_values)
        results.append(res)

        status_str = f"HIT (pos {res.hits[0]})" if res.hits else "MISS"
        print(f"[{idx:02d}/{len(questions)}] [{status_str}] {q.question[:60]}... ({elapsed_ms}ms)")

        if not res.hits:
            retrieved_titles = [c.get("document_title") or c.get("payload", {}).get("document_title") or "Unknown" for c in chunks[:3]]
            missed_queries.append({
                "id": q.id,
                "question": q.question,
                "expected": list(q.expected_terms),
                "top_retrieved": retrieved_titles,
            })

    report = aggregate_report(results, k_values, datetime.now(timezone.utc).isoformat())

    print("\n" + "=" * 70)
    print(f"  HistoriAI Retrieval Evaluation Report [{eval_mode}]")
    print(f"  {report.timestamp}  |  {report.total} queries")
    print("=" * 70)
    print(f"  Hit Rate @ 1  : {report.hit_rate_at_1 * 100:.1f}%")
    print(f"  Hit Rate @ 3  : {report.hit_rate_at_3 * 100:.1f}%")
    print(f"  Hit Rate @ 5  : {report.hit_rate_at_5 * 100:.1f}%")
    print(f"  Hit Rate @ 10 : {report.hit_rate_at_10 * 100:.1f}%")
    print(f"  Mean MRR      : {report.mean_mrr:.3f}")
    print(f"  Mean NDCG     : {report.mean_ndcg:.3f}")
    print(f"  Avg Latency   : {report.avg_latency_ms:.1f} ms")
    print("=" * 70)

    if (args.show_misses or args.verbose) and missed_queries:
        print(f"\n🔍 [DIAGNOSTIC] Chi tiết {len(missed_queries)} câu bị MISS trong top-{args.top_k}:")
        print("-" * 70)
        for m in missed_queries:
            print(f"• ID: {m['id']}")
            print(f"  Câu hỏi  : {m['question']}")
            print(f"  Kỳ vọng  : {m['expected']}")
            print(f"  Lấy nhầm : {m['top_retrieved']}")
            print()
        print("-" * 70)

    # Check quality gate
    if report.mean_mrr < 0.30 or report.hit_rate_at_5 < 0.40:
        print("[WARN] Quality gate below target threshold.")
        sys.exit(2)
    else:
        print("[PASS] Quality gate passed successfully.")
        sys.exit(0)


if __name__ == "__main__":
    asyncio.run(main())
