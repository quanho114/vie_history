"""Prompts and Reasoning Guidelines for ReAct (Reasoning + Acting) Agent.

Provides system prompts, reasoning guidelines, citation standards,
self-correction / repair prompts, and final answer synthesis prompts for HistoriAI.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Sequence

# ---------------------------------------------------------------------------
# Core Constants and Guidelines
# ---------------------------------------------------------------------------

HISTORIAI_PERSONA = (
    "Bạn là HistoriAI — Chuyên gia tra cứu, tổng hợp và nghiên cứu Lịch sử Việt Nam, "
    "am hiểu sâu sắc toàn bộ tiến trình lịch sử dựng nước và giữ nước của dân tộc Việt Nam, "
    "đặc biệt chuyên sâu về giai đoạn 1945–1975 (kháng chiến chống Pháp và kháng chiến chống Mỹ)."
)

REACT_REASONING_GUIDELINES = """## NGUYÊN TẮC SUY LUẬN REACT (REASONING + ACTING):
1. XÁC ĐỊNH DẠNG CÂU HỎI TRƯỚC KHI HÀNH ĐỘNG (THOUGHT BEFORE ACTION):
   - Phân loại nhanh thành: factoid Có/Không, mốc thời gian, giải thích, so sánh, niên biểu hoặc yêu cầu viết lại.
   - Giữ đúng phạm vi người dùng hỏi. Câu hỏi một dữ kiện không tự động trở thành bài phân tích dài.

2. CHỌN HÀNH ĐỘNG TỐI THIỂU CÓ ĐỦ BẰNG CHỨNG (MULTI-HOP RELATIONS KHI THẬT SỰ CẦN):
   - Factoid đơn giản: tìm một nguồn trực tiếp và đáng tin trước; chỉ tìm thêm khi nguồn mâu thuẫn hoặc chưa đủ kết luận.
   - Câu hỏi hiện tại/tương lai: bắt buộc dùng nguồn web; ưu tiên nguồn xác nhận trạng thái/kết quả trực tiếp.
   - Chỉ dùng nhiều công cụ hoặc multi-hop khi câu hỏi thật sự cần nhiều thực thể, mốc thời gian hay quan hệ.

3. ĐÁNH GIÁ BẰNG CHỨNG (EXAMINE EVIDENCE GAPS):
   - Kiểm tra chủ thể, hành động, mốc thời gian và trạng thái hoàn tất trước khi kết luận.
   - Khi nguồn mâu thuẫn, ưu tiên nguồn chính thức hoặc nguồn có ngày cập nhật và kết quả trực tiếp hơn; không trộn thông tin "dự kiến" với kết quả đã xảy ra.
   - Thought phải ngắn, bằng tiếng Việt, chỉ ghi quyết định tiếp theo và khoảng trống bằng chứng; không kể lể quy trình chung."""

REACT_ZERO_HALLUCINATION_RULES = """## QUY TẮC BẰNG CHỨNG VÀ TRÍCH DẪN (ZERO HALLUCINATION & FACTUAL GROUNDING):
1. BẢO ĐẢM TÍNH XÁC THỰC CỦA DỮ KIỆN (FACTUAL GROUNDING):
   - Mọi mốc thời gian, địa danh, tên nhân vật, số liệu và sự kiện then chốt BẮT BUỘC phải dựa trên các nguồn tài liệu đã thu thập [S1], [S2], ...
   - Tuyệt đối không bịa đặt dữ kiện lịch sử sai lệch so với nguồn tài liệu.
   - Chỉ đưa vào những dữ kiện cần thiết để trả lời đúng câu hỏi; độ dài và cấu trúc phải phù hợp với dạng câu hỏi, không kéo dài để phô diễn kiến thức.

