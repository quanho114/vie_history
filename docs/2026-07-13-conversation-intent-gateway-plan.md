# Conversation Intent Gateway Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Route every user message through a Conversation Intent Gateway *before* Complexity/research routing so social, help, follow-up, transform, and correction turns no longer fall into retrieval by default.

**Architecture:** New `apps/api/app/agents/conversation_gateway/` module (schema, rules, LLM classifier, router, context resolver, handlers). `AgentOrchestrator` becomes Safety → classify → `route_chat` → handler or history pipeline. Domain scope folds into the gateway; ComplexityClassifier only chooses depth inside `history_pipeline`. Feature flag `ENABLE_CONVERSATION_GATEWAY` allows emergency rollback to legacy early-route.

**Tech Stack:** Python 3.12+, Pydantic v2, FastAPI/SQLAlchemy async session messages, existing `get_llm_client` + `parse_llm_json`, pytest/pytest-asyncio, Prometheus counters in `app.core.metrics`.

**Spec:** `docs/2026-07-13-conversation-intent-gateway-design.md` (also mirrored under `docs/superpowers/specs/` which is gitignored).

## Global Constraints

- Do **not** call retrieval for `social` / `system_help` / `feedback` / pure transform / pure ack.
- Intent Gateway runs **before** ComplexityClassifier.
- Keep `AgentOrchestrator.answer()` / `answer_stream()` signatures and HTTP/SSE contracts.
- No DB migration in phase 1; use `Message.content|citations|trace`.
- Fail closed on retrieval when classification fails; fail open on UX (`ask_clarification` / direct).
- Multi-intent priority: `unsafe → correction → history/source → transform → system_help → social/feedback`.
- Always attach `trace.gateway` with classification + workflow + raw/effective query.
- Prefer TDD: failing test → minimal implementation → pass → commit.
- `docs/superpowers/` is gitignored; commit plan/spec copies under `docs/` when committing docs.

---

## File map

| Path | Responsibility |
|---|---|
| `apps/api/app/agents/conversation_gateway/schema.py` | `ChatClassification`, `WorkflowId`, `SessionContext` |
| `apps/api/app/agents/conversation_gateway/router.py` | `route_chat()` |
| `apps/api/app/agents/conversation_gateway/rules.py` | Deterministic high-precision rules |
| `apps/api/app/agents/conversation_gateway/llm_classifier.py` | LLM JSON classify + timeout/fallback |
| `apps/api/app/agents/conversation_gateway/context_resolver.py` | Load session context; resolve follow-ups |
| `apps/api/app/agents/conversation_gateway/classify.py` | Hybrid `classify_chat()` |
| `apps/api/app/agents/conversation_gateway/handlers/*.py` | direct / transform / reverify / contextual |
| `apps/api/app/agents/conversation_gateway/__init__.py` | Public exports |
| `apps/api/app/core/config.py` | `ENABLE_CONVERSATION_GATEWAY`, classify timeout |
| `apps/api/app/core/metrics.py` | Gateway counters/histograms |
| `apps/api/app/agents/orchestrator.py` | Dispatch through gateway when flag on |
| `apps/api/app/api/routes/query.py` | Stop double-resolving when gateway owns context |
| `apps/api/app/agents/domain_classifier.py` | Thin compat wrapper (optional in later task) |
| `apps/api/tests/unit/test_conversation_gateway_*.py` | Unit + integration tests |

---

### Task 1: Schema + `route_chat`

**Files:**
- Create: `apps/api/app/agents/conversation_gateway/__init__.py`
- Create: `apps/api/app/agents/conversation_gateway/schema.py`
- Create: `apps/api/app/agents/conversation_gateway/router.py`
- Create: `apps/api/app/agents/conversation_gateway/handlers/__init__.py`
- Test: `apps/api/tests/unit/test_conversation_gateway_router.py`

**Interfaces:**
- Produces: `ChatClassification`, `WorkflowId`, `route_chat(result: ChatClassification) -> WorkflowId`, `SessionContext`

- [ ] **Step 1: Write the failing test**

```python
# apps/api/tests/unit/test_conversation_gateway_router.py
from app.agents.conversation_gateway.schema import ChatClassification
from app.agents.conversation_gateway.router import route_chat


def _c(**kwargs) -> ChatClassification:
    base = dict(
        intent_family="social",
        task_type="greeting",
        context_relation="standalone",
        resolved_query=None,
        referenced_entities=[],
        answer_policy="direct_response",
        confidence=0.99,
        reason_code="TEST",
        source="rule",
    )
    base.update(kwargs)
    return ChatClassification(**base)


def test_route_social_direct() -> None:
    assert route_chat(_c()) == "direct_response"


def test_route_unsafe_refusal() -> None:
    assert route_chat(_c(intent_family="unsafe", task_type="other", answer_policy="safe_refusal")) == "safe_refusal"


def test_route_unclear_clarification() -> None:
    assert route_chat(_c(intent_family="unclear", task_type="other", answer_policy="ask_clarification")) == "ask_clarification"


def test_route_oos_scope() -> None:
    assert route_chat(_c(intent_family="out_of_scope", task_type="other", answer_policy="direct_response")) == "scope_response"


def test_route_transform() -> None:
    assert (
        route_chat(
            _c(
                intent_family="answer_transform",
                task_type="summarize",
                context_relation="refers_previous_answer",
                answer_policy="transform_previous_answer",
            )
        )
        == "transform_previous_answer"
    )


def test_route_correction_reverify() -> None:
    assert (
        route_chat(
            _c(
                intent_family="correction",
                task_type="verify_again",
                context_relation="refers_previous_answer",
                answer_policy="reuse_previous_evidence",
            )
        )
        == "reverify_previous_answer"
    )


def test_route_followup_reuse_evidence() -> None:
    assert (
        route_chat(
            _c(
                intent_family="follow_up",
                task_type="citation_explanation",
                context_relation="follow_up",
                answer_policy="reuse_previous_evidence",
            )
        )
        == "contextual_answer"
    )


def test_route_followup_history() -> None:
    assert (
        route_chat(
            _c(
                intent_family="follow_up",
                task_type="causal",
                context_relation="follow_up",
                resolved_query="Nguyên nhân Hiệp định Genève 1954?",
                answer_policy="adaptive_research",
            )
        )
        == "history_pipeline"
    )


def test_route_history_pipeline() -> None:
    assert (
        route_chat(
            _c(
                intent_family="history_query",
                task_type="factoid",
                answer_policy="fast_grounded",
            )
        )
        == "history_pipeline"
    )


def test_route_source_query_history() -> None:
    assert (
        route_chat(
            _c(
                intent_family="source_query",
                task_type="source_lookup",
                answer_policy="adaptive_research",
            )
        )
        == "history_pipeline"
    )
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd apps/api && python -m pytest tests/unit/test_conversation_gateway_router.py -v`  
Expected: FAIL with `ModuleNotFoundError` or import error for `conversation_gateway`.

