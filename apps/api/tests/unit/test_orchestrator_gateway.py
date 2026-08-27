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
    from app.core.config import settings
    monkeypatch.setattr(settings, "ENABLE_CONVERSATION_GATEWAY", False)
    monkeypatch.setattr(settings, "ENABLE_REACT_AGENT", False)
    fake_llm = FakeLLM([
        "Xin chào bạn! Mình là HistoriAI — trợ lý nghiên cứu Lịch sử Việt Nam giai đoạn 1945–1975. "
        "Bạn cần tra cứu sự kiện, nhân vật hay giai đoạn lịch sử nào hôm nay?"
    ])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)
    monkeypatch.setattr("app.core.credentials.CredentialValidator.ensure_llm_available", AsyncMock())

    orchestrator = AgentOrchestrator(enable_safety=False)
    events = []
    async for event in orchestrator.answer_stream("ê bạn", db=None):
        events.append(event)

    assert events[-1] == {"type": "done"}
    assert any(event.get("type") == "token" for event in events)
    trace_events = [event for event in events if event.get("type") == "trace"]
    assert trace_events
    assert trace_events[-1]["trace"]["workflow"] == "early_route_greeting"


async def test_loose_casual_greeting_stream_bypasses_llm(monkeypatch) -> None:
    from app.core.config import settings
    monkeypatch.setattr(settings, "ENABLE_CONVERSATION_GATEWAY", False)
    monkeypatch.setattr(settings, "ENABLE_REACT_AGENT", False)
    fake_llm = FakeLLM([
        "Chào bạn! Mình là HistoriAI, rất vui được đồng hành cùng bạn tìm hiểu lịch sử Việt Nam 1945–1975 có kiểm chứng nguồn."
    ])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)
    monkeypatch.setattr("app.core.credentials.CredentialValidator.ensure_llm_available", AsyncMock())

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


async def test_low_signal_text_stream_bypasses_llm(monkeypatch) -> None:
    from app.core.config import settings
    monkeypatch.setattr(settings, "ENABLE_CONVERSATION_GATEWAY", False)
    monkeypatch.setattr(settings, "ENABLE_REACT_AGENT", False)
    fake_llm = FakeLLM([
        "Mình chưa hiểu rõ câu hỏi của bạn. HistoriAI chuyên về nghiên cứu lịch sử Việt Nam 1945–1975. Bạn có thể hỏi về các sự kiện hoặc nhân vật lịch sử."
    ])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)
    monkeypatch.setattr("app.core.credentials.CredentialValidator.ensure_llm_available", AsyncMock())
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


async def test_capability_stream_bypasses_llm(monkeypatch) -> None:
    from app.core.config import settings
    monkeypatch.setattr(settings, "ENABLE_CONVERSATION_GATEWAY", False)
    monkeypatch.setattr(settings, "ENABLE_REACT_AGENT", False)
    fake_llm = FakeLLM([
        "Mình là HistoriAI, trợ lý nghiên cứu Lịch sử Việt Nam chuyên sâu giai đoạn 1945–1975. "
        "Hệ thống hỗ trợ tra cứu tư liệu, đối chiếu nguồn lịch sử có trích dẫn và phân tích đa chiều "
        "nhằm đảm bảo thông tin chuẩn xác và đáng tin cậy nhất cho quá trình học tập và nghiên cứu của bạn."
    ])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)
    monkeypatch.setattr("app.core.credentials.CredentialValidator.ensure_llm_available", AsyncMock())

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
