"""Unit tests for ReAct Agent Prompts and Reasoning Guidelines."""

from __future__ import annotations

import pytest

from app.agents.react.prompts import (
    HISTORIAI_PERSONA,
    REACT_CLARIFICATION_GUIDELINES,
    REACT_REASONING_GUIDELINES,
    REACT_STOP_VS_TOOL_GUIDELINES,
    REACT_ZERO_HALLUCINATION_RULES,
    build_react_repair_prompt,
    build_react_synthesis_prompt,
    build_react_system_prompt,
    format_evidence_blocks,
)
from app.agents.react.tools import ToolDefinition


# ============================================================================
# 1. Constants & Baseline Guidelines Tests
# ============================================================================


def test_historiai_persona_and_guidelines_constants():
    assert "HistoriAI" in HISTORIAI_PERSONA
    assert "Lịch sử Việt Nam" in HISTORIAI_PERSONA
    assert "1945–1975" in HISTORIAI_PERSONA

    assert "THOUGHT BEFORE ACTION" in REACT_REASONING_GUIDELINES
    assert "MULTI-HOP RELATIONS" in REACT_REASONING_GUIDELINES
    assert "EXAMINE EVIDENCE GAPS" in REACT_REASONING_GUIDELINES

    assert "ZERO HALLUCINATION" in REACT_ZERO_HALLUCINATION_RULES
    assert "[S#]" in REACT_ZERO_HALLUCINATION_RULES
    assert "[S1]" in REACT_ZERO_HALLUCINATION_RULES

    assert "SYNTHESIZE" in REACT_STOP_VS_TOOL_GUIDELINES
    assert "CALL TOOL" in REACT_STOP_VS_TOOL_GUIDELINES

    assert "DEFAULT TO ACTION: 95% of questions must be answered directly without asking." in REACT_CLARIFICATION_GUIDELINES
    assert "ONLY call `ask_clarification` when the query has multiple mutually exclusive historical interpretations or ambiguous entities" in REACT_CLARIFICATION_GUIDELINES
    assert "Always provide 2-3 concise options per question with `recommended` index pointing to the primary default interpretation." in REACT_CLARIFICATION_GUIDELINES

# ============================================================================
# 2. build_react_system_prompt Tests
# ============================================================================


def test_build_react_system_prompt_defaults():
    prompt = build_react_system_prompt()
    assert isinstance(prompt, str)
    assert HISTORIAI_PERSONA in prompt
    assert "THOUGHT BEFORE ACTION" in prompt
    assert "ZERO HALLUCINATION" in prompt
    assert "[S#]" in prompt
    assert "KHI NÀO DỪNG LẠI VÀ TỔNG HỢP" in prompt
    assert "DEFAULT TO ACTION: 95% of questions must be answered directly without asking." in prompt
    assert "ONLY call `ask_clarification`" in prompt
    assert "Always provide 2-3 concise options per question" in prompt
    assert "DANH SÁCH CÔNG CỤ KHẢ DỤNG" not in prompt
    assert "HƯỚNG DẪN BỔ SUNG" not in prompt

def test_build_react_system_prompt_with_tool_descriptions():
    tool_desc = "- search_corpus: Search internal Vietnamese history vector corpus.\n- lookup_timeline: Get chronological events."
    prompt = build_react_system_prompt(tool_descriptions=tool_desc)
    assert "## DANH SÁCH CÔNG CỤ KHẢ DỤNG:" in prompt
    assert "search_corpus" in prompt
    assert "lookup_timeline" in prompt