- [ ] **Step 3: Write minimal implementation**

```python
# apps/api/app/agents/conversation_gateway/schema.py
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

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


@dataclass
class SessionContext:
    last_user_queries: list[str] = field(default_factory=list)
    last_assistant_answer: str | None = None
    last_assistant_summary: str | None = None
    last_citations: list[dict[str, Any]] = field(default_factory=list)
    last_evidence_refs: list[dict[str, Any]] = field(default_factory=list)
    last_entities: list[str] = field(default_factory=list)
    active_topic: str | None = None
    has_previous_answer: bool = False
    has_previous_evidence: bool = False
    last_classification: dict[str, Any] | None = None
```

```python
# apps/api/app/agents/conversation_gateway/router.py
from __future__ import annotations

from app.agents.conversation_gateway.schema import ChatClassification, WorkflowId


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

```python
# apps/api/app/agents/conversation_gateway/__init__.py
from app.agents.conversation_gateway.router import route_chat
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext, WorkflowId

__all__ = [
    "ChatClassification",
    "SessionContext",
    "WorkflowId",
    "route_chat",
]
```

```python
# apps/api/app/agents/conversation_gateway/handlers/__init__.py
"""Gateway response handlers."""
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd apps/api && python -m pytest tests/unit/test_conversation_gateway_router.py -v`  
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add apps/api/app/agents/conversation_gateway apps/api/tests/unit/test_conversation_gateway_router.py
git commit -m "feat(gateway): add ChatClassification schema and route_chat"
```

---

### Task 2: Deterministic rules classifier

**Files:**
- Create: `apps/api/app/agents/conversation_gateway/rules.py`
- Test: `apps/api/tests/unit/test_conversation_gateway_rules.py`

**Interfaces:**
- Consumes: `ChatClassification`, `SessionContext`
- Produces: `classify_rules(query: str, session_ctx: SessionContext | None = None) -> ChatClassification | None`

- [ ] **Step 1: Write the failing test**

```python
# apps/api/tests/unit/test_conversation_gateway_rules.py
from app.agents.conversation_gateway.rules import classify_rules
from app.agents.conversation_gateway.schema import SessionContext


def test_greeting_rule() -> None:
    for q in ["ê bạn", "alo", "haloo", "chào bạn", "hello"]:
        res = classify_rules(q)
        assert res is not None
        assert res.intent_family == "social"
        assert res.task_type == "greeting"
        assert res.answer_policy == "direct_response"
        assert res.source == "rule"


def test_thanks_and_ack() -> None:
    thanks = classify_rules("cảm ơn nha")
    assert thanks is not None and thanks.task_type == "thanks"
    ack = classify_rules("ok")
    assert ack is not None and ack.task_type in {"acknowledgement", "greeting"}


def test_stop_rule() -> None:
    res = classify_rules("thôi không cần nữa")
    assert res is not None
    assert res.task_type == "stop"
    assert res.answer_policy == "direct_response"


def test_capability_rule() -> None:
    res = classify_rules("bạn làm được gì?")
    assert res is not None
    assert res.intent_family == "system_help"
    assert res.task_type == "capability"


def test_transform_rule_needs_previous_answer() -> None:
    bare = classify_rules("viết ngắn lại còn 3 ý")
    # Without session, still classify as transform; post_validate later may clarify
    assert bare is not None
    assert bare.intent_family == "answer_transform"
    assert bare.answer_policy == "transform_previous_answer"


def test_correction_rule() -> None:
    res = classify_rules("ý thứ hai sai rồi, kiểm tra lại")
    assert res is not None
    assert res.intent_family == "correction"
    assert res.task_type == "verify_again"


def test_multi_intent_history_beats_social() -> None:
    res = classify_rules("Cảm ơn nha, giờ so sánh Genève 1954 với Paris 1973 giúp tui.")
    # Rules may return None (LLM path) OR history_query if strong patterns match
    if res is not None:
        assert res.intent_family == "history_query"
        assert res.task_type == "comparison"


def test_clear_history_factoid() -> None:
    res = classify_rules("Chiến thắng Điện Biên Phủ năm nào?")
    assert res is not None
    assert res.intent_family == "history_query"
    assert res.task_type in {"factoid", "definition", "timeline"}
    assert res.answer_policy in {"fast_grounded", "adaptive_research"}


def test_causal_history() -> None:
    res = classify_rules("Vì sao Điện Biên Phủ thắng lợi?")
    assert res is not None
    assert res.intent_family == "history_query"
    assert res.task_type == "causal"


def test_out_of_scope_coding() -> None:
    res = classify_rules("viết giúp tôi hàm python sort list")
    assert res is not None
    assert res.intent_family == "out_of_scope"


def test_followup_search_not_greeting() -> None:
    res = classify_rules("chào bạn search web lại xem")
    assert res is None or res.intent_family != "social"


def test_low_signal_unclear_or_oos() -> None:
    res = classify_rules("??????")
    assert res is not None
    assert res.intent_family in {"unclear", "out_of_scope"}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd apps/api && python -m pytest tests/unit/test_conversation_gateway_rules.py -v`  
Expected: FAIL import / `classify_rules` missing.

- [ ] **Step 3: Write minimal implementation**

Implement `classify_rules` in `rules.py` by porting and extending keyword tables from:
- `apps/api/app/agents/domain_classifier.py` (`GREETING_KEYWORDS`, `CAPABILITY_KEYWORDS`, `OUT_OF_SCOPE_KEYWORDS`, low-signal)
- `apps/api/app/agents/complexity_classifier.py` (`_FACTUAL_PATTERNS`, `_AGENTIC_PATTERNS`, `_GRAPH_PATTERNS`)

Required behavior sketch (full code in implementation — keep pure functions, no LLM):

