from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.mark.asyncio
async def test_react_orchestrator_injects_shared_query_service(monkeypatch):
    from app.agents.orchestrator import AgentOrchestrator
    from app.agents.react.state import AgentEvent

    query_service = MagicMock()
    query_service.hybrid_search = AsyncMock(return_value=[])
    captured = {}

    class FakeReActEngine:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        async def stream_execute(self, **kwargs):
            yield AgentEvent(type="done")

    monkeypatch.setattr("app.agents.react.engine.ReActEngine", FakeReActEngine)

    events = [
        event
        async for event in AgentOrchestrator(
            enable_safety=False,
            retriever=query_service,
        ).run_react_agent_stream("Điện Biên Phủ", db=None)
    ]

    registry = captured["tool_registry"]
    await registry.execute("search_history_corpus", {"query": "Điện Biên Phủ"})

    query_service.hybrid_search.assert_awaited_once_with(
        query="Điện Biên Phủ",
        top_k=5,
        filters=None,
    )
    assert events[-1]["type"] == "done"
