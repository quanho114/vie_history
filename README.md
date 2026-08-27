# HistoriAI Agent 📜

> **RAG & Citation Verification System for Vietnamese Historical Inquiries (1945–1975 Focus)**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/Tests-run%20in%20CI-blue)](#-test-suite)

HistoriAI is a specialized Retrieval-Augmented Generation (RAG) system engineered for Vietnamese historical inquiries (with a curated seed focus on 1945–1975). The current default is a bounded **ReAct agent** with hybrid retrieval (Qdrant vector search + Meilisearch BM25), safe progress events, and citation verification. The legacy Gateway/V2 graph remains available only for explicit non-default workflows; NLI verification is optional and disabled by default.

Runtime baseline in the checked-in development environment: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions), `DEFAULT_AGENT_MODE=react`, and `ENABLE_NLI_VERIFICATION=false`.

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
│          ReAct Agent            │             │     Explicit V2 Graph Path     │
│ (default, bounded tool loop)    │             │ (adaptive/deep opt-in only)     │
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
                 │   ├── Optional NLI Claim Verification         │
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
| **Cache & Tasks** | Redis + in-process sequential queue (RQ/Arq adapters retained) | Query caching & background document ingestion |
| **Embedding Model** | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384-dim, current `.env`) | Text chunk vectorization |
| **NLI Verifier** | `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` (optional) | Offline/deep verification when explicitly enabled |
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

## 📊 Reproducible Retrieval Benchmark

The canonical protocol is `scripts/eval_retrieval_v3.py`. It evaluates the 96
corpus-grounded questions in `evals/golden_dataset_v2.json`; the remaining 64
cases are corpus-gap or out-of-scope checks and are not mixed into ranking
quality. The production retrieval path now combines broad hybrid retrieval
with short, focused historical-alias BM25 searches before RRF fusion.

The qrels are explicitly marked as **silver title qrels**: expected source
titles are matched with exact normalized document titles, without substring or
fuzzy matching, and have not yet received independent human annotation. These
are credible internal engineering measurements, not a claim of state-of-the-art
performance.

Run it with:

```bash
GIT_COMMIT=$(git rev-parse HEAD) \\
  .venv/bin/python scripts/eval_retrieval_v3.py \\
  --output /tmp/historiai-retrieval-v3.json
```

Measured on 2026-08-27 with 96/96 successful queries, embedding model
`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, HyDE disabled,
document deduplication enabled, and deterministic bootstrap intervals:

| Metric | Hybrid v3 | Bootstrap 95% interval |
|---|---:|---:|
| **Hit Rate @ 5** | **83.3%** | 76.0–89.6% |
| **Recall @ 5** | **72.9%** | 65.1–80.2% |
| **nDCG @ 10** | **72.8%** | 65.4–79.8% |
| **MRR @ 10** | **79.0%** | 71.9–87.3% |
| **MAP @ 10** | **69.4%** | 61.6–76.7% |

Warm retrieval latency was **27.9 ms p50 / 67.4 ms p95**. The first request
included model initialization and took **12.5 s cold-start**; it is reported
separately rather than hidden in the warm SLA.

The anchor, focused-alias, and punctuation-safe title-filter changes improved
the same protocol from the previous **66.7% to 83.3% Hit@5 (+16.7 percentage
points)**. A separate full reranker run using the
cached `mDeBERTa` fallback scored **64.6% Hit@5** with **175.5 ms warm p95**,
so it is not used as the primary benchmark claim until the intended Vietnamese
reranker loads successfully.

Benchmark v4 freezes document-ID qrels and a deterministic stratified dev/test
split. The current draft manifest is not yet human-reviewed; its post-hoc
20-case test split scored **80.0% Hit@5** and dev scored **84.2%**. Because the
earlier v3 tuning used the aggregate 96-case source set, this test score is a
sanity check, not a clean held-out claim. Re-run it with:

```bash
.venv/bin/python scripts/build_benchmark_v4.py
.venv/bin/python scripts/eval_retrieval_v4.py --split test \\
  --output /tmp/historiai-retrieval-v4-test.json
```

These are internal silver-qrel measurements, suitable for a CV only when
labeled with the dataset size, split, model, post-hoc status, and qrel-review
status; they are not an external SOTA comparison.

The benchmark reports standard retrieval metrics (Hit@k, Precision@k, Recall@k,
nDCG@k, MRR@10, MAP@10), per-category breakdowns, errors, dataset hash, model
metadata, and uncertainty intervals. The custom script
`evals/run_real_ragas_9router.py` is an LLM-judge harness, **not the official
RAGAS package**, and is not used for the retrieval numbers above.

---

## 🧪 Test Suite

The backend test suite verifies route contracts, safety guardrails, tokenizers, cleaners, and fail-closed orchestrator state transitions:

```bash
PYTHONPATH=apps/api .venv/bin/python -m pytest apps/api/tests/ -q
# The full count is intentionally maintained by CI as tests evolve.
# Retrieval/benchmark-focused gate on 2026-08-27: 30 passed.
```

---

## ⚠️ Scope & Known Limitations

To maintain absolute technical honesty:

1. **Corpus Scope & Provenance**: The current local rebuild snapshot contains **390 documents and 390 chunks** in PostgreSQL, mirrored one-for-one into Qdrant and Meilisearch. It is a structured educational/research testbed, **not** an exhaustive primary-source state archive.
2. **Out-of-Scope Rejection**: The system actively rejects queries outside Vietnamese history (e.g. coding, current weather, pop culture) and ungrounded hypothetical traps via zero-token classification rules and fallback gates.
3. **Multi-Turn Context**: Session memory is maintained per chat conversation, but multi-turn coreference resolution across long sessions remains rule-bounded.

---

## 📚 Documentation & Technical Records

* **[docs/DECISIONS.md](docs/DECISIONS.md)**: Rationale and trade-offs for 5 key architectural decisions (RRF vs linear sum, chunking boundaries, embedding choice, citation verifier thresholds, and routing policy).
* **[docs/CORPUS_PROVENANCE.md](docs/CORPUS_PROVENANCE.md)**: Dataset provenance, batch structure, and quality ingestion gates.
* **[docs/RETRIEVAL_BENCHMARKS.md](docs/RETRIEVAL_BENCHMARKS.md)**: Detailed retrieval ablation study and metric breakdowns.
