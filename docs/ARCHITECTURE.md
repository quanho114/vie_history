# HistoriAI Architecture

HistoriAI is organized as a focused monorepo:

```text
Vie_history/
├── apps/
│   ├── api/
│   │   ├── app/
│   │   │   ├── agents/        # LangGraph agent loop and orchestration
│   │   │   ├── api/routes/    # FastAPI route layer
│   │   │   ├── core/          # Config, database, cache, security, logging
│   │   │   ├── models/        # SQLAlchemy models
│   │   │   ├── retrieval/     # Retrieval adapters used by agents
│   │   │   ├── schemas/       # Pydantic API contracts
│   │   │   ├── services/      # Ingestion, retrieval, citation, agent tools
│   │   │   └── workers/       # Queue task entrypoints
│   │   └── tests/
│   └── web/
│       └── src/
│           ├── components/
│           ├── pages/
│           ├── stores/
│           └── lib/
├── data/                       # Seed data and normalization dictionaries
├── evals/                      # Golden retrieval/groundedness datasets
├── scripts/                    # Operational scripts
└── docs/
```

## Runtime Flow

The default query path is a bounded, single-pass adaptive RAG pipeline:

```text
React ChatPage -> POST /api/v1/query/stream
  -> deterministic domain/routing rules + cache
  -> dense and lexical retrieval in parallel
  -> RRF fusion
  -> bounded cross-encoder rerank (RRF fallback on timeout)
  -> focused evidence context
  -> one provider-streamed LLM synthesis with [Sn] citations
  -> response, citations, operational trace
```

Normal factual, causal, comparison, and timeline questions use this path. The
LangGraph planner/verifier/critic loop is an explicit deep-research path and is
disabled for automatic routing by default. Cache writes, analytics, and memory
consolidation stay outside user-facing latency. The hard product SLA is p95 under
20 seconds; runtime budgets are documented in root `AGENTS.md`.
## Agentic Source Map

```text
apps/api/app/agents/agent_graph.py
  LangGraph nodes, retry routing, final answer gate, trace state.

apps/api/app/agents/orchestrator.py
  API-facing orchestrator, streaming events, initial state, response metadata.

apps/api/app/services/agent/tool_registry.py
  Stable tool names used by planner output and trace.

apps/api/app/services/citation/
  Claim extraction, citation verification, NLI/heuristic grounding checks.

apps/web/src/components/Chat/LiveThinkingPanel.tsx
  Frontend trace and verification summary display.
```

## Active Product Surface

The active MVP exposes only:

- Agentic Q&A: `/chat`, `/api/v1/query`
- Source document management and ingestion: `/documents`, `/api/v1/documents`, `/api/v1/ingest`
- Data quality and index coverage report: `/api/v1/ingest/quality-report`
- Authentication, sessions, feedback, project workspace, and safety support routes

Graph, Timeline, Wiki, Admin, Brain Builder, and MCP Second Brain endpoints are
not part of the active public surface. Some legacy models, migrations, and
service modules remain in the tree for database compatibility and future reuse.

## Ingestion Flow

```text
POST /api/v1/ingest/url
  -> IngestService
  -> IngestionPipeline
  -> metadata extraction
  -> content files under storage/documents
  -> Document + DocumentChunk rows
  -> Qdrant + Meilisearch indexing
  -> index coverage gate
```

If embeddings, Qdrant, or Meilisearch are unavailable, ingestion still persists
chunks in PostgreSQL but the document is marked `indexing_failed` instead of
`approved`. This prevents unindexed documents from being silently treated as
retrieval-ready.

## File Ingestion Flow

```text
POST /api/v1/ingest/file
  -> UploadFile saved under storage/uploads
  -> FileExtractor
  -> text/markdown direct read or PDF text extraction through pypdfium2
  -> same document/chunk/index path as URL ingestion
```

## Data Quality Gate

The ingestion layer now records provenance fingerprints for every document and
chunk:

- document metadata: `source_url`, `source_type`, `crawl_at`, `content_hash`,
  `hash_algorithm`, `fingerprint_version`
- chunk metadata: `source_url`, `section_heading`, `heading_path`,
  `chunk_hash`, `content_hash`, `token_count`

`GET /api/v1/ingest/quality-report` returns a structured report covering:

- corpus size and status counts
- documents without chunks
- missing document/chunk provenance fields
- duplicate document `content_hash` groups
- low-quality document count
- Qdrant and Meilisearch coverage against PostgreSQL chunk count

The report gate fails when provenance is missing, duplicates exist, documents
have no chunks, or live index coverage is below 99%.

## Repo Hygiene Rules

- `apps/api/app` and `apps/web/src` are source code.
- `evals/dataset` is curated evaluation input.
- `evals/results` is generated output and should not be committed unless a
  report intentionally snapshots one run.
- `apps/api/storage`, root `storage`, Playwright reports, build output, caches,
  and virtual environments are runtime artifacts.
- `apps/api/scratch` is for local helper scripts only; reusable scripts should
  move to root `scripts`.

## Current Gaps

- The answer synthesizer can call configured LLM providers and validates
  citation markers per claim; it falls back to extractive answers when no
  provider is configured or validation fails.
- BM25 is in-memory; production lexical search should use a persistent index.
- Worker queue entrypoints exist, but URL ingestion currently runs
  synchronously for developer clarity.
- Eval scripts exist, but the Agentic RAG comparison should be rerun with a
  larger curated corpus after metadata enrichment.
