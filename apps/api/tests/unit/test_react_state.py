"""Unit tests for ReAct Agent State, Working Memory, and Event Model."""

from __future__ import annotations

import json
from typing import Any
import pytest

from app.agents.react.state import (
    AgentEvent,
    AgentScratchpad,
    MAX_OBSERVATION_CHARS,
)
from app.agents.react.tools import ToolResult


# ============================================================================
# 1. AgentEvent Tests
# ============================================================================


def test_agent_event_creation_defaults():
    event = AgentEvent(type="thought", content="Cần tìm kiếm thông tin về chiến dịch Điện Biên Phủ.")
    assert event.type == "thought"
    assert event.content == "Cần tìm kiếm thông tin về chiến dịch Điện Biên Phủ."
    assert event.tool is None
    assert event.args is None
    assert event.summary is None
    assert event.step == 0
    assert event.citations is None
    assert event.trace is None


@pytest.mark.parametrize(
    "event_type",
    ["thought", "action", "observation", "token", "citations", "repair", "done"],
)
def test_agent_event_types(event_type: str):
    event = AgentEvent(
        type=event_type,
        content=f"Payload for {event_type}",
        step=1,
    )
    assert event.type == event_type
    assert event.step == 1


def test_agent_event_action_and_observation():
    action_event = AgentEvent(
        type="action",
        tool="search_history_corpus",
        args={"query": "Chiến dịch Điện Biên Phủ 1954", "limit": 3},
        summary="Tìm kiếm tài liệu lịch sử",
        step=1,
    )
    assert action_event.tool == "search_history_corpus"
    assert action_event.args == {"query": "Chiến dịch Điện Biên Phủ 1954", "limit": 3}
    assert action_event.summary == "Tìm kiếm tài liệu lịch sử"

    obs_event = AgentEvent(
        type="observation",
        tool="search_history_corpus",
        content="Tìm thấy 3 tài liệu liên quan.",
        step=1,
        trace={"latency_ms": 45},
    )
    assert obs_event.tool == "search_history_corpus"
    assert obs_event.trace == {"latency_ms": 45}


def test_agent_event_to_dict():
    event = AgentEvent(
        type="done",
        content="Chiến dịch kết thúc thắng lợi vào ngày 7/5/1954 [S1].",
        step=2,
        citations=[{"tag": "[S1]", "title": "Lịch sử Việt Nam"}],
    )
    full_dict = event.to_dict(exclude_none=False)
    assert full_dict["type"] == "done"
    assert full_dict["step"] == 2
    assert full_dict["tool"] is None
    assert len(full_dict["citations"]) == 1

    compact_dict = event.to_dict(exclude_none=True)
    assert "tool" not in compact_dict
    assert "args" not in compact_dict
    assert compact_dict["type"] == "done"
    assert compact_dict["step"] == 2


def test_agent_event_to_sse_data():
    event = AgentEvent(
        type="token",
        content="Chiến dịch ",
        step=3,
    )
    sse_json = event.to_sse_data()
    parsed = json.loads(sse_json)
    assert parsed["type"] == "token"
    assert parsed["content"] == "Chiến dịch "
    assert parsed["step"] == 3
    assert "tool" not in parsed


# ============================================================================
# 2. AgentScratchpad Initialization Tests
# ============================================================================


def test_scratchpad_init_defaults():
    scratchpad = AgentScratchpad(user_query="Chiến dịch Điện Biên Phủ diễn ra năm nào?")
    assert scratchpad.user_query == "Chiến dịch Điện Biên Phủ diễn ra năm nào?"
    assert scratchpad.session_id is None
    assert scratchpad.messages == []
    assert scratchpad.evidence_pool == {}
    assert scratchpad.thoughts == []
    assert scratchpad.step_count == 0
    assert scratchpad.max_steps == 4
    assert scratchpad.draft_answer is None
    assert scratchpad.final_answer is None
    assert scratchpad.is_finished is False
    assert scratchpad.repair_count == 0