def test_build_react_system_prompt_with_available_tools_definitions():
    tools = [
        ToolDefinition(
            name="search_history_corpus",
            description="Tìm kiếm tài liệu lịch sử Việt Nam.",
            parameters={"type": "object", "properties": {"query": {"type": "string"}}},
            handler=lambda query: "result",
        ),
        ToolDefinition(
            name="query_entity_relations",
            description="Truy vấn đồ thị tri thức giữa các nhân vật và sự kiện.",
            parameters={"type": "object", "properties": {"entity": {"type": "string"}}},
            handler=lambda entity: "result",
        ),
    ]
    prompt = build_react_system_prompt(available_tools=tools)
    assert "## DANH SÁCH CÔNG CỤ KHẢ DỤNG:" in prompt
    assert "- **search_history_corpus**: Tìm kiếm tài liệu lịch sử Việt Nam." in prompt
    assert "- **query_entity_relations**: Truy vấn đồ thị tri thức giữa các nhân vật và sự kiện." in prompt


def test_build_react_system_prompt_with_dict_and_fallback_tools():
    tools = [
        {"name": "web_search", "description": "Tìm kiếm web trực tiếp."},
        "raw_tool_string",
    ]
    prompt = build_react_system_prompt(available_tools=tools)
    assert "## DANH SÁCH CÔNG CỤ KHẢ DỤNG:" in prompt
    assert "- **web_search**: Tìm kiếm web trực tiếp." in prompt
    assert "- raw_tool_string" in prompt


def test_build_react_system_prompt_with_custom_instructions():
    custom = "Tập trung phân tích vai trò của Đại tướng Võ Nguyên Giáp trong Chiến dịch Điện Biên Phủ."
    prompt = build_react_system_prompt(custom_instructions=custom)
    assert "## HƯỚNG DẪN BỔ SUNG:" in prompt
    assert "Đại tướng Võ Nguyên Giáp" in prompt


def test_build_react_system_prompt_combined_options():
    tools = [
        ToolDefinition(
            name="lookup_timeline",
            description="Tra cứu mốc thời gian.",
            parameters={},
            handler=lambda: "timeline",
        )
    ]
    custom = "Ưu tiên trình bày theo thứ tự biên niên sử."
    prompt = build_react_system_prompt(available_tools=tools, custom_instructions=custom)
    assert "- **lookup_timeline**: Tra cứu mốc thời gian." in prompt
    assert "Ưu tiên trình bày theo thứ tự biên niên sử." in prompt

def test_build_react_system_prompt_empty_and_whitespace_params():
    prompt = build_react_system_prompt(
        tool_descriptions="   ",
        available_tools=[],
        custom_instructions="   ",
    )
    assert "## DANH SÁCH CÔNG CỤ KHẢ DỤNG:" not in prompt
    assert "## HƯỚNG DẪN BỔ SUNG:" not in prompt
    assert HISTORIAI_PERSONA in prompt


# ============================================================================
# 3. build_react_repair_prompt Tests
# ============================================================================


def test_build_react_repair_prompt_standard():
    unsupported = [
        "Chiến dịch diễn ra vào năm 1955 thay vì 1954.",
        "Có 500.000 quân tham gia trận đánh.",
    ]
    evidence = (
        "[S1]\nTiêu đề: Chiến dịch Điện Biên Phủ\nVăn bản: Diễn ra từ tháng 3 đến tháng 5 năm 1954.\n\n"
        "[S2]\nTiêu đề: Lực lượng tham chiến\nVăn bản: Quân đội nhân dân Việt Nam huy động khoảng 55.000 quân chủ lực."
    )
    draft = "Chiến dịch Điện Biên Phủ diễn ra năm 1955. Có 500.000 quân tham gia trận đánh [S1]."

    prompt = build_react_repair_prompt(
        unsupported_claims=unsupported,
        evidence_text=evidence,
        draft_answer=draft,
    )

    assert "NHIỆM VỤ TỰ HIỆU CHỈNH BẰNG CHỨNG (NLI EVIDENCE REPAIR)" in prompt
    assert "- Chiến dịch diễn ra vào năm 1955 thay vì 1954." in prompt
    assert "- Có 500.000 quân tham gia trận đánh." in prompt
    assert "[S1]" in prompt
    assert "[S2]" in prompt
    assert "BẢN DỰ THẢO CẦN SỬA ĐỔI" in prompt
    assert draft in prompt
    assert "TUYỆT ĐỐI KHÔNG thêm thắt thông tin lịch sử mới" in prompt


