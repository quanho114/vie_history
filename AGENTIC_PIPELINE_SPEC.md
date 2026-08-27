# HistoriAI Agentic Pipeline - Complete Technical Specification

> **Tài liệu chi tiết cho việc generate pipeline diagram hoàn chỉnh**
> 
> Document Version: 2.0  
> Last Updated: 2026-07-21  
> System: Agentic RAG for Vietnamese Historical Research (1945-1975)

> **Current runtime note (2026-08-27):** The default chat architecture is the
> bounded ReAct path (`DEFAULT_AGENT_MODE=react`). Gateway/V2 is an explicit
> adaptive/deep workflow, not a second competing default. The active local
> embedding is MiniLM 384-dim; NLI is optional and disabled by default. The
> detailed V2 diagrams below describe the opt-in architecture.

---

## 📋 TABLE OF CONTENTS

1. [System Overview](#1-system-overview)
2. [Architecture Layers](#2-architecture-layers)
3. [Request Flow - Complete Journey](#3-request-flow---complete-journey)
4. [Conversation Gateway Layer](#4-conversation-gateway-layer)
5. [Retrieval Pipeline](#5-retrieval-pipeline)
6. [Agent Orchestration Modes](#6-agent-orchestration-modes)
7. [Citation Verification System](#7-citation-verification-system)
8. [Data Flow Sequences](#8-data-flow-sequences)
9. [Component Details](#9-component-details)
10. [Error Handling & Fallbacks](#10-error-handling--fallbacks)

---

## 1. SYSTEM OVERVIEW

### 1.1 Core Architecture Pattern
```
Multi-Tier Agentic RAG System = 
  Conversation Gateway (Intent Router) 
  + Complexity Classifier (Research Depth)  
  + Adaptive Orchestrator (LangGraph-based)
  + Hybrid Retrieval (Dense + BM25 + Reranker)
  + Citation Verifier (NLI + Embedding)
  + Quality Gate (Multi-stage validation)
```

### 1.2 Tech Stack Summary

| Layer | Components |
|-------|------------|
| **Orchestration** | FastAPI + LangGraph (StateGraph) + Redis Cache |
| **Embeddings** | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (dim=384 in current `.env`) |
| **Vector Store** | Qdrant (dense semantic search) |
| **Lexical Search** | Meilisearch (BM25, Vietnamese-tuned) |
| **Reranker** | `AITeamVN/Vietnamese_Reranker` (cross-encoder) |
| **NLI Verifier** | Sentence Transformers NLI Model (optional, disabled by default) |
| **LLM Providers** | Claude Sonnet 4.5, GPT-4o, Gemini, Ollama, Groq |
| **Observability** | Langfuse (LLM tracing), Prometheus metrics |
| **Database** | PostgreSQL 16 + SQLAlchemy asyncio |

### 1.3 Execution Modes

```
User Query
    ↓
Conversation Gateway Classification
    ↓
    ├─► Direct Response (greeting, capability, scope_refusal)
    ├─► Transform Previous Answer (elaboration, correction)
    ├─► Re-verify Previous Answer (fact-check)
    └─► History Pipeline
            ↓
        Complexity Classifier
            ↓
            ├─► Fast Mode (1 hybrid search → compose → light verify → gate)
            ├─► Adaptive Mode (iterative research → compose → full verify → repair loop → gate)
            └─► Deep Research Mode (multi-subgoal decomposition → web+internal → synthesis)
```

---

## 2. ARCHITECTURE LAYERS

### 2.1 Layer Stack (Top to Bottom)


```
┌─────────────────────────────────────────────────────────────┐
│ Layer 1: API Gateway (FastAPI)                             │
│ - Rate limiting (60 req/min)                                │
│ - Authentication (JWT Bearer token)                         │
│ - CORS handling                                             │
│ - SSE streaming support                                     │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ Layer 2: Conversation Gateway (Intent Classification)      │
│ - Rules-based classifier (keyword matching)                 │
│ - LLM classifier (Claude/GPT with 2s timeout)              │
│ - Fallback classifier                                       │
│ - Context resolver (session history + attached docs)       │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ Layer 3: Query Routing                                     │
│ - Direct handlers (greeting, capability, scope, transform) │
│ - History pipeline → Complexity Classifier                  │
│   • Keyword-based (0ms latency, no LLM)                    │
│   • Returns: fast | adaptive | deep                        │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ Layer 4: Agent Orchestrator (LangGraph StateGraph)        │
│ - Fast path: run_fast_grounded()                           │
│ - Adaptive path: AdaptiveGraphRunner (research loops)      │
│ - Deep research path: multi-subgoal decomposition          │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ Layer 5: Retrieval Services                                │
│ - QueryService: hybrid_search()                            │
│   • Stage 1: Vector (Qdrant) + BM25 (Meilisearch)         │
│   • Stage 2: RRF Fusion (Reciprocal Rank Fusion)          │
│   • Stage 3: Cross-Encoder Reranker                        │
│   • Stage 4: Metadata-aware boosting (era, dynasty, year) │
│   • Stage 5: Entity boosting + filtering                   │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ Layer 6: Answer Synthesis                                  │
│ - AnswerSynthesizer (LLM-based composition)                │
│ - Extractive fallback (build_readable_extractive)         │
│ - Citation marker normalization [S#]                       │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ Layer 7: Citation Verification                             │
│ - Light mode: embedding similarity + marker validation     │
│ - Full mode: NLI entailment + multi-aspect scoring         │
│   • Entity overlap                                          │
│   • Numeric verification                                    │
│   • Temporal verification (years)                           │
│   • NLI score (premise → hypothesis)                        │
│   • Formula: 0.15×entity + 0.15×numeric + 0.10×temporal    │
│              + 0.60×NLI                                     │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ Layer 8: Quality Gate                                      │
│ - Citation coverage check                                   │
│ - Critical claim support check                             │
│ - Weighted claim support score                             │
│ - Provenance validity                                       │
│ - Decision: publish | repair | extractive | abstain        │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ Layer 9: Response Formatting                               │
│ - Citation remapping [S#] → [1]..[N] (document-level)     │
│ - Duplicate citation collapsing                            │
│ - SSE streaming to frontend                                │
└─────────────────────────────────────────────────────────────┘
```

---

## 3. REQUEST FLOW - COMPLETE JOURNEY

### 3.1 Full Request Lifecycle

```
┌────────────┐
│ User sends │ "Sự kiện Điện Biên Phủ diễn ra khi nào?"
│   query    │
└─────┬──────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ STEP 1: API Endpoint (/api/v1/query/answer)                │
│ - Validate JWT token                                        │
│ - Check rate limit (60/min)                                 │
│ - Extract: query, session_id, filters, execution_mode      │
└─────┬───────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ STEP 2: Safety Input Check (AgentOrchestrator)             │
│ - PII detection (names, emails, phone numbers)             │
│ - Input validation (malicious patterns)                     │
│ - Returns: (passed: bool, safety_info: dict)               │
│ - IF NOT PASSED → Return blocked response                  │
└─────┬───────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ STEP 3: Answer Cache Lookup                                │
│ - Key: hash(query + filters + versions)                    │
│ - TTL: 900s (15 minutes)                                    │
│ - Cache poison check (fallback markers)                    │
│ - IF CACHE HIT → Return cached answer immediately          │
└─────┬───────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ STEP 4: Conversation Gateway Classification                │
│ • Input: query + session_context (history, attachment)     │
│ • Rules classifier (keyword matching) - 0ms                 │
│   → greeting, capability, out_of_scope, person_factoid     │
│ • LLM classifier (timeout 2s) - fallback if rules fail     │
│   → Returns ChatClassification:                            │
│     - intent_family: history_query | social | unsafe       │
│     - task_type: factual | synthesis | comparison | ...    │
│     - context_relation: standalone | continuation | ...    │
│     - answer_policy: direct_response | history_pipeline    │
│     - resolved_query: context-aware rewritten query        │
└─────┬───────────────────────────────────────────────────────┘
      │
      ├─► IF answer_policy = "direct_response"
      │   ├─ greeting → LLM generate natural greeting
      │   ├─ capability → LLM describe system capabilities
      │   ├─ scope_response → LLM polite out-of-scope refusal
      │   └─ Return answer (skip retrieval pipeline)
      │
      ├─► IF answer_policy = "transform_previous_answer"
      │   ├─ Load previous answer from session
      │   ├─ LLM transform (elaborate / simplify / correct)
      │   └─ Return transformed answer
      │
      ├─► IF answer_policy = "reverify_previous_answer"
      │   ├─ Load previous answer + original sources
      │   ├─ Re-run retrieval with new query
      │   ├─ CitationVerifier re-check claims
      │   └─ Return verification report
      │
      └─► IF answer_policy = "history_pipeline"
          ↓ Continue to STEP 5
```

### 3.2 History Pipeline Branch

```
      ↓ (from STEP 4: history_pipeline)
      ▼
┌─────────────────────────────────────────────────────────────┐
│ STEP 5: Complexity Classification (Keyword-based)          │
│ • Input: resolved_query from gateway                       │
│ • Classifier: ComplexityClassifier (zero LLM cost)         │
│ • Keyword matching tables:                                  │
│   - Greeting patterns (chào, hello, ...)                    │
│   - Out-of-scope (2025, coding, crypto, ...)               │
│   - Factual (là ai, năm nào, ở đâu, ...)                   │
│   - Graph/Relational (so sánh, liên quan, ảnh hưởng, ...)  │
│   - Agentic (tại sao, nguyên nhân, phân tích, ...)         │
│   - Deep research (/research, nghiên cứu sâu, ...)         │
│ • Output: ComplexityResult                                  │
│   - mode: "fast" | "adaptive" | "deep"                     │
│   - intent: "factual" | "causal_analysis" | "relational"   │
│   - confidence: 0.0–1.0                                     │
└─────┬───────────────────────────────────────────────────────┘
      │
      ├──► MODE = "fast" → STEP 6A: Fast Path
      ├──► MODE = "adaptive" → STEP 6B: Adaptive Path
      └──► MODE = "deep" → STEP 6C: Deep Research Path
```

---

## 4. CONVERSATION GATEWAY LAYER

### 4.1 Intent Classification Pipeline

```
┌─────────────────────────────────────────────────────────────┐
│ classify_chat(query, session_context)                      │
└─────┬───────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ STAGE 1: Rules-Based Classifier (classify_rules)           │
│ • Priority keywords (instant high-confidence matches):      │
│   - Greeting: chào, hello, cảm ơn, tạm biệt (conf=1.0)     │
│   - Capability: bạn làm được gì, chức năng (conf=0.99)     │
│   - Out-of-scope: 2025, coding, bóng đá (conf=0.95)        │
│   - Unsafe: hack, vũ khí, tự sát (conf=1.0)                │
│   - History facts: Điện Biên Phủ, Hồ Chí Minh (conf=0.9)   │
│ • IF confidence >= 0.9 → Return immediately                 │
└─────┬───────────────────────────────────────────────────────┘
      │ (if rules fail or confidence < 0.9)
      ▼
┌─────────────────────────────────────────────────────────────┐
│ STAGE 2: LLM Classifier (classify_with_llm)                │
│ • Timeout: 2 seconds                                        │
│ • Prompt structure:                                         │
│   - System: "Bạn là Intent Classifier"                     │
│   - User: Query + context + classification schema          │
│ • Output JSON:                                              │
│   {                                                         │
│     "intent_family": "history_query | social | unsafe",    │
│     "task_type": "factual | synthesis | comparison | ...", │
│     "context_relation": "standalone | continuation | ...",  │
│     "confidence": 0.0–1.0                                   │
│   }                                                         │
│ • IF confidence < 0.55 → Reclassify as "social/chitchat"   │
└─────┬───────────────────────────────────────────────────────┘
      │ (if LLM times out or fails)
      ▼
┌─────────────────────────────────────────────────────────────┐
│ STAGE 3: Fallback Classifier (fallback_classification)     │
│ • Detect year patterns (1945-1975) → history_query         │
│ • Detect history hints (lịch sử, điện biên, ...) → history │
│ • Otherwise → social/chitchat                               │
│ • Confidence: 0.45–0.55 (low confidence fallback)          │
└─────┬───────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ STAGE 4: Context Resolver (resolve_classification)         │
│ • Analyze session context:                                  │
│   - Previous turn                                           │
│   - Attached document                                       │
│   - User metadata                                           │
│ • Query rewriting:                                          │
│   - "còn ý nghĩa thì sao?" → "Ý nghĩa của Điện Biên Phủ?"  │
│   - "tóm tắt lại" → "Tóm tắt [previous_topic]"             │
│ • Context relation classification:                          │
│   - standalone: No prior context needed                     │
│   - continuation: Extends previous conversation            │
│   - clarification: Asks about previous answer              │
│   - correction: Points out error in previous answer        │
└─────┬───────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ STAGE 5: Router (route_chat)                               │
│ • Map intent_family + task_type → workflow:                │
│   - greeting/thanks/stop → direct_response                 │
│   - capability/help → direct_response                      │
│   - unsafe/harmful → safe_refusal                          │
│   - out_of_scope → scope_response                          │
│   - elaboration/simplification → transform_previous_answer │
│   - fact_check/correction → reverify_previous_answer       │
│   - history_query → history_pipeline                       │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 Session Context Structure

```typescript
interface SessionContext {
  session_id: string | null
  user_id: string | null
  previous_turn: {
    query: string
    answer: string
    topic: string
    citations: Citation[]
  } | null
  has_attachment: boolean
  attached_document_id: string | null
  attached_document_title: string | null
  turn_count: number
}
```

### 4.3 ChatClassification Schema

```typescript
interface ChatClassification {
  intent_family: "history_query" | "social" | "system" | "unsafe" | "out_of_scope"
  task_type: "factual" | "synthesis" | "comparison" | "timeline" | "causality" 
           | "verification" | "greeting" | "thanks" | "capability" | "stop"
           | "acknowledgement" | "chitchat" | "elaboration" | "simplification"
           | "clarification" | "correction"
  context_relation: "standalone" | "continuation" | "clarification" | "correction"
                  | "follow_up" | "related" | "unrelated"
  resolved_query: string  // Context-aware rewritten query
  answer_policy: "direct_response" | "history_pipeline" | "scope_response" 
               | "safe_refusal" | "ask_clarification" | "transform_previous_answer"
               | "reverify_previous_answer"
  confidence: number  // 0.0–1.0
  reason_code: string  // For debugging/telemetry
  source: "rules" | "llm" | "fallback"
  response_depth: "concise" | "standard" | "detailed"  // User preference
  requested_format: "auto" | "bullets" | "table" | "timeline" | "prose"
}
```

---

## 5. RETRIEVAL PIPELINE

### 5.1 Hybrid Search Architecture

```
hybrid_search(query, top_k, filters)
      │
      ├─► STAGE 1: Query Preprocessing
      │   ├─ Historical query expansion (aliases, dynasties)
      │   ├─ Entity extraction (person/event names)
      │   ├─ HyDE generation (optional: hypothetical document)
      │   └─ Calculate dynamic weights (lexical vs semantic bias)
      │
      ├─► STAGE 2: Parallel Retrieval
      │   │
      │   ├─► Vector Search (Qdrant)
      │   │   ├─ Embed query → vector(384 dim)
      │   │   ├─ Or use HyDE vector if generated
      │   │   ├─ Qdrant.search(vector, top_k=20, filters)
      │   │   └─ Returns: [{chunk_id, score, content, ...}]
      │   │
      │   └─► BM25 Lexical Search (Meilisearch)
      │       ├─ Tokenize query (Vietnamese word segmentation)
      │       ├─ Meilisearch.search(query, top_k=20, filters)
      │       ├─ Fallback: in-memory BM25 index if Meili down
      │       └─ Returns: [{chunk_id, score, content, ...}]
      │
      ├─► STAGE 3: Reciprocal Rank Fusion (RRF)
      │   ├─ Formula: RRF_score = Σ 1/(k + rank_i)
      │   ├─ k = 60 (fusion constant)
      │   ├─ Boost vector: dynamic_weight["vector"] (0.3–0.8)
      │   ├─ Boost BM25: dynamic_weight["bm25"] (0.2–0.7)
      │   └─ Returns: fused_results (sorted by RRF score)
      │
      ├─► STAGE 4: Cross-Encoder Reranking
      │   ├─ Model: AITeamVN/Vietnamese_Reranker
      │   ├─ For each candidate:
      │   │   score = reranker.predict(query, chunk_content)
      │   ├─ Blend: rerank_score = 0.6×cross_encoder + 0.4×rrf_score
      │   └─ Returns: top_k results sorted by rerank_score
      │
      ├─► STAGE 5: Metadata-Aware Boosting
      │   ├─ Extract query metadata (year, dynasty, region)
      │   ├─ Boost chunks matching:
      │   │   - Same dynasty: score × 1.20
      │   │   - Year overlap: score × 1.15
      │   │   - Region match: score × 1.10
      │   └─ Re-sort by boosted scores
      │
      ├─► STAGE 6: Entity Boosting
      │   ├─ Normalize query entities (aliases, variants)
      │   ├─ For each chunk mentioning target entity:
      │   │   score × 1.25
      │   └─ Protected phrases (avoid false positives)
      │
      └─► STAGE 7: Post-processing
          ├─ Filter to explicit document title (if query names doc)
          ├─ Filter to focus entity (person factoid queries)
          ├─ SQL title fallback (if hybrid search empty)
          ├─ Normalize output format
          └─ Return: List[ChunkResult]
```

### 5.2 ChunkResult Schema

```python
@dataclass
class ChunkResult:
    chunk_id: str
    document_id: str
    document_title: str
    source_url: str
    section_title: str
    section_path: List[str]
    content: str  # Actual text content
    
    # Scoring breakdown
    vector_score: float          # Qdrant cosine similarity (0–1)
    bm25_score: float           # Meilisearch BM25 score
    rrf_score: float            # Reciprocal rank fusion score
    cross_encoder_score: float  # Reranker score (-10 to +10)
    rerank_score: float         # Final blended score
    
    # Metadata for boosting
    year: Optional[int]
    dynasty: Optional[str]
    region: Optional[str]
    era: Optional[str]
    
    # Provenance
    content_hash: str
    ingested_at: datetime
    revision_id: str
    source_version: str
```

### 5.3 Filters Support

```python
filters: Dict[str, Any] = {
    "document_id": "uuid",           # Scope to single document
    "document_ids": ["uuid1", ...],  # Scope to multiple documents
    "year_from": 1945,               # Temporal filter
    "year_to": 1975,
    "dynasty": "Nguyễn",            # Metadata filter
    "region": "Bắc Bộ",
    "source_type": "internal"        # internal | web_fallback
}
```

---

## 6. AGENT ORCHESTRATION MODES

### 6.A FAST MODE PIPELINE