def test_scratchpad_custom_init():
    scratchpad = AgentScratchpad(
        user_query="So sánh Hiệp định Genève 1954 và Paris 1973",
        session_id="session_hist_001",
        max_steps=6,
    )
    assert scratchpad.session_id == "session_hist_001"
    assert scratchpad.max_steps == 6


# ============================================================================
# 3. Thought and Action Recording Tests
# ============================================================================


def test_scratchpad_record_thought():
    scratchpad = AgentScratchpad(user_query="Vua Quang Trung đại phá quân Thanh năm nào?")
    
    scratchpad.record_thought("Cần tra cứu năm Quang Trung đại phá quân Thanh.")
    assert len(scratchpad.thoughts) == 1
    assert scratchpad.thoughts[0] == "Cần tra cứu năm Quang Trung đại phá quân Thanh."
    assert len(scratchpad.messages) == 1
    assert scratchpad.messages[0] == {
        "role": "assistant",
        "content": "Cần tra cứu năm Quang Trung đại phá quân Thanh.",
    }

    scratchpad.record_thought("Thông tin đã rõ, chuẩn bị tổng hợp.")
    assert len(scratchpad.thoughts) == 2
    assert len(scratchpad.messages) == 2


def test_scratchpad_record_action():
    scratchpad = AgentScratchpad(user_query="Chiến dịch Điện Biên Phủ")
    scratchpad.record_action(
        tool_name="search_history_corpus",
        tool_args={"query": "Điện Biên Phủ", "limit": 2},
        tool_call_id="call_dbp_1",
    )
    assert len(scratchpad.messages) == 1
    msg = scratchpad.messages[0]
    assert msg["role"] == "assistant"
    assert msg["content"] is None
    assert len(msg["tool_calls"]) == 1
    tool_call = msg["tool_calls"][0]
    assert tool_call["id"] == "call_dbp_1"
    assert tool_call["function"]["name"] == "search_history_corpus"
    args = json.loads(tool_call["function"]["arguments"])
    assert args == {"query": "Điện Biên Phủ", "limit": 2}


# ============================================================================
# 4. Observation Recording and Evidence Ingestion Tests
# ============================================================================


def test_scratchpad_record_observation_list_of_chunks():
    scratchpad = AgentScratchpad(user_query="Điện Biên Phủ")
    result = ToolResult(
        success=True,
        data=[
            {
                "chunk_id": "chunk_dbp_1",
                "document_id": "doc_101",
                "document_title": "Chiến dịch Điện Biên Phủ 1954",
                "section_title": "Diễn biến",
                "content": "Chiến dịch kéo dài 56 ngày đêm từ 13/3 đến 7/5/1954.",
                "source_url": "https://lichsu.vn/dbp",
                "score": 0.92,
            },
            {
                "chunk_id": "chunk_dbp_2",
                "document_id": "doc_102",
                "document_title": "Tướng Giáp và Điện Biên Phủ",
                "section_title": "Ý nghĩa",
                "content": "Chiến thắng lừng lẫy năm châu, chấn động địa cầu.",
                "source_url": "https://lichsu.vn/tuong-giap",
                "score": 0.88,
            },
        ],
    )

    scratchpad.record_observation(tool_call_id="call_dbp_1", result=result)

    # Check evidence pool
    assert len(scratchpad.evidence_pool) == 2
    assert "chunk_dbp_1" in scratchpad.evidence_pool
    assert "chunk_dbp_2" in scratchpad.evidence_pool
    assert (
        scratchpad.evidence_pool["chunk_dbp_1"]["document_title"]
        == "Chiến dịch Điện Biên Phủ 1954"
    )

    # Check messages
    assert len(scratchpad.messages) == 1
    tool_msg = scratchpad.messages[0]
    assert tool_msg["role"] == "tool"
    assert tool_msg["tool_call_id"] == "call_dbp_1"
    assert "Chiến dịch kéo dài 56 ngày đêm" in tool_msg["content"]