def test_build_react_repair_prompt_no_draft():
    unsupported = ["Tuyên ngôn Độc lập được đọc vào tháng 10 năm 1945."]
    evidence = "[S1]\nTiêu đề: Ngày Quốc khánh\nVăn bản: Ngày 2 tháng 9 năm 1945 tại Quảng trường Ba Đình."

    prompt = build_react_repair_prompt(
        unsupported_claims=unsupported,
        evidence_text=evidence,
    )

    assert "BẢN DỰ THẢO CẦN SỬA ĐỔI" not in prompt
    assert "- Tuyên ngôn Độc lập được đọc vào tháng 10 năm 1945." in prompt
    assert "[S1]" in prompt


def test_build_react_repair_prompt_empty_and_whitespace_edge_cases():
    prompt = build_react_repair_prompt(
        unsupported_claims=[],
        evidence_text="",
    )
    assert "Không có câu cụ thể nào bị đánh dấu" in prompt
    assert "(Không có bằng chứng bổ sung)" in prompt

    prompt2 = build_react_repair_prompt(
        unsupported_claims=["   ", ""],
        evidence_text="   ",
    )
    assert "Không có câu cụ thể nào bị đánh dấu" in prompt2
    assert "(Không có bằng chứng bổ sung)" in prompt2

def test_build_react_repair_prompt_filters_blank_claims():
    unsupported = [
        "  ",
        "Khẳng định hợp lệ cần sửa 1.",
        "",
        "Khẳng định hợp lệ cần sửa 2.",
        "   ",
    ]
    evidence = "[S1]\nVăn bản: Bằng chứng lịch sử chính xác."
    prompt = build_react_repair_prompt(unsupported, evidence)
    assert "- Khẳng định hợp lệ cần sửa 1." in prompt
    assert "- Khẳng định hợp lệ cần sửa 2." in prompt
    assert "-   " not in prompt


# ============================================================================
# 4. build_react_synthesis_prompt Tests
# ============================================================================


def test_build_react_synthesis_prompt_with_thoughts():
    query = "Nguyên nhân thắng lợi của Chiến dịch Điện Biên Phủ 1954 là gì?"
    evidence = (
        "[S1]\nTiêu đề: Chiến dịch Điện Biên Phủ\nVăn bản: Đường lối quân sự đúng đắn và sự lãnh đạo của Đảng.\n\n"
        "[S2]\nTiêu đề: Hậu cần Điện Biên Phủ\nVăn bản: Tinh thần đoàn kết toàn dân và công tác hậu cần nhân dân hiệu quả."
    )
    thoughts = [
        "Cần xác định các yếu tố chiến lược quân sự và chỉ đạo tác chiến.",
        "Cần bổ sung yếu tố sức mạnh toàn dân và hậu cần vận lương.",
    ]

    prompt = build_react_synthesis_prompt(
        user_query=query,
        evidence_text=evidence,
        thoughts=thoughts,
    )

    assert "NHIỆM VỤ VIẾT CÂU TRẢ LỜI CUỐI (GROUNDED ANSWER)" in prompt
    assert query in prompt
    assert "QUÁ TRÌNH SUY LUẬN TRUNG GIAN (THOUGHT TRAJECTORY)" in prompt
    assert "1. Cần xác định các yếu tố chiến lược quân sự và chỉ đạo tác chiến." in prompt
    assert "2. Cần bổ sung yếu tố sức mạnh toàn dân và hậu cần vận lương." in prompt
    assert "[S1]" in prompt
    assert "[S2]" in prompt
    assert "BẮT BUỘC trích dẫn nguồn [S#]" in prompt


