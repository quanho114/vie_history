# Conversation Intent Gateway Design

**Date:** 2026-07-13  
**Status:** Approved for implementation planning  
**Branch context:** `feature/agentic-refactor-v2`

## Goal

Prevent HistoriAI from treating nearly every user message as a historical retrieval query. Introduce a **Conversation Intent Gateway** that classifies communicative intent *before* the Complexity / research router runs, so social, system-help, follow-up, answer-transform, and correction messages get the correct policy and response path.

## Problem (current state)

Observed pipeline:

```text
Safety → Cache → DomainClassifier → ComplexityClassifier → early_route | Fast | Adaptive
```

| Component | Current role | Gap |
|---|---|---|
| `domain_classifier.py` | Binary IN/OUT + greeting/capability keywords | No intent family, transform, correction, follow-up resolution |
| `complexity_classifier.py` | Keyword → `direct_llm` / `fast_rag` / `agentic` / `deep` | Runs too early; default falls into `fast_rag` so many non-history messages enter retrieval |
| `orchestrator.py` | Early-route greeting/capability/OOS; else RAG/adaptive | No transform, re-verify, or contextual answer workflows |
| `query.py` `resolve_effective_query` | Retry + “search web again” only | Does not resolve “Còn nguyên nhân?”, “Ông ấy là ai?”, “Viết ngắn lại…” |
| V2 agent state | `original_query` / `active_query` | No previous answer / evidence / conversation turns for non-history policies |
| Tests | Greeting/OOS/capability coverage | No full intent-gateway suite |

Root cause: there is no **conversation intent layer above** research-complexity routing.

## Success criteria

1. Social / help / feedback / short acknowledgements **never** call retrieval (Qdrant/Meilisearch/agent research loop).
2. Historical questions remain grounded via existing Fast / Adaptive / Deep paths.
3. Follow-ups resolve to a full `resolved_query` using session context before search.
4. Answer transforms operate on the previous answer without useless re-retrieval.
5. User corrections trigger re-verification, not defensive generic replies.
6. HTTP/SSE entrypoints (`answer`, `answer_stream`), Message DB schema, and public API stay compatible.
7. Classification is always visible in `trace.gateway` for debugging and metrics.

## Non-goals (phase 1)

- UI redesign
- Deep attachment / vision routing
- Nested multi-agent planning beyond existing V2 research graph
- New permanent DB columns for entities or classifications
- Replacing the V2 Adaptive research graph
- Fine-tuning a dedicated classifier model

## Decisions (locked)

| Decision | Choice |
|---|---|
| Phase 1 scope | Full `ChatClassification` schema and answer policies (not social-only MVP) |
| Classification engine | Hybrid: deterministic rules first, LLM JSON for ambiguous / multi-intent / follow-up |
| Domain vs Gateway | Merge domain scope into the Intent Gateway; deprecate standalone domain gate as the primary path |
| Architecture | New gateway module + thin orchestrator dispatch (Approach A) |
| Complexity router | Runs **only** after intent is `history_query` or `source_query` (or follow-up escalated to history pipeline) |

---

## Architecture

### Target pipeline

```text
User message
→ Safety (unchanged)
→ Conversation Intent Gateway
   ├─ rules (high-precision, ~0ms)
   └─ LLM JSON schema (ambiguous / follow-up / multi-intent)
→ route_chat(classification)
   ├─ social | system_help | feedback     → direct_response
   ├─ answer_transform                    → transform_previous_answer
   ├─ correction                          → reverify_previous_answer
   ├─ follow_up                           → context resolve → contextual_answer | history_pipeline
   ├─ history_query | source_query        → history_pipeline
   │                                         └─ ComplexityClassifier → fast | adaptive | deep
   ├─ unclear                             → ask_clarification
   ├─ unsafe                              → safe_refusal
   └─ out_of_scope                        → scope_response
```

### Layer boundaries

