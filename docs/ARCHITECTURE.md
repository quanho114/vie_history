# HistoriAI Architecture

HistoriAI is organized as a focused monorepo:

```text
Vie_history/
├── apps/
│   ├── api/
│   │   ├── app/
│   │   │   ├── agents/          # V2 AdaptiveGraphRunner + orchestrator
│   │   │   ├── api/routes/      # MVP FastAPI routes only
│   │   │   ├── core/            # Config, database, cache, security, logging
│   │   │   ├── models/          # SQLAlchemy (incl. legacy tables for DB compat)
│   │   │   ├── schemas/         # Pydantic API contracts (MVP)
│   │   │   ├── services/        # retrieval, ingestion, citation, llm, agent safety
│   │   │   └── workers/         # ARQ / queue task entrypoints
│   │   └── tests/               # unit + integration (MVP-focused)
│   └── web/src/                 # Chat, Documents, Ingest, Auth
├── data/                        # Seed / normalization dictionaries
├── evals/                       # Golden datasets & offline evals
├── scripts/                     # Ops scripts
├── docs/                        # Live architecture docs
└── docs/archive/                # Historical plans/specs (not runtime)
```

## Agentic Runtime Flow (V2 only)

Frozen research modes: **Fast / Adaptive / Deep** (Deep experimental).  
**Conversation Intent Gateway** runs *before* complexity routing (`ENABLE_CONVERSATION_GATEWAY`).

```text
React ChatPage
  -> Zustand chatStore
  -> POST /api/v1/query/stream
  -> AgentOrchestrator
       -> Safety
       -> Conversation Intent Gateway (rules → LLM)
            social / system_help / feedback     → direct_response
            answer_transform                    → transform previous answer (no retrieval)
            correction                          → re-verify previous evidence
            follow_up                           → resolve context → contextual | history
            history_query / source_query        → history_pipeline
            unclear / unsafe / out_of_scope     → clarify / refuse / scope
       -> history_pipeline only:
            ComplexityClassifier → Fast | Adaptive | Deep
            Fast: hybrid×1 → CRAG-lite grade → compose → light verify → gate
            Adaptive: subgoals → research loop → hybrid_search
                 → ledger + grade + subgoal coverage (+ corrective hop)
                 → compose → full verify + provenance re-read
                 → repair×1 + re-verify → gate / extractive / abstain
            Deep: larger budgets when ENABLE_DEEP_RESEARCH
  -> SSE stages; non-history streams gateway text; history after gate
```

Answer-derived memory consolidation is disabled.  
Per-run metrics: `trace.run_metrics`. Baseline harness: `evals/benchmark_agentic_v2.py`.

## Agentic Source Map

```text
apps/api/app/agents/v2/workflow.py
  AdaptiveGraphRunner + LangGraph topology.

apps/api/app/agents/v2/{research_agent,evidence_builder,evidence_grade,
                        subgoals,evaluator,repair,budgets,fast_path,metrics}.py
  Policy, CRAG-lite grade, subgoals, verify cascade, repair, Fast path.

apps/api/app/agents/conversation_gateway/
  Intent schema, rules, LLM classify, route_chat, handlers.

apps/api/app/agents/orchestrator.py
  Intent gateway dispatch + Fast path + Adaptive invoke/stream.

apps/api/app/agents/factory.py
  Installs the V2 runner (optionally with Postgres checkpointer).

apps/api/app/services/citation/
  Used by synthesizer / legacy verification utilities.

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
