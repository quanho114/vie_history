# Architecture & Engineering Decisions (DECISIONS.md)

> **Runtime baseline (2026-08-27):** The checked-in development runtime uses
> `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` with 384-dimensional
> vectors. The older 1024-dimensional Vietnamese embedding decision below is
> retained as historical context and is not the active default. NLI verification
> is also optional and disabled by default; it is enabled only for explicit
> deep/offline verification workflows.

This document records the 5 critical architectural decisions, trade-offs, and design rationales made during the engineering of **HistoriAI Agent**.

---

## Decision 1: Reciprocal Rank Fusion (RRF) vs. Linear Weighted Sum

### Context
Hybrid retrieval combines Dense Vector Search (Qdrant) and BM25 Lexical Keyword Search (Meilisearch). We needed a principled method to merge the candidate ranked lists.

### Options Considered
1. **Min-Max Score Normalization + Weighted Sum**: $\alpha \cdot \text{Score}_{dense} + (1-\alpha) \cdot \text{Score}_{bm25}$.
2. **Reciprocal Rank Fusion (RRF)**: $RRF(d) = \sum \frac{1}{k + r(d)}$ with constant $k=60$.

### Decision & Trade-offs
**We chose Reciprocal Rank Fusion (RRF)** with dynamic query-type weighting:
- **Reason**: Dense vector cosine distances (bounded $0..1$, heavily skewed towards $\approx 0.7-0.9$) and BM25 log-frequency scores (unbounded $0..\infty$) have wildly different distributions across diverse queries. Score normalization is highly sensitive to outlier documents and changes across corpus versions.
- **Trade-off**: RRF discards raw score magnitude differences within top ranks, but guarantees monotonic stability and zero calibration drift across new documents.

---

## Decision 2: Heading-Aware Markdown Chunking vs. Fixed-Size Token Splitting

### Context
Historical documents contain hierarchical structure (War $\rightarrow$ Campaign $\rightarrow$ Specific Battle Phase $\rightarrow$ Casualties/Significance). Fixed 500-token windows frequently split dates from the events they modify.

### Decision & Trade-offs
**We chose Heading-Aware Semantic Markdown Chunking** with hard token boundary enforcement (target 512 tokens, 50 overlap, min 80 tokens, max 900 tokens):
- **Reason**: By preserving the `section_path` (e.g., `"Chiến dịch Điện Biên Phủ / Đợt 3 / Trận đồi A1"`), the retrieval payload carries critical structural context that allows both BM25 and LLM synthesis to contextualize local paragraphs.
- **Trade-off**: Requires preprocessing and cleanup of raw Markdown to prevent table syntax or infobox markup from inflating token sizes.

---

## Decision 3: Specialized Vietnamese Embedding vs. General Multilingual Models

### Context
Dense vector representation requires handling Vietnamese diacritics, compound words, and historical terminology.

### Decision & Trade-offs
**Historical decision (superseded in the current local runtime):** We chose `AITeamVN/Vietnamese_Embedding_v2` (1024-dim) over `sentence-transformers/all-MiniLM-L6-v2` or `multilingual-e5-base`:
- **Reason**: General multilingual models often exhibit cross-lingual collapse on historical Vietnamese names (*"Nguyễn Ánh"* vs *"Gia Long"*, *"Phan Bội Châu"* vs *"Phan Châu Trinh"*). `Vietnamese_Embedding_v2` was trained specifically on Vietnamese syntax and historical corpora, producing tighter cluster separation.
- **Trade-off**: Higher vector dimensionality (1024-dim vs 384-dim) increases RAM footprint in Qdrant by $\approx 2.6\times$.

---

## Decision 4: Deterministic NLI Citation Verifier with Strict Rejection Threshold

### Context
Preventing hallucinations in sensitive historical inquiries requires an automated fact-checking mechanism.

### Decision & Trade-offs
**Historical optional workflow:** We established a dual-threshold NLI Verifier ($\tau_{supported} = 0.75$, $\tau_{partial} = 0.55$) combined with exact claim extraction. It is not part of the default chat path:
- **Reason**: LLM-as-a-judge for citation verification is slow ($\ge 2000\text{ ms}$) and suffers from confirmation bias. Running sentence-level NLI using cross-encoder inference provides sub-100ms deterministic classification.
- **Trade-off**: Claims containing implicit historical reasoning or background knowledge without direct verbatim text in the chunk may be flagged as `unsupported`. We mitigate this by providing extractive fallbacks rather than fabricating text.

---

## Decision 5: Two-Tier Query Routing (Fast RAG vs. Agentic Adaptive)

### Context
Balancing latency (SLA $\le 500\text{ ms}$) for routine fact queries against deep reasoning capabilities for multi-step historical questions.

### Decision & Trade-offs
**We implemented a zero-token Complexity Classifier** that routes queries into two discrete pipelines:
1. **Fast RAG Path**: Single-pass hybrid retrieval $\rightarrow$ direct synthesis $\rightarrow$ citation extraction ($\approx 27\text{ ms}$ p50).
2. **Adaptive Agentic Path**: Subgoal decomposition $\rightarrow$ iterative evidence gathering $\rightarrow$ citation verification $\rightarrow$ reflection / repair loop.
- **Reason**: Over 70% of historical research queries are direct factoids ("Ai", "Năm nào", "Ở đâu"). Forcing all queries through an iterative multi-agent loop wastes compute and degrades user experience.
- **Trade-off**: Relies on robust keyword and intent heuristics; edge-case ambiguous questions fall back gracefully to the adaptive path.