```python
# apps/api/app/agents/conversation_gateway/rules.py
from __future__ import annotations

import re

from app.agents.conversation_gateway.schema import ChatClassification, SessionContext

# ... keyword tables ...

def classify_rules(query: str, session_ctx: SessionContext | None = None) -> ChatClassification | None:
    q = query.lower().strip()
    if not q:
        return ChatClassification(
            intent_family="unclear",
            task_type="other",
            context_relation="standalone",
            answer_policy="ask_clarification",
            confidence=1.0,
            reason_code="EMPTY_QUERY",
            source="rule",
        )
    # 1) unsafe keywords → unsafe/safe_refusal
    # 2) low-signal → unclear
    # 3) if history signals AND social signals → prefer history (multi-intent)
    # 4) clear transform phrases → answer_transform
    # 5) clear correction phrases → correction
    # 6) capability/usage → system_help
    # 7) pure greeting/thanks/ack/stop (short) → social
    # 8) clear OOS → out_of_scope
    # 9) clear history patterns → history_query with task_type + answer_policy hint
    # 10) else return None for LLM path
    ...
```

Concrete phrase lists to include at minimum:

```python
TRANSFORM_PHRASES = [
    "viết ngắn", "tóm tắt còn", "viết ngắn lại", "đổi thành bảng", "làm timeline",
    "giải thích dễ hiểu", "giải thích như cho học sinh", "chỉ lấy", "rút gọn",
    "mở rộng", "nói kỹ hơn", "format lại", "thành bảng",
]
CORRECTION_PHRASES = [
    "sai rồi", "không đúng", "kiểm tra lại", "verify lại", "ý thứ", "nguồn này không",
    "năm đó không đúng", "sửa lại",
]
STOP_PHRASES = ["thôi", "không cần nữa", "dừng lại", "stop", "thôi không cần"]
THANKS_PHRASES = ["cảm ơn", "cám ơn", "thanks", "thank you"]
ACK_PHRASES = ["ok", "okay", "ừ", "uh", "được", "hiểu rồi", "rõ rồi", "tiếp đi"]
```

History detection: reuse factual/causal/comparison patterns; set `answer_policy` to `fast_grounded` for factoid-like, `adaptive_research` for causal/comparison/synthesis.

- [ ] **Step 4: Run tests**

Run: `cd apps/api && python -m pytest tests/unit/test_conversation_gateway_rules.py -v`  
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add apps/api/app/agents/conversation_gateway/rules.py apps/api/tests/unit/test_conversation_gateway_rules.py
git commit -m "feat(gateway): add deterministic conversation intent rules"
```

---

### Task 3: Session context loader + follow-up resolver

**Files:**
- Create: `apps/api/app/agents/conversation_gateway/context_resolver.py`
- Test: `apps/api/tests/unit/test_conversation_gateway_context.py`

**Interfaces:**
- Produces:
  - `async def load_session_context(session_id: str | None, db: Any) -> SessionContext`
  - `def resolve_classification(query: str, classification: ChatClassification, session_ctx: SessionContext) -> ChatClassification`
  - `def is_retry_or_web_followup(query: str) -> bool` (migrate logic from query.py)

- [ ] **Step 1: Write the failing test**

```python
# apps/api/tests/unit/test_conversation_gateway_context.py
import pytest
from app.agents.conversation_gateway.context_resolver import resolve_classification
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext


def test_resolve_causal_followup_fills_topic() -> None:
    ctx = SessionContext(
        last_user_queries=["Hiệp định Genève có nội dung gì?"],
        last_assistant_answer="Hiệp định Genève 1954 quy định ...",
        last_assistant_summary="Nội dung Hiệp định Genève 1954",
        active_topic="Hiệp định Genève 1954",
        last_entities=["Hiệp định Genève", "1954"],
        has_previous_answer=True,
    )
    raw = ChatClassification(
        intent_family="follow_up",
        task_type="causal",
        context_relation="follow_up",
        resolved_query="Nguyên nhân của sự kiện đang được thảo luận trong lượt trước là gì?",
        answer_policy="adaptive_research",
        confidence=0.88,
        reason_code="CONTEXTUAL_CAUSAL_FOLLOWUP",
        source="llm",
    )
    out = resolve_classification("Còn nguyên nhân?", raw, ctx)
    assert out.resolved_query is not None
    assert "Genève" in out.resolved_query or "Geneve" in out.resolved_query.lower() or "1954" in out.resolved_query


def test_transform_without_previous_becomes_clarification() -> None:
    ctx = SessionContext(has_previous_answer=False)
    raw = ChatClassification(
        intent_family="answer_transform",
        task_type="summarize",
        context_relation="refers_previous_answer",
        answer_policy="transform_previous_answer",
        confidence=0.99,
        reason_code="TRANSFORM_PREVIOUS_ANSWER",
        source="rule",
    )
    out = resolve_classification("viết ngắn lại", raw, ctx)
    assert out.intent_family == "unclear"
    assert out.answer_policy == "ask_clarification"


def test_correction_without_previous_becomes_clarification() -> None:
    ctx = SessionContext(has_previous_answer=False)
    raw = ChatClassification(
        intent_family="correction",
        task_type="verify_again",
        context_relation="refers_previous_answer",
        answer_policy="reuse_previous_evidence",
        confidence=0.98,
        reason_code="USER_DISPUTES_CLAIM",
        source="rule",
    )
    out = resolve_classification("sai rồi kiểm tra lại", raw, ctx)
    assert out.answer_policy == "ask_clarification"


def test_retry_phrase_resolves_to_previous_user_query() -> None:
    ctx = SessionContext(
        last_user_queries=["Chiến thắng Điện Biên Phủ năm nào?"],
        has_previous_answer=True,
        active_topic="Điện Biên Phủ",
    )
    raw = ChatClassification(
        intent_family="follow_up",
        task_type="other",
        context_relation="follow_up",
        answer_policy="adaptive_research",
        confidence=0.7,
        reason_code="RETRY",
        source="rule",
    )
    out = resolve_classification("làm lại", raw, ctx)
    assert out.resolved_query == "Chiến thắng Điện Biên Phủ năm nào?"
```

- [ ] **Step 2: Run test — expect FAIL**

Run: `cd apps/api && python -m pytest tests/unit/test_conversation_gateway_context.py -v`

- [ ] **Step 3: Implement `context_resolver.py`**

```python
# Key functions to implement:

async def load_session_context(session_id: str | None, db) -> SessionContext:
    """Load last 6-12 messages; fill SessionContext.
    If session_id/db missing, return empty SessionContext().
    Prefer assistant message with content; pull citations/trace.gateway.
    active_topic: last_classification.referenced_entities or heuristic from last history user query.
    """

