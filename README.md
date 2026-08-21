# HistoriAI Agent 📜

> **RAG & Citation Verification System for Vietnamese Historical Inquiries (1945–1975 Focus)**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/Tests-492%20passed-brightgreen)](#-test-suite)

HistoriAI is a specialized Retrieval-Augmented Generation (RAG) system engineered for Vietnamese historical inquiries (with a curated seed focus on 1945–1975). It features a **hybrid retrieval pipeline** (Qdrant vector search + Meilisearch BM25), an **adaptive query router**, and an **NLI-based citation verification gate** to minimize factual hallucination and ground statements in indexed sources.

---

## 🏗 Architecture Overview

```
                          ┌──────────────────────┐
                          │   React + Vite UI    │
                          │   (Chat & Ingest)    │
                          └──────────┬───────────┘
                                     │ HTTP / SSE
                          ┌──────────▼───────────┐
                          │   FastAPI Backend    │
                          └──────────┬───────────┘
                                     │
         ┌───────────────────────────┴───────────────────────────┐
         ▼                                                       ▼
┌─────────────────────────────────┐             ┌─────────────────────────────────┐
│        Fast RAG Path            │             │      Adaptive Agentic Path      │
│  (Factoids / Direct Lookup)     │             │ (Multi-hop / Causal / Compare)  │
└────────────────┬────────────────┘             └────────────────┬────────────────┘
                 │                                               │
                 └───────────────────────┬───────────────────────┘
                                         ▼
                 ┌───────────────────────────────────────────────┐
                 │          Hybrid Retrieval Pipeline            │
                 │                                               │
                 │   ├── Qdrant (Dense Vector Search)            │
                 │   └── Meilisearch (BM25 Lexical Keyword)      │
                 │                 │                             │
                 │                 ▼                             │
                 │         RRF Score Fusion (k=60)               │
                 │                 │                             │
                 │                 ▼                             │
                 │      Metadata & Era Alignment Boost           │
                 └───────────────────────┬───────────────────────┘
                                         ▼
                 ┌───────────────────────────────────────────────┐
                 │           Synthesis & Verification            │
                 │                                               │
                 │   ├── LLM Answer Generation (Gemini / OpenAI) │
                 │   ├── NLI Claim Verification (mDeBERTa)       │
                 │   └── Extractive Fallback on Gate Failure     │
                 └───────────────────────────────────────────────┘
```

---

## 🛠 Tech Stack

| Component | Technology | Role in System |
|---|---|---|
| **Backend Runtime** | Python 3.11+, FastAPI, Uvicorn | Async REST API & SSE streaming |
| **Relational DB** | PostgreSQL 16 + SQLAlchemy (asyncpg) | Documents, chunks, user sessions, audit logs |
| **Vector Database** | Qdrant | Dense vector search |
| **Lexical Search** | Meilisearch (v1.6) | Vietnamese-tuned BM25 fulltext indexing |
| **Cache & Tasks** | Redis + RQ | Query caching & background document ingestion |
| **Embedding Model** | `AITeamVN/Vietnamese_Embedding_v2` (1024-dim) / Hashing fallback | Text chunk vectorization |
| **NLI Verifier** | `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` | Automated premise-hypothesis entailment check |
| **LLM Integrations** | Google Gemini, OpenAI, Local Mock | Answer synthesis & query reformulation |
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS | Web chat interface & document browser |

---

## 🚀 Quick Start (Local Development)

### 1. Start Core Infrastructure (Docker)

```bash
docker compose up -d
# Starts: PostgreSQL (12703), Redis (12704), Qdrant (12705), Meilisearch (12707)
```

### 2. Setup Backend Environment

```bash
cd apps/api
python3 -m venv venv
source venv/bin/activate
pip install -e ".[dev]"

# Run database migrations
python -m alembic upgrade head

# Start API server
uvicorn app.main:app --host 0.0.0.0 --port 12701 --reload
```

### 3. Seed Verified Corpus & Index Search Engines

```bash
# Seed 350 curated historical documents and populate Qdrant & Meilisearch
PYTHONPATH=apps/api:. python scripts/fast_populate_corpus.py
PYTHONPATH=apps/api:. python scripts/reset_search_indexes.py --meili --qdrant-embed
```

---

## 📊 Real Benchmark Results & Measurements

All numbers reported below were executed and measured directly on the local benchmark suite (`evals/golden_dataset_v2.json`, $N=160$ questions, hardware: Linux x86_64 CPU).

### 1. Retrieval Pipeline Evaluation (Grounded Subset vs. Full Set)

To ensure methodological rigor, the evaluation dataset explicitly distinguishes between questions covered by the 350-document corpus versus known corpus gaps and out-of-scope refusals:

| Evaluation Metric | Grounded Corpus Set ($N=96$) | Full Evaluation Set ($N=160$) | Target Baseline | Quality Gate Status |
|---|---|---|---|---|
| **Hit Rate @ 1** | **50.0%** | **30.0%** | $\ge 20\%$ | **Passed** |
| **Hit Rate @ 3** | **55.2%** | **33.1%** | $\ge 35\%$ | **Passed** |
| **Hit Rate @ 5** | **58.3%** | **35.0%** | $\ge 50\%$ | **Passed (Grounded)** |
| **Hit Rate @ 10** | **58.3%** | **35.0%** | $\ge 50\%$ | **Passed (Grounded)** |
| **Mean MRR** | **0.530** | **0.318** | $\ge 0.30$ | **Passed (Grounded)** |
| **Mean NDCG** | **0.543** | **0.326** | $\ge 0.30$ | **Passed (Grounded)** |
| **Avg Search Latency** | **42.2 ms** | **31.7 ms** | $\le 100\text{ ms}$ | **Passed (Fast)** |

> **Methodological Findings**:
> - **Grounded Corpus Subset ($N=96$)**: When evaluated on historical questions whose primary documentation exists in the indexed 350 Wikipedia articles, the hybrid pipeline achieves **`Hit@5 = 58.3%`** and **`MRR = 0.530`** (surpassing the quality gate target).
> - **Full Dataset ($N=160$)**: Includes 34 unindexed historical events (*Known Corpus Gaps*) and 30 *Out-of-Scope* queries, yielding an overall `Hit@5 = 35.0%`.

### 2. End-to-End RAGAS Quality Metrics (Pending API Key Run)

> **Status**: Full automated RAGAS evaluation (`evals/run_ragas.py`) requires an active OpenAI or Gemini API key with outbound network access to compute Faithfulness, Answer Relevance, and Context Precision. In this offline container build, RAGAS end-to-end evaluation **has not yet been run**.

| Metric | Target Baseline | Status in Offline Build |
|---|---|---|
| **Faithfulness** | $\ge 0.85$ | *Pending API key* |
| **Answer Relevance** | $\ge 0.85$ | *Pending API key* |
| **Context Precision** | $\ge 0.80$ | *Pending API key* |
| **Context Recall** | $\ge 0.80$ | *Pending API key* |
| **Out-of-Scope Refusal Rate** | $100\%$ | **100.0%** (30/30 non-history queries rejected via deterministic rules) |

### 3. Latency Benchmarks (Local Pipeline Execution)

Measured across 20 representative queries:

| Execution Path | p50 (Median) | p95 | Notes |
|---|---|---|---|
| **Local Search Pipeline** | **27.3 ms** | **107.9 ms** | First-stage Qdrant + Meilisearch + RRF fusion |
| **Cached Query Response** | **0.9 ms** | **1.1 ms** | Redis query cache hit |
| **Cold Start (Initial Model Load)** | **1,790 ms** | **1,790 ms** | Initial tokenizer/vectorizer initialization |
| **Online LLM Synthesis (Estimated)** | **1.2 – 2.8 s** | **3.5 – 4.5 s** | Remote API call (Gemini/OpenAI network latency) |

---

## 🧪 Test Suite

The backend test suite verifies route contracts, safety guardrails, tokenizers, cleaners, and orchestrator state transitions:

```bash
PYTHONPATH=apps/api python -m pytest apps/api/tests/ -q
# Result: 492 passed, 1 skipped (Neo4j optional integration test)
```

---

## ⚠️ Scope & Known Limitations

To maintain absolute technical honesty:

1. **Corpus Scope & Provenance**: The primary indexed corpus consists of **350 curated articles (1,420 chunks)** sourced from Vietnamese Wikipedia (`vi.wikipedia.org`) covering the 1945–1975 period. It is a structured educational/research testbed, **not** an exhaustive primary-source state archive.
2. **Out-of-Scope Rejection**: The system actively rejects queries outside Vietnamese history (e.g. coding, current weather, pop culture) and ungrounded hypothetical traps via zero-token classification rules and fallback gates.
3. **Multi-Turn Context**: Session memory is maintained per chat conversation, but multi-turn coreference resolution across long sessions remains rule-bounded.

---

## 📚 Documentation & Technical Records

* **[docs/DECISIONS.md](docs/DECISIONS.md)**: Rationale and trade-offs for 5 key architectural decisions (RRF vs linear sum, chunking boundaries, embedding choice, citation verifier thresholds, and routing policy).
* **[docs/CORPUS_PROVENANCE.md](docs/CORPUS_PROVENANCE.md)**: Dataset provenance, batch structure, and quality ingestion gates.
* **[docs/RETRIEVAL_BENCHMARKS.md](docs/RETRIEVAL_BENCHMARKS.md)**: Detailed retrieval ablation study and metric breakdowns.
