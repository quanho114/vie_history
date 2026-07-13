#!/usr/bin/env python3
"""Agentic V2 acceptance harness (dry-run default; optional live orchestrator).

Examples:
  cd apps/api && source venv/bin/activate
  python ../../evals/benchmark_agentic_v2.py \\
    --dataset ../../evals/agentic_acceptance_set.jsonl \\
    --out ../../evals/agentic_v2_baseline.json

  # Live (needs services + LLM keys):
  python ../../evals/benchmark_agentic_v2.py --live --limit 20
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1] / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

DEFAULT_SMOKE = [
    {"query": "Chiến thắng Điện Biên Phủ năm nào?", "mode": "fast"},
    {"query": "Tại sao Pháp thất bại ở Điện Biên Phủ?", "mode": "adaptive"},
    {"query": "So sánh chiến thuật nhà Trần và Tây Sơn", "mode": "adaptive"},
    {"query": "Xin chào", "mode": "gateway"},
]


def _summarize(rows: list[dict]) -> dict:
    latencies = [r["latency_ms"] for r in rows if r.get("latency_ms") is not None]
    tools = [r.get("tool_call_count") or 0 for r in rows]
    llm = [r.get("llm_compose_calls") or 0 for r in rows]
    cov = [r["citation_coverage"] for r in rows if r.get("citation_coverage") is not None]
    crit = [r.get("unsupported_critical_count") or 0 for r in rows]
    return {
        "n": len(rows),
        "latency_p50_ms": statistics.median(latencies) if latencies else None,
        "latency_mean_ms": round(statistics.mean(latencies), 2) if latencies else None,
        "tool_calls_mean": round(statistics.mean(tools), 3) if tools else 0,
        "llm_compose_mean": round(statistics.mean(llm), 3) if llm else 0,
        "citation_coverage_mean": round(statistics.mean(cov), 4) if cov else None,
        "critical_unsupported_sum": sum(crit),
        "gate_pass_rate": round(sum(1 for r in rows if r.get("gate_pass")) / max(len(rows), 1), 4),
        "abstain_rate": round(
            sum(1 for r in rows if "abstain" in str(r.get("termination_reason") or "")) / max(len(rows), 1),
            4,
        ),
        "by_mode": {},
    }


async def _run_dry(rows_in: list[dict], limit: int | None) -> list[dict]:
    from app.agents.v2.fast_path import run_fast_grounded
    from app.agents.v2.subgoals import decompose_subgoals
    from app.agents.v2.tool_executor import ToolExecutor
    from app.agents.v2.workflow import build_agent_graph

    async def search(arguments):
        q = str(arguments.get("query", ""))
        return [
            {
                "document_id": "doc-1",
                "chunk_id": "c1",
                "content": f"Tư liệu liên quan {q}. Năm 1954 Điện Biên Phủ thắng lợi.",
                "score": 0.9,
                "rerank_score": 0.85,
            }
        ]

    async def compose(query, evidence):
        return f"Trả lời mock về {query}: năm 1954 [S1]."

    async def source_reader(item):
        return item.get("content")

    rows_in = rows_in[:limit] if limit else rows_in
    out = []
    for item in rows_in:
        q = item["query"]
        mode = item.get("mode") or "adaptive"
        t0 = time.perf_counter()
        if mode in {"fast", "fast_rag"}:
            state = await run_fast_grounded(q, hybrid_search=search, compose=compose)
        elif mode == "gateway":
            state = {
                "termination_reason": "gateway_policy",
                "run_metrics": {"tool_call_count": 0, "llm_compose_calls": 0, "gate_pass": True},
                "final_quality_gate": {"pass": True},
            }
        else:
            graph = build_agent_graph(
                executor=ToolExecutor({"hybrid_search": search}),
                composer=compose,
                source_reader=source_reader,
            )
            state = await graph.ainvoke(
                {
                    "original_query": q,
                    "active_query": q,
                    "execution_mode": "deep" if mode == "deep" else "adaptive",
                    "research_questions": decompose_subgoals(q),
                }
            )
        ms = int((time.perf_counter() - t0) * 1000)
        metrics = dict(state.get("run_metrics") or {})
        ver = dict(state.get("verification_result") or {})
        out.append(
            {
                "query": q,
                "mode": mode,
                "latency_ms": ms,
                "tool_call_count": metrics.get("tool_call_count") or state.get("tool_call_count") or 0,
                "llm_compose_calls": metrics.get("llm_compose_calls") or 0,
                "gate_pass": bool((state.get("final_quality_gate") or {}).get("pass")),
                "termination_reason": state.get("termination_reason"),
                "evidence_grade": state.get("evidence_grade") or metrics.get("evidence_grade"),
                "citation_coverage": ver.get("citation_coverage") or metrics.get("citation_coverage"),
                "unsupported_critical_count": ver.get("unsupported_critical_count")
                or metrics.get("unsupported_critical_count")
                or 0,
                "run_metrics": metrics,
            }
        )
    return out


async def _run_live(rows_in: list[dict], limit: int | None) -> list[dict]:
    from unittest.mock import MagicMock

    from app.agents.orchestrator import AgentOrchestrator

    orch = AgentOrchestrator(enable_safety=False)
    rows_in = rows_in[:limit] if limit else rows_in
    out = []
    for item in rows_in:
        q = item["query"]
        mode = item.get("mode")
        t0 = time.perf_counter()
        try:
            res = await orch.answer(q, db=MagicMock(), mode=mode)
            ms = int((time.perf_counter() - t0) * 1000)
            trace = res.trace or {}
            metrics = dict(trace.get("run_metrics") or {})
            ver = dict(trace.get("verification_result") or {})
            out.append(
                {
                    "query": q,
                    "mode": mode or res.mode,
                    "latency_ms": ms,
                    "tool_call_count": metrics.get("tool_call_count") or 0,
                    "llm_compose_calls": metrics.get("llm_compose_calls") or 0,
                    "gate_pass": bool((trace.get("final_quality_gate") or {}).get("pass")),
                    "termination_reason": (trace.get("final_quality_gate") or {}).get("termination_reason"),
                    "evidence_grade": trace.get("evidence_grade"),
                    "citation_coverage": ver.get("citation_coverage"),
                    "unsupported_critical_count": ver.get("unsupported_critical_count") or 0,
                    "answer_preview": (res.answer or "")[:160],
                }
            )
        except Exception as exc:
            out.append({"query": q, "mode": mode, "error": str(exc), "latency_ms": int((time.perf_counter() - t0) * 1000)})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="V2 agentic acceptance harness")
    parser.add_argument("--dataset", type=str, default="")
    parser.add_argument("--out", type=str, default="evals/agentic_v2_baseline.json")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--live", action="store_true", help="Call real AgentOrchestrator")
    parser.add_argument("--dry-run", action="store_true", default=True)
    args = parser.parse_args()

    if args.dataset:
        rows_in = [json.loads(l) for l in Path(args.dataset).read_text(encoding="utf-8").splitlines() if l.strip()]
    else:
        default_set = Path(__file__).resolve().parent / "agentic_acceptance_set.jsonl"
        if default_set.exists():
            rows_in = [json.loads(l) for l in default_set.read_text(encoding="utf-8").splitlines() if l.strip()]
        else:
            rows_in = DEFAULT_SMOKE

    limit = args.limit or None
    if args.live:
        rows = asyncio.run(_run_live(rows_in, limit))
    else:
        rows = asyncio.run(_run_dry(rows_in, limit))

    summary = _summarize([r for r in rows if "error" not in r])
    by_mode: dict[str, list] = {}
    for r in rows:
        by_mode.setdefault(str(r.get("mode")), []).append(r)
    summary["by_mode"] = {m: _summarize([x for x in rs if "error" not in x]) for m, rs in by_mode.items()}

    payload = {"summary": summary, "rows": rows}
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"Wrote {out_path} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