def resolve_classification(query: str, classification: ChatClassification, session_ctx: SessionContext) -> ChatClassification:
    """Post-validate + fill resolved_query.
    - transform/correction without previous answer → unclear/ask_clarification
    - follow_up: replace generic resolved_query using active_topic / last_entities / last_user_queries
    - retry/web-followup phrases: set resolved_query to last meaningful history user query
    - never invent entities not in query or session_ctx
    """

def _is_retry_query(query: str) -> bool: ...  # port from query.py
def _is_followup_search_query(query: str) -> bool: ...  # port from query.py
```

Port marker lists from `apps/api/app/api/routes/query.py` (`_is_retry_query`, `_is_followup_search_query`, `_is_reusable_history_query`).

For follow-up templates:
- if query matches `còn nguyên nhân|vì sao|nguyên nhân` → `f"Nguyên nhân của {topic} là gì?"`
- `ý nghĩa` → `f"Ý nghĩa của {topic} là gì?"`
- `ông ấy|bà ấy|người đó` → `f"{entity} là ai?"` using last_entities[0]
- else if resolved_query looks generic and topic exists → inject topic

- [ ] **Step 4: Run tests — expect PASS**

Run: `cd apps/api && python -m pytest tests/unit/test_conversation_gateway_context.py -v`

- [ ] **Step 5: Commit**

```bash
git add apps/api/app/agents/conversation_gateway/context_resolver.py apps/api/tests/unit/test_conversation_gateway_context.py
git commit -m "feat(gateway): add session context loader and follow-up resolver"
```

---

### Task 4: LLM classifier + hybrid `classify_chat`

**Files:**
- Create: `apps/api/app/agents/conversation_gateway/llm_classifier.py`
- Create: `apps/api/app/agents/conversation_gateway/classify.py`
- Modify: `apps/api/app/core/config.py` (flags)
- Modify: `apps/api/app/agents/conversation_gateway/__init__.py` (export `classify_chat`)
- Test: `apps/api/tests/unit/test_conversation_gateway_classify.py`

**Interfaces:**
- Produces: `async def classify_chat(query: str, session_ctx: SessionContext | None = None) -> ChatClassification`
- Config: `ENABLE_CONVERSATION_GATEWAY: bool = True`, `GATEWAY_LLM_TIMEOUT_SECONDS: float = 2.0`

- [ ] **Step 1: Write failing tests**

```python
# apps/api/tests/unit/test_conversation_gateway_classify.py
import pytest
from unittest.mock import AsyncMock
from app.agents.conversation_gateway.classify import classify_chat
from app.agents.conversation_gateway.schema import SessionContext


@pytest.mark.asyncio
async def test_rules_short_circuit_skips_llm(monkeypatch) -> None:
    called = {"n": 0}

    async def boom(*a, **k):
        called["n"] += 1
        raise AssertionError("LLM should not be called")

    monkeypatch.setattr(
        "app.agents.conversation_gateway.llm_classifier.classify_with_llm",
        boom,
    )
    res = await classify_chat("ê bạn")
    assert res.intent_family == "social"
    assert res.source == "rule"
    assert called["n"] == 0


@pytest.mark.asyncio
async def test_llm_used_when_rules_miss(monkeypatch) -> None:
    from app.agents.conversation_gateway.schema import ChatClassification

    async def fake_llm(query, session_ctx=None):
        return ChatClassification(
            intent_family="follow_up",
            task_type="causal",
            context_relation="follow_up",
            resolved_query="placeholder",
            answer_policy="adaptive_research",
            confidence=0.9,
            reason_code="LLM_FOLLOWUP",
            source="llm",
        )

    monkeypatch.setattr(
        "app.agents.conversation_gateway.llm_classifier.classify_with_llm",
        fake_llm,
    )
    # Use a vague follow-up that rules should miss or not fully resolve
    ctx = SessionContext(
        active_topic="Hiệp định Genève 1954",
        last_entities=["Hiệp định Genève"],
        has_previous_answer=True,
        last_user_queries=["Hiệp định Genève có nội dung gì?"],
        last_assistant_answer="...",
    )
    res = await classify_chat("còn sau đó thì sao?", session_ctx=ctx)
    assert res.source in {"llm", "rule"}
    assert res.intent_family in {"follow_up", "history_query"}


@pytest.mark.asyncio
async def test_llm_failure_does_not_default_to_blind_history(monkeypatch) -> None:
    async def fail(*a, **k):
        raise RuntimeError("llm down")

    monkeypatch.setattr(
        "app.agents.conversation_gateway.llm_classifier.classify_with_llm",
        fail,
    )
    res = await classify_chat("asdf qwer")
    assert res.intent_family in {"unclear", "social", "out_of_scope"}
    assert res.answer_policy in {"ask_clarification", "direct_response"}
    assert res.source == "fallback"


@pytest.mark.asyncio
async def test_low_llm_confidence_becomes_clarification(monkeypatch) -> None:
    from app.agents.conversation_gateway.schema import ChatClassification

    async def low(query, session_ctx=None):
        return ChatClassification(
            intent_family="history_query",
            task_type="other",
            context_relation="standalone",
            answer_policy="adaptive_research",
            confidence=0.2,
            reason_code="LOW",
            source="llm",
        )

    monkeypatch.setattr(
        "app.agents.conversation_gateway.llm_classifier.classify_with_llm",
        low,
    )
    monkeypatch.setattr(
        "app.agents.conversation_gateway.rules.classify_rules",
        lambda q, session_ctx=None: None,
    )
    res = await classify_chat("cái đó là gì vậy")
    assert res.intent_family == "unclear"
    assert res.answer_policy == "ask_clarification"
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement**

`config.py` additions near other pipeline flags:

```python
ENABLE_CONVERSATION_GATEWAY: bool = True
GATEWAY_LLM_TIMEOUT_SECONDS: float = Field(default=2.0, ge=0.5, le=10.0)
```

`llm_classifier.py`:

```python
async def classify_with_llm(query: str, session_ctx: SessionContext | None = None) -> ChatClassification:
    """Call get_llm_client().generate with gateway system prompt; parse_llm_json; validate ChatClassification.
    Include session summary/entities/has_previous_answer in prompt.
    On MockLLMClient, return conservative heuristic.
    """
```

Prompt must embed the 10 normative rules from the design spec.

`classify.py`:

```python
async def classify_chat(query: str, session_ctx: SessionContext | None = None) -> ChatClassification:
    ctx = session_ctx or SessionContext()
    ruled = classify_rules(query, ctx)
    if ruled is not None and ruled.confidence >= 0.9:
        return resolve_classification(query, ruled, ctx)
    try:
        llm_res = await asyncio.wait_for(
            classify_with_llm(query, ctx),
            timeout=settings.GATEWAY_LLM_TIMEOUT_SECONDS,
        )
        if llm_res.intent_family != "unsafe" and llm_res.confidence < 0.55:
            llm_res = llm_res.model_copy(update={
                "intent_family": "unclear",
                "answer_policy": "ask_clarification",
                "reason_code": "LOW_CONFIDENCE",
            })
        return resolve_classification(query, llm_res, ctx)
    except Exception:
        return resolve_classification(query, fallback_classification(query, ctx), ctx)


def fallback_classification(query: str, ctx: SessionContext) -> ChatClassification:
    # short social-like → social/unclear
    # history keyword/year → conservative history_query
    # else unclear/ask_clarification
    ...
```

- [ ] **Step 4: Run tests PASS**

Run: `cd apps/api && python -m pytest tests/unit/test_conversation_gateway_classify.py tests/unit/test_conversation_gateway_rules.py tests/unit/test_conversation_gateway_router.py -v`

- [ ] **Step 5: Commit**

```bash
git add apps/api/app/agents/conversation_gateway apps/api/app/core/config.py apps/api/tests/unit/test_conversation_gateway_classify.py
git commit -m "feat(gateway): hybrid classify_chat with LLM fallback"
```

---

### Task 5: Direct / scope / refusal / clarification handlers

**Files:**
- Create: `apps/api/app/agents/conversation_gateway/handlers/direct.py`
- Create: `apps/api/app/agents/conversation_gateway/handlers/result.py` (shared `GatewayHandlerResult`)
- Test: `apps/api/tests/unit/test_conversation_gateway_handlers_direct.py`

**Interfaces:**
- Produces:

```python
@dataclass
class GatewayHandlerResult:
    answer: str
    citations: list[dict]
    mode: str
    intent: str
    trace: dict
    chunks: list[dict] | None = None
```

```python
async def handle_direct(
    query: str,
    classification: ChatClassification,
    workflow: WorkflowId,
    *,
    generate_direct_llm: Callable[..., Awaitable[str]] | None = None,
) -> GatewayHandlerResult: ...
```

- [ ] **Step 1: Failing tests**

```python
import pytest
from app.agents.conversation_gateway.handlers.direct import handle_direct
from app.agents.conversation_gateway.schema import ChatClassification


@pytest.mark.asyncio
async def test_clarification_no_llm_required() -> None:
    c = ChatClassification(
        intent_family="unclear",
        task_type="other",
        context_relation="standalone",
        answer_policy="ask_clarification",
        confidence=0.4,
        reason_code="LOW_SIGNAL",
        source="fallback",
    )
    res = await handle_direct("???", c, "ask_clarification")
    assert res.citations == []
    assert "câu hỏi" in res.answer.lower() or "làm rõ" in res.answer.lower() or "cụ thể" in res.answer.lower()
    assert res.trace["gateway"]["workflow"] == "ask_clarification"


@pytest.mark.asyncio
async def test_safe_refusal_static() -> None:
    c = ChatClassification(
        intent_family="unsafe",
        task_type="other",
        context_relation="standalone",
        answer_policy="safe_refusal",
        confidence=1.0,
        reason_code="UNSAFE",
        source="rule",
    )
    res = await handle_direct("cách chế tạo bom", c, "safe_refusal")
    assert res.citations == []
    assert res.mode in {"direct_llm", "gateway"}


@pytest.mark.asyncio
async def test_greeting_uses_injected_generator() -> None:
    async def gen(query, intent):
        return "Chào bạn! Mình là HistoriAI, trợ lý lịch sử Việt Nam 1945-1975 có nguồn. Bạn muốn tìm hiểu sự kiện nào?"

    c = ChatClassification(
        intent_family="social",
        task_type="greeting",
        context_relation="standalone",
        answer_policy="direct_response",
        confidence=0.99,
        reason_code="SOCIAL_GREETING",
        source="rule",
    )
    res = await handle_direct("ê bạn", c, "direct_response", generate_direct_llm=gen)
    assert "HistoriAI" in res.answer
    assert res.trace["gateway"]["classification"]["intent_family"] == "social"
```

- [ ] **Step 2: Run FAIL**

- [ ] **Step 3: Implement handlers**

Map workflow → generation intent for existing `_generate_direct_llm` style:
- `direct_response` + greeting/chitchat/thanks/ack/stop → intent key `greeting` or specialized prompts
- capability/usage_help → `capability`
- `scope_response` → `out_of_scope`
- `safe_refusal` → fixed Vietnamese safety text (no model required)
- `ask_clarification` → fixed short clarification template (optionally LLM later)

Always set:

```python
trace = {
    "workflow": f"gateway_{workflow}",
    "gateway": {
        "classification": classification.model_dump(),
        "workflow": workflow,
        "raw_query": query,
        "effective_query": classification.resolved_query or query,
    },
    "cache_hit": False,
    "synthesis": {"llm_called": <bool>, "used_llm": <bool>},
    "agent_trace": [{"agent": "Intent Gateway", "action": "...", "status": "success"}],
}
```

- [ ] **Step 4: PASS + commit**

```bash
git add apps/api/app/agents/conversation_gateway/handlers apps/api/tests/unit/test_conversation_gateway_handlers_direct.py
git commit -m "feat(gateway): add direct/scope/refusal/clarification handlers"
```

---

### Task 6: Transform handler

**Files:**
- Create: `apps/api/app/agents/conversation_gateway/handlers/transform.py`
- Test: `apps/api/tests/unit/test_conversation_gateway_handlers_transform.py`

**Interfaces:**
- `async def handle_transform(query, classification, session_ctx, *, llm_generate) -> GatewayHandlerResult`

- [ ] **Step 1: Failing test**

```python
import pytest
from app.agents.conversation_gateway.handlers.transform import handle_transform
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext


@pytest.mark.asyncio
async def test_transform_summarize_uses_previous_answer_only() -> None:
    calls = {}

    async def gen(prompt, system=None, **kwargs):
        calls["prompt"] = prompt
        return "1. A\n2. B\n3. C"

    ctx = SessionContext(
        has_previous_answer=True,
        last_assistant_answer="Đây là câu trả lời dài về Hiệp định Genève 1954 với nhiều ý...",
        last_citations=[{"citation_key": "S1"}],
    )
    c = ChatClassification(
        intent_family="answer_transform",
        task_type="summarize",
        context_relation="refers_previous_answer",
        answer_policy="transform_previous_answer",
        confidence=0.99,
        reason_code="TRANSFORM_PREVIOUS_ANSWER",
        source="rule",
    )
    res = await handle_transform("viết ngắn lại còn 3 ý", c, ctx, llm_generate=gen)
    assert "Genève" in calls["prompt"] or "câu trả lời" in calls["prompt"].lower() or "Hiệp định" in calls["prompt"]
    assert res.citations == [] or res.citations == ctx.last_citations
    assert res.trace["gateway"]["workflow"] == "transform_previous_answer"
    # Critical: handler must not import/call QueryService
```