| Layer | Decides | Must not decide |
|---|---|---|
| **Intent Gateway** | Communicative intent, task type, context relation, answer policy, `resolved_query` | Research depth (fast vs adaptive vs deep) |
| **Complexity Router** | Depth for true history/source tasks only | Social / transform / correction / pure feedback |
| **Domain** | Folded into gateway as `out_of_scope` / `unsafe` | Independent binary gate before intent |

### File layout

```text
apps/api/app/agents/
  conversation_gateway/
    __init__.py              # classify_chat, route_chat
    schema.py                # ChatClassification (Pydantic)
    rules.py                 # deterministic rule layer
    llm_classifier.py        # LLM JSON fallback
    router.py                # route_chat()
    context_resolver.py      # follow-up → resolved_query + SessionContext loader
    handlers/
      direct.py              # greeting, help, feedback, OOS, unsafe, clarify
      transform.py           # summarize / expand / simplify / reformat
      reverify.py            # correction → re-check claims/evidence
      contextual.py          # reuse previous evidence when policy says so
  domain_classifier.py       # thin compatibility wrapper → gateway (temporary)
  complexity_classifier.py   # research-depth only for history pipeline
  orchestrator.py            # Safety → gateway → dispatch
```

### Compatibility

- Keep `AgentOrchestrator.answer()` / `answer_stream()` signatures.
- Keep `DomainClassifier` / `classify_domain()` as thin wrappers during migration.
- Benchmark and API routes continue to call the orchestrator; they do not implement intent logic.
- `resolve_effective_query` in `query.py` is absorbed by the gateway context resolver when the gateway is enabled.

---

## Schema

### `ChatClassification`

```python
from typing import Literal
from pydantic import BaseModel, Field


class ChatClassification(BaseModel):
    intent_family: Literal[
        "social",
        "system_help",
        "history_query",
        "source_query",
        "follow_up",
        "answer_transform",
        "correction",
        "feedback",
        "out_of_scope",
        "unsafe",
        "unclear",
    ]

    task_type: Literal[
        "greeting",
        "chitchat",
        "thanks",
        "acknowledgement",
        "stop",
        "capability",
        "usage_help",
        "factoid",
        "definition",
        "timeline",
        "causal",
        "consequence",
        "comparison",
        "synthesis",
        "multi_hop",
        "source_lookup",
        "citation_explanation",
        "summarize",
        "expand",
        "simplify",
        "reformat",
        "verify_again",
        "correct_false_premise",
        "other",
    ]

    context_relation: Literal[
        "standalone",
        "follow_up",
        "refers_previous_answer",
        "refers_previous_source",
        "refers_attachment",
        "topic_switch",
    ]

    resolved_query: str | None = None
    referenced_entities: list[str] = Field(default_factory=list)

    answer_policy: Literal[
        "direct_response",
        "fast_grounded",
        "adaptive_research",
        "reuse_previous_evidence",
        "transform_previous_answer",
        "ask_clarification",
        "safe_refusal",
        "abstain",
    ]

    confidence: float
    reason_code: str
    source: Literal["rule", "llm", "fallback"] = "rule"
```

### Field rules

- `resolved_query` is required when `context_relation` is a follow-up/reference relation (or topic switch into a history task). It is `null` for pure social and pure transform.
- `referenced_entities` may come from the current message **or** prior session turns; the system must not invent entities absent from both.
- `answer_policy` is the primary routing signal; `intent_family` + `task_type` support metrics, traces, and debugging.
- If LLM `confidence < 0.55`, force `intent_family=unclear` and `answer_policy=ask_clarification` (except `unsafe`).

### Multi-intent priority (fixed)

When one message contains multiple intents, pick the highest:

```text
unsafe
→ correction
→ history_query / source_query
→ answer_transform
→ system_help
→ social / feedback
```

Example: “Cảm ơn nha, giờ so sánh Genève 1954 với Paris 1973” → `history_query` + `comparison`, not `social`.

---

## Classification engine

### Hybrid flow

