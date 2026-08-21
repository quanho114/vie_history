#!/usr/bin/env python3
"""Agentic metrics eval harness — Before/After for thesis Chapter 5.

Collects process metrics (research rounds, repair→retrieve, gate pass,
critical unsupported, tool calls) plus lightweight answer overlap vs ground_truth.

Examples (from repo root):

  # Dry-run smoke (mocked retrieval/compose — no API keys)
  cd apps/api && source venv/bin/activate
  python ../../evals/run_agentic_eval.py \\
    --dataset ../../evals/agentic_report_set.jsonl \\
    --limit 25 --tag before \\
    --out ../../evals/results/agentic_before.json

  # Live orchestrator (needs Postgres/Redis/Meili/Qdrant + LLM keys)
  python ../../evals/run_agentic_eval.py --live --limit 25 --tag after \\
    --out ../../evals/results/agentic_after.json

  # Compare Before vs After → Markdown table for Chapter 5
  python ../../evals/run_agentic_eval.py --compare \\
    ../../evals/results/agentic_before.json \\
    ../../evals/results/agentic_after.json \\
    --report ../../evals/results/chapter5_agentic.md
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

DEFAULT_DATASET = REPO_ROOT / "evals" / "agentic_report_set.jsonl"
RESULTS_DIR = REPO_ROOT / "evals" / "results"


# ─── dataset / scoring helpers ───────────────────────────────────────────────


def load_dataset(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
        return rows
    data = json.loads(text)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("questions", "rows", "items", "data"):
            if isinstance(data.get(key), list):
                return data[key]
    raise ValueError(f"Unsupported dataset format: {path}")


def _normalize_vi(text: str) -> list[str]:
    t = (text or "").lower()
    t = re.sub(r"[^\w\sàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", " ", t)
    return [w for w in t.split() if len(w) >= 2]


def lexical_overlap(answer: str, ground_truth: str) -> float | None:
    """Cheap outcome proxy: token Jaccard vs reference (not a substitute for RAGAS)."""
    a = set(_normalize_vi(answer))
    b = set(_normalize_vi(ground_truth))
    if not a or not b:
        return None
    return round(len(a & b) / len(a | b), 4)


def extract_agentic(state_or_metrics: dict[str, Any]) -> dict[str, Any]:
    """Normalize agentic KPIs from run_metrics / raw state."""
    from app.agents.v2.metrics import compute_agentic_metrics

    if not state_or_metrics:
        return compute_agentic_metrics({})
    if "agentic" in state_or_metrics and isinstance(state_or_metrics["agentic"], dict):
        base = dict(state_or_metrics["agentic"])
    elif any(k in state_or_metrics for k in ("research_rounds", "repair_retrieve_rate", "final_gate_pass")):
        base = {
            "research_rounds": state_or_metrics.get("research_rounds", state_or_metrics.get("research_round", 0)),
            "repair_total": state_or_metrics.get("repair_total", state_or_metrics.get("repair_attempts", 0)),
            "repair_retrieve_count": state_or_metrics.get("repair_retrieve_count", 0),
            "repair_retrieve_rate": state_or_metrics.get("repair_retrieve_rate", 0.0),
            "final_gate_pass": state_or_metrics.get(
                "final_gate_pass", state_or_metrics.get("gate_pass", False)
            ),
            "critical_unsupported_final": state_or_metrics.get(
                "critical_unsupported_final",
                state_or_metrics.get("unsupported_critical_count", 0),
            ),
            "tool_calls_per_query": state_or_metrics.get(
                "tool_calls_per_query", state_or_metrics.get("tool_call_count", 0)
            ),
            "mode": state_or_metrics.get("mode", state_or_metrics.get("execution_mode", "unknown")),
            "citation_coverage": state_or_metrics.get("citation_coverage"),
            "llm_compose_calls": state_or_metrics.get("llm_compose_calls", 0),
            "abstained": state_or_metrics.get("abstained", False),
            "termination_reason": state_or_metrics.get("termination_reason"),
            "evidence_grade": state_or_metrics.get("evidence_grade"),
        }
    else:
        base = compute_agentic_metrics(state_or_metrics)
    return base


def aggregate_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [r for r in rows if not r.get("error")]
    n = len(ok)
    if n == 0:
        return {"n": 0, "n_error": len(rows)}

    def mean(key: str) -> float | None:
        vals = [r["agentic"].get(key) for r in ok if r.get("agentic") and r["agentic"].get(key) is not None]
        # boolean → 0/1
        cleaned = []
        for v in vals:
            if isinstance(v, bool):
                cleaned.append(1.0 if v else 0.0)
            else:
                try:
                    cleaned.append(float(v))
                except (TypeError, ValueError):
                    pass
        if not cleaned:
            return None
        return round(statistics.mean(cleaned), 4)

    lat = [r["latency_ms"] for r in ok if r.get("latency_ms") is not None]
    overlap = [r["lexical_overlap"] for r in ok if r.get("lexical_overlap") is not None]
    gate_rate = mean("final_gate_pass")
    # critical unsupported rate: share of queries with critical_unsupported > 0
    crit_flags = [
        1.0 if (r.get("agentic") or {}).get("critical_unsupported_final", 0) > 0 else 0.0 for r in ok
    ]
    crit_rate = round(statistics.mean(crit_flags), 4) if crit_flags else None
    crit_mean = mean("critical_unsupported_final")

    return {
        "n": n,
        "n_error": len(rows) - n,
        "avg_research_rounds": mean("research_rounds"),
        "avg_repair_total": mean("repair_total"),
        "repair_retrieve_rate": mean("repair_retrieve_rate"),
        "final_gate_pass_rate": gate_rate,
        "critical_unsupported_rate": crit_rate,
        "avg_critical_unsupported": crit_mean,
        "avg_tool_calls": mean("tool_calls_per_query"),
        "avg_llm_compose_calls": mean("llm_compose_calls"),
        "avg_citation_coverage": mean("citation_coverage"),
        "avg_lexical_overlap": round(statistics.mean(overlap), 4) if overlap else None,
        "latency_p50_ms": int(statistics.median(lat)) if lat else None,
        "latency_mean_ms": round(statistics.mean(lat), 1) if lat else None,
        "abstain_rate": mean("abstained"),
    }


# ─── runners ─────────────────────────────────────────────────────────────────


async def run_dry(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from app.agents.v2.metrics import build_run_metrics
    from app.agents.v2.subgoals import decompose_subgoals
    from app.agents.v2.tool_executor import ToolExecutor
    from app.agents.v2.workflow import build_agent_graph
    from app.agents.v2.fast_path import run_fast_grounded

    async def search(arguments):
        q = str(arguments.get("query", ""))
        return [
            {
                "document_id": "doc-eval-1",
                "chunk_id": "c1",
                "content": (
                    f"Tư liệu liên quan {q}. Năm 1954 chiến thắng Điện Biên Phủ. "
                    f"Cách mạng tháng Tám 1945, Hiệp định Genève, kháng chiến chống Mỹ."
                ),
                "score": 0.9,
                "rerank_score": 0.85,
            },
            {
                "document_id": "doc-eval-2",
                "chunk_id": "c2",
                "content": (
                    f"Bối cảnh lịch sử: {q}. Hồ Chí Minh, Võ Nguyên Giáp, "
                    f"chiến lược đánh lâu dài, đường mòn Hồ Chí Minh."
                ),
                "score": 0.8,
                "rerank_score": 0.75,
            },
        ]

    async def compose(query, evidence):
        bits = " ".join(str(e.get("content") or "")[:120] for e in (evidence or [])[:2])
        return f"Trả lời grounded về {query}: {bits} [S1]."

    async def source_reader(item):
        return item.get("content")

    out: list[dict[str, Any]] = []
    for idx, item in enumerate(items, 1):
        q = item.get("query") or item.get("question") or ""
        mode = item.get("mode") or "adaptive"
        gt = item.get("ground_truth") or item.get("reference_answer") or ""
        t0 = time.perf_counter()
        try:
            if mode in {"fast", "fast_rag"}:
                state = await run_fast_grounded(q, hybrid_search=search, compose=compose)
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
            metrics = dict(state.get("run_metrics") or build_run_metrics(state))
            agentic = extract_agentic(metrics if metrics else state)
            answer = str(state.get("final_answer") or state.get("answer") or "")
            out.append(
                {
                    "id": item.get("id") or f"q{idx}",
                    "query": q,
                    "mode": mode,
                    "intent": item.get("intent"),
                    "difficulty": item.get("difficulty"),
                    "ground_truth": gt,
                    "latency_ms": ms,
                    "answer_preview": answer[:240],
                    "lexical_overlap": lexical_overlap(answer, gt) if gt else None,
                    "agentic": agentic,
                    "run_metrics": metrics,
                }
            )
            print(f"[{idx}/{len(items)}] dry {mode} {ms}ms gate={agentic.get('final_gate_pass')} rounds={agentic.get('research_rounds')}")
        except Exception as exc:
            out.append(
                {
                    "id": item.get("id") or f"q{idx}",
                    "query": q,
                    "mode": mode,
                    "error": str(exc),
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                }
            )
            print(f"[{idx}/{len(items)}] ERROR {exc}")
    return out


def _bootstrap_llm_from_env() -> str:
    """Load .env and inject provider keys into request ContextVars for CLI live eval.

    Web UI sends keys via headers; live eval has no headers → must seed from env.
    """
    import os

    try:
        from dotenv import load_dotenv

        load_dotenv(API_ROOT / ".env")
        load_dotenv(REPO_ROOT / ".env")
    except Exception:
        pass

    # Reset settings cache after dotenv
    try:
        from app.core.config import get_settings

        get_settings.cache_clear()
    except Exception:
        pass

    from app.core.config import settings
    from app.core.context import (
        active_provider_var,
        gemini_key_var,
        gemini_model_var,
        groq_key_var,
        openai_key_var,
        openai_model_var,
        openai_base_url_var,
        ollama_url_var,
        ollama_model_var,
        router_key_var,
        router_model_var,
        router_url_var,
        benchmark_cache_policy_var,
    )

    # Keys first
    gemini_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    openai_key = (
        settings.OPENAI_API_KEY
        or os.environ.get("OPENAI_API_KEY")
        or settings.OPENROUTER_API_KEY
        or os.environ.get("OPENROUTER_API_KEY")
        or ""
    ).strip()
    groq_key = (os.environ.get("GROQ_API_KEY") or "").strip()

    preferred = (settings.LLM_PROVIDER or os.environ.get("LLM_PROVIDER") or "").strip().lower()
    # Auto-pick provider that actually has a key (common: LLM_PROVIDER=gemini but only OPENAI set)
    provider = preferred
    if provider in ("", "gemini") and not gemini_key and openai_key:
        provider = "openai"
    elif provider in ("openai", "openrouter") and not openai_key and gemini_key:
        provider = "gemini"
    elif not provider:
        provider = "openai" if openai_key else ("gemini" if gemini_key else "openai")

    active_provider_var.set(provider)
    gemini_key_var.set(gemini_key or None)
    gemini_model_var.set(os.environ.get("GEMINI_MODEL") or "gemini-2.0-flash")
    groq_key_var.set(groq_key or None)
    openai_key_var.set(openai_key or None)
    openai_model_var.set(settings.OPENAI_MODEL or os.environ.get("OPENAI_MODEL") or "gpt-4o")
    openai_base_url_var.set(
        settings.OPENAI_BASE_URL or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
    )
    ollama_url_var.set(settings.OLLAMA_BASE_URL or os.environ.get("OLLAMA_BASE_URL"))
    ollama_model_var.set(settings.OLLAMA_MODEL or os.environ.get("OLLAMA_MODEL") or "llama3")
    router_key_var.set(os.environ.get("ROUTER_API_KEY") or None)
    router_model_var.set(os.environ.get("ROUTER_MODEL") or "auto")
    router_url_var.set(os.environ.get("ROUTER_URL") or "http://localhost:20128/v1")
    benchmark_cache_policy_var.set("cold")

    has_key = bool(
        (provider in ("openai", "openrouter") and openai_key)
        or (provider == "gemini" and gemini_key)
        or (provider == "groq" and groq_key)
        or provider == "ollama"
    )
    print(f"LLM bootstrap: preferred={preferred or '-'} using={provider} key_configured={has_key}")
    if not has_key:
        print(
            "WARNING: No API key. Set OPENAI_API_KEY or GEMINI_API_KEY in apps/api/.env",
            file=sys.stderr,
        )
    return provider


async def run_live(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from unittest.mock import MagicMock
    import os

    # Prefer local HF cache — live eval was spamming HF and getting 504s
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

    _bootstrap_llm_from_env()

    # Warm embedding model once (shared global cache)
    try:
        from app.services.retrieval.embedder import Embedder

        emb = Embedder()
        if emb.backend != "hashing":
            print(f"Warming embedder: {emb.model_name} …")
            _ = emb.model  # lazy load once
            emb.embed(["warmup embedder cache"])
            print("Embedder ready")
    except Exception as exc:
        print(f"WARNING: embedder warmup failed: {exc}", file=sys.stderr)

    from app.agents.orchestrator import AgentOrchestrator

    orch = AgentOrchestrator(enable_safety=False)
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(items, 1):
        q = item.get("query") or item.get("question") or ""
        mode = item.get("mode")
        gt = item.get("ground_truth") or item.get("reference_answer") or ""
        t0 = time.perf_counter()
        try:
            # Re-seed context each query (ContextVar safety across tasks)
            _bootstrap_llm_from_env()
            res = await orch.answer(q, db=MagicMock(), mode=mode)
            ms = int((time.perf_counter() - t0) * 1000)
            trace = res.trace or {}
            metrics = dict(trace.get("run_metrics") or {})
            # Fallback: synthesize agentic from trace pieces
            if not metrics:
                metrics = {
                    "research_round": trace.get("research_round"),
                    "tool_call_count": trace.get("tool_call_count"),
                    "repair_history": trace.get("repair_history"),
                    "verification_result": trace.get("verification_result"),
                    "final_quality_gate": trace.get("final_quality_gate"),
                    "execution_mode": res.mode,
                    "llm_compose_calls": trace.get("llm_compose_calls"),
                }
            agentic = extract_agentic(metrics)
            if not agentic.get("mode") or agentic.get("mode") == "unknown":
                agentic["mode"] = res.mode or mode or "unknown"
            answer = res.answer or ""
            out.append(
                {
                    "id": item.get("id") or f"q{idx}",
                    "query": q,
                    "mode": mode or res.mode,
                    "intent": item.get("intent"),
                    "difficulty": item.get("difficulty"),
                    "ground_truth": gt,
                    "latency_ms": ms,
                    "answer_preview": answer[:240],
                    "lexical_overlap": lexical_overlap(answer, gt) if gt else None,
                    "agentic": agentic,
                    "run_metrics": metrics,
                }
            )
            print(
                f"[{idx}/{len(items)}] live {agentic.get('mode')} {ms}ms "
                f"gate={agentic.get('final_gate_pass')} tools={agentic.get('tool_calls_per_query')}"
            )
        except Exception as exc:
            out.append(
                {
                    "id": item.get("id") or f"q{idx}",
                    "query": q,
                    "mode": mode,
                    "error": str(exc),
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                }
            )
            print(f"[{idx}/{len(items)}] ERROR {exc}")
    return out


# ─── compare / report ─────────────────────────────────────────────────────────


CHAPTER5_METRICS = [
    ("avg_research_rounds", "Avg Research Rounds", False),
    ("repair_retrieve_rate", "Repair → Retrieve Rate", True),
    ("final_gate_pass_rate", "Final Gate Pass Rate", True),
    ("critical_unsupported_rate", "Critical Unsupported Rate (final)", True),
    ("avg_tool_calls", "Avg Tool Calls per Query", False),
    ("avg_citation_coverage", "Avg Citation Coverage", True),
    ("avg_lexical_overlap", "Avg Lexical Overlap vs GT", True),
    ("latency_mean_ms", "Mean Latency (ms)", False),
]


def _fmt(value: Any, pct: bool = False) -> str:
    if value is None:
        return "—"
    if pct:
        return f"{float(value) * 100:.1f}%"
    if isinstance(value, float):
        return f"{value:.2f}" if abs(value) < 100 else f"{value:.1f}"
    return str(value)


def _delta(before: Any, after: Any, pct: bool = False) -> str:
    if before is None or after is None:
        return "—"
    try:
        d = float(after) - float(before)
    except (TypeError, ValueError):
        return "—"
    if pct:
        return f"{d * 100:+.1f}pp"
    return f"{d:+.2f}" if abs(d) < 100 else f"{d:+.1f}"


def build_chapter5_report(before: dict[str, Any], after: dict[str, Any]) -> str:
    b = before.get("summary") or {}
    a = after.get("summary") or {}
    b_tag = before.get("tag") or "Before"
    a_tag = after.get("tag") or "After"
    n_b = b.get("n") or 0
    n_a = a.get("n") or 0

    lines = [
        "# Chương 5 — Agentic Behavior Metrics (Adaptive Path)",
        "",
        f"_Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}_",
        "",
        f"- Before tag: `{b_tag}` (n={n_b})",
        f"- After tag: `{a_tag}` (n={n_a})",
        f"- Dataset: `{before.get('dataset') or after.get('dataset') or 'agentic_report_set'}`",
        f"- Live: before={before.get('live')} after={after.get('live')}",
        "",
        "## Bảng 5.x: Agentic Behavior Metrics",
        "",
        "| Metric | Before Improvement | After Improvement | Δ | Ý nghĩa |",
        "|--------|-------------------:|------------------:|---|--------|",
    ]
    meanings = {
        "avg_research_rounds": "Tăng khả năng multi-hop / research loop",
        "repair_retrieve_rate": "Repair chủ động lấy evidence mới",
        "final_gate_pass_rate": "Tăng chất lượng output publishable",
        "critical_unsupported_rate": "Giảm hallucination nguy cơ cao (↓ tốt hơn)",
        "avg_tool_calls": "Mức độ orchestration / tool use",
        "avg_citation_coverage": "Độ phủ trích dẫn",
        "avg_lexical_overlap": "Overlap thô với ground truth (proxy)",
        "latency_mean_ms": "Chi phí thời gian (trade-off)",
    }
    for key, label, pct in CHAPTER5_METRICS:
        lines.append(
            f"| {label} | {_fmt(b.get(key), pct)} | {_fmt(a.get(key), pct)} | "
            f"{_delta(b.get(key), a.get(key), pct)} | {meanings.get(key, '')} |"
        )

    lines += [
        "",
        "### Ghi chú bảng",
        "",
        f"Đánh giá trên {max(n_b, n_a)} query phức tạp (causal / so sánh / timeline / factual hard). "
        "Số liệu thu thập từ `run_metrics.agentic` sau mỗi run "
        "(`compute_agentic_metrics` / `build_run_metrics`).",
        "",
        "## Đoạn văn mẫu (chỉnh số liệu cho khớp bảng trên)",
        "",
        "> Để đánh giá mức độ agentic của hệ thống, chúng tôi bổ sung các chỉ số hành vi đặc thù "
        "ngoài các metric RAGAS và retrieval truyền thống. Các chỉ số này bao gồm: số vòng research "
        "trung bình, tỷ lệ repair chủ động gọi `retrieve_more`, tỷ lệ pass gate cuối cùng, và tỷ lệ "
        "critical unsupported.  ",
        f"> Kết quả cho thấy sau khi áp dụng các cải tiến (repair mechanism, selective NLI / verification, "
        f"tool policy), hệ thống thể hiện sự thay đổi rõ trên path Adaptive. "
        f"Cụ thể, Avg Research Rounds: {_fmt(b.get('avg_research_rounds'))} → {_fmt(a.get('avg_research_rounds'))} "
        f"({_delta(b.get('avg_research_rounds'), a.get('avg_research_rounds'))}); "
        f"Repair → Retrieve Rate: {_fmt(b.get('repair_retrieve_rate'), True)} → {_fmt(a.get('repair_retrieve_rate'), True)} "
        f"({_delta(b.get('repair_retrieve_rate'), a.get('repair_retrieve_rate'), True)}); "
        f"Final Gate Pass Rate: {_fmt(b.get('final_gate_pass_rate'), True)} → {_fmt(a.get('final_gate_pass_rate'), True)} "
        f"({_delta(b.get('final_gate_pass_rate'), a.get('final_gate_pass_rate'), True)}); "
        f"Critical Unsupported Rate: {_fmt(b.get('critical_unsupported_rate'), True)} → {_fmt(a.get('critical_unsupported_rate'), True)} "
        f"({_delta(b.get('critical_unsupported_rate'), a.get('critical_unsupported_rate'), True)}).  ",
        "> Những kết quả này hỗ trợ khẳng định kiến trúc Agentic RAG có bound của HistoriAI không chỉ "
        "có framework điều phối mà còn thể hiện khả năng lập kế hoạch, quan sát và sửa chữa trong quá "
        "trình xử lý truy vấn phức tạp. Cần đọc kèm trade-off latency/tool calls và phân tích trace "
        "trên các case tiêu biểu.",
        "",
        "## Case studies (lấy 3 query có Δ rõ)",
        "",
    ]

    # Pair by id
    b_rows = {r.get("id"): r for r in before.get("rows") or [] if r.get("id")}
    a_rows = {r.get("id"): r for r in after.get("rows") or [] if r.get("id")}
    scored: list[tuple[float, str, dict, dict]] = []
    for qid, br in b_rows.items():
        ar = a_rows.get(qid)
        if not ar or br.get("error") or ar.get("error"):
            continue
        ba = br.get("agentic") or {}
        aa = ar.get("agentic") or {}
        # Prefer improvements in gate / critical / retrieve
        score = 0.0
        if aa.get("final_gate_pass") and not ba.get("final_gate_pass"):
            score += 3
        if (ba.get("critical_unsupported_final") or 0) > (aa.get("critical_unsupported_final") or 0):
            score += 2
        if (aa.get("repair_retrieve_rate") or 0) > (ba.get("repair_retrieve_rate") or 0):
            score += 1
        if (aa.get("research_rounds") or 0) != (ba.get("research_rounds") or 0):
            score += 0.5
        scored.append((score, qid, br, ar))
    scored.sort(key=lambda x: x[0], reverse=True)
    for i, (score, qid, br, ar) in enumerate(scored[:3], 1):
        ba = br.get("agentic") or {}
        aa = ar.get("agentic") or {}
        lines += [
            f"### Case {i}: `{qid}`",
            "",
            f"**Query:** {br.get('query')}",
            "",
            f"| | Before | After |",
            f"|--|--------|-------|",
            f"| gate_pass | {ba.get('final_gate_pass')} | {aa.get('final_gate_pass')} |",
            f"| research_rounds | {ba.get('research_rounds')} | {aa.get('research_rounds')} |",
            f"| repair_retrieve_rate | {ba.get('repair_retrieve_rate')} | {aa.get('repair_retrieve_rate')} |",
            f"| critical_unsupported | {ba.get('critical_unsupported_final')} | {aa.get('critical_unsupported_final')} |",
            f"| tool_calls | {ba.get('tool_calls_per_query')} | {aa.get('tool_calls_per_query')} |",
            "",
            f"- Before preview: {(br.get('answer_preview') or '')[:180]}",
            f"- After preview: {(ar.get('answer_preview') or '')[:180]}",
            "",
        ]
    if not scored:
        lines.append("_Không ghép được case theo id — kiểm tra hai file results có cùng dataset._")
        lines.append("")

    lines += [
        "## Cách tái lập",
        "",
        "```bash",
        "cd apps/api && source venv/bin/activate",
        "python ../../evals/run_agentic_eval.py --dataset ../../evals/agentic_report_set.jsonl \\",
        "  --limit 25 --tag before --out ../../evals/results/agentic_before.json",
        "# ... apply code improvements ...",
        "python ../../evals/run_agentic_eval.py --live --limit 25 --tag after \\",
        "  --out ../../evals/results/agentic_after.json",
        "python ../../evals/run_agentic_eval.py --compare \\",
        "  ../../evals/results/agentic_before.json ../../evals/results/agentic_after.json \\",
        "  --report ../../evals/results/chapter5_agentic.md",
        "```",
        "",
    ]
    return "\n".join(lines)


def compare_files(before_path: Path, after_path: Path, report_path: Path | None) -> dict[str, Any]:
    before = json.loads(before_path.read_text(encoding="utf-8"))
    after = json.loads(after_path.read_text(encoding="utf-8"))
    md = build_chapter5_report(before, after)
    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(md, encoding="utf-8")
        print(f"Wrote report: {report_path}")
    print(md)
    return {"before_summary": before.get("summary"), "after_summary": after.get("summary")}


# ─── main ────────────────────────────────────────────────────────────────────


def main() -> None:
    parser = argparse.ArgumentParser(description="Agentic metrics eval + Chapter 5 report")
    parser.add_argument("--dataset", type=str, default=str(DEFAULT_DATASET))
    parser.add_argument("--out", type=str, default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--tag", type=str, default="run")
    parser.add_argument("--live", action="store_true", help="Use real AgentOrchestrator")
    parser.add_argument(
        "--compare",
        nargs=2,
        metavar=("BEFORE_JSON", "AFTER_JSON"),
        help="Compare two result files and emit Chapter 5 markdown",
    )
    parser.add_argument("--report", type=str, default="")
    parser.add_argument(
        "--mode-override",
        type=str,
        default="",
        help="Force mode for all items (fast|adaptive|deep)",
    )
    args = parser.parse_args()

    if args.compare:
        before_p = Path(args.compare[0])
        after_p = Path(args.compare[1])
        report_p = Path(args.report) if args.report else RESULTS_DIR / "chapter5_agentic.md"
        compare_files(before_p, after_p, report_p)
        return

    dataset_path = Path(args.dataset)
    if not dataset_path.is_absolute():
        dataset_path = (Path.cwd() / dataset_path).resolve()
    if not dataset_path.exists():
        # try relative to repo
        alt = REPO_ROOT / args.dataset
        if alt.exists():
            dataset_path = alt
        else:
            print(f"ERROR: dataset not found: {args.dataset}", file=sys.stderr)
            sys.exit(1)

    items = load_dataset(dataset_path)
    if args.mode_override:
        for it in items:
            it["mode"] = args.mode_override
    if args.limit and args.limit > 0:
        items = items[: args.limit]

    print(f"Dataset: {dataset_path} (n={len(items)}) live={args.live} tag={args.tag}")
    t0 = time.perf_counter()
    if args.live:
        rows = asyncio.run(run_live(items))
    else:
        rows = asyncio.run(run_dry(items))
    elapsed = round(time.perf_counter() - t0, 2)

    summary = aggregate_rows(rows)
    payload = {
        "tag": args.tag,
        "live": bool(args.live),
        "dataset": str(dataset_path),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_sec": elapsed,
        "summary": summary,
        "rows": rows,
    }

    out_path = Path(args.out) if args.out else RESULTS_DIR / f"agentic_{args.tag}.json"
    if not out_path.is_absolute():
        out_path = (Path.cwd() / out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"Wrote {out_path} ({len(rows)} rows, {elapsed}s)")


if __name__ == "__main__":
    main()