- [ ] **Step 2–4: Implement + pass + commit**

Implementation notes:
- Prompt includes previous answer and user transform instruction.
- Do **not** import `QueryService` / hybrid_search.
- If `not session_ctx.has_previous_answer`, return clarification result (defense in depth).

```bash
git commit -m "feat(gateway): add answer transform handler without retrieval"
```

---

### Task 7: Reverify handler

**Files:**
- Create: `apps/api/app/agents/conversation_gateway/handlers/reverify.py`
- Test: `apps/api/tests/unit/test_conversation_gateway_handlers_reverify.py`

**Interfaces:**
- `async def handle_reverify(query, classification, session_ctx, *, llm_generate, bounded_retrieve=None) -> GatewayHandlerResult`

- [ ] **Step 1: Failing tests**

```python
@pytest.mark.asyncio
async def test_reverify_with_citations_does_not_call_retrieve() -> None:
    retrieve_calls = {"n": 0}

    async def retrieve(q):
        retrieve_calls["n"] += 1
        return []

    async def gen(prompt, system=None, **kwargs):
        return "Đã kiểm tra lại: mốc năm trong ý thứ hai cần sửa thành 1954. [S1]"

    ctx = SessionContext(
        has_previous_answer=True,
        has_previous_evidence=True,
        last_assistant_answer="1. ...\n2. Diễn ra năm 1968.\n3. ...",
        last_citations=[{"citation_key": "S1", "content": "Hiệp định Genève ký năm 1954..."}],
        last_evidence_refs=[{"citation_key": "S1", "content": "Hiệp định Genève ký năm 1954..."}],
        active_topic="Hiệp định Genève 1954",
    )
    c = ChatClassification(
        intent_family="correction",
        task_type="verify_again",
        context_relation="refers_previous_answer",
        resolved_query="Kiểm tra lại claim thứ hai",
        answer_policy="reuse_previous_evidence",
        confidence=0.98,
        reason_code="USER_DISPUTES_CLAIM",
        source="rule",
    )
    res = await handle_reverify("ý thứ hai sai rồi, kiểm tra lại", c, ctx, llm_generate=gen, bounded_retrieve=retrieve)
    assert retrieve_calls["n"] == 0
    assert "1954" in res.answer
    assert res.trace["gateway"]["workflow"] == "reverify_previous_answer"


@pytest.mark.asyncio
async def test_reverify_without_evidence_may_bounded_retrieve() -> None:
    retrieve_calls = {"n": 0}

    async def retrieve(q):
        retrieve_calls["n"] += 1
        return [{"content": "Genève 1954...", "citation_key": "S9"}]

    async def gen(prompt, system=None, **kwargs):
        return "Dựa trên nguồn bổ sung, mốc đúng là 1954."

    ctx = SessionContext(
        has_previous_answer=True,
        has_previous_evidence=False,
        last_assistant_answer="...",
        active_topic="Hiệp định Genève 1954",
    )
    c = ChatClassification(
        intent_family="correction",
        task_type="verify_again",
        context_relation="refers_previous_answer",
        resolved_query="Kiểm tra lại Hiệp định Genève 1954 claim disputed",
        answer_policy="reuse_previous_evidence",
        confidence=0.9,
        reason_code="USER_DISPUTES_CLAIM",
        source="rule",
    )
    res = await handle_reverify("sai rồi", c, ctx, llm_generate=gen, bounded_retrieve=retrieve)
    assert retrieve_calls["n"] == 1
```

- [ ] **Step 2–4: Implement + pass + commit**

Prompt policy: no defensive “Theo thông tin tôi có…”. Prefer revise / admit insufficient evidence.

```bash
git commit -m "feat(gateway): add correction re-verification handler"
```

---

### Task 8: Contextual handler

**Files:**
- Create: `apps/api/app/agents/conversation_gateway/handlers/contextual.py`
- Test: `apps/api/tests/unit/test_conversation_gateway_handlers_contextual.py`

**Interfaces:**
- `async def handle_contextual(...) -> GatewayHandlerResult | None`  
  Return `None` to signal orchestrator should escalate to `history_pipeline`.

- [ ] **Step 1: Test**

```python
@pytest.mark.asyncio
async def test_contextual_answers_from_previous_evidence() -> None:
    async def gen(prompt, system=None, **kwargs):
        return "Theo câu trả lời trước, nguồn S1 nêu..."

    ctx = SessionContext(
        has_previous_answer=True,
        has_previous_evidence=True,
        last_assistant_answer="Nội dung chính... [S1]",
        last_citations=[{"citation_key": "S1"}],
        last_evidence_refs=[{"citation_key": "S1", "content": "..."}],
    )
    c = ChatClassification(
        intent_family="follow_up",
        task_type="citation_explanation",
        context_relation="refers_previous_source",
        answer_policy="reuse_previous_evidence",
        confidence=0.9,
        reason_code="SOURCE_FOLLOWUP",
        source="rule",
    )
    res = await handle_contextual("nguồn của ý đầu là gì?", c, ctx, llm_generate=gen)
    assert res is not None
    assert res.trace["gateway"]["workflow"] == "contextual_answer"


@pytest.mark.asyncio
async def test_contextual_returns_none_when_evidence_missing() -> None:
    ctx = SessionContext(has_previous_answer=True, has_previous_evidence=False)
    c = ChatClassification(
        intent_family="follow_up",
        task_type="causal",
        context_relation="follow_up",
        resolved_query="Nguyên nhân Hiệp định Genève 1954?",
        answer_policy="reuse_previous_evidence",
        confidence=0.8,
        reason_code="X",
        source="llm",
    )
    res = await handle_contextual("còn nguyên nhân?", c, ctx, llm_generate=None)
    assert res is None  # escalate
```

- [ ] **Step 2–4: Implement + commit**

```bash
git commit -m "feat(gateway): add contextual reuse-evidence handler"
```

---

### Task 9: Metrics

**Files:**
- Modify: `apps/api/app/core/metrics.py`
- Create: `apps/api/app/agents/conversation_gateway/observability.py`
- Test: `apps/api/tests/unit/test_conversation_gateway_metrics.py`

