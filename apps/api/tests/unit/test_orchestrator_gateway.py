import pytest
from unittest.mock import AsyncMock
from app.agents.orchestrator import AgentOrchestrator
from app.services.llm.client import LLMToken


class FakeLLM:
    def __init__(self, response_tokens):
        self.response_tokens = response_tokens

    async def astream(self, prompt, **kwargs):
        for token in self.response_tokens:
            yield LLMToken(text=token)

    async def generate(self, prompt, **kwargs):
        return "".join(self.response_tokens)


@pytest.mark.asyncio
async def test_casual_greeting_stream_bypasses_llm(monkeypatch) -> None:
    # Set fake LLM and mock credentials verification to bypass key check
    fake_llm = FakeLLM(["Xin chào, ", "mình là ", "HistoriAI."])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)

    orchestrator = AgentOrchestrator(enable_safety=False)
    events = []
    async for event in orchestrator.answer_stream("ê bạn", db=None):
        events.append(event)

    assert events[-1] == {"type": "done"}
    assert any(event.get("type") == "token" for event in events)
    trace_events = [event for event in events if event.get("type") == "trace"]
    assert trace_events
    assert trace_events[-1]["trace"]["workflow"] == "early_route_greeting"


@pytest.mark.asyncio
async def test_loose_casual_greeting_stream_bypasses_llm(monkeypatch) -> None:
    fake_llm = FakeLLM(["Chào bạn, ", "mình là ", "HistoriAI."])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)

    orchestrator = AgentOrchestrator(enable_safety=False)
    events = []
    async for event in orchestrator.answer_stream("haloo", db=None):
        events.append(event)

    answer = "".join(event["token"] for event in events if event.get("type") == "token")
    assert events[-1] == {"type": "done"}
    assert "HistoriAI" in answer
    trace_events = [event for event in events if event.get("type") == "trace"]
    assert trace_events
    assert trace_events[-1]["trace"]["workflow"] == "early_route_greeting"


@pytest.mark.asyncio
async def test_low_signal_text_stream_bypasses_llm(monkeypatch) -> None:
    # Low-signal text still goes to standard out-of-scope bypass or rules
    orchestrator = AgentOrchestrator(enable_safety=False)
    events = []
    async for event in orchestrator.answer_stream("eeeeeeeeeeeeeeeeee\\", db=None):
        events.append(event)

    answer = "".join(event["token"] for event in events if event.get("type") == "token")
    assert events[-1] == {"type": "done"}
    assert "mình chưa hiểu rõ" in answer.lower()
    trace_events = [event for event in events if event.get("type") == "trace"]
    assert trace_events
    assert trace_events[-1]["trace"]["workflow"] == "early_route_out_of_scope"


@pytest.mark.asyncio
async def test_capability_stream_bypasses_llm(monkeypatch) -> None:
    fake_llm = FakeLLM(["Mình là ", "HistoriAI và ", "có khả năng giúp bạn."])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)

    orchestrator = AgentOrchestrator(enable_safety=False)
    events = []
    async for event in orchestrator.answer_stream("bạn có khả năng gì?", db=None):
        events.append(event)

    answer = "".join(event["token"] for event in events if event.get("type") == "token")
    assert events[-1] == {"type": "done"}
    assert "HistoriAI" in answer
    trace_events = [event for event in events if event.get("type") == "trace"]
    assert trace_events
    assert trace_events[-1]["trace"]["workflow"] == "early_route_capability"


def test_normal_analysis_queries_use_bounded_fast_rag(monkeypatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_AUTONOMOUS_AGENT_LOOP", False)
    orchestrator = AgentOrchestrator(enable_safety=False)

    mode, intent = orchestrator._classify_complexity(
        "Tại sao chiến thắng Điện Biên Phủ có ý nghĩa lịch sử?"
    )
    assert mode == "agentic"  # raw classifier preserves semantic intent
    assert intent == "causal_analysis"
    assert orchestrator._apply_execution_policy(mode) == "fast_rag"


def test_explicit_agent_loop_flag_preserves_agentic_mode(monkeypatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_AUTONOMOUS_AGENT_LOOP", True)
    orchestrator = AgentOrchestrator(enable_safety=False)
    assert orchestrator._apply_execution_policy("agentic") == "agentic"