```text
1. normalize(text)
2. gateway unsafe precheck → safe_refusal
3. rules.classify(text, session_ctx?)
   - high-precision hit with confidence ≥ 0.9 → return (source=rule)
4. else llm.classify(text, session_summary, previous_answer_meta)
   - strict JSON schema
   - on failure → fallback heuristic (never default blindly to history_query)
5. post_validate(classification, session_ctx)
   - follow-up without antecedent → unclear
   - transform/correction without previous answer → ask_clarification
     (or escalate to history only if message alone has enough historical entities)
```

### Rules cover (no LLM)

- Short greeting / thanks / acknowledgement / stop
- Capability and usage-help phrases
- Clear transform phrases (“viết ngắn”, “thành bảng”, “giải thích dễ hiểu”)
- Clear correction phrases (“sai rồi”, “kiểm tra lại”)
- Low-signal garbage
- Clear out-of-scope (coding, weather, etc.)
- Unsafe keyword patterns

### LLM required when

- Pronoun / elliptical follow-ups
- Multi-intent messages
- Borderline history vs chitchat
- False-premise candidates
- Mixed Vietnamese–English ambiguity
- Topic switches that need entity carry-over

### LLM prompt policy (normative)

1. Do not treat every message as a history query.
2. Greetings, thanks, acknowledgements, capability, and usage questions → direct response, no retrieval.
3. Questions about events, people, dates, causes, consequences, comparisons → grounded history policies.
4. Follow-ups like “còn nguyên nhân?”, “sau đó thì sao?”, “ông ấy là ai?” must produce a full `resolved_query` from conversation history.
5. “viết ngắn hơn”, “đổi thành bảng”, “giải thích dễ hiểu” → transform previous answer; do not re-retrieve unless the user asks for new verification or new facts not covered.
6. If the user says the answer is wrong → `correction` and re-verification.
7. False premises must not be accepted; use `correct_false_premise`.
8. If the referent cannot be resolved → `ask_clarification`.
9. Do not invent entities or events absent from the message or conversation.
10. Return valid JSON only, matching the schema.

### Fallback when LLM fails

Fail **closed** on retrieval, fail **open** on UX:

- Very short social-like text → social / unclear
- Strong history keyword or explicit historical year → conservative `history_query`
- Otherwise → `ask_clarification`
- Never route to Adaptive research solely because classification failed

---

## Routing

```python
WorkflowId = Literal[
    "direct_response",
    "scope_response",
    "safe_refusal",
    "ask_clarification",
    "transform_previous_answer",
    "reverify_previous_answer",
    "contextual_answer",
    "history_pipeline",
]


def route_chat(result: ChatClassification) -> WorkflowId:
    if result.intent_family == "unsafe":
        return "safe_refusal"
    if result.intent_family == "unclear":
        return "ask_clarification"
    if result.intent_family == "out_of_scope":
        return "scope_response"
    if result.intent_family in {"social", "system_help", "feedback"}:
        return "direct_response"
    if result.intent_family == "answer_transform":
        return "transform_previous_answer"
    if result.intent_family == "correction":
        return "reverify_previous_answer"
    if result.intent_family == "follow_up":
        if result.answer_policy == "reuse_previous_evidence":
            return "contextual_answer"
        return "history_pipeline"
    if result.intent_family in {"history_query", "source_query"}:
        return "history_pipeline"
    return "scope_response"
```

### History pipeline

Only after gateway routing:

```text
effective_query = classification.resolved_query or raw_query
ComplexityClassifier(effective_query) → fast | adaptive | deep
→ existing V2 Fast path / AdaptiveGraphRunner / Deep (feature-flagged)
```

Complexity classifier responsibility shrinks to **research depth**, not greetings or general chat policy. Greeting/OOS short-circuits inside complexity become deprecated once gateway is default-on.

---

## Session context

### No DB migration in phase 1

`Message` already stores `content`, `mode`, `citations`, `trace`. That is sufficient.

### `SessionContext`