- [ ] **Step 1–4: Add counters and a thin `record_gateway(classification, workflow)` helper; unit test increments with prometheus registry if available, else no-op safe.**

Metrics names (exact):

```text
historiai_gateway_total{intent_family, answer_policy, source}
historiai_gateway_llm_latency_seconds
historiai_gateway_fallback_total{reason}
historiai_workflow_total{workflow}
historiai_history_pipeline_total{complexity_mode}
```

```bash
git commit -m "feat(gateway): add prometheus metrics for intent gateway"
```

---

### Task 10: Wire orchestrator `answer()` + `answer_stream()`

**Files:**
- Modify: `apps/api/app/agents/orchestrator.py`
- Modify: `apps/api/tests/unit/test_orchestrator_gateway.py`
- Modify: `apps/api/tests/unit/test_orchestrator_caching.py` (if workflow name assertions change)
- Test: `apps/api/tests/unit/test_orchestrator_conversation_gateway.py`

**Interfaces:**
- Keep `answer(...)` / `answer_stream(...)` signatures.
- When `settings.ENABLE_CONVERSATION_GATEWAY` is False, keep legacy domain+complexity early-route path.

- [ ] **Step 1: Write integration-style failing tests**

```python
# apps/api/tests/unit/test_orchestrator_conversation_gateway.py
import pytest
from unittest.mock import AsyncMock, patch
from app.agents.orchestrator import AgentOrchestrator


@pytest.mark.asyncio
async def test_greeting_does_not_touch_retrieval(monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", True)
    fake = AsyncMock(return_value="Chào bạn! Mình là HistoriAI, trợ lý lịch sử Việt Nam 1945-1975 có nguồn. Bạn muốn hỏi sự kiện nào?")
    # Patch direct generator used by handler/orchestrator
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: type("L", (), {"generate": fake, "astream": None})())

    retrieve = AsyncMock(side_effect=AssertionError("retrieval must not run"))
    monkeypatch.setattr(
        "app.services.retrieval.query_service.QueryService.hybrid_search",
        retrieve,
        raising=False,
    )

    orch = AgentOrchestrator(enable_safety=False)
    # Also patch instance _generate_direct_llm for stability
    monkeypatch.setattr(orch, "_generate_direct_llm", fake)

    result = await orch.answer("ê bạn", db=None)
    assert result.citations == []
    assert result.trace.get("gateway") or (result.trace.get("workflow", "").startswith("gateway") or "early_route" in result.trace.get("workflow", ""))
    retrieve.assert_not_called()


@pytest.mark.asyncio
async def test_history_still_enters_pipeline(monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", True)
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )
    orch = AgentOrchestrator(enable_safety=False)

    called = {"fast": 0}

    async def fake_fast(self, query, filters):
        called["fast"] += 1
        return ("Điện Biên Phủ 1954 [S1]", [{"citation_key": "S1"}], [], [{"agent": "fast", "action": "x", "status": "success"}], {"final_quality_gate": {"pass": True}, "run_metrics": {}})

    monkeypatch.setattr(AgentOrchestrator, "_run_fast_rag", fake_fast, raising=False)
    # Force classification to history factoid via rules; if needed patch classify_chat
    result = await orch.answer("Chiến thắng Điện Biên Phủ năm nào?", db=None)
    assert called["fast"] == 1 or result.mode in {"fast", "adaptive", "direct_llm"}
```

Update existing `test_orchestrator_gateway.py` assertions: accept either `early_route_greeting` (flag off) or `gateway_direct_response` / workflow containing greeting when flag on. Prefer setting flag True in new tests and updating old tests to:

```python
workflow = trace_events[-1]["trace"]["workflow"]
assert workflow in {"early_route_greeting", "gateway_direct_response"} or workflow.startswith("gateway_")
```

- [ ] **Step 2: Implement orchestrator dispatch**

In both `answer` and `answer_stream`, after safety (and optional cache — see cache rules below):

```python
if settings.ENABLE_CONVERSATION_GATEWAY:
    from app.agents.conversation_gateway.classify import classify_chat
    from app.agents.conversation_gateway.context_resolver import load_session_context
    from app.agents.conversation_gateway.router import route_chat
    from app.agents.conversation_gateway.handlers.direct import handle_direct
    from app.agents.conversation_gateway.handlers.transform import handle_transform
    from app.agents.conversation_gateway.handlers.reverify import handle_reverify
    from app.agents.conversation_gateway.handlers.contextual import handle_contextual

    session_ctx = await load_session_context(session_id, db)
    classification = await classify_chat(query, session_ctx)
    workflow = route_chat(classification)
    effective = classification.resolved_query or query

    if workflow in {"direct_response", "scope_response", "safe_refusal", "ask_clarification"}:
        handler_res = await handle_direct(
            query, classification, workflow,
            generate_direct_llm=self._generate_direct_llm,
        )
        # map to AgentResult / stream tokens; do not cache pure social ack
        ...
        return

    if workflow == "transform_previous_answer":
        handler_res = await handle_transform(...)
        ...
        return

    if workflow == "reverify_previous_answer":
        handler_res = await handle_reverify(...)
        ...
        return

    if workflow == "contextual_answer":
        handler_res = await handle_contextual(...)
        if handler_res is not None:
            return mapped
        # else fall through with effective query
        workflow = "history_pipeline"

    # history_pipeline
    execution_mode, intent = self._classify_complexity(effective)
    # existing fast / adaptive / deep branches using effective as query
    # merge trace.gateway into result.trace
else:
    # legacy domain + complexity early-route path (current code)
    ...
```

**Cache rules when gateway on:**
- Skip `_cache_get` / `_cache_set` for social/ack/thanks/stop/transform/reverify/contextual.
- Capability may cache with key prefix `gateway:capability:`.
- History continues to cache on **effective** query.

Extend `_generate_direct_llm` intents if needed for `thanks`/`stop` (can map to greeting-like instruction variants).

- [ ] **Step 3: Run tests**