def test_build_react_synthesis_prompt_prioritizes_direct_yes_no_answers():
    prompt = build_react_synthesis_prompt(
        user_query="Messi có vô địch World Cup 2026 không?",
        evidence_text="[S1]\nTiêu đề: Chung kết World Cup 2026\nVăn bản: Tây Ban Nha thắng Argentina 1-0.",
    )

    assert "câu đầu tiên phải là **Có**, **Không** hoặc **Chưa thể xác minh**" in prompt
    assert "Mặc định tối đa 120 từ" in prompt
    assert "Mỗi dữ kiện quan trọng chỉ nêu một lần" in prompt


def test_build_react_synthesis_prompt_no_thoughts():
    query = "Hiệp định Genève được ký kết vào ngày nào?"
    evidence = "[S1]\nTiêu đề: Hiệp định Genève 1954\nVăn bản: Ký kết ngày 21/07/1954 tại Genève, Thụy Sĩ."

    prompt = build_react_synthesis_prompt(
        user_query=query,
        evidence_text=evidence,
    )

    assert "QUÁ TRÌNH SUY LUẬN TRUNG GIAN" not in prompt
    assert query in prompt
    assert "[S1]" in prompt


def test_build_react_synthesis_prompt_empty_thoughts_list():
    query = "Chiến dịch Tây Nguyên diễn ra khi nào?"
    evidence = "[S1]\nVăn bản: Mở màn tháng 3 năm 1975."

    prompt = build_react_synthesis_prompt(
        user_query=query,
        evidence_text=evidence,
        thoughts=["  ", ""],
    )
    assert "QUÁ TRÌNH SUY LUẬN TRUNG GIAN" not in prompt


def test_build_react_synthesis_prompt_empty_query_and_evidence():
    prompt = build_react_synthesis_prompt(user_query="", evidence_text="")
    assert "Câu hỏi tra cứu lịch sử" in prompt
    assert "(Chưa có nguồn tài liệu)" in prompt


# ============================================================================
# 5. format_evidence_blocks Tests
# ============================================================================


def test_format_evidence_blocks_empty():
    assert format_evidence_blocks([]) == ""


def test_format_evidence_blocks_complete_chunks():
    chunks = [
        {
            "document_title": "Chiến dịch Hồ Chí Minh",
            "section_title": "Giai đoạn tiến công",
            "source_url": "https://lichsu.vn/hcm-1975",
            "content": "Từ 26/4 đến 30/4/1975, quân ta giải phóng hoàn toàn Sài Gòn.",
        },
        {
            "title": "Đại thắng mùa Xuân 1975",
            "section": "Ý nghĩa lịch sử",
            "url": "https://lichsu.vn/spring-1975",
            "text": "Kết thúc 21 năm kháng chiến chống Mỹ cứu nước.",
        },
    ]

    formatted = format_evidence_blocks(chunks)
    assert "[S1]" in formatted
    assert "Tiêu đề: Chiến dịch Hồ Chí Minh" in formatted
    assert "Mục: Giai đoạn tiến công" in formatted
    assert "URL: https://lichsu.vn/hcm-1975" in formatted
    assert "Văn bản: Từ 26/4 đến 30/4/1975, quân ta giải phóng hoàn toàn Sài Gòn." in formatted

    assert "[S2]" in formatted
    assert "Tiêu đề: Đại thắng mùa Xuân 1975" in formatted
    assert "Mục: Ý nghĩa lịch sử" in formatted
    assert "URL: https://lichsu.vn/spring-1975" in formatted
    assert "Văn bản: Kết thúc 21 năm kháng chiến chống Mỹ cứu nước." in formatted


