"""Streaming contract tests for AgentOrchestrator (V2)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from app.agents.domain_classifier import DomainDecision, DomainResult
from app.agents.orchestrator import AgentOrchestrator
from app.core.exceptions import LLMInvocationError


@pytest.mark.asyncio
async def test_orchestrator_answer_stream_generator() -> None:
    orchestrator = AgentOrchestrator()

    async def mock_stream_graph(initial_state, thread_id):
        yield {
            "research": {
                "execution_mode": "adaptive",
                "agent_trace": [{"agent": "Research", "action": "Planning", "status": "success"}],
            }
        }
        yield {
            "tools": {
                "retrieved_chunks": [{"content": "Evidence chunk 1 [S1]", "document_title": "Doc 1"}],
                "agent_trace": [
                    {"agent": "Research", "action": "Planning", "status": "success"},
                    {"agent": "Tools", "action": "Retrieving", "status": "success"},
                ],
            }
        }
        yield {
            "final": {
                "answer": "This is a mock answer [S1].",
                "citations": [{"document_title": "Doc 1"}],
                "agent_trace": [
                    {"agent": "Research", "action": "Planning", "status": "success"},
                    {"agent": "Tools", "action": "Retrieving", "status": "success"},
                    {"agent": "Final", "action": "Done", "status": "success"},
                ],
            }
        }

    orchestrator._stream_agent_graph = mock_stream_graph
    db_mock = AsyncMock()
    mock_rules_res = DomainResult(
        decision=DomainDecision.IN_SCOPE,
        confidence=1.0,
        source="rule",
        reason="test",
    )
    events = []
    with patch("app.core.credentials.CredentialValidator.ensure_llm_available", new_callable=AsyncMock):
        with patch("app.agents.domain_classifier._classifier.classify_rules", return_value=mock_rules_res):
            with patch.object(orchestrator, "_classify_complexity", return_value=("adaptive", "fast")):
                async for event in orchestrator.answer_stream("Test query", db=db_mock, mode="factual"):
                    events.append(event)

    stages = [ev["stage"] for ev in events if ev.get("type") == "stage"]
    assert "classifying" in stages
    tokens = [ev["token"] for ev in events if ev.get("type") == "token"]
    assert len(tokens) > 0
    citations = [ev["citations"] for ev in events if ev.get("type") == "citations"][0]
    assert isinstance(citations, list)
    trace = [ev["trace"] for ev in events if ev.get("type") == "trace"][-1]
    assert trace["workflow"] in {"adaptive_research", "langgraph_multi_agent", "fast_grounded"}
    assert events[-1] == {"type": "done"}


@pytest.mark.asyncio
async def test_stream_surfaces_llm_failure_without_running_fallback() -> None:
    orchestrator = AgentOrchestrator()
    orchestrator._fallback_answer = AsyncMock()

    async def failing_stream_graph(initial_state, thread_id):
        del initial_state, thread_id
        raise LLMInvocationError(cause_type="RuntimeError", provider="gemini")
        yield {}

    orchestrator._stream_agent_graph = failing_stream_graph
    rules = DomainResult(
        decision=DomainDecision.IN_SCOPE,
        confidence=1.0,
        source="rule",
        reason="test",
    )
    events = []
    with patch("app.core.credentials.CredentialValidator.ensure_llm_available", new_callable=AsyncMock):
        with patch("app.agents.domain_classifier._classifier.classify_rules", return_value=rules):
            with patch.object(orchestrator, "_classify_complexity", return_value=("adaptive", "timeline")):
                async for event in orchestrator.answer_stream(
                    "Diễn biến Điện Biên Phủ 1954",
                    db=AsyncMock(),
                    mode="adaptive",
                ):
                    events.append(event)

    assert any(event.get("type") == "error" for event in events)
    trace = next(event["trace"] for event in events if event.get("type") == "trace")
    assert trace["termination_reason"] == "llm_failed"
    orchestrator._fallback_answer.assert_not_awaited()