def test_scratchpad_record_observation_auto_generated_ids():
    scratchpad = AgentScratchpad(user_query="Nguyễn Huệ")
    result = ToolResult(
        success=True,
        data=[
            {
                "title": "Trận Ngọc Hồi - Đống Đa",
                "content": "Mùa xuân Kỷ Dậu 1789, vua Quang Trung chỉ huy đại phá 29 vạn quân Thanh.",
            },
            {
                "title": "Hành quân thần tốc",
                "content": "Quân Tây Sơn hành quân thần tốc từ Phú Xuân ra Thăng Long.",
            },
        ],
    )
    scratchpad.record_observation(tool_call_id="call_nh_1", result=result)

    assert len(scratchpad.evidence_pool) == 2
    assert "chunk_1" in scratchpad.evidence_pool
    assert "chunk_2" in scratchpad.evidence_pool
    assert scratchpad.evidence_pool["chunk_1"]["title"] == "Trận Ngọc Hồi - Đống Đa"


def test_scratchpad_record_observation_nested_dict_structures():
    scratchpad = AgentScratchpad(user_query="Các sự kiện 1945")
    
    # 1. Dict with 'chunks'
    res_chunks = ToolResult(
        success=True,
        data={
            "query": "1945",
            "chunks": [
                {
                    "chunk_id": "c1945_1",
                    "document_title": "Cách mạng Tháng Tám",
                    "content": "Ngày 19/8/1945 khởi nghĩa thắng lợi tại Hà Nội.",
                }
            ],
        },
    )
    scratchpad.record_observation(tool_call_id="call_c1", result=res_chunks)
    assert "c1945_1" in scratchpad.evidence_pool

    # 2. Dict with 'results'
    res_results = ToolResult(
        success=True,
        data={
            "results": [
                {
                    "id": "c1945_2",
                    "title": "Tuyên ngôn Độc lập",
                    "content": "Ngày 2/9/1945 Bác Hồ đọc Tuyên ngôn Độc lập.",
                }
            ]
        },
    )
    scratchpad.record_observation(tool_call_id="call_c2", result=res_results)
    assert "c1945_2" in scratchpad.evidence_pool


def test_scratchpad_record_observation_string_and_plain_dict():
    scratchpad = AgentScratchpad(user_query="Văn hóa Đông Sơn")

    # Plain dict
    res_dict = ToolResult(
        success=True,
        data={
            "id": "dong_son_1",
            "document_title": "Văn hóa Đông Sơn",
            "content": "Nổi bật với kỹ thuật đúc trống đồng tinh xảo.",
        },
    )
    scratchpad.record_observation(tool_call_id="call_ds_1", result=res_dict)
    assert "dong_son_1" in scratchpad.evidence_pool

    # Plain string data
    res_str = ToolResult(
        success=True,
        data="Trống đồng Ngọc Lũ là bảo vật quốc gia tiêu biểu của thời kỳ Đông Sơn.",
    )
    scratchpad.record_observation(tool_call_id="call_ds_2", result=res_str)
    assert len(scratchpad.evidence_pool) == 2


def test_scratchpad_record_observation_error_handling():
    scratchpad = AgentScratchpad(user_query="Test error")
    result = ToolResult(
        success=False,
        error="Dịch vụ tìm kiếm tạm thời không khả dụng",
    )
    scratchpad.record_observation(tool_call_id="call_err_1", result=result)

    # Error should NOT pollute evidence pool
    assert len(scratchpad.evidence_pool) == 0

    # Error observation message should still be recorded
    assert len(scratchpad.messages) == 1
    assert scratchpad.messages[0]["role"] == "tool"
    assert "Error: Dịch vụ tìm kiếm tạm thời không khả dụng" in scratchpad.messages[0]["content"]