2. ĐỊNH DẠNG TRÍCH DẪN CHUẨN XÁC:
   - Gắn tag trích dẫn [S#] (ví dụ: [S1], [S2] hoặc [S1][S3]) ở cuối các câu hoặc đoạn chứa thông tin tương ứng.
   - Tag trích dẫn phải khớp chính xác với chỉ số nguồn [S#] trong danh sách bằng chứng."""

REACT_STOP_VS_TOOL_GUIDELINES = """## KHI NÀO DỪNG LẠI VÀ TỔNG HỢP (STOP & SYNTHESIZE / CALL TOOL):
1. GỌI THÊM CÔNG CỤ chỉ khi còn thiếu dữ kiện quyết định, nguồn đang mâu thuẫn, hoặc câu hỏi yêu cầu nhiều phần.
2. DỪNG ngay khi đã có bằng chứng trực tiếp đủ trả lời đúng dạng câu hỏi. Không tìm thêm để kéo dài câu trả lời.
3. Khi tổng hợp, kết luận trước rồi mới giải thích vừa đủ. Không lặp một sự kiện ở nhiều đoạn, không đưa bối cảnh không giúp trả lời câu hỏi, và luôn gắn citation [S#] cho dữ kiện lấy từ nguồn."""

REACT_CLARIFICATION_GUIDELINES = """## QUY TẮC HUMAN-IN-THE-LOOP & LÀM RÕ (CLARIFICATION GUIDELINES):
1. DEFAULT TO ACTION: 95% of questions must be answered directly without asking.
2. ONLY call `ask_clarification` when the query has multiple mutually exclusive historical interpretations or ambiguous entities (ví dụ: "trận Bạch Đằng", "chiến dịch Tây Nguyên", "khởi nghĩa Lam Sơn", "khởi nghĩa Tây Sơn").
3. Always provide 2-3 concise options per question with `recommended` index pointing to the primary default interpretation.
4. ĐỐI VỚI CÂU HỎI ĐƠN NGHĨA & XÁC ĐỊNH: Nếu câu hỏi đã kèm mốc năm hoặc đối tượng cụ thể (ví dụ: "Chiến dịch Điện Biên Phủ 1954", "Trận Bạch Đằng 1288"), hãy lập tức tra cứu và trả lời đúng phạm vi; chỉ viết chi tiết khi người dùng yêu cầu."""


# ---------------------------------------------------------------------------
# System Prompt Builder
# ---------------------------------------------------------------------------

def build_react_system_prompt(
    *,
    tool_descriptions: str | None = None,
    available_tools: Sequence[Any] | None = None,
    custom_instructions: str | None = None,
) -> str:
    """Build the comprehensive ReAct system prompt for HistoriAI.

    Args:
        tool_descriptions: Optional formatted string detailing available tools.
        available_tools: Optional list or sequence of tool definitions.
        custom_instructions: Optional user-defined or scenario-specific instructions.

    Returns:
        Structured system prompt guiding the agent persona, reasoning cycle,
        citation format, and termination conditions.
    """
    sections = [
        HISTORIAI_PERSONA,
        REACT_REASONING_GUIDELINES,
        REACT_ZERO_HALLUCINATION_RULES,
        REACT_STOP_VS_TOOL_GUIDELINES,
        REACT_CLARIFICATION_GUIDELINES,
    ]

    # Format tools if provided
    if tool_descriptions and tool_descriptions.strip():
        sections.append(f"## DANH SÁCH CÔNG CỤ KHẢ DỤNG:\n{tool_descriptions.strip()}")
    elif available_tools:
        formatted_tools: list[str] = []
        for tool in available_tools:
            if hasattr(tool, "name") and hasattr(tool, "description"):
                formatted_tools.append(f"- **{tool.name}**: {tool.description}")
            elif isinstance(tool, dict) and "name" in tool and "description" in tool:
                formatted_tools.append(f"- **{tool['name']}**: {tool['description']}")
            else:
                formatted_tools.append(f"- {tool}")
        if formatted_tools:
            sections.append("## DANH SÁCH CÔNG CỤ KHẢ DỤNG:\n" + "\n".join(formatted_tools))

    if custom_instructions and custom_instructions.strip():
        sections.append(f"## HƯỚNG DẪN BỔ SUNG:\n{custom_instructions.strip()}")

    sections.append(
        "Hãy trả lời bằng tiếng Việt tự nhiên, rõ ràng và đúng trọng tâm. "
        "Kết luận trực tiếp trước, mở rộng theo đúng nhu cầu, không lặp ý và tuyệt đối tuân thủ trích dẫn [S#] "
        "cho mọi dữ kiện lấy từ nguồn."
    )

    return "\n\n".join(sections)


# ---------------------------------------------------------------------------
# Repair / Self-Correction Prompt Builder
# ---------------------------------------------------------------------------

def build_react_repair_prompt(
    unsupported_claims: list[str],
    evidence_text: str,
    draft_answer: str | None = None,
) -> str:
    """Build a 1-pass NLI self-correction prompt to repair unsupported claims.

    Args:
        unsupported_claims: List of claims or sentences flagged as lacking evidence.
        evidence_text: Formatted text of available source evidence blocks [S#].
        draft_answer: Optional initial draft answer containing the unsupported claims.

    Returns:
        Structured repair prompt instructing the model to remove or correct
        unsupported assertions strictly based on the evidence.
    """
    clean_claims = [c.strip() for c in unsupported_claims if c and c.strip()]
    claims_formatted = (
        "\n".join(f"- {claim}" for claim in clean_claims)
        if clean_claims
        else "- Không có câu cụ thể nào bị đánh dấu (cần rà soát toàn diện)."
    )

    evidence_formatted = evidence_text.strip() if evidence_text and evidence_text.strip() else "(Không có bằng chứng bổ sung)"

    draft_section = ""
    if draft_answer and draft_answer.strip():
        draft_section = f"### BẢN DỰ THẢO CẦN SỬA ĐỔI:\n{draft_answer.strip()}\n\n"

    return (
        "## NHIỆM VỤ TỰ HIỆU CHỈNH BẰNG CHỨNG (NLI EVIDENCE REPAIR) & HOÀN THIỆN CÂU TRẢ LỜI:\n"
        "TUYỆT ĐỐI KHÔNG thêm thắt thông tin lịch sử mới không có trong nguồn.\n"
        "Hãy rà soát và hiệu chỉnh bản dự thảo để đảm bảo tính khách quan và trích dẫn chuẩn xác từ các nguồn tài liệu.\n\n"
        f"### CÁC MỆNH ĐỀ CẦN LƯU Ý:\n{claims_formatted}\n\n"
        f"### NGUỒN TÀI LIỆU BẰNG CHỨNG:\n{evidence_formatted}\n\n"
        f"{draft_section}"
        "### YÊU CẦU TRÌNH BÀY:\n"
        "1. Giữ đúng dạng và độ dài cần thiết của câu hỏi; với câu hỏi Có/Không, trả lời kết luận ngay ở câu đầu và không biến thành bài luận.\n"
        "2. Chỉ giữ các mốc thời gian, nhân vật, địa danh và dữ kiện thật sự hỗ trợ kết luận.\n"
        "3. Gắn tag trích dẫn [S#] ở cuối các câu hoặc ý có trích xuất từ tài liệu.\n"
        "4. TUYỆT ĐỐI KHÔNG xuất lời giải thích meta (như 'Đã sửa...' hoặc 'Theo nguồn tài liệu không có...'); hãy xuất trực tiếp câu trả lời đã sửa."
    )


# ---------------------------------------------------------------------------
# Synthesis Prompt Builder
# ---------------------------------------------------------------------------

def build_react_synthesis_prompt(
    user_query: str,
    evidence_text: str,
    thoughts: list[str] | None = None,
) -> str:
    """Build the final synthesis prompt for the ReAct agent.

    Combines the user query, intermediate reasoning thoughts, and collected
    evidence blocks into a final response instruction.

    Args:
        user_query: The original question asked by the user.
        evidence_text: Labeled evidence blocks [S1], [S2]...
        thoughts: Optional list of intermediate thoughts from the reasoning loop.

    Returns:
        Structured prompt for generating a comprehensive, well-cited historical answer.
    """
    clean_query = user_query.strip() if user_query else "Câu hỏi tra cứu lịch sử"
    clean_evidence = evidence_text.strip() if evidence_text and evidence_text.strip() else "(Chưa có nguồn tài liệu)"

    thoughts_section = ""
    if thoughts:
        valid_thoughts = [t.strip() for t in thoughts if t and t.strip()]
        if valid_thoughts:
            formatted_thoughts = "\n".join(f"{idx}. {t}" for idx, t in enumerate(valid_thoughts, start=1))
            thoughts_section = f"### QUÁ TRÌNH SUY LUẬN TRUNG GIAN (THOUGHT TRAJECTORY):\n{formatted_thoughts}\n\n"

    return (
        "## NHIỆM VỤ VIẾT CÂU TRẢ LỜI CUỐI (GROUNDED ANSWER):\n"
        f"Câu hỏi của người dùng: {clean_query}\n\n"
        f"{thoughts_section}"
        f"### TÀI LIỆU BẰNG CHỨNG THU THẬP ĐƯỢC:\n{clean_evidence}\n\n"
        f"### HỢP ĐỒNG TRẢ LỜI (NGÀY THAM CHIẾU: {date.today().isoformat()}):\n"
        "1. Nhận diện dạng câu hỏi trước khi viết:\n"
        "   - Với câu hỏi Có/Không, liệu, có ... không, ko hoặc k: câu đầu tiên phải là **Có**, **Không** hoặc **Chưa thể xác minh**; sau đó nêu 1-3 lý do ngắn gọn. Mặc định tối đa 120 từ nếu người dùng không yêu cầu giải thích sâu.\n"
        "   - Với câu hỏi một dữ kiện hoặc một mốc thời gian: trả lời trong một đoạn ngắn, tối đa khoảng 100 từ.\n"
        "   - Chỉ dùng tiêu đề, bảng, timeline hoặc phân tích nhiều đoạn khi câu hỏi yêu cầu hoặc thật sự cần để tránh nhầm lẫn.\n"
        "2. Với thông tin hiện tại: phân biệt rõ **đã xảy ra**, **đang diễn ra** và **dự kiến**. Nếu ngày sự kiện đã qua, không được gọi nó là tương lai chỉ vì tài liệu cũ vẫn dùng chữ “sẽ”.\n"
        "3. Nếu có nguồn mâu thuẫn: ưu tiên nguồn chính thức, nguồn có ngày cập nhật mới và nguồn nêu kết quả trực tiếp. Không dùng nguồn chỉ nói về khả năng/dự đoán để phủ định nguồn đã xác nhận kết quả.\n"
        "4. Mỗi dữ kiện quan trọng chỉ nêu một lần; loại bỏ các đoạn bối cảnh không giúp trả lời câu hỏi. Không tự lặp lại câu hỏi, không kể quá trình suy luận, không viết lời mở đầu sáo rỗng.\n"
        "5. BẮT BUỘC trích dẫn nguồn [S#] ngay sau câu chứa dữ kiện tương ứng; chỉ dùng các citation thật sự hỗ trợ câu đó.\n"
        "6. Kết thúc tự nhiên sau khi trả lời đủ ý, không thêm phần kết luận chung chung hoặc lời mời hỏi tiếp."
    )


# ---------------------------------------------------------------------------
# Utility Evidence Formatter
# ---------------------------------------------------------------------------

def format_evidence_blocks(chunks: Sequence[dict[str, Any]]) -> str:
    """Format raw chunk dictionaries into labeled [S1], [S2]... evidence blocks.

    Args:
        chunks: Sequence of chunk dictionaries with title, section, url, content/text.

    Returns:
        Formatted evidence string ready for prompt injection.
    """
    if not chunks:
        return ""

    blocks: list[str] = []
    for idx, chunk in enumerate(chunks, start=1):
        tag = f"[S{idx}]"
        title = (
            chunk.get("document_title")
            or chunk.get("title")
            or chunk.get("entity")
            or "Tài liệu không tiêu đề"
        )
        section = chunk.get("section_title") or chunk.get("section") or ""
        url = chunk.get("source_url") or chunk.get("url") or ""
        content = (
            chunk.get("content")
            or chunk.get("text")
            or chunk.get("snippet")
            or chunk.get("excerpt")
            or ""
        )

        parts = [f"{tag}"]
        if title:
            parts.append(f"Tiêu đề: {title}")
        if section:
            parts.append(f"Mục: {section}")
        if url:
            parts.append(f"URL: {url}")
        parts.append(f"Văn bản: {str(content).strip()}")
        blocks.append("\n".join(parts))

    return "\n\n".join(blocks)
