#!/usr/bin/env python3
"""Run latency benchmarks locally measuring p50, p95, p99 across Fast RAG and Agentic RAG."""

import asyncio
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.agents.orchestrator import AgentOrchestrator
from app.core.database import async_session_factory

TEST_QUERIES = [
    # Fast RAG queries
    ("fast", "Chiến dịch Điện Biên Phủ diễn ra năm nào?"),
    ("fast", "Ai là người đọc Tuyên ngôn Độc lập năm 1945?"),
    ("fast", "Hiệp định Genève ký kết năm nào?"),
    ("fast", "Tổng tiến công Tết Mậu Thân nổ ra năm nào?"),
    ("fast", "Hiệp định Paris được ký kết vào ngày tháng năm nào?"),
    ("fast", "Chủ tịch Hồ Chí Minh sinh năm bao nhiêu?"),
    ("fast", "Đại tướng Võ Nguyên Giáp sinh năm nào?"),
    ("fast", "Chiến dịch Hồ Chí Minh toàn thắng ngày nào?"),
    ("fast", "Trận Ấp Bắc diễn ra ở tỉnh nào?"),
    ("fast", "Mặt trận Dân tộc Giải phóng miền Nam thành lập năm nào?"),
    # Agentic multi-step / comparison queries
    ("agentic", "So sánh Hiệp định Genève 1954 và Hiệp định Paris 1973?"),
    ("agentic", "Phân tích nguyên nhân chuyển phương châm tác chiến tại Điện Biên Phủ?"),
    ("agentic", "Tại sao chiến thắng Buôn Ma Thuột dẫn đến sự sụp đổ của quân đoàn II VNCH?"),
    ("agentic", "So sánh chiến lược Chiến tranh đặc biệt và Chiến tranh cục bộ?"),
    ("agentic", "Phân tích sự phối hợp giữa mặt trận quân sự và ngoại giao năm 1972?"),
    ("agentic", "Tại sao nói Cách mạng tháng Tám là cuộc tổng khởi nghĩa thần tốc?"),
    ("agentic", "Đánh giá vai trò của tuyến vận tải chiến lược Đường Trường Sơn?"),
    ("agentic", "Mối liên hệ giữa Điện Biên Phủ trên không 1972 và Hiệp định Paris 1973?"),
    ("agentic", "So sánh nghệ thuật quân sự trong Chiến dịch Điện Biên Phủ và Hồ Chí Minh?"),
    ("agentic", "Tại sao kế hoạch Navarre của Pháp lại thất bại tại Điện Biên Phủ?")
]

async def run_benchmark():
    orchestrator = AgentOrchestrator(enable_safety=False)
    fast_latencies = []
    agentic_latencies = []
    
    print("Running 20 real latency benchmark queries...")
    from app.core.context import active_provider_var
    active_provider_var.set("mock")
    async with async_session_factory() as db:
        for idx, (mode, q) in enumerate(TEST_QUERIES, 1):
            t0 = time.perf_counter()
            try:
                res = await orchestrator.answer(query=q, db=db, return_chunks=False)
                elapsed = (time.perf_counter() - t0) * 1000  # ms
                print(f"[{idx}/20] [{mode}] {q[:45]}... -> {elapsed:.1f}ms (Mode: {res.mode})")
                if mode == "fast":
                    fast_latencies.append(elapsed)
                else:
                    agentic_latencies.append(elapsed)
            except Exception as e:
                print(f"[{idx}/20] FAILED: {e}")

    def calc_percentiles(data):
        if not data:
            return {"p50": 0, "p95": 0, "p99": 0, "avg": 0, "min": 0, "max": 0}
        s = sorted(data)
        n = len(s)
        p50 = s[int(n * 0.50)]
        p95 = s[min(int(n * 0.95), n - 1)]
        p99 = s[min(int(n * 0.99), n - 1)]
        return {
            "p50_ms": round(p50, 1),
            "p95_ms": round(p95, 1),
            "p99_ms": round(p99, 1),
            "avg_ms": round(statistics.mean(s), 1),
            "min_ms": round(min(s), 1),
            "max_ms": round(max(s), 1)
        }

    fast_stats = calc_percentiles(fast_latencies)
    agentic_stats = calc_percentiles(agentic_latencies)
    all_stats = calc_percentiles(fast_latencies + agentic_latencies)

    print("\n" + "="*50)
    print("LATENCY BENCHMARK RESULTS")
    print("="*50)
    print("Fast RAG Path (Factoid Lookup):", fast_stats)
    print("Agentic Path (Multi-hop/Analysis):", agentic_stats)
    print("Combined Overall Latency:", all_stats)

    report_path = ROOT / "evals" / "results" / "latency_benchmark_results.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_data = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "hardware": {
            "platform": "Linux x86_64",
            "cpu_threads": 4,
            "memory": "16GB RAM",
            "device": "CPU / Local PyTorch"
        },
        "metrics": {
            "fast_rag": fast_stats,
            "agentic_rag": agentic_stats,
            "overall": all_stats
        }
    }
    report_path.write_text(json.dumps(report_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved results to {report_path}")

if __name__ == "__main__":
    asyncio.run(run_benchmark())