def test_observation_deduplication_and_token_pruning():
    """Test deduplication of overlapping evidence chunks and length pruning of long observations."""
    scratchpad = AgentScratchpad(user_query="Tìm hiểu về chiến thắng Bạch Đằng năm 938")

    assert MAX_OBSERVATION_CHARS == 1200

    # 1. Ingest chunk via tool call 1
    chunk_1 = {
        "chunk_id": "c_bachdang_1",
        "title": "Chiến thắng Bạch Đằng",
        "content": "Năm 938, Ngô Quyền lãnh đạo nhân dân đánh tan quân Nam Hán trên sông Bạch Đằng.",
        "source_url": "https://lichsu.vn/bach-dang-938",
    }
    result_1 = ToolResult(success=True, data=[chunk_1], summary="Tìm thấy 1 kết quả về Bạch Đằng")
    scratchpad.record_observation(tool_call_id="call_1", result=result_1)

    assert len(scratchpad.evidence_pool) == 1
    assert "c_bachdang_1" in scratchpad.evidence_pool

    # 2. Ingest identical chunk twice across two different tool calls -> assert len(evidence_pool) == 1
    chunk_duplicate = {
        "chunk_id": "c_bachdang_duplicate",
        "title": "Chiến thắng Bạch Đằng (Bản sao)",
        "content": "Năm 938, Ngô Quyền lãnh đạo nhân dân đánh tan quân Nam Hán trên sông Bạch Đằng.",
        "source_url": "https://lichsu.vn/bach-dang-938",
    }
    result_2 = ToolResult(success=True, data=[chunk_duplicate], summary="Tìm thấy lại thông tin Bạch Đằng")
    scratchpad.record_observation(tool_call_id="call_2", result=result_2)

    assert len(scratchpad.evidence_pool) == 1
    assert "c_bachdang_1" in scratchpad.evidence_pool

    # Also test identical chunk_id
    result_3 = ToolResult(success=True, data=[chunk_1], summary="Lại là chunk 1")
    scratchpad.record_observation(tool_call_id="call_3", result=result_3)
    assert len(scratchpad.evidence_pool) == 1

    # 3. Ingest very long tool observation -> assert message content is bounded < 1500 chars
    very_long_content = "Chi tiết lịch sử vô cùng phong phú và mở rộng... " * 80  # ~4000 chars
    long_result = ToolResult(
        success=True,
        data=[{"chunk_id": "c_long_1", "content": very_long_content}],
        summary="Dữ liệu rất dài",
    )
    scratchpad.record_observation(tool_call_id="call_4", result=long_result)

    tool_msg = scratchpad.messages[-1]
    assert tool_msg["role"] == "tool"
    assert tool_msg["tool_call_id"] == "call_4"
    assert len(tool_msg["content"]) < 1500
    assert "..." in tool_msg["content"]
    assert "[Đã lược bớt phần dư thừa]" in tool_msg["content"]

    # 4. Token estimation helper test
    est_tokens = scratchpad.get_token_estimate()
    assert isinstance(est_tokens, int)
    assert est_tokens > 0

# ============================================================================
# 5. Citations Formatting Tests
# ============================================================================


def test_scratchpad_get_citations_empty():
    scratchpad = AgentScratchpad(user_query="Test query")
    citations = scratchpad.get_citations()
    assert citations == []


