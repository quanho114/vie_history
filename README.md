# HistoriAI Agent 📜

> **RAG & Citation Verification System for Vietnamese Historical Inquiries (1945–1975 Focus)**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/Tests-run%20in%20CI-blue)](#-test-suite)

HistoriAI is a specialized Retrieval-Augmented Generation (RAG) system engineered for Vietnamese historical inquiries (with a curated seed focus on 1945–1975). The current default is a bounded **ReAct agent** with hybrid retrieval (Qdrant vector search + Meilisearch BM25), safe progress events, and citation verification. The legacy Gateway/V2 graph remains available only for explicit non-default workflows; NLI verification is optional and disabled by default.

Runtime baseline in the checked-in development environment: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions), `DEFAULT_AGENT_MODE=react`, and `ENABLE_NLI_VERIFICATION=false`.

---

## Live demo

The repository currently ships a reproducible local full-stack demo rather than
an unverified public deployment. Start the stack with the platform guide below,
then use these surfaces:

| Surface | URL | What to inspect |
|---|---|---|
| Web app | <http://localhost:12702> | Agentic chat, source documents, citations, and safe progress trace |
| API docs | <http://localhost:12701/docs> | REST contracts and streaming query endpoint |
| API health | <http://localhost:12701/health> | Service readiness |

Suggested demo prompts:

1. `Trận Bạch Đằng năm 938 diễn ra như thế nào và vì sao có ý nghĩa?`
2. `So sánh chiến thắng Điện Biên Phủ với Tổng tiến công Tết Mậu Thân.`
3. `Thời tiết hôm nay ở Hà Nội thế nào?` to demonstrate out-of-scope rejection.

While an answer is streaming, the UI exposes tool progress and evidence
building without exposing raw model reasoning. The final answer should contain
source-linked citations; when the grounding gate fails, the system uses a
bounded fallback instead of presenting unsupported claims as facts.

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

### Architecture principles

| Principle | Implementation | Engineering value |
|---|---|---|
| Bounded agent loop | ReAct is the default; explicit V2 is opt-in | Predictable tool use and latency |
| Hybrid evidence retrieval | Qdrant dense search + Meilisearch BM25, alias expansion, RRF, and era metadata boosts | Handles both Vietnamese phrasing and exact historical names |
| Grounded answer gate | Citation/provenance checks, optional NLI, extractive fallback | Reduces unsupported historical claims |
| Derived search indexes | PostgreSQL is the source of truth; Qdrant and Meilisearch are rebuilt and checked against it | Prevents stale or partial retrieval state |
| Safe observability | SSE progress events expose status labels and evidence metadata only | Keeps the UI useful without leaking raw thought |
| Scoped access | JWT/RBAC and project-scoped documents and ingestion jobs | Limits data access across workspaces |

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

## Installation by platform

<div align="center">
  <a href="#windows"><img alt="Windows" src="https://img.shields.io/badge/Windows_10%2B-0078D4?style=for-the-badge&logo=windows&logoColor=white"></a>
  <a href="#macos"><img alt="macOS" src="https://img.shields.io/badge/macOS_12%2B-111111?style=for-the-badge&logo=apple&logoColor=white"></a>
  <a href="#ubuntu"><img alt="Ubuntu" src="https://img.shields.io/badge/Ubuntu_22.04%2B-E95420?style=for-the-badge&logo=ubuntu&logoColor=white"></a>
</div>

HistoriAI can run entirely with Docker. This is the recommended path for a
first run because PostgreSQL, Redis, Qdrant, Meilisearch, the API, and the web
client start together.

### Prerequisites

- Git
- [Docker Desktop](https://docs.docker.com/desktop/) on Windows/macOS, or [Docker Engine with the Compose plugin](https://docs.docker.com/engine/install/ubuntu/) on Ubuntu
- An LLM API key in `.env` for generated answers. Ollama can be used instead for a local provider.
- Python 3.11+ and Node.js 20+ are only needed for the optional host development mode.

### Windows

Install Docker Desktop with the WSL 2 backend, then open PowerShell. If the
tools are not installed yet, you can use `winget`:

```powershell
winget install --id Git.Git -e
winget install --id Docker.DockerDesktop -e

git clone https://github.com/quanho114/vie_history.git
Set-Location Vie_history
Copy-Item .env.example .env
notepad .env
```

Start the full stack after Docker Desktop reports that it is running:

```powershell
docker compose -f docker-compose.yml -f docker-compose.full.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.full.yml exec api alembic upgrade head
docker compose -f docker-compose.yml -f docker-compose.full.yml ps
```

If PowerShell blocks local scripts while setting up a host development
environment, allow scripts for the current user with
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

### macOS

Install Docker Desktop and Git with Homebrew, then use Terminal:

```bash
brew install git
brew install --cask docker
open -a Docker

git clone https://github.com/quanho114/vie_history.git
cd Vie_history
cp .env.example .env
${EDITOR:-nano} .env
```

Start the full stack:

```bash
docker compose -f docker-compose.yml -f docker-compose.full.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.full.yml exec api alembic upgrade head
docker compose -f docker-compose.yml -f docker-compose.full.yml ps
```

### Ubuntu

Install Git and Docker Engine with the official Docker instructions for your
Ubuntu release. Then use a shell:

```bash
sudo apt update
sudo apt install -y git

git clone https://github.com/quanho114/vie_history.git
cd Vie_history
cp .env.example .env
${EDITOR:-nano} .env
```

If your user is not already allowed to run Docker without `sudo`, run
`sudo usermod -aG docker "$USER"`, sign out and back in, then start the stack:

```bash
docker compose -f docker-compose.yml -f docker-compose.full.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.full.yml exec api alembic upgrade head
docker compose -f docker-compose.yml -f docker-compose.full.yml ps
```

### Open the app

All three platforms use the same local URLs:

- Web client: <http://localhost:12702>
- API: <http://localhost:12701>
- API health: <http://localhost:12701/health>

Stop the stack with:

```bash
docker compose -f docker-compose.yml -f docker-compose.full.yml down
```

### Optional: run API and web locally

Use this mode when you want hot reload and local debugging. Start the core
services first with `docker compose up -d`, then create a Python environment:

```bash
# macOS / Ubuntu / WSL
cd apps/api
python3 -m venv venv
source venv/bin/activate
pip install -e ".[dev]"
python -m alembic upgrade head
cd ../web
npm ci
```

```powershell
# Windows PowerShell, from the repository root
py -3.11 -m venv apps/api/venv
& .\apps\api\venv\Scripts\Activate.ps1
Set-Location apps/api
python -m pip install -e ".[dev]"
python -m alembic upgrade head
Set-Location ..\web
npm ci
```

Run the API with `uvicorn app.main:app --host 0.0.0.0 --port 12701 --reload`
from `apps/api`, and run the web client with `npm run dev` from `apps/web`.

### Optional: populate the local corpus

Run these commands from the repository root after installing the API
dependencies. They seed the verified documents and rebuild both search indexes:

```bash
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
