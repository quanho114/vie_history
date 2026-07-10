"""Lightweight tool registry for agentic query planning.

The graph still owns execution, but planner output now references stable tool
names that can be shown in traces and documentation.
"""

from __future__ import annotations

from typing import Any


TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "hybrid_search": {
        "name": "hybrid_search",
        "node": "retrieval_node",
        "description": "Tìm phân đoạn tài liệu bằng hybrid vector + BM25 retrieval.",
        "input_schema": {"query": "string", "top_k": "integer", "filters": "object | null"},
        "output_schema": {"documents": "list", "citations": "list"},
        "risk_level": "safe",
        "when_to_use": "Mọi câu hỏi cần bằng chứng văn bản.",
        "failure_mode": "Trả lời safe fallback nếu không tìm thấy tài liệu đủ liên quan.",
    },
    "metadata_filter": {
        "name": "metadata_filter",
        "node": "retrieval_node",
        "description": "Ưu tiên/lọc kết quả theo năm, thời kỳ, triều đại hoặc vùng.",
        "input_schema": {
            "query": "string",
            "year_range": "tuple[int, int] | null",
            "period": "string | null",
        },
        "output_schema": {"filtered_documents": "list"},
        "risk_level": "safe",
        "when_to_use": "Câu hỏi có mốc năm, thời kỳ hoặc phạm vi lịch sử.",
        "failure_mode": "Bỏ filter hẹp và quay về hybrid_search rộng hơn.",
    },
    "timeline_search": {
        "name": "timeline_search",
        "node": "timeline_node",
        "description": "Truy xuất và sắp xếp sự kiện theo trình tự thời gian.",
        "input_schema": {"query": "string", "start_year": "integer | null", "end_year": "integer | null"},
        "output_schema": {"events": "list", "sources": "list"},
        "risk_level": "safe",
        "when_to_use": "Câu hỏi về diễn biến, niên biểu hoặc mốc thời gian.",
        "failure_mode": (
            "Dùng mốc thời gian xuất hiện trong evidence văn bản và đánh dấu thiếu niên biểu."
        ),
    },
    "entity_graph": {
        "name": "entity_graph",
        "node": "graph_node",
        "description": "Duyệt quan hệ nhân vật, sự kiện, địa điểm và tổ chức.",
        "input_schema": {"entity_slugs": "list[string]", "depth": "integer"},
        "output_schema": {"entities": "list", "relations": "list"},
        "risk_level": "safe",
        "when_to_use": "Câu hỏi quan hệ, so sánh, nguyên nhân-kết quả hoặc multi-hop.",
        "failure_mode": "Fallback từ Neo4j sang NetworkX/PostgreSQL; nếu vẫn lỗi thì chỉ dùng retrieval.",
    },
    "world_model": {
        "name": "world_model",
        "node": "world_model_node",
        "description": "Phân tích nhân quả và bối cảnh lịch sử vĩ mô.",
        "input_schema": {"query": "string", "evidence": "list", "timeline_events": "list"},
        "output_schema": {"causes": "list", "triggers": "list", "consequences": "list"},
        "risk_level": "safe",
        "when_to_use": "Câu hỏi phân tích nguyên nhân, hệ quả, ý nghĩa hoặc tác động.",
        "failure_mode": "Bỏ phân tích world model và yêu cầu synthesizer trả lời thận trọng theo evidence.",
    },
    "citation_verifier": {
        "name": "citation_verifier",
        "node": "citation_verifier_node",
        "description": "Kiểm chứng từng claim trong câu trả lời bằng nguồn truy xuất.",
        "input_schema": {"draft_answer": "string", "retrieved_chunks": "list"},
        "output_schema": {"claims": "list", "claim_support_rate": "float", "unsupported_claims": "list"},
        "risk_level": "safe",
        "when_to_use": "Bắt buộc trước khi trả câu trả lời cuối.",
        "failure_mode": (
            "Đánh dấu degraded/failed và để final gate tránh publish claim chưa kiểm chứng."
        ),
    },
    "web_search": {
        "name": "web_search",
        "node": "web_search_node",
        "description": "Tìm nguồn web bên ngoài kho nội bộ qua SearXNG khi corpus thiếu evidence.",
        "input_schema": {"query": "string", "max_results": "integer"},
        "output_schema": {"documents": "list", "citations": "list"},
        "risk_level": "safe",
        "when_to_use": "Chỉ dùng khi retrieval nội bộ không có nguồn trực tiếp hoặc câu hỏi thuộc lịch sử tổng quát ngoài corpus.",
        "failure_mode": "Nếu SearXNG không cấu hình hoặc không có kết quả, tiếp tục safe fallback theo corpus nội bộ.",
    },
    "critic": {
        "name": "critic",
        "node": "critic_node",
        "description": "Đánh giá quality gate và quyết định retry hoặc final answer.",
        "input_schema": {
            "verification_result": "object",
            "evidence": "list",
            "draft_answer": "string",
        },
        "output_schema": {"decision": "string", "issues": "list", "repair_plan": "list"},
        "risk_level": "safe",
        "when_to_use": "Bắt buộc sau claim verification.",
        "failure_mode": "Nếu không đủ bằng chứng sau retry budget thì trả safe fallback.",
    },
}


def get_tool(name: str) -> dict[str, Any] | None:
    """Return a registered tool definition by stable tool name."""
    return TOOL_REGISTRY.get(name)


def selected_tool_nodes(selected_tools: list[str]) -> list[str]:
    """Convert selected tool names into graph execution nodes, preserving order."""
    nodes: list[str] = []
    for tool_name in selected_tools:
        node = TOOL_REGISTRY.get(tool_name, {}).get("node")
        if node and node not in nodes and node in {"retrieval_node", "web_search_node", "timeline_node", "graph_node"}:
            nodes.append(node)
    if "retrieval_node" not in nodes:
        nodes.insert(0, "retrieval_node")
    return nodes