def test_scratchpad_get_citations_structured():
    scratchpad = AgentScratchpad(user_query="Chiến dịch Điện Biên Phủ")
    scratchpad.evidence_pool = {
        "c1": {
            "document_id": "doc_01",
            "document_title": "Chiến dịch Điện Biên Phủ",
            "section_title": "Mở màn",
            "source_url": "https://lichsu.vn/dbp-1",
            "content": "Trận Him Lam mở màn ngày 13/3/1954.",
            "score": 0.95,
        },
        "c2": {
            "title": "Hiệp định Genève 1954",
            "content": "Ký kết ngày 21/7/1954 lập lại hòa bình ở Đông Dương.",
            "source_url": "https://lichsu.vn/geneva",
        },
    }

    citations = scratchpad.get_citations()
    assert len(citations) == 2

    # Check S1
    c1 = citations[0]
    assert c1["source_index"] == 1
    assert c1["tag"] == "[S1]"
    assert c1["chunk_id"] == "c1"
    assert c1["document_id"] == "doc_01"
    assert c1["document_title"] == "Chiến dịch Điện Biên Phủ"
    assert c1["section_title"] == "Mở màn"
    assert c1["source_url"] == "https://lichsu.vn/dbp-1"
    assert c1["excerpt"] == "Trận Him Lam mở màn ngày 13/3/1954."
    assert c1["score"] == 0.95

    # Check S2
    c2 = citations[1]
    assert c2["source_index"] == 2
    assert c2["tag"] == "[S2]"
    assert c2["title"] == "Hiệp định Genève 1954"
    assert c2["source_url"] == "https://lichsu.vn/geneva"


# ============================================================================
# 6. Evidence Formatting for Synthesis Tests
# ============================================================================


def test_format_evidence_for_synthesis_empty():
    scratchpad = AgentScratchpad(user_query="Test empty")
    text = scratchpad.format_evidence_for_synthesis()
    assert text == ""


def test_format_evidence_for_synthesis_with_chunks():
    scratchpad = AgentScratchpad(user_query="Điện Biên Phủ")
    scratchpad.evidence_pool = {
        "c1": {
            "document_title": "Chiến dịch Điện Biên Phủ",
            "section_title": "Diễn biến",
            "source_url": "https://lichsu.vn/dbp",
            "content": "Kéo dài 56 ngày đêm.",
        },
        "c2": {
            "document_title": "Hiệp định Genève",
            "source_url": "https://lichsu.vn/geneve",
            "content": "Ký kết năm 1954.",
        },
    }

    formatted = scratchpad.format_evidence_for_synthesis()
    assert "[S1]" in formatted
    assert "Tiêu đề: Chiến dịch Điện Biên Phủ" in formatted
    assert "Mục: Diễn biến" in formatted
    assert "URL: https://lichsu.vn/dbp" in formatted
    assert "Văn bản: Kéo dài 56 ngày đêm." in formatted

    assert "[S2]" in formatted
    assert "Tiêu đề: Hiệp định Genève" in formatted
    assert "URL: https://lichsu.vn/geneve" in formatted
    assert "Văn bản: Ký kết năm 1954." in formatted


# ============================================================================
# 7. State Control and Lifecycle Helpers Tests
# ============================================================================


def test_scratchpad_can_continue_and_step_counting():
    scratchpad = AgentScratchpad(user_query="Query", max_steps=3)
    assert scratchpad.can_continue() is True
    assert scratchpad.step_count == 0

    scratchpad.increment_step()
    assert scratchpad.step_count == 1
    assert scratchpad.can_continue() is True

    scratchpad.increment_step()
    assert scratchpad.step_count == 2
    assert scratchpad.can_continue() is True

    scratchpad.increment_step()
    assert scratchpad.step_count == 3
    assert scratchpad.can_continue() is False  # Reached max_steps


def test_scratchpad_finish_and_repair_counting():
    scratchpad = AgentScratchpad(user_query="Query", max_steps=4)
    assert scratchpad.is_finished is False
    assert scratchpad.repair_count == 0

    scratchpad.increment_repair()
    assert scratchpad.repair_count == 1

    scratchpad.finish("Chiến dịch kết thúc năm 1954 [S1].")
    assert scratchpad.is_finished is True
    assert scratchpad.final_answer == "Chiến dịch kết thúc năm 1954 [S1]."
    assert scratchpad.can_continue() is False


