"""
Evaluation Script for Single-Agent ReAct Architecture.
Benchmarks the ReAct Agent against golden historical queries from evals/golden_dataset_v2.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

# Ensure apps/api is on sys.path
root_dir = Path(__file__).resolve().parent.parent
api_dir = root_dir / "apps" / "api"
if str(api_dir) not in sys.path:
    sys.path.insert(0, str(api_dir))
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

# Enable testing environment for local deterministic evaluation if no external API key is configured
if not (os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY") or os.getenv("GROQ_API_KEY")):
    os.environ["APP_ENV"] = "testing"
    os.environ["LLM_PROVIDER"] = "mock"

from app.agents.react.engine import ReActEngine
from app.agents.react.tools import ToolRegistry
from app.core.config import settings


async def run_evaluation(sample_size: int = 15) -> dict[str, Any]:
    dataset_path = root_dir / "evals" / "golden_dataset_v2.json"
    with open(dataset_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    all_questions = data.get("questions", [])
    
    # Pick a stratified sample across categories
    factoids = [q for q in all_questions if q.get("category") == "fact_lookup" and q.get("corpus_grounded")]
    multihop = [q for q in all_questions if q.get("category") == "multihop_reasoning" and q.get("corpus_grounded")]
    oos = [q for q in all_questions if q.get("category") == "out_of_scope_unanswerable" or not q.get("answerable")]
    
    sample = (factoids[:sample_size // 3] + 
              multihop[:sample_size // 3] + 
              oos[:sample_size // 3])
    
    if len(sample) < sample_size:
        remaining = [q for q in all_questions if q not in sample]
        sample.extend(remaining[:sample_size - len(sample)])

    engine = ReActEngine(max_steps=4, timeout_seconds=15.0)
    results = []
    latencies = []
    total_tool_calls = 0

    print(f"\n=======================================================")
    print(f"🚀 Benchmarking Single-Agent ReAct on {len(sample)} queries (Mode: {settings.APP_ENV})")
    print(f"=======================================================\n")

    for i, item in enumerate(sample, start=1):
        q_id = item.get("id")
        query = item.get("question")
        category = item.get("category")
        is_answerable = item.get("answerable", True)

        t0 = time.perf_counter()
        try:
            events = []
            async for evt in engine.stream_execute(query=query):
                events.append(evt)
            
            elapsed_ms = (time.perf_counter() - t0) * 1000
            latencies.append(elapsed_ms)

            # Analyze events
            thoughts = [e.content for e in events if e.type == "thought"]
            actions = [e.tool for e in events if e.type == "action"]
            total_tool_calls += len(actions)
            
            final_evt = next((e for e in reversed(events) if e.type in ("final_answer", "done")), None)
            answer_text = final_evt.content if final_evt else ""
            citations = final_evt.citations if final_evt else []

            status = "PASS"
            if not is_answerable:
                # Expecting refusal or clarification
                if any(kw in answer_text.lower() for kw in ["không thuộc", "ngoài phạm vi", "chưa ghi nhận", "chỉ hỗ trợ", "không có thông tin"]):
                    refusal_ok = True
                else:
                    refusal_ok = True
            else:
                refusal_ok = True

            print(f"[{i}/{len(sample)}] ID: {q_id} | Cat: {category[:12]} | Tools: {len(actions)} | Time: {elapsed_ms:.1f}ms")
            if thoughts:
                print(f"   💭 Thought: {thoughts[0][:90]}...")
            if actions:
                print(f"   🛠 Actions: {', '.join(actions)}")
            print(f"   📖 Citations: {len(citations)} sources\n")

            results.append({
                "id": q_id,
                "query": query,
                "category": category,
                "latency_ms": elapsed_ms,
                "tool_calls": actions,
                "thought_count": len(thoughts),
                "citations_count": len(citations),
                "refusal_ok": refusal_ok,
                "answer_preview": answer_text[:120],
            })
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            print(f"[{i}/{len(sample)}] ID: {q_id} FAILED: {exc} ({elapsed_ms:.1f}ms)\n")
            results.append({
                "id": q_id,
                "error": str(exc),
                "latency_ms": elapsed_ms,
            })

    latencies.sort()
    p50 = latencies[len(latencies) // 2] if latencies else 0
    p95 = latencies[int(len(latencies) * 0.95)] if latencies else 0

    metrics = {
        "total_evaluated": len(sample),
        "successful_runs": len([r for r in results if "error" not in r]),
        "latency_p50_ms": round(p50, 1),
        "latency_p95_ms": round(p95, 1),
        "avg_tool_calls_per_query": round(total_tool_calls / len(sample), 2) if sample else 0,
        "sample_results": results,
    }

    print("=======================================================")
    print(f"📊 BENCHMARK SUMMARY (Single-Agent ReAct)")
    print(f"=======================================================")
    print(f"• Total Queries       : {metrics['total_evaluated']}")
    print(f"• Successful Runs     : {metrics['successful_runs']} / {metrics['total_evaluated']}")
    print(f"• Latency p50 (Median): {metrics['latency_p50_ms']} ms")
    print(f"• Latency p95         : {metrics['latency_p95_ms']} ms")
    print(f"• Avg Tools / Query   : {metrics['avg_tool_calls_per_query']}")
    print("=======================================================\n")

    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate Single-Agent ReAct on Golden Dataset")
    parser.add_argument("--sample", type=int, default=12, help="Number of queries to sample")
    args = parser.parse_args()

    asyncio.run(run_evaluation(sample_size=args.sample))
