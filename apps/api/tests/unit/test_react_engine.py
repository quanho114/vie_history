"""Unit tests for Core ReAct Execution Engine."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.react.engine import ReActEngine
from app.agents.react.state import AgentEvent, AgentScratchpad
from app.agents.react.tools import (
    ToolDefinition,
    ToolRegistry,
    ToolResult,
)
from app.services.llm.client import BaseLLMClient


class MockLLMClientForTest(BaseLLMClient):
    """Configurable mock LLM client for testing ReAct execution scenarios."""

    def __init__(
        self,
        responses: list[dict[str, Any]] | None = None,
        generate_response: str = "Câu trả lời tổng hợp mô phỏng.",
    ) -> None:
        self.responses = list(responses or [])
        self.generate_response = generate_response
        self.generate_calls: list[dict[str, Any]] = []
        self.generate_with_tools_calls: list[dict[str, Any]] = []

    async def astream(self, prompt: str, **kwargs: Any):
        raise NotImplementedError

    async def generate(self, prompt: str, **kwargs: Any) -> str:
        self.generate_calls.append({"prompt": prompt, "kwargs": kwargs})
        return self.generate_response

    async def generate_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float = 0.1,
        system: str | None = None,
    ) -> dict[str, Any]:
        self.generate_with_tools_calls.append({
            "messages": messages,
            "tools": tools,
            "temperature": temperature,
            "system": system,
        })
        if self.responses:
            return self.responses.pop(0)
        return {
            "thought": "Mặc định không có phản hồi cấu hình.",
            "tool_calls": [],
            "content": "Câu trả lời mặc định.",
            "finish_reason": "stop",
        }


# ============================================================================
# 1. Single-Turn Direct Answer (No Tools)
# ============================================================================


@pytest.mark.asyncio
async def test_react_engine_single_turn_direct_answer():
    """Test when the LLM answers directly in step 1 without calling any tools."""
    mock_client = MockLLMClientForTest(
        responses=[
            {
                "thought": "Tôi đã có đủ kiến thức để trả lời trực tiếp.",
                "tool_calls": [],
                "content": "Ngô Quyền đánh bại quân Nam Hán trên sông Bạch Đằng năm 938.",
                "finish_reason": "stop",
            }
        ]
    )
    registry = ToolRegistry()
    engine = ReActEngine(tool_registry=registry, max_steps=4, llm_client=mock_client)

    events: list[AgentEvent] = []
    async for event in engine.stream_execute("Ngô Quyền đánh bại quân Nam Hán năm nào?"):
        events.append(event)

    # Verify event sequence: thought -> final_answer -> done
    assert len(events) == 3
    assert events[0].type == "thought"
    assert events[0].content == "Tôi đã có đủ kiến thức để trả lời trực tiếp."
    assert events[0].step == 1

    assert events[1].type == "final_answer"
    assert "Ngô Quyền" in (events[1].content or "")
    assert events[1].citations == []
    assert events[1].trace == {"steps": 1, "thoughts": ["Tôi đã có đủ kiến thức để trả lời trực tiếp."], "repair_count": 0}

    assert events[2].type == "done"
    assert "938" in (events[2].content or "")
    assert events[2].citations == []


@pytest.mark.asyncio
async def test_react_engine_execute_helper_direct_answer():
    """Test non-streaming execute() helper returning fully populated scratchpad."""
    mock_client = MockLLMClientForTest(
        responses=[
            {
                "thought": "Trả lời trực tiếp.",
                "tool_calls": [],
                "content": "Chiến thắng Ngọc Hồi - Đống Đa diễn ra vào mùa xuân năm Kỷ Dậu 1789.",
                "finish_reason": "stop",
            }
        ]
    )
    engine = ReActEngine(max_steps=4, llm_client=mock_client)
    scratchpad = await engine.execute("Quang Trung đại phá quân Thanh năm nào?")

    assert isinstance(scratchpad, AgentScratchpad)
    assert scratchpad.is_finished is True
    assert scratchpad.step_count == 1
    assert "1789" in (scratchpad.final_answer or "")
    assert len(scratchpad.thoughts) == 1
    assert scratchpad.thoughts[0] == "Trả lời trực tiếp."


# ============================================================================
# 2. Multi-Step Tool Execution (Tool Call -> Observation -> Final Answer)
# ============================================================================


@pytest.mark.asyncio
async def test_react_engine_one_tool_call_to_final_answer():
    """Test 1 tool call iteration followed by final synthesized answer."""
    mock_client = MockLLMClientForTest(
        responses=[
            # Step 1: LLM issues tool call
            {
                "thought": "Cần tra cứu tư liệu lịch sử về chiến dịch Điện Biên Phủ.",
                "tool_calls": [
                    {
                        "id": "call_db_01",
                        "name": "search_history_corpus",
                        "args": {"query": "Chiến dịch Điện Biên Phủ 1954"},
                    }
                ],
                "content": None,
                "finish_reason": "tool_calls",
            },
            # Step 2: LLM provides final answer with citation
            {
                "thought": "Đã có đủ dữ kiện từ tài liệu để tổng hợp câu trả lời.",
                "tool_calls": [],
                "content": "Chiến dịch Điện Biên Phủ kết thúc thắng lợi vào ngày 7/5/1954 [S1].",
                "finish_reason": "stop",
            },
        ]
    )

    registry = ToolRegistry()

    async def mock_search(query: str) -> list[dict[str, Any]]:
        return [
            {
                "chunk_id": "chunk_dbp_1",
                "content": "Chiến dịch Điện Biên Phủ diễn ra từ ngày 13/3/1954 đến ngày 7/5/1954.",
                "document_title": "Lịch sử Quân sự Việt Nam",
                "source_url": "https://lichsu.vn/dbp",
            }
        ]

    registry.register(
        ToolDefinition(
            name="search_history_corpus",
            description="Tìm kiếm văn bản lịch sử",
            handler=mock_search,
            parameters={"type": "object", "properties": {"query": {"type": "string"}}},
        )
    )

    engine = ReActEngine(tool_registry=registry, max_steps=4, llm_client=mock_client)

    events: list[AgentEvent] = []
    async for event in engine.stream_execute("Chiến dịch Điện Biên Phủ diễn ra trong khoảng thời gian nào?"):
        events.append(event)

    # Step 1 events: thought, action, observation
    # Step 2 events: thought, final_answer, done
    types = [e.type for e in events]
    assert types == ["thought", "action", "observation", "thought", "final_answer", "done"]

    # Check step 1 action & observation
    assert events[1].type == "action"
    assert events[1].tool == "search_history_corpus"
    assert events[1].args == {"query": "Chiến dịch Điện Biên Phủ 1954"}
    assert events[1].step == 1

    assert events[2].type == "observation"
    assert events[2].tool == "search_history_corpus"
    assert events[2].step == 1
    assert "thành công" in (events[2].summary or "")

    # Check step 2 final answer & done
    assert events[4].type == "final_answer"
    assert "7/5/1954" in (events[4].content or "")
    assert len(events[4].citations or []) == 1
    assert events[4].citations[0]["tag"] == "[S1]"
    assert events[4].citations[0]["chunk_id"] == "chunk_dbp_1"

    assert events[5].type == "done"
    assert events[5].content == events[4].content
    assert events[5].citations == events[4].citations


# ============================================================================
# 3. Multi-Tool Calls (Parallel and Sequential)
# ============================================================================


@pytest.mark.asyncio
async def test_react_engine_parallel_tool_calls_in_single_step():
    """Test model requesting multiple tool calls in a single ReAct step."""
    mock_client = MockLLMClientForTest(
        responses=[
            # Step 1: Parallel tool calls
            {
                "thought": "Tra cứu đồng thời tư liệu lịch sử và đồ thị nhân vật.",
                "tool_calls": [
                    {
                        "id": "call_p1",
                        "name": "search_corpus",
                        "args": {"query": "Võ Nguyên Giáp"},
                    },
                    {
                        "id": "call_p2",
                        "name": "entity_relations",
                        "args": {"entity": "Võ Nguyên Giáp"},
                    },
                ],
                "content": None,
                "finish_reason": "tool_calls",
            },
            # Step 2: Final answer
            {
                "thought": "Đã tổng hợp đủ thông tin từ cả hai nguồn.",
                "tool_calls": [],
                "content": "Đại tướng Võ Nguyên Giáp là Tổng tư lệnh [S1], chỉ huy chiến dịch Điện Biên Phủ [S2].",
                "finish_reason": "stop",
            },
        ]
    )

    registry = ToolRegistry()

    async def search_fn(query: str):
        return [{"chunk_id": "c1", "content": "Đại tướng Võ Nguyên Giáp sinh năm 1911", "document_title": "Tiểu sử"}]

    async def entity_fn(entity: str):
        return {"entity": entity, "chunks": [{"chunk_id": "c2", "content": "Chỉ huy chiến dịch Điện Biên Phủ", "title": "Quan hệ"}]}

    registry.register(ToolDefinition(name="search_corpus", description="search", handler=search_fn))
    registry.register(ToolDefinition(name="entity_relations", description="entity", handler=entity_fn))

    engine = ReActEngine(tool_registry=registry, max_steps=4, llm_client=mock_client)
    scratchpad = await engine.execute("Hãy cho biết thông tin về Đại tướng Võ Nguyên Giáp")

    assert scratchpad.step_count == 2
    assert len(scratchpad.evidence_pool) == 2
    assert "c1" in scratchpad.evidence_pool
    assert "c2" in scratchpad.evidence_pool
    citations = scratchpad.get_citations()
    assert len(citations) == 2
    assert citations[0]["tag"] == "[S1]"
    assert citations[1]["tag"] == "[S2]"



@pytest.mark.asyncio
async def test_react_engine_parallel_tool_execution():
    """Test concurrent parallel tool execution via asyncio.gather and event order."""
    mock_client = MockLLMClientForTest(
        responses=[
            # Step 1: Parallel tool calls
            {
                "thought": "Tra cứu đồng thời hai nguồn dữ liệu độc lập.",
                "tool_calls": [
                    {
                        "id": "call_slow_1",
                        "name": "slow_source_alpha",
                        "args": {"query": "chiến dịch Điện Biên Phủ"},
                    },
                    {
                        "id": "call_slow_2",
                        "name": "slow_source_beta",
                        "args": {"query": "tướng De Castries"},
                    },
                ],
                "content": None,
                "finish_reason": "tool_calls",
            },
            # Step 2: Final answer
            {
                "thought": "Đã nhận kết quả song song từ cả hai nguồn.",
                "tool_calls": [],
                "content": "Tổng hợp kết quả Điện Biên Phủ [S1] và De Castries [S2].",
                "finish_reason": "stop",
            },
        ]
    )

    registry = ToolRegistry()

    async def slow_alpha(query: str) -> list[dict[str, Any]]:
        await asyncio.sleep(0.1)
        return [{"chunk_id": "c_alpha", "content": f"Dữ liệu alpha: {query}", "document_title": "Tài liệu Alpha"}]

    async def slow_beta(query: str) -> list[dict[str, Any]]:
        await asyncio.sleep(0.1)
        return [{"chunk_id": "c_beta", "content": f"Dữ liệu beta: {query}", "document_title": "Tài liệu Beta"}]

    registry.register(ToolDefinition(name="slow_source_alpha", description="alpha", handler=slow_alpha))
    registry.register(ToolDefinition(name="slow_source_beta", description="beta", handler=slow_beta))

    engine = ReActEngine(tool_registry=registry, max_steps=4, llm_client=mock_client, enable_verification=False)

    start_time = time.monotonic()
    events: list[AgentEvent] = []
    async for event in engine.stream_execute("Tìm hiểu về Điện Biên Phủ và De Castries"):
        events.append(event)
    duration = time.monotonic() - start_time

    # Parallel execution of two 0.1s tools should complete in < 0.18s (sequential would be >= 0.20s)
    assert duration < 0.18, f"Expected parallel duration < 0.18s, got {duration:.3f}s"

    # Verify event types and sequence
    event_types = [e.type for e in events]
    # Sequence: thought -> action (alpha) -> action (beta) -> observation (alpha) -> observation (beta) -> thought -> final_answer -> done
    assert event_types == [
        "thought",
        "action",
        "action",
        "observation",
        "observation",
        "thought",
        "final_answer",
        "done",
    ]

    # Verify action events emitted before observations
    assert events[1].type == "action"
    assert events[1].tool == "slow_source_alpha"
    assert events[1].args == {"query": "chiến dịch Điện Biên Phủ"}
    assert events[1].step == 1

    assert events[2].type == "action"
    assert events[2].tool == "slow_source_beta"
    assert events[2].args == {"query": "tướng De Castries"}
    assert events[2].step == 1

    # Verify observation events emitted in correct order
    assert events[3].type == "observation"
    assert events[3].tool == "slow_source_alpha"
    assert events[3].step == 1
    assert "thành công" in (events[3].summary or "")

    assert events[4].type == "observation"
    assert events[4].tool == "slow_source_beta"
    assert events[4].step == 1
    assert "thành công" in (events[4].summary or "")

    # Verify citations and final answer
    assert events[6].type == "final_answer"
    assert len(events[6].citations or []) == 2
    assert events[6].citations[0]["chunk_id"] == "c_alpha"
    assert events[6].citations[1]["chunk_id"] == "c_beta"

@pytest.mark.asyncio
async def test_react_engine_sequential_multi_step_tool_calls():
    """Test sequential multi-step tool calls: Step 1 (search) -> Step 2 (timeline) -> Step 3 (answer)."""
    mock_client = MockLLMClientForTest(
        responses=[
            # Step 1: Search corpus
            {
                "thought": "Bước 1: Tìm kiếm tài liệu khái quát.",
                "tool_calls": [{"id": "c1", "name": "search_corpus", "args": {"query": "Hiệp định Paris 1973"}}],
                "content": None,
                "finish_reason": "tool_calls",
            },
            # Step 2: Lookup timeline
            {
                "thought": "Bước 2: Tra cứu niên biểu các mốc đàm phán.",
                "tool_calls": [{"id": "c2", "name": "timeline_lookup", "args": {"topic": "Paris 1973"}}],
                "content": None,
                "finish_reason": "tool_calls",
            },
            # Step 3: Final answer
            {
                "thought": "Tổng hợp câu trả lời hoàn chỉnh.",
                "tool_calls": [],
                "content": "Hiệp định Paris được ký kết ngày 27/1/1973 [S1] sau nhiều năm đàm phán [S2].",
                "finish_reason": "stop",
            },
        ]
    )

    registry = ToolRegistry()
    registry.register(ToolDefinition(name="search_corpus", description="s", handler=lambda query: [{"chunk_id": "doc1", "content": "Ký 27/1/1973"}]))
    registry.register(ToolDefinition(name="timeline_lookup", description="t", handler=lambda topic: [{"chunk_id": "doc2", "content": "Bắt đầu đàm phán 1968"}]))

    engine = ReActEngine(tool_registry=registry, max_steps=4, llm_client=mock_client, enable_verification=False)
    scratchpad = await engine.execute("Trình bày về Hiệp định Paris 1973")

    assert scratchpad.step_count == 3
    assert len(scratchpad.thoughts) == 3
    assert len(scratchpad.evidence_pool) == 2
    assert "27/1/1973" in (scratchpad.final_answer or "")


# ============================================================================
# 4. Max Steps Budget Cutoff and Synthesis
# ============================================================================


@pytest.mark.asyncio
async def test_react_engine_max_steps_budget_cutoff_triggers_synthesis():
    """Test when agent hits max_steps budget limit, synthesis is triggered on collected evidence."""
    mock_client = MockLLMClientForTest(
        responses=[
            # Step 1: tool call
            {
                "thought": "Bước 1: Tìm kiếm tài liệu.",
                "tool_calls": [{"id": "c1", "name": "search_corpus", "args": {"query": "Cách mạng tháng Tám"}}],
                "content": None,
                "finish_reason": "tool_calls",
            },
            # Step 2: another tool call (hits max_steps = 2)
            {
                "thought": "Bước 2: Vẫn muốn tìm thêm tài liệu...",
                "tool_calls": [{"id": "c2", "name": "search_corpus", "args": {"query": "Tuyên ngôn độc lập 1945"}}],
                "content": None,
                "finish_reason": "tool_calls",
            },
        ],
        generate_response="Tổng hợp tự động: Cách mạng tháng Tám nổ ra năm 1945 [S1] và Tuyên ngôn độc lập đọc ngày 2/9 [S2].",
    )

    registry = ToolRegistry()
    call_cnt = 0

    def mock_search(query: str):
        nonlocal call_cnt
        call_cnt += 1
        return [{"chunk_id": f"chunk_1945_{call_cnt}", "content": f"Dữ liệu về {query}", "document_title": "CMT8"}]

    registry.register(ToolDefinition(name="search_corpus", description="s", handler=mock_search))

    engine = ReActEngine(tool_registry=registry, max_steps=2, llm_client=mock_client, enable_verification=False)
    events: list[AgentEvent] = []
    async for ev in engine.stream_execute("Diễn biến Cách mạng tháng Tám 1945?"):
        events.append(ev)

    # Check that loop stopped at step 2
    assert any(e.type == "action" and e.step == 1 for e in events)
    assert any(e.type == "action" and e.step == 2 for e in events)
    assert not any(e.type == "action" and e.step > 2 for e in events)

    # Synthesis should have been called via generate()
    assert len(mock_client.generate_calls) == 1
    assert "NHIỆM VỤ VIẾT CÂU TRẢ LỜI CUỐI (GROUNDED ANSWER)" in mock_client.generate_calls[0]["prompt"]

    # Final answer & done events emitted
    final_ev = next(e for e in events if e.type == "final_answer")
    assert "Cách mạng tháng Tám" in (final_ev.content or "")
    assert len(final_ev.citations or []) == 2

    done_ev = next(e for e in events if e.type == "done")
    assert done_ev.content == final_ev.content


# ============================================================================
# 5. Error Handling and Resilience
# ============================================================================


@pytest.mark.asyncio
async def test_react_engine_tool_execution_error_recovery():
    """Test that if a tool raises an error, ReAct engine logs observation error and continues."""
    mock_client = MockLLMClientForTest(
        responses=[
            # Step 1: call failing tool
            {
                "thought": "Gọi công cụ bị lỗi.",
                "tool_calls": [{"id": "c_fail", "name": "failing_tool", "args": {}}],
                "content": None,
                "finish_reason": "tool_calls",
            },
            # Step 2: model recovers and produces answer
            {
                "thought": "Công cụ lỗi, tôi sẽ dùng kiến thức dự phòng.",
                "tool_calls": [],
                "content": "Câu trả lời phục hồi sau lỗi công cụ.",
                "finish_reason": "stop",
            },
        ]
    )

    registry = ToolRegistry()

    def boom():
        raise RuntimeError("Database connection timed out")

    registry.register(ToolDefinition(name="failing_tool", description="fail", handler=boom))

    engine = ReActEngine(tool_registry=registry, max_steps=4, llm_client=mock_client)
    events: list[AgentEvent] = []
    async for ev in engine.stream_execute("Test tool failure"):
        events.append(ev)

    # Observation should report error summary
    obs_ev = next(e for e in events if e.type == "observation")
    assert "Lỗi khi thực thi" in (obs_ev.summary or "")
    assert "Database connection timed out" in (obs_ev.summary or "")

    # Final answer successfully reached
    done_ev = next(e for e in events if e.type == "done")
    assert done_ev.content == "Câu trả lời phục hồi sau lỗi công cụ."


@pytest.mark.asyncio
async def test_react_engine_llm_exception_fallback():
    """Test that if the LLM client throws during a step, engine falls back gracefully."""
    mock_client = MagicMock(spec=BaseLLMClient)
    mock_client.generate_with_tools = AsyncMock(side_effect=ConnectionError("LLM API Gateway down"))
    mock_client.generate = AsyncMock(return_value="Câu trả lời cứu nguy khi LLM gặp sự cố.")

    registry = ToolRegistry()
    engine = ReActEngine(tool_registry=registry, max_steps=3, llm_client=mock_client)

    events: list[AgentEvent] = []
    async for ev in engine.stream_execute("Test LLM throw"):
        events.append(ev)

    done_ev = next(e for e in events if e.type == "done")
    assert done_ev.content is not None
    assert len(done_ev.content) > 0


@pytest.mark.asyncio
async def test_react_engine_timeout_handling():
    """Test step timeout handling when tool execution hangs."""
    mock_client = MockLLMClientForTest(
        responses=[
            {
                "thought": "Gọi công cụ chạy chậm.",
                "tool_calls": [{"id": "c_slow", "name": "slow_tool", "args": {}}],
                "content": None,
                "finish_reason": "tool_calls",
            },
            {
                "thought": "Hoàn tất sau timeout.",
                "tool_calls": [],
                "content": "Hoàn tất sau khi xử lý timeout.",
                "finish_reason": "stop",
            },
        ]
    )

    registry = ToolRegistry()

    async def slow_fn():
        await asyncio.sleep(0.5)
        return "slow data"

    registry.register(ToolDefinition(name="slow_tool", description="slow", handler=slow_fn))

    # timeout of 0.05s triggers timeout in slow_tool
    engine = ReActEngine(tool_registry=registry, max_steps=4, timeout_seconds=0.05, llm_client=mock_client)
    events: list[AgentEvent] = []
    async for ev in engine.stream_execute("Test timeout"):
        events.append(ev)

    obs_ev = next(e for e in events if e.type == "observation")
    assert "timed out" in (obs_ev.summary or "").lower()


# ============================================================================
# 6. Session Context and Filter Passing
# ============================================================================


@pytest.mark.asyncio
async def test_react_engine_session_context_and_filters_forwarding():
    """Test that session_id and filters are appropriately propagated."""
    mock_client = MockLLMClientForTest(
        responses=[
            {
                "thought": "Tra cứu tài liệu với bộ lọc.",
                "tool_calls": [
                    {
                        "id": "c_filt",
                        "name": "search_history_corpus",
                        "args": {"query": "Nguyễn Ái Quốc"},
                    }
                ],
                "content": None,
                "finish_reason": "tool_calls",
            },
            {
                "thought": "Hoàn tất.",
                "tool_calls": [],
                "content": "Nguyễn Ái Quốc giai đoạn 1911-1920 [S1].",
                "finish_reason": "stop",
            },
        ]
    )

    received_args: dict[str, Any] = {}

    async def mock_search(**kwargs: Any):
        received_args.update(kwargs)
        return [{"chunk_id": "c_naq", "content": "1911 ra đi tìm đường cứu nước"}]

    registry = ToolRegistry()
    registry.register(ToolDefinition(name="search_history_corpus", description="s", handler=mock_search))

    engine = ReActEngine(tool_registry=registry, max_steps=4, llm_client=mock_client)
    session_ctx = {"session_id": "sess_viet_1911", "user_id": "u_99"}
    filters = {"year_from": 1911, "year_to": 1920}

    scratchpad = await engine.execute(
        query="Nguyễn Ái Quốc hoạt động thế nào từ 1911 đến 1920?",
        session_context=session_ctx,
        filters=filters,
    )

    assert scratchpad.session_id == "sess_viet_1911"
    assert received_args.get("year_from") == 1911
    assert received_args.get("year_to") == 1920
    assert received_args.get("query") == "Nguyễn Ái Quốc"


# ============================================================================
# 7. NLI Verification & 1-Pass Self-Correction Integration
# ============================================================================


@pytest.mark.asyncio
async def test_react_engine_triggers_repair_event_on_unsupported_claim(monkeypatch):
    """Test that ReActEngine yields a 'repair' event when self-correction occurs."""
    mock_client = MockLLMClientForTest(
        responses=[
            # Step 1: Tool call
            {
                "thought": "Cần tra cứu chiến thắng Ngọc Hồi - Đống Đa.",
                "tool_calls": [
                    {
                        "id": "c1",
                        "name": "search_corpus",
                        "args": {"query": "Nguyễn Huệ Quang Trung 1789"},
                    }
                ],
                "content": None,
                "finish_reason": "tool_calls",
            },
            # Step 2: Final draft answer with hallucination
            {
                "thought": "Đã có đủ dữ kiện để trả lời.",
                "tool_calls": [],
                "content": "Vua Quang Trung đại phá quân Thanh năm 1789 [S1]. Ông cũng lãnh đạo trận Bạch Đằng năm 938 [S2].",
                "finish_reason": "stop",
            },
        ],
        generate_response="Vua Quang Trung đại phá quân Thanh vào mùa xuân Kỷ Dậu năm 1789 [S1].",
    )

    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="search_corpus",
            description="search",
            handler=lambda query: [
                {
                    "chunk_id": "chunk_qt_1789",
                    "content": "Năm 1789, vua Quang Trung chỉ huy quân Tây Sơn đại phá 29 vạn quân Thanh.",
                    "document_title": "Chiến thắng Kỷ Dậu 1789",
                }
            ],
        )
    )

    engine = ReActEngine(tool_registry=registry, max_steps=4, llm_client=mock_client, enable_verification=True)
    events: list[AgentEvent] = []
    async for ev in engine.stream_execute("Trình bày chiến công của vua Quang Trung năm 1789?"):
        events.append(ev)

    event_types = [e.type for e in events]
    assert "thought" in event_types
    assert "action" in event_types
    assert "observation" in event_types
    assert "repair" in event_types
    assert "final_answer" in event_types
    assert "done" in event_types

    # Verify repair event details
    repair_ev = next(e for e in events if e.type == "repair")
    assert "Kỷ Dậu năm 1789" in (repair_ev.content or "")
    assert repair_ev.trace is not None
    assert repair_ev.trace.get("repaired") is True

    # Final answer matches repaired content
    final_ev = next(e for e in events if e.type == "final_answer")
    assert final_ev.content == repair_ev.content
    assert final_ev.trace is not None
    assert final_ev.trace.get("repair_count", 0) >= 1


# ============================================================================
# 8. Interactive Clarification Event Emission
# ============================================================================


@pytest.mark.asyncio
async def test_react_engine_emits_clarification_event():
    """Test that ReActEngine yields a 'clarification' event and terminates cleanly when ask_clarification is called."""
    clarification_args = {
        "questions": [
            {
                "id": "quang_tri_era",
                "question": "Bạn muốn tìm hiểu về Trận Thành cổ Quảng Trị năm 1972 hay Chiến dịch Quảng Trị năm 1968?",
                "options": [
                    {
                        "label": "Trận Thành cổ Quảng Trị (1972)",
                        "description": "Cuộc chiến đấu 81 ngày đêm bảo vệ Thành cổ Quảng Trị trong mùa hè đỏ lửa 1972.",
                    },
                    {
                        "label": "Chiến dịch Đường 9 - Khe Sanh / Quảng Trị (1968)",
                        "description": "Chiến dịch diễn ra tại mặt trận Đường 9 và Khe Sanh năm 1968.",
                    },
                    {
                        "label": "Khác",
                        "description": "Nhập yêu cầu hoặc mốc thời gian cụ thể khác.",
                    },
                ],
                "recommended": 0,
                "multi": False,
            }
        ]
    }

    mock_client = MockLLMClientForTest(
        responses=[
            {
                "thought": "Câu hỏi 'Trận Quảng Trị' có thể đề cập đến các sự kiện lịch sử khác nhau (1968 hoặc 1972). Cần hỏi người dùng để làm rõ.",
                "tool_calls": [
                    {
                        "id": "call_clarif_1",
                        "name": "ask_clarification",
                        "args": clarification_args,
                    }
                ],
                "content": None,
                "finish_reason": "tool_calls",
            }
        ]
    )

    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="ask_clarification",
            description="Ask user for clarification.",
            parameters={"type": "object"},
            handler=lambda questions: {"questions": questions},
        )
    )

    engine = ReActEngine(tool_registry=registry, max_steps=5, llm_client=mock_client)
    state = AgentScratchpad(user_query="Trận Quảng Trị", max_steps=5)

    events: list[AgentEvent] = []
    async for ev in engine.stream_execute("Trận Quảng Trị", state=state):
        events.append(ev)

    event_types = [e.type for e in events]
    assert "thought" in event_types
    assert "clarification" in event_types
    assert "final_answer" not in event_types
    assert "done" not in event_types

    clarif_ev = next(e for e in events if e.type == "clarification")
    assert clarif_ev.tool == "ask_clarification"
    assert clarif_ev.args is not None
    assert "questions" in clarif_ev.args

    questions = clarif_ev.args["questions"]
    assert len(questions) == 1
    assert questions[0]["id"] == "quang_tri_era"
    assert questions[0]["recommended"] == 0
    assert len(questions[0]["options"]) == 3
    assert questions[0]["options"][0]["label"] == "Trận Thành cổ Quảng Trị (1972)"

    assert clarif_ev.trace is not None
    assert "thoughts" in clarif_ev.trace
    assert len(clarif_ev.trace["thoughts"]) >= 1

    # Verify state is marked as finished
    assert state.is_finished is True


@pytest.mark.asyncio
async def test_react_engine_execute_helper_with_clarification():
    """Test non-streaming execute() helper cleanly halts when clarification is requested."""
    mock_client = MockLLMClientForTest(
        responses=[
            {
                "thought": "Cần làm rõ thực thể.",
                "tool_calls": [
                    {
                        "id": "call_clarif_2",
                        "name": "ask_clarification",
                        "args": {
                            "questions": [
                                {
                                    "id": "q1",
                                    "question": "Lựa chọn thời kỳ",
                                    "options": [{"label": "Thời kỳ 1"}, {"label": "Thời kỳ 2"}],
                                    "recommended": 0,
                                }
                            ]
                        },
                    }
                ],
                "content": None,
            }
        ]
    )
    engine = ReActEngine(max_steps=3, llm_client=mock_client)
    scratchpad = await engine.execute("Trận Quảng Trị")
    assert scratchpad.is_finished is True
    assert len(scratchpad.thoughts) == 1
