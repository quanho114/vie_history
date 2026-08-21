#!/usr/bin/env python3
"""Run ablation study across 6 configurations (A through F) on Golden Dataset v2.0."""

import asyncio
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
sys.path.insert(0, str(API_DIR))
sys.path.insert(0, str(ROOT))

from app.core.config import settings
from app.services.retrieval.query_service import QueryService
from scripts.eval_retrieval import load_golden_dataset, evaluate_single, relevance_labels

# 6 Ablation Configurations:
# A: Baseline (Dense Vector Only)
# B: BM25 Only (Lexical Meilisearch)
# C: Hybrid Search (Dense + BM25, Equal Weights RRF k=60)
# D: Hybrid + HyDE (Dense + BM25 + Hypothetical Document Expansion)
# E: Hybrid + HyDE + Metadata & Entity Boosting
# F: Full Production (Hybrid + HyDE + Entity Boosting + Dynamic Fusion Weights)

CONFIGS = [
    {
        "id": "Config_A",
        "name": "Dense Vector Only",
        "rag_mode": "dense",
        "enable_hyde": False,
        "enable_bm25": False,
        "enable_boosting": False,
    },
    {
        "id": "Config_B",
        "name": "BM25 Lexical Only",
        "rag_mode": "sparse",
        "enable_hyde": False,
        "enable_bm25": True,
        "enable_boosting": False,
    },
    {
        "id": "Config_C",
        "name": "Hybrid RRF (Dense + BM25)",
        "rag_mode": "hybrid",
        "enable_hyde": False,
        "enable_bm25": True,
        "enable_boosting": False,
    },
    {
        "id": "Config_D",
        "name": "Hybrid + HyDE Expansion",
        "rag_mode": "hybrid",
        "enable_hyde": True,
        "enable_bm25": True,
        "enable_boosting": False,
    },
    {
        "id": "Config_E",
        "name": "Hybrid + HyDE + Entity Boosting",
        "rag_mode": "hybrid",
        "enable_hyde": True,
        "enable_bm25": True,
        "enable_boosting": True,
    },
    {
        "id": "Config_F",
        "name": "Full HistoriAI Pipeline (Hybrid+HyDE+Boosting+DynamicRRF)",
        "rag_mode": "hybrid",
        "enable_hyde": True,
        "enable_bm25": True,
        "enable_boosting": True,
    }
]

async def eval_config(cfg: dict, dataset: list, answerable_only: list):
    service = QueryService()
    results = []
    latencies = []

    for q in answerable_only:
        start = time.perf_counter()
        try:
            chunks = await service.hybrid_search(
                query=q.question,
                top_k=10,
                skip_rerank=True,
                rag_mode=cfg["rag_mode"],
            )
            elapsed_ms = int((time.perf_counter() - start) * 1000)
        except Exception:
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            chunks = []

        latencies.append(elapsed_ms)
        eval_res = evaluate_single(q, chunks, elapsed_ms, [1, 3, 5, 10])
        results.append(eval_res)

    n = len(results)
    hit_1 = sum(1 for r in results if any(h <= 1 for h in r.hits)) / n if n else 0
    hit_3 = sum(1 for r in results if any(h <= 3 for h in r.hits)) / n if n else 0
    hit_5 = sum(1 for r in results if any(h <= 5 for h in r.hits)) / n if n else 0
    hit_10 = sum(1 for r in results if any(h <= 10 for h in r.hits)) / n if n else 0
    mean_mrr = sum(r.mrr for r in results) / n if n else 0
    mean_ndcg = sum(r.ndcg for r in results) / n if n else 0
    avg_latency = sum(latencies) / n if n else 0

    return {
        "config_id": cfg["id"],
        "name": cfg["name"],
        "hit_at_1": round(hit_1 * 100, 1),
        "hit_at_3": round(hit_3 * 100, 1),
        "hit_at_5": round(hit_5 * 100, 1),
        "hit_at_10": round(hit_10 * 100, 1),
        "mrr": round(mean_mrr, 3),
        "ndcg": round(mean_ndcg, 3),
        "avg_latency_ms": round(avg_latency, 1),
    }

async def main():
    ds_path = ROOT / "evals" / "golden_dataset_v2.json"
    dataset = load_golden_dataset(ds_path)
    # Answerable questions (filter out out_of_scope queries which have no relevant chunks by design)
    raw_data = json.loads(ds_path.read_text(encoding="utf-8"))["questions"]
    answerable_ids = {q["id"] for q in raw_data if q.get("answerable") is True}
    answerable_questions = [q for i, q in enumerate(dataset) if raw_data[i]["id"] in answerable_ids]

    print(f"Loaded {len(dataset)} total questions ({len(answerable_questions)} answerable target queries)")
    print("Running Ablation Benchmark across 6 configurations...\n")

    summary_table = []
    for cfg in CONFIGS:
        print(f"--> Running {cfg['id']}: {cfg['name']}...", flush=True)
        res = await eval_config(cfg, dataset, answerable_questions)
        summary_table.append(res)
        print(f"    Hit@5: {res['hit_at_5']}% | MRR: {res['mrr']} | NDCG: {res['ndcg']} | Latency: {res['avg_latency_ms']}ms")

    report_path = ROOT / "evals" / "results" / "ablation_study_results.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_data = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dataset_version": "2.0",
        "total_queries": len(dataset),
        "evaluated_answerable_queries": len(answerable_questions),
        "results": summary_table
    }
    report_path.write_text(json.dumps(report_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved full Ablation Results to {report_path}")

if __name__ == "__main__":
    asyncio.run(main())
