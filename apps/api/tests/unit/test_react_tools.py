"""Unit tests for ReAct Agent Action Space and Tool Registry."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock
import pytest

from app.agents.react.tools import (
    ToolDefinition,
    ToolRegistry,
    ToolResult,
    create_default_tool_registry,
    handle_ask_clarification,
    lookup_timeline_sequence,
    query_entity_relations,
    search_external_web,
    search_history_corpus,
)


# ============================================================================
# 1. ToolResult Tests
# ============================================================================


def test_tool_result_success_observation():
    result = ToolResult(
        success=True,
        data={"title": "Trận Điện Biên Phủ", "year": 1954},
        metadata={"latency_ms": 12},
    )
    assert result.success is True
    assert result.error is None
    assert result.metadata == {"latency_ms": 12}
    
    obs = result.to_observation()
    assert "Trận Điện Biên Phủ" in obs
    assert "1954" in obs


def test_tool_result_error_observation():
    result = ToolResult(
        success=False,
        error="Connection to database failed",
    )
    assert result.success is False
    assert result.error == "Connection to database failed"
    
    obs = result.to_observation()
    assert "Error: Connection to database failed" in obs


def test_tool_result_string_and_empty_data():
    str_res = ToolResult(success=True, data="Simple text observation")
    assert str_res.to_observation() == "Simple text observation"

    empty_res = ToolResult(success=True, data=None)
    assert empty_res.to_observation() == "No data returned."


def test_tool_result_to_dict():
    result = ToolResult(success=True, data=["item1", "item2"], error=None)
    d = result.to_dict()
    assert isinstance(d, dict)
    assert d["success"] is True
    assert d["data"] == ["item1", "item2"]


# ============================================================================
# 2. ToolDefinition and Schema Tests
# ============================================================================


def test_tool_definition_to_schema():
    async def sample_handler(param_a: str, param_b: int = 10):
        return f"{param_a}:{param_b}"

    tool = ToolDefinition(
        name="sample_tool",
        description="A sample tool for testing schemas.",
        parameters={
            "type": "object",
            "properties": {
                "param_a": {"type": "string", "description": "Parameter A"},
                "param_b": {"type": "integer", "description": "Parameter B"},
            },
            "required": ["param_a"],
        },
        handler=sample_handler,
    )

    schema = tool.to_schema()
    assert schema == {
        "type": "function",
        "function": {
            "name": "sample_tool",
            "description": "A sample tool for testing schemas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "param_a": {"type": "string", "description": "Parameter A"},
                    "param_b": {"type": "integer", "description": "Parameter B"},
                },
                "required": ["param_a"],
            },
        },
    }


@pytest.mark.asyncio
async def test_tool_definition_execute_sync_and_async():
    async def async_fn(x: int) -> int:
        return x * 2

    def sync_fn(x: int) -> int:
        return x + 10

    tool_async = ToolDefinition(
        name="async_tool",
        description="async",
        parameters={"type": "object", "properties": {}},
        handler=async_fn,
    )
    tool_sync = ToolDefinition(
        name="sync_tool",
        description="sync",
        parameters={"type": "object", "properties": {}},
        handler=sync_fn,
    )

    res_async = await tool_async.execute(x=5)
    assert res_async.success is True
    assert res_async.data == 10

    res_sync = await tool_sync.execute(x=5)
    assert res_sync.success is True
    assert res_sync.data == 15


# ============================================================================
# 3. ToolRegistry Tests
# ============================================================================


def test_tool_registry_management():
    registry = ToolRegistry()
    assert len(registry.list_tools()) == 0

    tool = ToolDefinition(
        name="test_tool",
        description="test tool description",
        parameters={"type": "object", "properties": {}},
        handler=lambda: "ok",
    )
    registry.register(tool)

    assert registry.has_tool("test_tool") is True
    assert registry.has_tool("unknown_tool") is False
    assert registry.get("test_tool") == tool
    assert registry.get("unknown_tool") is None
    assert len(registry.list_tools()) == 1


def test_tool_registry_get_schemas():
    registry = ToolRegistry()
    registry.register_tool(
        name="tool_1",
        description="desc 1",
        parameters={"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]},
        handler=lambda q: q,
    )
    registry.register_tool(
        name="tool_2",
        description="desc 2",
        parameters={"type": "object", "properties": {"n": {"type": "integer"}}},
        handler=lambda n: n,
    )

    schemas = registry.get_schemas()
    assert len(schemas) == 2
    assert schemas[0]["type"] == "function"
    assert schemas[0]["function"]["name"] == "tool_1"
    assert schemas[1]["function"]["name"] == "tool_2"


@pytest.mark.asyncio
async def test_tool_registry_execute():
    registry = ToolRegistry()
    registry.register_tool(
        name="multiply",
        description="Multiply two numbers",
        parameters={"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}}},
        handler=lambda a, b: a * b,
    )

    # Execution with dictionary arguments
    res1 = await registry.execute("multiply", {"a": 3, "b": 4})
    assert res1.success is True
    assert res1.data == 12

    # Execution with kwargs
    res2 = await registry.execute("multiply", a=5, b=6)
    assert res2.success is True
    assert res2.data == 30

    # Execution of non-existent tool
    res_unknown = await registry.execute("unknown_tool", {})
    assert res_unknown.success is False
    assert "not found" in (res_unknown.error or "")

    # Execution of tool raising error
    def fail_fn():
        raise RuntimeError("Something exploded")

    registry.register_tool(
        name="exploder",
        description="fails",
        parameters={"type": "object", "properties": {}},
        handler=fail_fn,
    )
    res_fail = await registry.execute("exploder")
    assert res_fail.success is False
    assert "Something exploded" in (res_fail.error or "")


# ============================================================================
# 4. Default Registry and 4 Core Tools Tests
# ============================================================================


def test_default_tool_registry_schemas():
    registry = create_default_tool_registry()
    schemas = registry.get_schemas()

    assert len(schemas) == 5
    tool_names = [s["function"]["name"] for s in schemas]
    assert "search_history_corpus" in tool_names
    assert "lookup_timeline_sequence" in tool_names
    assert "query_entity_relations" in tool_names
    assert "search_external_web" in tool_names
    assert "ask_clarification" in tool_names
    # Check search_history_corpus schema
    search_schema = next(s for s in schemas if s["function"]["name"] == "search_history_corpus")
    params = search_schema["function"]["parameters"]
    assert "query" in params["properties"]
    assert "year_from" in params["properties"]
    assert "year_to" in params["properties"]
    assert "entity_filter" in params["properties"]
    assert "query" in params["required"]

    # Check lookup_timeline_sequence schema
    timeline_schema = next(s for s in schemas if s["function"]["name"] == "lookup_timeline_sequence")
    params = timeline_schema["function"]["parameters"]
    assert "topic" in params["properties"]
    assert "limit" in params["properties"]
    assert "topic" in params["required"]

    # Check query_entity_relations schema
    graph_schema = next(s for s in schemas if s["function"]["name"] == "query_entity_relations")
    params = graph_schema["function"]["parameters"]
    assert "entity_name" in params["properties"]
    assert "entity_name" in params["required"]

    # Check search_external_web schema
    web_schema = next(s for s in schemas if s["function"]["name"] == "search_external_web")
    params = web_schema["function"]["parameters"]
    assert "query" in params["properties"]
    assert "query" in params["required"]


    # Check ask_clarification schema
    clarif_schema = next(s for s in schemas if s["function"]["name"] == "ask_clarification")
    params = clarif_schema["function"]["parameters"]
    assert "questions" in params["properties"]
    assert "questions" in params["required"]

# ============================================================================
# 5. Mocked Execution of Each Core Tool
# ============================================================================


@pytest.mark.asyncio
async def test_mocked_search_history_corpus():
    mock_query_svc = MagicMock()
    mock_query_svc.hybrid_search = AsyncMock(return_value=[
        {"chunk_id": "c1", "content": "Tài liệu về Chiến dịch Điện Biên Phủ 1954", "score": 0.95}
    ])

    registry = create_default_tool_registry(query_service=mock_query_svc)
    result = await registry.execute(
        "search_history_corpus",
        {
            "query": "Điện Biên Phủ",
            "year_from": 1953,
            "year_to": 1954,
            "entity_filter": "Võ Nguyên Giáp",
        },
    )

    assert result.success is True
    assert len(result.data) == 1
    assert result.data[0]["chunk_id"] == "c1"

    mock_query_svc.hybrid_search.assert_awaited_once_with(
        query="Điện Biên Phủ",
        top_k=5,
        filters={"year_from": 1953, "year_to": 1954, "entity_filter": "Võ Nguyên Giáp"},
    )


@pytest.mark.asyncio
async def test_mocked_lookup_timeline_sequence():
    mock_timeline_svc = MagicMock()
    mock_events = [
        MagicMock(
            id="ev-1",
            event_name="Ký Hiệp định Genève",
            slug="ky-hiep-dinh-geneve",
            summary="Kết thúc chiến tranh Đông Dương",
            start_year=1954,
            end_year=1954,
            period="khang_chien_chong_phap",
            event_type="treaty",
            importance_level=5,
        )
    ]
    mock_timeline_svc.get_events = AsyncMock(return_value=(mock_events, 1))

    mock_db = AsyncMock()

    registry = create_default_tool_registry(
        timeline_service=mock_timeline_svc,
        db=mock_db,
    )

    result = await registry.execute(
        "lookup_timeline_sequence",
        {"topic": "Hiệp định Genève", "limit": 5},
    )

    assert result.success is True
    assert len(result.data) == 1
    assert result.data[0]["event_name"] == "Ký Hiệp định Genève"
    assert result.data[0]["start_year"] == 1954

    mock_timeline_svc.get_events.assert_awaited_once_with(
        mock_db,
        search="Hiệp định Genève",
        page_size=5,
    )


@pytest.mark.asyncio
async def test_mocked_query_entity_relations():
    mock_neo4j_svc = MagicMock()
    mock_neo4j_svc.get_neighbors = AsyncMock(return_value={
        "node": {"name": "Võ Nguyên Giáp", "slug": "võ-nguyên-giáp", "node_type": "Person"},
        "neighbors": [
            {
                "node_slug": "dien-bien-phu",
                "node_name": "Chiến dịch Điện Biên Phủ",
                "node_type": "Event",
                "edge_type": "COMMANDED",
            }
        ],
    })

    registry = create_default_tool_registry(neo4j_service=mock_neo4j_svc)

    result = await registry.execute(
        "query_entity_relations",
        {"entity_name": "Võ Nguyên Giáp"},
    )

    assert result.success is True
    assert result.data["node"]["name"] == "Võ Nguyên Giáp"
    assert len(result.data["neighbors"]) == 1
    assert result.data["neighbors"][0]["node_name"] == "Chiến dịch Điện Biên Phủ"

    mock_neo4j_svc.get_neighbors.assert_awaited_once_with("võ-nguyên-giáp", depth=1)


@pytest.mark.asyncio
async def test_mocked_search_external_web():
    mock_web_svc = MagicMock()
    mock_web_svc.search = AsyncMock(return_value=[
        {"title": "Genève Conference 1954", "url": "https://en.wikipedia.org/wiki/1954_Geneva_Conference", "content": "Summary"}
    ])

    registry = create_default_tool_registry(web_search_service=mock_web_svc)

    result = await registry.execute(
        "search_external_web",
        {"query": "1954 Geneva Conference"},
    )

    assert result.success is True
    assert len(result.data) == 1
    assert result.data[0]["title"] == "Genève Conference 1954"

    mock_web_svc.search.assert_awaited_once_with("1954 Geneva Conference")

@pytest.mark.asyncio
async def test_mocked_search_history_corpus_defaults():
    mock_query_svc = MagicMock()
    mock_query_svc.hybrid_search = AsyncMock(return_value=[])

    registry = create_default_tool_registry(query_service=mock_query_svc)
    result = await registry.execute(
        "search_history_corpus",
        {"query": "Hồ Chí Minh"},
    )

    assert result.success is True
    assert result.data == []
    mock_query_svc.hybrid_search.assert_awaited_once_with(
        query="Hồ Chí Minh",
        top_k=5,
        filters=None,
    )


@pytest.mark.asyncio
async def test_mocked_query_entity_relations_exception_handling():
    mock_neo4j_svc = MagicMock()
    mock_neo4j_svc.get_neighbors = AsyncMock(side_effect=Exception("Node slug not found: 'unknown-entity'"))

    registry = create_default_tool_registry(neo4j_service=mock_neo4j_svc)
    result = await registry.execute(
        "query_entity_relations",
        {"entity_name": "unknown-entity"},
    )

    assert result.success is True
    assert result.data["entity"] == "unknown-entity"
    assert result.data["neighbors"] == []
    assert "Node slug not found" in result.data["error"]


@pytest.mark.asyncio
async def test_mocked_lookup_timeline_sequence_fallback_db_context(monkeypatch):
    mock_timeline_svc = MagicMock()
    mock_timeline_svc.get_events = AsyncMock(return_value=([
        {"id": "ev-2", "event_name": "Cách mạng Tháng Tám", "start_year": 1945}
    ], 1))

    from contextlib import asynccontextmanager

    mock_session = AsyncMock()
    @asynccontextmanager
    async def mock_get_db_context():
        yield mock_session

    monkeypatch.setattr("app.core.database.get_db_context", mock_get_db_context)

    registry = create_default_tool_registry(timeline_service=mock_timeline_svc)
    result = await registry.execute(
        "lookup_timeline_sequence",
        {"topic": "Cách mạng Tháng Tám"},
    )

    assert result.success is True
    assert len(result.data) == 1
    assert result.data[0]["event_name"] == "Cách mạng Tháng Tám"
    mock_timeline_svc.get_events.assert_awaited_once_with(
        mock_session,
        search="Cách mạng Tháng Tám",
        page_size=10,
    )


@pytest.mark.asyncio
async def test_ask_clarification_tool_registration_and_payload():
    registry = create_default_tool_registry()
    tool_names = registry.get_tool_names()
    assert "ask_clarification" in tool_names

    sample_questions = [
        {
            "id": "q1",
            "question": "Bạn muốn tìm hiểu về giai đoạn lịch sử nào?",
            "options": [
                {
                    "label": "Kháng chiến chống Pháp (1945-1954)",
                    "description": "Chiến dịch Điện Biên Phủ, Hiệp định Genève",
                },
                {
                    "label": "Kháng chiến chống Mỹ (1954-1975)",
                    "description": "Chiến dịch Hồ Chí Minh, Thống nhất đất nước",
                },
            ],
            "recommended": 0,
            "multi": False,
        }
    ]

    res = await registry.execute(
        "ask_clarification",
        {"questions": sample_questions},
    )

    assert res.success is True
    assert res.error is None
    assert "questions" in res.data
    assert len(res.data["questions"]) == 1
    q_out = res.data["questions"][0]
    assert q_out["id"] == "q1"
    assert q_out["question"] == "Bạn muốn tìm hiểu về giai đoạn lịch sử nào?"
    assert q_out["recommended"] == 0
    assert q_out["multi"] is False
    assert len(q_out["options"]) == 2
    assert q_out["options"][0]["label"] == "Kháng chiến chống Pháp (1945-1954)"
    assert q_out["options"][0]["description"] == "Chiến dịch Điện Biên Phủ, Hiệp định Genève"
    assert q_out["options"][1]["label"] == "Kháng chiến chống Mỹ (1954-1975)"
    assert q_out["options"][1]["description"] == "Chiến dịch Hồ Chí Minh, Thống nhất đất nước"
    assert res.metadata.get("is_clarification") is True
    assert res.metadata.get("questions") == res.data["questions"]


@pytest.mark.asyncio
async def test_handle_ask_clarification_edge_cases():
    # Test string options and default values
    res = await handle_ask_clarification(
        questions=[
            {
                "question": "Chọn nhân vật lịch sử",
                "options": ["Nguyễn Huệ", "Trần Hưng Đạo"],
            }
        ]
    )
    assert res.success is True
    q_out = res.data["questions"][0]
    assert q_out["id"] == "q_1"
    assert q_out["recommended"] == 0
    assert q_out["multi"] is False
    assert q_out["options"] == [
        {"label": "Nguyễn Huệ", "description": ""},
        {"label": "Trần Hưng Đạo", "description": ""},
    ]

    # Test invalid / empty questions list
    res_empty = await handle_ask_clarification(questions=[])
    assert res_empty.success is False
    assert "must be a non-empty list" in (res_empty.error or "")

    # Test questions without valid text
    res_invalid = await handle_ask_clarification(questions=[{"question": "   ", "options": []}])
    assert res_invalid.success is False
    assert "No valid clarification questions" in (res_invalid.error or "")
