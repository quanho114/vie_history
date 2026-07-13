# Agentic V2 — Acceptance & Operations

## Modes (frozen)

| Mode | Meaning |
|------|---------|
| Gateway Policy | greeting / capability / out_of_scope (not an execution mode) |
| Fast | 1× hybrid → grade → compose (light verify) → gate |
| Adaptive | subgoals + research loop + corrective + full verify + repair×1 |
| Deep | experimental; larger budgets + forced multi-subgoal (`ENABLE_DEEP_RESEARCH`) |

## Baseline harness

```bash
cd apps/api && source venv/bin/activate

# Dry-run (~200 acceptance set, mocked retrieval/compose)
python ../../evals/benchmark_agentic_v2.py \
  --dataset ../../evals/agentic_acceptance_set.jsonl \
  --out ../../evals/agentic_v2_baseline.json

# Live orchestrator (needs Redis/DB/LLM as configured)
python ../../evals/benchmark_agentic_v2.py --live --limit 20 \
  --out ../../evals/agentic_v2_live.json

# Calibrate CRAG-lite thresholds (synthetic or labeled JSONL)
python ../../evals/calibrate_agentic_thresholds.py
```

Acceptance set (curated **1945–1975**, with `ground_truth`):

- `evals/agentic_acceptance_set.jsonl` — 200 dòng (harness)
- `evals/agentic_acceptance_set_1945_1975.json` — full metadata + stats

Mỗi câu có: `query`, `ground_truth`, `mode` (fast|adaptive), `intent`, `difficulty`, `era`, `category`, `key_entities`.  
**Không** lấy filler triều đại cổ; scope cố định kháng chiến / chống Mỹ 1945–1975.

## SLO targets (warm, local)

| Mode | p50 latency | Tool calls mean | Critical unsupported published |
|------|-------------|-----------------|--------------------------------|
| Fast | < 4s | ≤ 1.1 | 0 |
| Adaptive | < 10s | ≤ 2.5 | 0 |

## Feature flags

| Flag | Default | Effect |
|------|---------|--------|
| `ENABLE_DEEP_RESEARCH` | false | Deep budgets + multi-subgoal |
| `ENABLE_WEB_SEARCH_FALLBACK` | false | 1× web tool after Incorrect grade |
| `ENABLE_LLM_QUERY_REWRITE` | false | Optional LLM rewrite/decompose |
| `ENABLE_NLI_VERIFICATION` | false | Selective NLI on critical claims (Adaptive) |
| `ENABLE_RETRIEVAL_CACHE` | true | Cache hybrid results by corpus/retrieval version |
| `CORPUS_REVISION` / `RETRIEVAL_VERSION` / `PROMPT_VERSION` | dev stamps | Cache invalidation |

## Rollback

V2 is the sole agent graph. Rollback = git revert of agentic upgrade commits.  
Answer cache only stores gate-pass results; poison/fallback answers are never cached.