Loaded from the last 6–12 messages:

```python
@dataclass
class SessionContext:
    last_user_queries: list[str]       # up to 3 meaningful user turns
    last_assistant_answer: str | None  # full or truncated (~2–4k chars)
    last_assistant_summary: str | None # ~500 chars for LLM classify
    last_citations: list[dict]
    last_evidence_refs: list[dict]     # from prior trace when present; else citations
    last_entities: list[str]
    active_topic: str | None
    has_previous_answer: bool
    has_previous_evidence: bool
    last_classification: dict | None   # prior trace.gateway.classification if any
```

Persist each turn’s classification under `trace.gateway` on the assistant message (no new column).

### Context resolver

Runs after classify / during post-validate when context is required.

| Situation | Behavior |
|---|---|
| “Còn nguyên nhân?” after a Genève answer | Resolve to a full causal query about Hiệp định Genève 1954 |
| “Ông ấy là ai?” | Resolve using nearest entity in `last_entities` / prior answer |
| “Ý thứ hai sai” | Target claim #2 + topic; policy re-verify |
| “Viết ngắn lại” | `resolved_query=null`, `transform_previous_answer` |
| Cannot resolve antecedent | `unclear` + `ask_clarification` |

Rules-first for clear patterns; LLM only for ambiguous pronouns/ellipsis.

Absorb current `resolve_effective_query` retry / “search web again” behavior into this resolver so route handlers do not keep ad-hoc rewrite logic.

---

## Handlers

### `direct_response`

- Families: `social`, `system_help`, `feedback` (greeting, thanks, ack, stop, capability, usage_help)
- No retrieval, no complexity router
- Reuse/extend orchestrator `_generate_direct_llm` with task-specific instructions
- Negative feedback without an explicit correction request: short apology + invite the user to point at the error (do not auto re-verify)
- Caching: do **not** globally cache raw social strings like “Ok”; capability/help may cache by intent key

### `scope_response` / `safe_refusal` / `ask_clarification`

- Out of scope: polite refusal + 2–3 in-scope suggestions
- Unsafe: fixed safety policy response; no harmful improvisation
- Clarification: one concrete question; optionally two interpretations

### `transform_previous_answer`

- Requires `has_previous_answer`
- Tasks: summarize / expand / simplify / reformat
- **No** Qdrant/Meilisearch/Adaptive by default
- Input: previous answer (+ citation markers when still valid)
- Expand that clearly needs new facts not covered by prior evidence may escalate to `history_pipeline` with an explicit reason in trace
- Missing previous answer → clarification, never invent content

### `reverify_previous_answer`

```text
correction intent
→ identify disputed claim/span (index, quote, or whole answer)
→ load prior citations / evidence refs
→ re-read source spans
→ re-verify claim
→ revise | admit insufficient evidence | partial correction
```

- No defensive “Theo thông tin tôi có…”
- If evidence is missing from the session: one **bounded** re-retrieve on `resolved_query`, then verify — not full deep research by default
- `correct_false_premise`: correct the premise first; do not accept the false premise

### `contextual_answer`

- Follow-up with `reuse_previous_evidence` when prior evidence is sufficient
- Otherwise escalate to `history_pipeline` with resolved query
- `source_query` / `citation_explanation`: prefer previous citations; retrieve only if insufficient

### Orchestrator dispatch (thin)

```text
answer(query, session_id, ...):
  safety_input_check
  session_ctx = load_session_context(session_id)
  classification = gateway.classify(query, session_ctx)
  workflow = route_chat(classification)
  effective = classification.resolved_query or query

  match workflow:
    direct_response | scope_response | safe_refusal | ask_clarification
        → handlers.direct
    transform_previous_answer → handlers.transform
    reverify_previous_answer → handlers.reverify
    contextual_answer → handlers.contextual
    history_pipeline → complexity(effective) → fast | adaptive | deep
```

Every response attaches:

```json
{
  "gateway": {
    "classification": { "...ChatClassification fields..." },
    "workflow": "history_pipeline",
    "raw_query": "...",
    "effective_query": "..."
  }
}
```

### Streaming

- Non-history workflows: `classifying` → `generating` → token stream (same UX as current early routes)
- History workflows: keep existing V2 streaming
- Emit a gateway `trace_step` for observability

### Cache policy

| Workflow | Cache |
|---|---|
| social / ack / thanks / stop | No global raw-query cache |
| capability / usage_help | Optional, key by intent + locale |
| transform / reverify / contextual | No (session-dependent) |
| history fast/adaptive | Existing cache on **effective_query** + filters |

---

## Errors and resilience

| Situation | Behavior |
|---|---|
| Rule miss + LLM classify failure | Fallback heuristic; never blind Adaptive |
| Invalid LLM JSON | One repair retry; then fallback |
| Transform/reverify without previous answer | Clarification |
| Reverify without citations | Bounded re-retrieve or admit insufficient evidence |
| Unresolvable follow-up | Clarification |
| Safety block | Unchanged; runs before gateway |
| History pipeline failure | Existing V2 degradation |
| LLM classify timeout | Short timeout (config, ~1–2s) then fallback |

---

## Metrics and observability

```text
historiai_gateway_total{intent_family, answer_policy, source}
historiai_gateway_llm_latency_seconds
historiai_gateway_fallback_total{reason}
historiai_workflow_total{workflow}
historiai_history_pipeline_total{complexity_mode}
```

- Always record `trace.gateway`
- Log `reason_code`, `source`, `confidence`
- Do not log credentials or full long transcripts

---

## Testing

### Unit

- Schema validation and `route_chat` matrix
- Rules: greeting, thanks, ok/ack, stop, capability, transform, correction, OOS, unsafe, low-signal
- Multi-intent priority
- Context resolver cases
- LLM-down fallback

### Integration / orchestrator

- “Chào bạn” / “Ok” / “Cảm ơn” → zero retrieval calls (spy/mock QueryService)
- Factoid history → fast grounded path
- Causal history → adaptive
- “Viết ngắn lại còn 3 ý” after an answer → transform, no retrieval
- “Ý thứ hai sai, kiểm tra lại” → reverify path
- “Còn ý nghĩa?” → effective query contains prior topic/entity
- Stream and non-stream share policy
- Cache isolation for social vs history

### Regression to preserve / migrate

- `test_complexity_classifier`
- `test_domain_classifier` (compat wrapper)
- `test_orchestrator_gateway`
- `test_query_retry_resolution` (assertions move toward gateway resolver)

### Golden set

About 30–50 utterances covering the examples in product requirements (social, history, transform, correction, follow-up, multi-intent). Rules + mocked LLM; no live model required in CI.

---

## Migration and rollout

1. Add `conversation_gateway/` + handlers; gate with `ENABLE_CONVERSATION_GATEWAY` (default on in dev once tests pass).
2. Orchestrator: replace early domain + greeting blocks with gateway dispatch.
3. `domain_classifier.py` becomes a compatibility wrapper (or rules are moved into `gateway.rules` with wrapper retained).
4. `complexity_classifier` stops owning greeting/OOS as primary policy; depth-only for history pipeline.
5. `query.py` retry resolution delegates to gateway context resolver when enabled.
6. After green tests and stable metrics, remove dead early-route duplication.

### Rollout sequence

```text
Implement + unit tests
→ flag on local/dev + golden dialogues
→ benchmark: history cases unchanged; non-history must not retrieve
→ optional staging shadow logs for one release
→ default on; watch gateway_fallback_total and wrong-route samples
→ delete obsolete early-route paths
```

---

## Example classifications

### “Ê bạn”

```json
{
  "intent_family": "social",
  "task_type": "greeting",
  "context_relation": "standalone",
  "resolved_query": null,
  "referenced_entities": [],
  "answer_policy": "direct_response",
  "confidence": 0.99,
  "reason_code": "SOCIAL_GREETING",
  "source": "rule"
}
```