def test_format_evidence_blocks_minimal_chunks():
    chunks = [
        {"content": "Dữ kiện ngắn gọn không tiêu đề."},
        {"snippet": "Dữ kiện thứ hai."},
    ]
    formatted = format_evidence_blocks(chunks)
    assert "[S1]" in formatted
    assert "Tiêu đề: Tài liệu không tiêu đề" in formatted
    assert "Văn bản: Dữ kiện ngắn gọn không tiêu đề." in formatted
    assert "[S2]" in formatted
    assert "Văn bản: Dữ kiện thứ hai." in formatted


def test_format_evidence_blocks_varied_keys_and_types():
    chunks = [
        {"entity": "Võ Nguyên Giáp", "text": "Đại tướng Tổng tư lệnh Quân đội Nhân dân Việt Nam."},
        {"title": "Mốc 1954", "content": 1954},
    ]
    formatted = format_evidence_blocks(chunks)
    assert "[S1]" in formatted
    assert "Tiêu đề: Võ Nguyên Giáp" in formatted
    assert "Văn bản: Đại tướng Tổng tư lệnh Quân đội Nhân dân Việt Nam." in formatted
    assert "[S2]" in formatted
    assert "Tiêu đề: Mốc 1954" in formatted
    assert "Văn bản: 1954" in formatted

# ============================================================================
# 6. Package __init__ exports
# ============================================================================


def test_react_package_exports():
    import app.agents.react as react_pkg

    assert hasattr(react_pkg, "HISTORIAI_PERSONA")
    assert hasattr(react_pkg, "REACT_REASONING_GUIDELINES")
    assert hasattr(react_pkg, "REACT_ZERO_HALLUCINATION_RULES")
    assert hasattr(react_pkg, "REACT_STOP_VS_TOOL_GUIDELINES")
    assert hasattr(react_pkg, "build_react_system_prompt")
    assert hasattr(react_pkg, "build_react_repair_prompt")
    assert hasattr(react_pkg, "build_react_synthesis_prompt")
    assert hasattr(react_pkg, "format_evidence_blocks")
    assert hasattr(react_pkg, "ReActEngine")


def test_scratchpad_integration_with_prompts():
    from app.agents.react.state import AgentScratchpad
    from app.agents.react.tools import ToolResult

    pad = AgentScratchpad(user_query="Trận Điện Biên Phủ kết thúc vào ngày nào?")
    pad.record_thought("Cần tra cứu ngày kết thúc chiến dịch Điện Biên Phủ.")
    pad.record_action("search_history_corpus", {"query": "Điện Biên Phủ kết thúc 1954"})
    pad.record_observation(
        "call_1",
        ToolResult(
            success=True,
            data=[
                {
                    "document_title": "Chiến thắng Điện Biên Phủ",
                    "content": "Chiều ngày 7/5/1954, lá cờ Quyết chiến Quyết thắng tung bay trên nóc hầm De Castries.",
                }
            ],
        ),
    )

    evidence_text = pad.format_evidence_for_synthesis()
    synthesis_prompt = build_react_synthesis_prompt(
        user_query=pad.user_query,
        evidence_text=evidence_text,
        thoughts=pad.thoughts,
    )

    assert pad.user_query in synthesis_prompt
    assert "1. Cần tra cứu ngày kết thúc chiến dịch Điện Biên Phủ." in synthesis_prompt
    assert "[S1]" in synthesis_prompt
    assert "Chiến thắng Điện Biên Phủ" in synthesis_prompt
    assert "Chiều ngày 7/5/1954" in synthesis_prompt

    # Test repair prompt with scratchpad
    repair_prompt = build_react_repair_prompt(
        unsupported_claims=["Trận đánh kết thúc ngày 8/5/1954."],
        evidence_text=evidence_text,
        draft_answer="Trận đánh kết thúc ngày 8/5/1954 [S1].",
    )
    assert "- Trận đánh kết thúc ngày 8/5/1954." in repair_prompt
    assert "BẢN DỰ THẢO CẦN SỬA ĐỔI" in repair_prompt
    assert "[S1]" in repair_prompt
