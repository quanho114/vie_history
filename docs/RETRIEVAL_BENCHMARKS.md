# Retrieval Benchmark Protocol

## Scope decision

`golden_dataset_v2.json` contains 160 questions:

- 96 are marked `corpus_grounded=true` and are scored for document retrieval.
- 34 historical questions refer to known corpus gaps.
- 30 are out-of-scope or unanswerable checks.

The canonical runner is `scripts/eval_retrieval_v3.py`. It uses the grounded
subset by default, disables HyDE, deduplicates chunks to documents, and records
failures instead of silently dropping them. The retrieval path performs broad
hybrid retrieval plus focused historical-alias BM25 searches before RRF fusion.

## Scoring contract

Expected source titles are currently **silver title qrels**: NFKC/casefold and
punctuation-normalized exact document-title matching. The evaluator does not
use substring or fuzzy matching. `human_reviewed=false` is written into every
JSON report because the qrels still need independent annotation before a
paper-quality claim.

Reported metrics are Hit@k, Precision@k, Recall@k, nDCG@k, MRR@10, and MAP@10
at document level. Every run also stores the dataset SHA-256, commit, model
metadata, category breakdown, errors, cold-start latency, warm p50/p95, and a
deterministic 2,000-sample query-level bootstrap interval.

## Current measured result

Run date: **2026-08-27** · 96/96 successful · embedding model
`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` · HyDE disabled.

| Metric | Hybrid v3 | Bootstrap 95% interval |
|---|---:|---:|
| **Hit@5** | **83.3%** | 76.0–89.6% |
| **Recall@5** | **72.9%** | 65.1–80.2% |
| **nDCG@10** | **72.8%** | 65.4–79.8% |
| **MRR@10** | **79.0%** | 71.9–87.3% |
| **MAP@10** | **69.4%** | 61.6–76.7% |

Warm retrieval latency was **27.9 ms p50 / 67.4 ms p95**. The first request
was **12.5 s** because it loaded the embedding model; this cold start is shown
separately from warm latency.

The anchor, focused-alias, and punctuation-safe title-filter changes improved
Hit@5 from **66.7% to 83.3%** (+16.7 percentage points) on the same dataset and
protocol. This is an internal
A/B engineering result, not a comparison against an external benchmark.

## Holdout protocol v4

`scripts/build_benchmark_v4.py` freezes exact document-ID qrels resolved from
the PostgreSQL catalog and assigns a deterministic stratified dev/test split.
`scripts/eval_retrieval_v4.py` evaluates one split at a time, uses the same
document-level metrics, stores the manifest hash, and excludes unresolved qrels
from scored aggregates. The current manifest is explicitly
`draft_silver_qrels` and `human_reviewed=false`.

The current run scored **84.2% Hit@5 on dev (64/76)** and **80.0% on the test
split (16/20)**. This split is post-hoc: earlier v3 tuning used the aggregate
source set, so it is not a clean held-out estimate. It is still not an
independent human-annotated or external benchmark.

```bash
python scripts/build_benchmark_v4.py
python scripts/eval_retrieval_v4.py --split test
```

## Reranker note

A full `--rerank` run completed 96/96 but loaded the cached
`MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` fallback because the configured
Vietnamese reranker could not initialize. It scored **64.6% Hit@5** and **175.5
ms warm p95**, so it is not the primary CV number. Fixing model loading and
running a controlled ablation is follow-up work.

The file `evals/run_real_ragas_9router.py` is a custom LLM-judge harness, not
the official RAGAS package; its scores must be labeled accordingly.