### “Hiệp định Genève có nội dung gì?”

```json
{
  "intent_family": "history_query",
  "task_type": "synthesis",
  "context_relation": "standalone",
  "resolved_query": "Nội dung cốt lõi của Hiệp định Genève năm 1954 liên quan đến Việt Nam là gì?",
  "referenced_entities": ["Hiệp định Genève", "Việt Nam"],
  "answer_policy": "adaptive_research",
  "confidence": 0.97,
  "reason_code": "HISTORY_MULTI_CLAIM_SYNTHESIS",
  "source": "rule"
}
```

Note: final fast vs adaptive still comes from ComplexityClassifier inside `history_pipeline`; gateway may suggest `answer_policy` as a hint, but depth is owned by the complexity layer for history tasks. If gateway emits `fast_grounded` vs `adaptive_research`, complexity should respect clear factoid vs multi-claim signals already present today.

### “Viết ngắn lại còn 3 ý”

```json
{
  "intent_family": "answer_transform",
  "task_type": "summarize",
  "context_relation": "refers_previous_answer",
  "resolved_query": null,
  "referenced_entities": [],
  "answer_policy": "transform_previous_answer",
  "confidence": 0.99,
  "reason_code": "TRANSFORM_PREVIOUS_ANSWER",
  "source": "rule"
}
```

### “Ý thứ hai sai rồi, kiểm tra lại”

```json
{
  "intent_family": "correction",
  "task_type": "verify_again",
  "context_relation": "refers_previous_answer",
  "resolved_query": "Kiểm tra lại claim thứ hai của câu trả lời trước dựa trên nguồn gốc.",
  "referenced_entities": [],
  "answer_policy": "reuse_previous_evidence",
  "confidence": 0.98,
  "reason_code": "USER_DISPUTES_CLAIM",
  "source": "rule"
}
```

### “Còn nguyên nhân?”

```json
{
  "intent_family": "follow_up",
  "task_type": "causal",
  "context_relation": "follow_up",
  "resolved_query": "Nguyên nhân của sự kiện đang được thảo luận trong lượt trước là gì?",
  "referenced_entities": [],
  "answer_policy": "adaptive_research",
  "confidence": 0.88,
  "reason_code": "CONTEXTUAL_CAUSAL_FOLLOWUP",
  "source": "llm"
}
```

Resolver must replace the placeholder with the concrete prior topic before retrieval (e.g. include “Hiệp định Genève 1954”).

### “Cảm ơn nha, giờ so sánh Genève 1954 với Paris 1973 giúp tui.”

```json
{
  "intent_family": "history_query",
  "task_type": "comparison",
  "context_relation": "topic_switch",
  "resolved_query": "So sánh Hiệp định Genève năm 1954 và Hiệp định Paris năm 1973.",
  "referenced_entities": ["Hiệp định Genève 1954", "Hiệp định Paris 1973"],
  "answer_policy": "adaptive_research",
  "confidence": 0.99,
  "reason_code": "HISTORY_COMPARISON",
  "source": "llm"
}
```

---

## Implementation notes for the plan

1. Prefer small pure functions for `route_chat`, rule tables, and resolver so unit tests do not need the full graph.
2. Keep V2 research code paths untouched except for receiving an already-resolved effective query and optional gateway trace merge.
3. Feature flag should allow emergency disable back to legacy early-route behavior during rollout.
4. When both gateway `answer_policy` and complexity mode exist for history, document precedence: gateway chooses *whether* to enter history pipeline; complexity chooses *depth* inside it. Gateway `fast_grounded` vs `adaptive_research` is a hint that complexity may confirm via existing keyword signals.

## Open points deferred (not blocking design)

- Attachment-heavy routing details beyond `refers_attachment` enum value
- Whether to later persist `active_topic` on `sessions` table for cheaper context loads
- Shadow-mode dual classification in production (optional operational nicety)
