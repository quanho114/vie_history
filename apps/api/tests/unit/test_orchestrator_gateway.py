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


class RetryingFakeLLM:
    def __init__(self):
        self.calls = []

    async def generate(self, prompt, **kwargs):
        self.calls.append({"prompt": prompt, **kwargs})
        if len(self.calls) == 1:
            return "Chào bạn, mình là HistoriAI"
        return (
            "Chào bạn! Mình là HistoriAI, trợ lý giúp bạn tìm hiểu lịch sử Việt Nam "
            "giai đoạn 1945-1975 dựa trên nguồn tư liệu. Hôm nay bạn muốn khám phá sự kiện nào?"
        )


@pytest.mark.asyncio
async def test_casual_greeting_stream_bypasses_llm(monkeypatch) -> None:
    # Set fake LLM and mock credentials verification to bypass key check
    fake_llm = FakeLLM([
        "Xin chào! Mình là HistoriAI, trợ lý giúp bạn tìm hiểu lịch sử Việt Nam 1945-1975 "
        "dựa trên nguồn tư liệu. Bạn muốn bắt đầu với sự kiện nào?"
    ])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )

    orchestrator = AgentOrchestrator(enable_safety=False)
    events = []
    async for event in orchestrator.answer_stream("ê bạn", db=None):
        events.append(event)

    assert events[-1] == {"type": "done"}
    assert any(event.get("type") == "token" for event in events)
    trace_events = [event for event in events if event.get("type") == "trace"]
    assert trace_events
    workflow = trace_events[-1]["trace"]["workflow"]
    assert workflow in {"early_route_greeting", "gateway_direct_response"} or str(workflow).startswith(
        "gateway_"
    )


@pytest.mark.asyncio
async def test_loose_casual_greeting_stream_bypasses_llm(monkeypatch) -> None:
    fake_llm = FakeLLM([
        "Chào bạn! Mình là HistoriAI, người bạn đồng hành khi bạn muốn khám phá lịch sử Việt Nam "
        "1945-1975 có nguồn kiểm chứng. Bạn đang tò mò điều gì?"
    ])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )

    orchestrator = AgentOrchestrator(enable_safety=False)
    events = []
    async for event in orchestrator.answer_stream("haloo", db=None):
        events.append(event)

    answer = "".join(event["token"] for event in events if event.get("type") == "token")
    assert events[-1] == {"type": "done"}
    assert "HistoriAI" in answer
    trace_events = [event for event in events if event.get("type") == "trace"]
    assert trace_events
    workflow = trace_events[-1]["trace"]["workflow"]
    assert workflow in {"early_route_greeting", "gateway_direct_response"} or str(workflow).startswith(
        "gateway_"
    )


@pytest.mark.asyncio
async def test_short_gateway_completion_retries_with_larger_budget(monkeypatch) -> None:
    fake_llm = RetryingFakeLLM()
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )

    events = []
    async for event in AgentOrchestrator(enable_safety=False).answer_stream("chào bạn nha", db=None):
        events.append(event)

    answer = "".join(event["token"] for event in events if event.get("type") == "token")
    assert len(fake_llm.calls) == 2
    assert "max_tokens" not in fake_llm.calls[0]
    assert "max_tokens" not in fake_llm.calls[1]
    assert "Hôm nay bạn muốn" in answer


@pytest.mark.asyncio
async def test_low_signal_text_stream_uses_llm(monkeypatch) -> None:
    fake_llm = FakeLLM([
        "Mình chưa hiểu rõ câu hỏi này. Bạn thử hỏi về một nhân vật, sự kiện hoặc mốc thời gian "
        "trong lịch sử Việt Nam giai đoạn 1945-1975 nhé."
    ])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )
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
    fake_llm = FakeLLM([
        "Mình là HistoriAI, trợ lý nghiên cứu lịch sử Việt Nam 1945-1975. Mình có thể tra cứu "
        "tư liệu có nguồn, giải thích nguyên nhân và hệ quả, xây dựng niên biểu, so sánh sự kiện "
        "và kiểm tra citation. Bạn có thể thử hỏi về Điện Biên Phủ, Hiệp định Genève hoặc mùa Xuân 1975."
    ])
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: fake_llm)
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(return_value=None),
    )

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


@pytest.mark.asyncio
async def test_coding_query_surfaces_llm_configuration_error(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.core.credentials.CredentialValidator.ensure_llm_available",
        AsyncMock(side_effect=RuntimeError("API_KEY_MISSING")),
    )

    orchestrator = AgentOrchestrator(enable_safety=False)
    events = []
    async for event in orchestrator.answer_stream("coding tui xem", db=None):
        events.append(event)

    assert any(e.get("type") == "error" for e in events)
    assert events[-1] == {"type": "done"}