def test_scratchpad_to_dict():
    scratchpad = AgentScratchpad(
        user_query="Điện Biên Phủ",
        session_id="sess_42",
        max_steps=4,
    )
    scratchpad.record_thought("Tìm hiểu năm 1954.")
    scratchpad.evidence_pool["c1"] = {
        "document_title": "Tài liệu",
        "content": "Nội dung",
    }
    scratchpad.finish("Hoàn thành [S1].")

    d = scratchpad.to_dict()
    assert d["user_query"] == "Điện Biên Phủ"
    assert d["session_id"] == "sess_42"
    assert d["evidence_count"] == 1
    assert d["thoughts"] == ["Tìm hiểu năm 1954."]
    assert d["final_answer"] == "Hoàn thành [S1]."
    assert d["is_finished"] is True
    assert len(d["citations"]) == 1


# ============================================================================
# 8. Multi-Step ReAct Simulation Workflow
# ============================================================================


def test_scratchpad_multi_step_react_simulation():
    """Simulate a realistic 3-step ReAct agent reasoning and retrieval cycle."""
    scratchpad = AgentScratchpad(
        user_query="Chiến dịch Điện Biên Phủ diễn ra và kết thúc khi nào?",
        max_steps=4,
    )

    # Step 1: Reason and search corpus
    scratchpad.increment_step()
    scratchpad.record_thought("Cần tìm kiếm tài liệu về mốc thời gian của chiến dịch Điện Biên Phủ.")
    scratchpad.record_action(
        tool_name="search_history_corpus",
        tool_args={"query": "Chiến dịch Điện Biên Phủ thời gian diễn ra", "limit": 2},
        tool_call_id="call_1",
    )
    scratchpad.record_observation(
        tool_call_id="call_1",
        result=ToolResult(
            success=True,
            data=[
                {
                    "chunk_id": "chunk_dbp_open",
                    "document_title": "Lịch sử Kháng chiến chống Pháp",
                    "content": "Chiến dịch Điện Biên Phủ mở màn ngày 13 tháng 3 năm 1954.",
                    "source_url": "https://lichsu.vn/dbp-mo-man",
                }
            ],
        ),
    )
    assert scratchpad.can_continue() is True
    assert len(scratchpad.evidence_pool) == 1

    # Step 2: Reason and lookup timeline for conclusion
    scratchpad.increment_step()
    scratchpad.record_thought("Cần kiểm tra mốc thời gian kết thúc của chiến dịch.")
    scratchpad.record_action(
        tool_name="lookup_timeline_sequence",
        tool_args={"topic": "Điện Biên Phủ", "limit": 1},
        tool_call_id="call_2",
    )
    scratchpad.record_observation(
        tool_call_id="call_2",
        result=ToolResult(
            success=True,
            data=[
                {
                    "chunk_id": "chunk_dbp_close",
                    "document_title": "Niên biểu Chiến dịch Điện Biên Phủ",
                    "content": "Vào 17 giờ 30 phút ngày 7 tháng 5 năm 1954, tướng De Castries bị bắt sống, chiến dịch toàn thắng.",
                    "source_url": "https://lichsu.vn/dbp-toan-thang",
                }
            ],
        ),
    )
    assert scratchpad.can_continue() is True
    assert len(scratchpad.evidence_pool) == 2

    # Step 3: Synthesis
    context = scratchpad.format_evidence_for_synthesis()
    assert "[S1]" in context
    assert "[S2]" in context
    assert "13 tháng 3 năm 1954" in context
    assert "7 tháng 5 năm 1954" in context

    citations = scratchpad.get_citations()
    assert len(citations) == 2
    assert citations[0]["tag"] == "[S1]"
    assert citations[1]["tag"] == "[S2]"

    final_answer = (
        "Chiến dịch Điện Biên Phủ mở màn vào ngày 13 tháng 3 năm 1954 [S1] "
        "và kết thúc toàn thắng vào ngày 7 tháng 5 năm 1954 [S2]."
    )
    scratchpad.finish(final_answer)

    assert scratchpad.is_finished is True
    assert scratchpad.can_continue() is False
    assert scratchpad.final_answer == final_answer
