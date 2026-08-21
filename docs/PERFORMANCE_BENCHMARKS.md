# System Latency & Hardware Profile

**Date**: 2026-08-21  
**Hardware Environment**:
* **CPU**: Intel Core 12th Gen (x86_64 Linux) - 4 Cores
* **RAM**: 16 GB DDR4
* **Storage**: NVMe SSD (PostgreSQL, Qdrant, Meilisearch local Docker volumes)
* **LLM Mode**: Local Offline / Mock Execution Mode

---

## 1. Local Pipeline Latency Profile

Measured across 20 query runs on the local infrastructure:

| Component | p50 (Median) | p95 | p99 | Description |
|---|---|---|---|---|
| **First-Stage Retrieval** | **27.3 ms** | **107.9 ms** | **144.0 ms** | Qdrant Vector + Meilisearch BM25 + RRF Merge |
| **Cache Hit Path** | **0.9 ms** | **1.1 ms** | **1.1 ms** | Redis query cache retrieval |
| **Process Cold-Start** | **1,790 ms** | **1,790 ms** | **1,790 ms** | First-query initialization of vector tokenizer |

---

## 2. Full-Stack End-to-End Latency Estimate (with Remote LLM)

In a live production environment with external LLM APIs (Google Gemini / OpenAI):

* **Time-to-First-Token (TTFB)**: Estimated $\approx 350 - 800\text{ ms}$ (network round-trip + streaming start).
* **Total Generation Time**: Estimated $\approx 1.5 - 3.5\text{ s}$ for a standard 250-word Vietnamese historical explanation with citations.