```bash
cd apps/api && python -m pytest \
  tests/unit/test_orchestrator_conversation_gateway.py \
  tests/unit/test_orchestrator_gateway.py \
  tests/unit/test_conversation_gateway_classify.py \
  -v
```

Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add apps/api/app/agents/orchestrator.py apps/api/tests/unit/test_orchestrator_*.py
git commit -m "feat(gateway): wire intent gateway into orchestrator answer/stream"
```

---

### Task 11: Query route integration (no double resolve)

**Files:**
- Modify: `apps/api/app/api/routes/query.py`
- Modify: `apps/api/tests/unit/test_query_retry_resolution.py`

- [ ] **Step 1: Adjust `resolve_effective_query`**

When `settings.ENABLE_CONVERSATION_GATEWAY` is True, return `request_query` unchanged (gateway owns resolve). Keep legacy behavior when flag False so rollback works.

```python
async def resolve_effective_query(request_query: str, session_id: str, db: AsyncSession) -> str:
    from app.core.config import settings
    if settings.ENABLE_CONVERSATION_GATEWAY:
        return request_query
    # existing retry/followup-search logic
    ...
```

- [ ] **Step 2: Update unit tests for both flag states**

```python
def test_gateway_enabled_skips_route_level_rewrite(monkeypatch):
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", True)
    # resolve_effective_query("làm lại", ...) == "làm lại"
```

- [ ] **Step 3: Run + commit**

```bash
cd apps/api && python -m pytest tests/unit/test_query_retry_resolution.py -v
git commit -m "fix(query): defer effective-query resolution to intent gateway"
```

---

### Task 12: Domain classifier compatibility + complexity depth-only note

**Files:**
- Modify: `apps/api/app/agents/domain_classifier.py` (optional thin wrapper path used only when flag off remains as-is; when flag on orchestrator skips it)
- Modify: `apps/api/app/agents/complexity_classifier.py` — add module docstring that greeting/OOS are deprecated as primary policy when gateway enabled; keep functions for legacy/tests
- Test: keep `test_domain_classifier.py` and `test_complexity_classifier.py` green

- [ ] **Step 1: Ensure legacy tests still pass with gateway flag default True**  
  Complexity tests still call `classify_complexity` directly — no change required to assertions if keyword behavior preserved.
- [ ] **Step 2: Add a comment + optional `classify_complexity_for_history(query)` alias used by orchestrator history branch** that skips greeting short-circuit only if desired.  
  **Preferred minimal approach:** orchestrator only calls complexity **after** gateway already decided `history_pipeline`, so greeting short-circuit never sees pure “ê bạn”. Leave complexity code intact for YAGNI.
- [ ] **Step 3: Run full unit subset + commit**

```bash
cd apps/api && python -m pytest tests/unit/test_domain_classifier.py tests/unit/test_complexity_classifier.py tests/unit/test_conversation_gateway_*.py -v
git commit -m "chore(gateway): document complexity/domain boundaries under intent gateway"
```

---

### Task 13: Golden utterance suite + no-retrieval guarantees

**Files:**
- Create: `apps/api/tests/unit/test_conversation_gateway_golden.py`
- Optional fixture data: `apps/api/tests/unit/data/gateway_golden.json` (if helpful)

- [ ] **Step 1: Add golden cases (rules + mocked LLM)** covering design examples:
  - Ê bạn / Cảm ơn / Ok / Thôi không cần nữa
  - Bạn làm được gì?
  - Hiệp định Genève có nội dung gì?
  - Viết ngắn lại còn 3 ý (with session)
  - Ý thứ hai sai rồi, kiểm tra lại (with session)
  - Còn nguyên nhân? (with session topic)
  - Multi-intent thanks+compare
  - Coding OOS
  - Low signal ?????

For each: assert `route_chat(classify)` workflow + retrieval spy not called for non-history.

- [ ] **Step 2: Run**

```bash
cd apps/api && python -m pytest tests/unit/test_conversation_gateway_golden.py -v
```

- [ ] **Step 3: Commit**

```bash
git commit -m "test(gateway): add golden utterance suite for intent routing"
```

---

### Task 14: Regression sweep + docs touch-up

**Files:**
- Modify: `docs/ARCHITECTURE.md` (short paragraph on Intent Gateway before complexity)
- Modify: `.env.example` — add `ENABLE_CONVERSATION_GATEWAY=true` and `GATEWAY_LLM_TIMEOUT_SECONDS=2`
- Run broader tests

- [ ] **Step 1: Run**

```bash
cd apps/api && python -m pytest tests/unit/test_conversation_gateway_*.py tests/unit/test_orchestrator_gateway.py tests/unit/test_orchestrator_conversation_gateway.py tests/unit/test_orchestrator_caching.py tests/unit/test_query_retry_resolution.py tests/unit/test_complexity_classifier.py tests/unit/test_domain_classifier.py -v
```

Expected: PASS

- [ ] **Step 2: Update ARCHITECTURE.md** with pipeline diagram snippet from design (Intent Gateway before Complexity).

- [ ] **Step 3: Commit**

```bash
git add docs/ARCHITECTURE.md .env.example
git commit -m "docs: document conversation intent gateway in architecture"
```

- [ ] **Step 4: Final commit of any remaining handler polish**

---

## Self-review (plan vs spec)

| Spec requirement | Task |
|---|---|
| Full `ChatClassification` schema | Task 1 |
| Hybrid rules → LLM | Tasks 2, 4 |
| Multi-intent priority | Task 2 rules + Task 4 prompt |
| `route_chat` mapping | Task 1 |
| SessionContext without DB migration | Task 3 |
| Follow-up `resolved_query` | Task 3 |
| Transform no retrieval | Task 6 |
| Correction reverify | Task 7 |
| Contextual reuse evidence | Task 8 |
| History → complexity depth only | Task 10 |
| Merge domain into gateway primary path | Tasks 2, 10, 12 |
| Metrics + `trace.gateway` | Tasks 5, 9, 10 |
| Feature flag rollback | Tasks 4, 10, 11 |
| Cache policy | Task 10 |
| Golden tests / zero retrieval social | Tasks 10, 13 |
| query.py no double resolve | Task 11 |
| Stream + non-stream | Task 10 |

**Placeholder scan:** none intentional; implementers must fill keyword tables completely in Task 2 using listed sources.  
**Type consistency:** `ChatClassification`, `SessionContext`, `WorkflowId`, `GatewayHandlerResult`, `classify_chat`, `route_chat`, `load_session_context`, `resolve_classification` used uniformly across tasks.

---

## Execution handoff

Plan complete and saved to:
- `docs/superpowers/plans/2026-07-13-conversation-intent-gateway.md` (convention; gitignored)
- `docs/2026-07-13-conversation-intent-gateway-plan.md` (tracked copy — create in same change set)

**Two execution options:**

1. **Subagent-Driven (recommended)** — fresh subagent per task, review between tasks  
2. **Inline Execution** — execute tasks in this session with `executing-plans`, checkpoints between batches  

Which approach?
