# Core Answer Quality Hardening

## Goal

Prevent HistoriAI from presenting off-topic historical excerpts as an answer while preserving useful, source-backed partial answers when the indexed corpus is incomplete.

## Required Behavior

- Grade relevance per evidence item instead of allowing one strong item to validate the entire ledger.
- Treat explicit entities and years in the query as hard relevance anchors.
- Remove evidence that conflicts with explicit query years or lacks the query's distinctive subject anchors.
- When the research budget is exhausted, compose only from retained relevant evidence.
- If retained evidence covers only part of the request, publish only verified claims and state that the available sources are incomplete.
- If no relevant evidence remains, abstain.
- Never publish a draft merely because it is structured and contains citation markers after the quality gate has failed.
- Extractive fallback must rank exact entity/year matches and exclude cross-era distractors.
- Never write credential values to application logs.

## Data Flow

1. Hybrid retrieval returns candidate chunks and retrieval scores.
2. Evidence construction calculates item-level relevance signals:
   - lexical subject overlap;
   - distinctive entity-anchor coverage;
   - explicit year match or conflict;
   - retrieval/rerank score.
3. Clearly irrelevant items are rejected before entering the evidence ledger.
4. The ledger grade is derived from the retained items and coverage of the original research subgoals.
5. Research policy performs a corrective hop when useful evidence is incomplete.
6. At budget exhaustion:
   - retained relevant evidence exists: compose a partial answer;
   - no retained evidence exists: abstain.
7. Claim verification removes unsupported claims. A failed publication gate cannot be bypassed by citation-format heuristics.
8. A safe extractive fallback uses only retained evidence and adds an incomplete-evidence notice when appropriate.

## Relevance Rules

- An explicit query year is a hard anchor. A chunk containing other historical years but not the requested year is not promoted merely for containing a date.
- A chunk is rejected for year conflict when it contains explicit historical years and none match the query year, unless it also contains strong direct subject evidence and is necessary historical context.
- Distinctive query subject tokens must occur in the chunk content, title, or section path. Generic tokens such as `hiệp định`, `lịch sử`, `nội dung`, and `Việt Nam` cannot establish relevance alone.
- Missing retrieval scores are handled conservatively and cannot independently produce a `Correct` grade.
- Thresholds remain deterministic and testable; no additional LLM judge is introduced.

## Partial Answer Contract

- Partial answers contain only claims that pass citation and support verification.
- The answer includes a concise notice that the indexed evidence does not fully cover the request.
- Citations reference only evidence retained after relevance filtering.
- Partial publication is distinct from a quality-gate bypass: unsupported claims are removed, not soft-accepted.

## Testing

- Regression: a Geneva 1954 query with distractors from August 1945 and Tet 1968 returns no distractor sentences.
- Evidence grading: one relevant item cannot validate unrelated ledger items.
- Temporal relevance: mismatched explicit years are rejected; legitimate contextual passages remain possible when subject anchors are strong.
- Budget exhaustion: relevant incomplete evidence yields a partial answer; irrelevant evidence yields abstention.
- Quality gate: structured cited drafts still fail when their claims are unsupported.
- Security: credential values are not passed to log calls.
- Existing agent, retrieval, synthesis, integration, lint, and type checks continue to pass.

## Scope

This change is limited to retrieval relevance filtering, evidence grading, research termination, answer publication/fallback behavior, regression evaluation, and credential-safe logging. It does not redesign the UI, change database schemas, or add external model dependencies.
