"""LangGraph stateful cyclical multi-agent graph orchestrating supervisor, retrieval, timeline, graph, reasoning, critic, and memory consolidation."""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from app.core.database import get_db_context
from app.core.logging import get_logger
from app.models.evolution import KnowledgeDraft
from app.services.citation.claim_extractor import ClaimExtractor
from app.services.citation.verifier import CitationVerifier
from app.services.graph.neo4j_service import Neo4jService
from app.services.llm.client import get_llm_client
from app.services.llm.json_parser import parse_llm_json
from app.services.retrieval.query_service import QueryService
from app.services.retrieval.web_search import WebSearchService

logger = get_logger("agent_graph")


class AgentState(TypedDict):
    """The persistent state across the multi-agent graph execution."""

    query: str
    session_id: str | None
    filters: dict | None
    # execution_mode: "fast" | "graph" | "agentic" — set by orchestrator via complexity classifier
    execution_mode: str
    plan: list[str]
    current_step: int
    retrieved_chunks: list[dict[str, Any]]
    timeline_events: list[dict[str, Any]]
    graph_entities: list[dict[str, Any]]
    reasoning_steps: list[str]
    critic_feedback: str | None
    replanning_required: bool
    replanning_count: int
    answer: str | None
    citations: list[dict[str, Any]]
    draft_answer: str | None
    claims: list[dict[str, Any]]
    verification_result: dict[str, Any] | None
    unsupported_claims: list[str]
    claim_support_rate: float
    critic_result: dict[str, Any] | None
    retry_count: int
    final_quality_gate: dict[str, Any] | None
    extractive_fallback: bool
    planner_result: dict[str, Any] | None
    selected_tools: list[str]
    subquestions: list[str]
    evidence: list[dict[str, Any]]
    draft_knowledge: list[dict[str, Any]]
    agent_trace: list[dict[str, Any]]
    retrieval_queries: list[str]
    timeline_queries: list[str]
    graph_slugs: list[str]
    web_search_performed: bool
    world_model_analysis: str | None


# ------------------------------------------------------------------
# Nodes implementation
# ------------------------------------------------------------------


def _infer_question_type(query: str) -> str:
    q = query.lower()
    if any(k in q for k in ["so sánh", "khác nhau", "giống nhau", "đối chiếu", " vs ", "versus"]):
        return "comparison"
    if _is_date_factoid(q):
        return "factoid"
    if _is_event_list_query(q) or any(k in q for k in ["niên biểu", "diễn biến", "trình tự", "mốc thời gian", "khi nào", "năm nào"]):
        return "timeline"
    if any(k in q for k in ["tại sao", "vì sao", "nguyên nhân", "hệ quả", "tác động", "ý nghĩa", "phân tích"]):
        return "causal"
    if any(k in q for k in ["liên quan", "quan hệ", "dẫn đến", "ảnh hưởng tới", "multi-hop", "nhiều bước"]):
        return "multihop"
    return "factoid"


def _is_event_list_query(query: str) -> bool:
    q = query.lower()
    return any(
        phrase in q
        for phrase in [
            "có những gì",
            "gồm những gì",
            "bao gồm những gì",
            "có gì nổi bật",
            "có gì chính",
            "gồm những nội dung",
            "bao gồm những nội dung",
            "nội dung gì",
            "nội dung gif",
            "nội dung chính",
            "các nội dung chính",
            "những nội dung chính",
            "có những sự kiện gì",
            "có các sự kiện gì",
            "có sự kiện gì",
            "các sự kiện",
            "những sự kiện",
            "sự kiện chính",
            "mốc chính",
        ]
    )


def _is_content_listing_query(query: str) -> bool:
    q = query.lower()
    return any(
        phrase in q
        for phrase in [
            "gồm những nội dung",
            "bao gồm những nội dung",
            "nội dung gì",
            "nội dung gif",
            "nội dung chính",
            "các nội dung chính",
            "những nội dung chính",
        ]
    )


def _is_date_factoid(query: str) -> bool:
    """Detect single-date questions so they do not get expanded into timelines."""
    q = query.lower().strip()
    asks_for_single_date = any(k in q for k in ["năm nào", "khi nào", "bao giờ", "ngày nào", "tháng nào"])
    timeline_signals = ["niên biểu", "diễn biến", "trình tự", "mốc thời gian", "quá trình", "tiến trình", "các mốc"]
    analytical_signals = ["tại sao", "vì sao", "nguyên nhân", "hệ quả", "ý nghĩa", "phân tích", "so sánh"]
    if not asks_for_single_date:
        return False
    if any(k in q for k in timeline_signals + analytical_signals):
        return False
    return len(q.split()) <= 14


_WEB_FALLBACK_MARKERS = [
    "chiến tranh thế giới",
    "thế chiến",
    "world war",
    "ww1",
    "ww2",
    "war1",
    "war 1",
    "war2",
    "war 2",
    "đệ nhất thế chiến",
    "đệ nhị thế chiến",
    "cách mạng pháp",
    "cách mạng nga",
    "chiến tranh lạnh",
    "lịch sử thế giới",
]


def _query_has_web_fallback_marker(query: str) -> bool:
    q = query.lower()
    return any(marker in q for marker in _WEB_FALLBACK_MARKERS)


def _has_external_web_chunks(chunks: list[dict[str, Any]]) -> bool:
    return any(chunk.get("source_type") == "external_web" or chunk.get("external") is True for chunk in chunks)


_QUERY_STOP_TERMS = {
    "anh",
    "ban",
    "bang",
    "bao",
    "boi",
    "cac",
    "cai",
    "can",
    "cau",
    "chi",
    "cho",
    "chinh",
    "co",
    "cua",
    "diem",
    "dieu",
    "dinh",
    "duoc",
    "gi",
    "giua",
    "giup",
    "gom",
    "hay",
    "hoi",
    "khac",
    "khi",
    "lich",
    "mot",
    "nao",
    "neu",
    "nguon",
    "nhan",
    "nhung",
    "noi",
    "phan",
    "sanh",
    "su",
    "the",
    "theo",
    "thong",
    "thu",
    "tim",
    "tranh",
    "trinh",
    "trong",
    "tui",
    "va",
    "voi",
    "xem",
}


def _subject_terms(text: str) -> set[str]:
    import re

    normalized = _normalize_for_focus(text)
    return {
        token
        for token in re.findall(r"[a-z0-9]+", normalized)
        if len(token) >= 3 and token not in _QUERY_STOP_TERMS
    }


def _strip_query_intent(text: str) -> str:
    normalized = _normalize_for_focus(text)
    prefixes = [
        "so sanh",
        "doi chieu",
        "phan biet",
        "phan tich",
        "tim hieu",
        "hay so sanh",
        "giup tui so sanh",
        "tui muon so sanh",
    ]
    for prefix in prefixes:
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix):].strip()
            break
    return normalized


def _comparison_subjects(query: str) -> list[str]:
    import re

    normalized = _strip_query_intent(query)
    pieces = [
        piece.strip(" ,.;:-")
        for piece in re.split(r"\s+(?:va|voi|vs|versus)\s+", normalized)
        if piece.strip(" ,.;:-")
    ]
    return [piece for piece in pieces if len(_subject_terms(piece)) >= 1]


def _chunk_subject_support(chunk: dict[str, Any], subject: str) -> float:
    subject_normalized = _strip_query_intent(subject)
    terms = _subject_terms(subject_normalized)
    if not terms:
        return 0.0

    title_heading = _normalize_for_focus(
        f"{chunk.get('document_title', '')}\n{chunk.get('section_title', '')}"
    )
    full_text = _normalize_for_focus(
        f"{chunk.get('document_title', '')}\n"
        f"{chunk.get('section_title', '')}\n"
        f"{chunk.get('content', '')}"
    )

    if len(subject_normalized) >= 6 and subject_normalized in title_heading:
        return 1.0
    if len(subject_normalized) >= 6 and subject_normalized in full_text:
        return 0.8

    title_terms = _subject_terms(title_heading)
    full_terms = _subject_terms(full_text)
    title_overlap = len(terms & title_terms) / len(terms)
    full_overlap = len(terms & full_terms) / len(terms)
    if len(terms & title_terms) >= 2 and title_overlap >= 0.5:
        return max(0.75, title_overlap)
    if len(terms & full_terms) >= 2 and full_overlap >= 0.65:
        return max(0.55, full_overlap)
    return full_overlap * 0.5


def _evidence_directness_score(query: str, chunks: list[dict[str, Any]]) -> float:
    if not chunks:
        return 0.0
    return max(_chunk_subject_support(chunk, query) for chunk in chunks)


def _comparison_coverage(query: str, chunks: list[dict[str, Any]]) -> dict[str, Any]:
    subjects = _comparison_subjects(query)
    if len(subjects) < 2:
        return {"subjects": subjects, "covered_subjects": subjects, "coverage_rate": 1.0}

    covered = []
    for subject in subjects:
        if any(_chunk_subject_support(chunk, subject) >= 0.55 for chunk in chunks):
            covered.append(subject)

    return {
        "subjects": subjects,
        "covered_subjects": covered,
        "coverage_rate": len(covered) / len(subjects),
    }


def _chunks_directly_match_query_subject(query: str, chunks: list[dict[str, Any]]) -> bool:
    q = query.lower()
    requires_ww1 = any(term in q for term in ["thứ nhất", "đệ nhất", "world war i", "ww1", "war1", "war 1", " 1 "])
    requires_ww2 = any(term in q for term in ["thứ hai", "đệ nhị", "world war ii", "ww2", "war2", "war 2", " 2"])
    if "chiến tranh thế giới" in q and requires_ww1 and requires_ww2:
        def has_direct_subject(chunk: dict[str, Any], terms: list[str]) -> bool:
            if chunk.get("source_type") == "external_web":
                haystack = (
                    f"{chunk.get('document_title', '')}\n"
                    f"{chunk.get('section_title', '')}\n"
                    f"{chunk.get('content', '')}"
                ).lower()
            else:
                # Internal corpus chunks may mention world wars only as background.
                # Require title/heading alignment before treating them as direct evidence.
                haystack = f"{chunk.get('document_title', '')}\n{chunk.get('section_title', '')}".lower()
            return any(term in haystack for term in terms)

        ww1_terms = ["chiến tranh thế giới thứ nhất", "đệ nhất thế chiến", "world war i", "ww1"]
        ww2_terms = ["chiến tranh thế giới thứ hai", "đệ nhị thế chiến", "world war ii", "ww2"]
        has_ww1 = any(has_direct_subject(chunk, ww1_terms) for chunk in chunks)
        has_ww2 = any(has_direct_subject(chunk, ww2_terms) for chunk in chunks)
        return has_ww1 and has_ww2

    markers = [marker for marker in _WEB_FALLBACK_MARKERS if marker in q]
    if not markers:
        return bool(chunks)

    for chunk in chunks:
        haystack = f"{chunk.get('document_title', '')}\n{chunk.get('section_title', '')}\n{chunk.get('content', '')}".lower()
        if any(marker in haystack for marker in markers):
            return True
    return False


def _should_run_web_search_fallback(state: AgentState) -> bool:
    from app.core.config import settings

    if not settings.ENABLE_WEB_SEARCH_FALLBACK or not settings.SEARXNG_BASE_URL:
        return False
    if state.get("web_search_performed"):
        return False

    plan = state.get("plan", [])
    current_step = state.get("current_step", 0)
    if current_step == 0 and "retrieval_node" in plan:
        return False

    chunks = state.get("retrieved_chunks", [])
    if not chunks:
        return True
    if _has_external_web_chunks(chunks):
        return False

    query = state["query"]
    question_type = (state.get("planner_result") or {}).get("query_type") or _infer_question_type(query)

    if question_type == "comparison":
        coverage = _comparison_coverage(query, chunks)
        if len(coverage["subjects"]) >= 2 and coverage["coverage_rate"] < 1.0:
            return True

    if _query_has_web_fallback_marker(query) and not _chunks_directly_match_query_subject(query, chunks):
        return True

    directness = _evidence_directness_score(query, chunks)
    if directness < 0.35:
        return True

    avg_score = sum(float(chunk.get("score", chunk.get("rerank_score", 0)) or 0) for chunk in chunks) / len(chunks)
    return avg_score > 0 and avg_score < settings.WEB_SEARCH_MIN_INTERNAL_SCORE


def _planner_from_query(query: str, mode: str) -> dict[str, Any]:
    question_type = _infer_question_type(query)
    selected_tools = ["hybrid_search", "citation_verifier", "critic"]
    subquestions = [query]
    output_format = "analytical"

    if question_type == "timeline":
        selected_tools.insert(1, "timeline_search")
        output_format = "chronological"
        subquestions = [f"Tìm các mốc chính liên quan đến: {query}", "Sắp xếp các mốc theo trình tự thời gian"]
    elif question_type == "comparison":
        selected_tools.insert(1, "entity_graph")
        selected_tools.insert(2, "timeline_search")
        output_format = "comparison_table"
        subquestions = [f"Tìm bằng chứng cho từng đối tượng trong câu hỏi: {query}", "Rút ra điểm giống và khác nhau có dẫn nguồn"]
    elif question_type in {"causal", "multihop"}:
        selected_tools.insert(1, "entity_graph")
        selected_tools.insert(2, "timeline_search")
        selected_tools.insert(3, "world_model")
        output_format = "analytical"
        subquestions = [f"Tìm bối cảnh và bằng chứng trực tiếp: {query}", "Tìm mối quan hệ nhân quả và trình tự sự kiện"]
    else:
        output_format = "short_answer" if mode == "fast" else "analytical"

    if "metadata_filter" not in selected_tools and any(ch.isdigit() for ch in query):
        selected_tools.insert(1, "metadata_filter")
    if _query_has_web_fallback_marker(query) and "web_search" not in selected_tools:
        insert_at = selected_tools.index("hybrid_search") + 1 if "hybrid_search" in selected_tools else 0
        selected_tools.insert(insert_at, "web_search")

    tool_plan = [
        {
            "step": idx,
            "tool": tool,
            "input": query if tool != "citation_verifier" else "draft_answer + retrieved_chunks",
            "reason": _tool_selection_reason(tool, question_type),
        }
        for idx, tool in enumerate(selected_tools, 1)
    ]

    success_criteria = [
        "Có nguồn dẫn cho các nhận định lịch sử chính.",
        "Không publish claim unsupported sau bước citation_verifier.",
        "Câu trả lời đi đúng loại truy vấn và có cấu trúc phù hợp.",
    ]
    if question_type == "timeline":
        success_criteria.append("Các sự kiện chính được sắp xếp theo trình tự thời gian.")
    if question_type in {"causal", "multihop", "comparison"}:
        success_criteria.append("Có phân tích quan hệ, bối cảnh hoặc điểm so sánh dựa trên evidence.")

    return {
        "goal": f"Trả lời câu hỏi lịch sử Việt Nam: {query}",
        "query_type": question_type,
        "question_type": question_type,
        "complexity": mode,
        "subquestions": subquestions,
        "tool_plan": tool_plan,
        "selected_tools": selected_tools,
        "success_criteria": success_criteria,
        "fallback_strategy": "Nếu evidence không đủ hoặc verifier phát hiện claim unsupported, trả lời thận trọng rằng hệ thống chưa có đủ căn cứ và gợi ý hỏi hẹp hơn/nạp thêm tư liệu.",
        "output_format": output_format,
        "reason": f"Câu hỏi được phân loại là {question_type}; chọn công cụ để truy xuất, kiểm chứng claim và phản biện trước khi trả lời.",
    }


def _tool_selection_reason(tool: str, question_type: str) -> str:
    reasons = {
        "hybrid_search": "Cần truy xuất bằng chứng văn bản làm nền cho mọi câu trả lời.",
        "metadata_filter": "Câu hỏi có mốc năm/thời kỳ nên cần ưu tiên phạm vi metadata phù hợp.",
        "timeline_search": "Cần xác định hoặc kiểm tra trình tự mốc thời gian lịch sử.",
        "entity_graph": "Cần duyệt quan hệ giữa nhân vật, sự kiện, tổ chức hoặc địa danh.",
        "world_model": "Cần phân tích bối cảnh, nguyên nhân, hệ quả hoặc quan hệ nhiều bước.",
        "citation_verifier": "Cần kiểm chứng claim trước khi trả lời cuối.",
        "critic": "Cần quality gate để quyết định pass, replan hoặc safe fallback.",
    }
    return reasons.get(tool, f"Công cụ phù hợp với loại truy vấn {question_type}.")


def _coerce_structured_plan(raw_plan: dict[str, Any], query: str, mode: str) -> dict[str, Any]:
    """Validate LLM planner output and preserve the stable planner schema."""
    from app.services.agent.tool_registry import TOOL_REGISTRY

    fallback = _planner_from_query(query, mode)
    query_type = raw_plan.get("query_type") or raw_plan.get("question_type") or fallback["query_type"]
    if query_type not in {"factoid", "timeline", "comparison", "causal", "multihop", "summary", "out_of_scope"}:
        query_type = fallback["query_type"]

    selected_tools: list[str] = []
    tool_plan = raw_plan.get("tool_plan") or []
    for idx, step in enumerate(tool_plan, 1):
        tool = step.get("tool") if isinstance(step, dict) else None
        if tool in TOOL_REGISTRY and tool not in selected_tools:
            selected_tools.append(tool)

    if "hybrid_search" not in selected_tools and query_type != "out_of_scope":
        selected_tools.insert(0, "hybrid_search")
    if _query_has_web_fallback_marker(query) and "web_search" not in selected_tools:
        insert_at = selected_tools.index("hybrid_search") + 1 if "hybrid_search" in selected_tools else 0
        selected_tools.insert(insert_at, "web_search")
    if "citation_verifier" not in selected_tools:
        selected_tools.append("citation_verifier")
    if "critic" not in selected_tools:
        selected_tools.append("critic")
    if not selected_tools:
        selected_tools = fallback["selected_tools"]

    normalized_tool_plan = [
        {
            "step": idx,
            "tool": tool,
            "input": next(
                (
                    str(step.get("input", query))
                    for step in tool_plan
                    if isinstance(step, dict) and step.get("tool") == tool
                ),
                query,
            ),
            "reason": next(
                (
                    str(step.get("reason", ""))
                    for step in tool_plan
                    if isinstance(step, dict) and step.get("tool") == tool
                ),
                _tool_selection_reason(tool, query_type),
            ),
        }
        for idx, tool in enumerate(selected_tools, 1)
    ]

    subquestions = raw_plan.get("subquestions")
    if not isinstance(subquestions, list) or not all(isinstance(item, str) for item in subquestions):
        subquestions = fallback["subquestions"]
    success_criteria = raw_plan.get("success_criteria")
    if not isinstance(success_criteria, list) or not all(isinstance(item, str) for item in success_criteria):
        success_criteria = fallback["success_criteria"]

    return {
        **fallback,
        "goal": str(raw_plan.get("goal") or fallback["goal"]),
        "query_type": query_type,
        "question_type": query_type,
        "complexity": str(raw_plan.get("complexity") or mode),
        "subquestions": subquestions,
        "tool_plan": normalized_tool_plan,
        "selected_tools": selected_tools,
        "success_criteria": success_criteria,
        "fallback_strategy": str(raw_plan.get("fallback_strategy") or fallback["fallback_strategy"]),
        "reason": str(raw_plan.get("reason") or fallback["reason"]),
    }


async def _llm_planner_from_query(query: str, mode: str) -> dict[str, Any] | None:
    """Ask the LLM for a structured plan, returning None when unavailable/invalid."""
    try:
        from app.core.config import settings

        llm_config = settings.get_llm_config()
        if settings.LLM_PROVIDER != "ollama" and not llm_config.get("api_key"):
            return None

        prompt = (
            "Bạn là Planner Agent của HistoriAI, hệ thống Agentic AI hỗ trợ tra cứu lịch sử Việt Nam.\n"
            "Hãy phân tích câu hỏi, lập kế hoạch công cụ và trả về DUY NHẤT một JSON hợp lệ theo schema:\n"
            "{"
            "\"goal\":\"...\","
            "\"query_type\":\"factoid|timeline|comparison|causal|multihop|summary|out_of_scope\","
            "\"complexity\":\"simple|medium|complex|fast|graph|agentic\","
            "\"subquestions\":[\"...\"],"
            "\"tool_plan\":[{\"step\":1,\"tool\":\"hybrid_search|metadata_filter|timeline_search|entity_graph|world_model|citation_verifier|critic\",\"input\":\"...\",\"reason\":\"...\"}],"
            "\"success_criteria\":[\"...\"],"
            "\"fallback_strategy\":\"...\""
            "}\n"
            "Ràng buộc: mọi câu trả lời cuối phải có citation_verifier và critic; không bịa tool ngoài registry; nếu ngoài phạm vi lịch sử Việt Nam đặt query_type=out_of_scope.\n\n"
            f"Câu hỏi: {query}\nExecution mode: {mode}"
        )
        llm = get_llm_client()
        response = await llm.generate(
            prompt,
            system="Bạn là Planner Agent nghiêm ngặt, chỉ trả JSON hợp lệ.",
            max_tokens=900,
            temperature=0.0,
        )
        if response.startswith("[Phản hồi từ bộ nhớ tạm"):
            return None
        return _coerce_structured_plan(parse_llm_json(response), query, mode)
    except Exception as exc:
        logger.warning("llm_planner_failed_using_deterministic_fallback", error=str(exc))
        return None


def _nodes_from_tools(selected_tools: list[str]) -> list[str]:
    from app.services.agent.tool_registry import selected_tool_nodes
    return selected_tool_nodes(selected_tools)


def _trace_event(
    *,
    agent_name: str,
    node_name: str,
    action: str,
    status: str = "success",
    decision: str | None = None,
    decision_reason: str | None = None,
    selected_tool: str | None = None,
    input_summary: str | None = None,
    output_summary: str | None = None,
    latency_ms: int | None = None,
    output: dict[str, Any] | None = None,
) -> dict[str, Any]:
    event = {
        "agent": agent_name,
        "agent_name": agent_name,
        "node_name": node_name,
        "action": action,
        "decision": decision or action,
        "decision_reason": decision_reason or action,
        "selected_tool": selected_tool,
        "input_summary": input_summary or "",
        "output_summary": output_summary or "",
        "latency_ms": int(latency_ms or 0),
        "duration_ms": int(latency_ms or 0),
        "status": status,
    }
    if output is not None:
        event["output"] = output
    return event


def _quality_score(claim_support_rate: float, has_evidence: bool, unsupported_count: int) -> float:
    score = claim_support_rate
    if not has_evidence:
        score -= 0.25
    score -= min(unsupported_count * 0.10, 0.35)
    return round(max(0.0, min(1.0, score)), 4)


def _normalize_for_focus(text: str) -> str:
    from app.services.retrieval.historical_utils import normalize_vietnamese_text

    return " ".join(normalize_vietnamese_text(text).split())


def _focus_chunks_for_query(query: str, chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Prefer chunks from the document whose title is explicitly named in the query."""
    normalized_query = _normalize_for_focus(query)
    focus_titles: set[str] = set()
    for chunk in chunks:
        title = str(chunk.get("document_title") or "")
        normalized_title = _normalize_for_focus(title)
        if len(normalized_title) >= 8 and normalized_title in normalized_query:
            focus_titles.add(normalized_title)

    if not focus_titles:
        return chunks

    focused = [
        chunk for chunk in chunks
        if _normalize_for_focus(str(chunk.get("document_title") or "")) in focus_titles
    ]
    return focused or chunks


def _is_llm_unavailable_sentinel(text: str) -> bool:
    return text.strip().startswith("[Phản hồi từ bộ nhớ tạm")


def _split_evidence_sentences(content: str) -> list[str]:
    import re

    compact = " ".join(str(content or "").split())
    if not compact:
        return []
    return [
        sentence.strip(" -")
        for sentence in re.split(r"(?<=[.!?。])\s+|(?<=\.)\s+|\n+", compact)
        if len(sentence.strip()) >= 35
    ]


def _extract_time_label(sentence: str) -> str:
    import re

    patterns = [
        r"\b\d{1,2}\s*giờ(?:\s*\d{1,2})?\b",
        r"\bngày\s+\d{1,2}\s+tháng\s+\d{1,2}(?:\s+năm\s+\d{4})?\b",
        r"\b\d{1,2}\s+tháng\s+\d{1,2}(?:\s+năm\s+\d{4})?\b",
        r"\btháng\s+\d{1,2}\s+năm\s+\d{4}\b",
        r"\bnăm\s+\d{4}\b",
        r"\b\d{4}\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, sentence, flags=re.IGNORECASE)
        if match:
            return match.group(0)
    return "Mốc chính"


def _event_candidate_score(query: str, section: str, sentence: str) -> int:
    normalized_section = _normalize_for_focus(section)
    normalized_sentence = _normalize_for_focus(sentence)
    score = 0

    if _extract_time_label(sentence) != "Mốc chính":
        score += 4
    if any(k in normalized_section for k in ["dien bien", "dot ", "huong ", "tan cong", "chinh tri ngoai giao"]):
        score += 3
    if any(k in normalized_sentence for k in ["ngay ", "gio ", "thang ", "nam 1975", "tan cong", "ngung ban", "dau hang"]):
        score += 2
    if any(k in normalized_section for k in ["nguon goc ten goi", "danh gia", "ket qua", "luc luong"]):
        score -= 3
    if _is_content_listing_query(query) and "nguon goc ten goi" in normalized_section:
        score -= 2
    return score


def _extractive_answer_from_evidence(query: str, evidence: list[dict[str, Any]]) -> str:
    """Build a citation-preserving answer when the LLM is temporarily unavailable."""
    document_title = next(
        (str(item.get("document_title")) for item in evidence if item.get("document_title")),
        "tư liệu đã truy xuất",
    )
    candidates: list[tuple[int, int, str, str, int]] = []
    seen: set[str] = set()

    for idx, item in enumerate(evidence, 1):
        content = str(item.get("content") or "")
        section = str(item.get("section_title") or "")
        for sentence in _split_evidence_sentences(content):
            key = _normalize_for_focus(sentence[:160])
            if key in seen:
                continue
            seen.add(key)
            label = _extract_time_label(sentence)
            display_label = label if label != "Mốc chính" else section or label
            score = _event_candidate_score(query, section, sentence)
            candidates.append((score, idx, display_label, sentence, idx))

    rows = [
        (label, sentence, source_idx)
        for _, _, label, sentence, source_idx in sorted(candidates, key=lambda row: (-row[0], row[1]))[:5]
    ]

    if not rows:
        return (
            "Mình đã tìm thấy nguồn liên quan, nhưng dịch vụ LLM đang tạm thời không khả dụng nên chưa thể tổng hợp đầy đủ. "
            "Bạn có thể thử lại sau ít phút."
        )

    if _is_event_list_query(query):
        heading = "Các nội dung chính" if _is_content_listing_query(query) else "Các sự kiện chính"
        summary_noun = "nội dung/mốc chính" if _is_content_listing_query(query) else "mốc/sự kiện chính"
        bullets = "\n\n".join(
            f"- **{label}:** {sentence} [{source_idx}]"
            for label, sentence, source_idx in rows
        )
        return (
            f"> **Tóm tắt:** Dựa trên nguồn đã truy xuất, **{document_title}** có các {summary_noun} sau.\n\n"
            f"## {heading}\n"
            f"{bullets}"
        )

    bullets = "\n\n".join(
        f"- {sentence} [{source_idx}]"
        for _, sentence, source_idx in rows[:4]
    )
    return (
        f"> **Tóm tắt:** Dựa trên nguồn đã truy xuất, đây là các điểm chính về **{document_title}**.\n\n"
        "## Nội dung chính\n"
        f"{bullets}"
    )


async def planner_node(state: AgentState) -> dict[str, Any]:
    """Planner Agent: classify the question, select tools, and produce a JSON plan."""
    import time

    start = time.perf_counter()
    query = state["query"]
    mode = state.get("execution_mode", "agentic")
    trace = list(state.get("agent_trace", []))

    if mode in ("agentic", "deep_research"):
        planner_result = await _llm_planner_from_query(query, mode) or _planner_from_query(query, mode)
    else:
        planner_result = _planner_from_query(query, mode)
    selected_tools = planner_result["selected_tools"]
    subquestions = planner_result["subquestions"]
    graph_slugs = []

    if _query_has_web_fallback_marker(query) and "web_search" not in selected_tools:
        insert_at = selected_tools.index("hybrid_search") + 1 if "hybrid_search" in selected_tools else 0
        selected_tools.insert(insert_at, "web_search")
        planner_result["selected_tools"] = selected_tools
        planner_result["tool_plan"] = [
            {
                "step": idx,
                "tool": tool,
                "input": query if tool != "citation_verifier" else "draft_answer + retrieved_chunks",
                "reason": _tool_selection_reason(tool, planner_result.get("question_type", "comparison")),
            }
            for idx, tool in enumerate(selected_tools, 1)
        ]

    try:
        from app.services.agent.query_analyzer import QueryAnalyzer
        analysis = await QueryAnalyzer().analyze(query)
        graph_slugs = analysis.get("entities", []) or []
        if graph_slugs:
            planner_result["entities"] = graph_slugs
    except Exception as exc:
        logger.warning("planner_query_analysis_failed", error=str(exc))

    plan = _nodes_from_tools(selected_tools)
    retrieval_queries = [query] + [sq for sq in subquestions if sq != query]
    timeline_queries = subquestions if "timeline_search" in selected_tools else []

    duration_ms = int((time.perf_counter() - start) * 1000)
    trace.append(
        _trace_event(
            agent_name="Planner Agent",
            node_name="planner_node",
            action=(
                f"Lập kế hoạch xử lý: loại câu hỏi={planner_result['question_type']}; "
                f"công cụ={', '.join(selected_tools)}; số truy vấn con={len(subquestions)}."
            ),
            decision="plan_created",
            decision_reason=planner_result.get("reason", ""),
            selected_tool=selected_tools[0] if selected_tools else None,
            input_summary=query[:180],
            output_summary=(
                f"goal={planner_result.get('goal', '')[:80]}; "
                f"tools={', '.join(selected_tools)}; subquestions={len(subquestions)}"
            ),
            latency_ms=duration_ms,
            output=planner_result,
        )
    )

    return {
        "planner_result": planner_result,
        "selected_tools": selected_tools,
        "subquestions": subquestions,
        "plan": plan,
        "current_step": 0,
        "retrieval_queries": retrieval_queries,
        "timeline_queries": timeline_queries,
        "graph_slugs": graph_slugs,
        "agent_trace": trace,
    }


async def supervisor_node(state: AgentState) -> dict[str, Any]:
    """Meta-agent node: understands query, decomposes task, or replans."""
    query = state["query"]
    replanning = state.get("replanning_required", False)
    replanning_count = state.get("replanning_count", 0)
    trace = list(state.get("agent_trace", []))
    plan = state.get("plan", [])

    if plan and not replanning:
        # Returning from sub-agent to supervisor, do not re-plan or overwrite state.
        return {}

    # ── Smart Greeting Detection ──────────────────────────────────
    _GREETING_KEYWORDS = [
        "chào", "hello", "hi", "xin chào", "cảm ơn", "thank", "bye",
        "tạm biệt", "hey", "hola", "good morning", "good evening",
        "chào buổi sáng", "chào buổi tối", "bạn khỏe", "how are you",
        "nice to meet", "rất vui", "giới thiệu", "tên gì", "bạn là ai",
        "what is your name", "who are you",
    ]
    query_lower = query.lower().strip()
    query_clean = query_lower
    for p in ".,!?;:":
        query_clean = query_clean.replace(p, " ")
    words = query_clean.split()
    word_count = len(words)
    
    is_greeting = False
    if word_count <= 15:
        for kw in _GREETING_KEYWORDS:
            if " " in kw:
                if kw in query_lower:
                    is_greeting = True
                    break
            else:
                if kw in words:
                    is_greeting = True
                    break

    if is_greeting and not replanning:
        logger.info("greeting_detected_skipping_pipeline", query=query[:50])
        trace.append({
            "agent": "Supervisor (Greeting Detection)",
            "action": f"Phát hiện câu chào/xã giao: \"{query}\". Bỏ qua pipeline tìm kiếm lịch sử, trả lời trực tiếp.",
            "status": "success",
        })
        return {
            "plan": [],
            "current_step": 0,
            "replanning_required": False,
            "replanning_count": 0,
            "retrieved_chunks": [],
            "timeline_events": [],
            "graph_entities": [],
            "reasoning_steps": [],
            "retrieval_queries": [],
            "timeline_queries": [],
            "graph_slugs": [],
            "agent_trace": trace,
        }

    if replanning:
        # Perform dynamic replanning based on Critic feedback
        feedback = state.get("critic_feedback", "evidence lacks depth")
        logger.info("agentic_replanning_triggered", count=replanning_count, feedback=feedback)

        # Trigger LLM to rewrite queries or extend plan based on critic feedback
        prompt = (
            f"User Query: {query}\n"
            f"Previous Plan: {state.get('plan', [])}\n"
            f"Critic Feedback: {feedback}\n"
            f"Hãy viết lại chiến lược tìm kiếm và các truy vấn con để khắc phục ý kiến phản hồi của Critic.\n"
            f"Trả về kết quả dưới dạng JSON thuần túy có cấu trúc:\n"
            f"{{\n"
            f"  \"retrieval_queries\": [...], # Mảng 1-3 câu truy vấn tìm kiếm văn bản mới tập trung hơn\n"
            f"  \"timeline_queries\": [...],  # Mảng 1-2 từ khóa/năm cụ thể để tra cứu niên biểu mới\n"
            f"  \"graph_slugs\": [...],        # Mảng 1-3 slug thực thể mới cần truy vấn Neo4j\n"
            f"  \"additional_steps\": [\"retrieval_node\", \"graph_node\"] # các node cần chạy lại (ví dụ: ['retrieval_node', 'graph_node'])\n"
            f"}}"
        )

        llm = get_llm_client()
        additional_steps = ["retrieval_node"]
        retrieval_queries = [query]
        timeline_queries = [query]
        graph_slugs = []
        status = "success"
        try:
            resp = await llm.generate(prompt, system="Bạn là Trí tuệ Điều phối Lịch sử (Autonomous History Planner AI).", max_tokens=600)
            if resp.startswith("[Phản hồi từ bộ nhớ tạm"):
                status = "failed"
            parsed = parse_llm_json(resp)
            additional_steps = parsed.get("additional_steps", ["retrieval_node"])
            retrieval_queries = parsed.get("retrieval_queries", [query])
            timeline_queries = parsed.get("timeline_queries", [query])
            graph_slugs = parsed.get("graph_slugs", [])
        except Exception as exc:
            logger.error("agentic_replanning_llm_failed", error=str(exc))
            status = "failed"

        # Append new steps and advance plan
        new_plan = list(state.get("plan", [])) + additional_steps
        trace.append(
            {
                "agent": "Supervisor (Replanning)",
                "action": f"Phân tích phản hồi từ Critic. Tái lập kế hoạch, cấu trúc lại sub-queries:\n"
                          f"- Retrieval: {retrieval_queries}\n"
                          f"- Timeline: {timeline_queries}\n"
                          f"- Graph Slugs: {graph_slugs}" if status == "success" else "Tái lập kế hoạch thất bại do lỗi kết nối LLM.",
                "status": status,
            }
        )

        return {
            "plan": new_plan,
            "replanning_required": False,
            "replanning_count": replanning_count + 1,
            "critic_feedback": None,
            "retrieval_queries": retrieval_queries,
            "timeline_queries": timeline_queries,
            "graph_slugs": graph_slugs,
            "agent_trace": trace,
        }

    # Initial path: build plan based on execution_mode
    if not state.get("planner_result"):
        compatibility_plan = ["retrieval_node"] if _infer_question_type(query) == "factoid" else []
        trace.append({
            "agent": "Supervisor",
            "action": "Chuyển câu hỏi sang Planner Agent để lập kế hoạch và chọn công cụ.",
            "status": "success",
        })
        return {
            "agent_trace": trace,
            "plan": compatibility_plan,
            "current_step": 0,
            "retrieved_chunks": [],
            "timeline_events": [],
            "graph_entities": [],
            "reasoning_steps": [],
            "retrieval_queries": [],
            "timeline_queries": [],
            "graph_slugs": [],
        }

    return {}


async def retrieval_node(state: AgentState) -> dict[str, Any]:
    """Dense & Lexical text search agent."""
    import time
    start_time = time.perf_counter()
    query = state["query"]
    queries = state.get("retrieval_queries") or [query]
    trace = list(state.get("agent_trace", []))
    logger.info("agent_retrieval_node_running", queries=queries)

    status = "success"
    retrieved = []
    try:
        service = QueryService()
        import asyncio
        tasks = [service.hybrid_search(q, top_k=6) for q in queries]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for res in results:
            if isinstance(res, Exception):
                logger.error("hybrid_search_task_failed", error=str(res))
                status = "failed"
            elif res:
                retrieved.extend(res)
        
        # Deduplicate and cap retrieved chunks by length to prevent exceeding LLM TPM rate limits
        from app.core.context import active_provider_var
        from app.core.config import settings
        provider = active_provider_var.get() or settings.LLM_PROVIDER
        char_limit = 3500 if provider == "groq" else 16000
        logger.info("retrieval_capping_configured", provider=provider, char_limit=char_limit)

        seen = set()
        deduped = []
        total_chars = 0
        for chunk in retrieved:
            # Filter low-relevance documents (relevance threshold < 15%)
            # Only apply if cross-encoder score is present and valid, since RRF/lexical scores are on a different scale
            ce_score = chunk.get("cross_encoder_score", 0.0)
            if ce_score > 0.0 and ce_score < 0.15:
                continue
            key = str(chunk.get("chunk_id") or chunk.get("id") or chunk.get("content", "")[:120])
            if key not in seen:
                seen.add(key)
                content = chunk.get("content", "")
                available_chars = char_limit - total_chars
                if available_chars <= 0:
                    break
                if len(content) > available_chars:
                    # If this is the first chunk or we have enough space (>= 200 chars), truncate it
                    if not deduped or available_chars >= 200:
                        chunk_copy = dict(chunk)
                        chunk_copy["content"] = content[:available_chars] + "... [nội dung bị cắt giảm để tránh quá tải]"
                        deduped.append(chunk_copy)
                        total_chars += len(chunk_copy["content"])
                    break
                else:
                    deduped.append(chunk)
                    total_chars += len(content)
        retrieved = _focus_chunks_for_query(query, deduped)
    except Exception as exc:
        logger.error("agent_retrieval_failed", error=str(exc))
        status = "failed"

    duration = int((time.perf_counter() - start_time) * 1000)
    trace.append(
        {
            "agent": "Retrieval Agent",
            "action": f"Tìm kiếm văn bản song song hoàn tất. Thu thập {len(retrieved)} phân đoạn văn bản phù hợp." if status == "success" else "Lỗi tìm kiếm cơ sở dữ liệu phân đoạn văn bản.",
            "action_reason": "Truy xuất phân đoạn văn bản có độ liên quan ngữ nghĩa và từ khóa cao nhất để làm cơ sở chứng cứ lịch sử.",
            "duration_ms": duration,
            "status": status,
        }
    )

    return {
        "retrieved_chunks": retrieved,
        "current_step": state["current_step"] + 1,
        "agent_trace": trace,
    }


async def web_search_node(state: AgentState) -> dict[str, Any]:
    """External web-search fallback when the approved corpus lacks direct evidence."""
    import time
    from app.core.config import settings

    start_time = time.perf_counter()
    query = state["query"]
    trace = list(state.get("agent_trace", []))
    existing_chunks = list(state.get("retrieved_chunks", []))

    status = "skipped"
    web_chunks: list[dict[str, Any]] = []
    if settings.ENABLE_WEB_SEARCH_FALLBACK and settings.SEARXNG_BASE_URL:
        status = "success"
        try:
            web_chunks = await WebSearchService().search(query, max_results=settings.WEB_SEARCH_MAX_RESULTS)
        except Exception as exc:
            logger.warning("agent_web_search_failed", error=str(exc), query=query[:80])
            status = "failed"

    merged = existing_chunks + web_chunks
    trace.append(
        {
            "agent": "Web Search Agent",
            "selected_tool": "web_search",
            "action": (
                f"Tìm kiếm web qua SearXNG để bổ sung nguồn ngoài kho. Thu thập {len(web_chunks)} kết quả."
                if status == "success"
                else "Bỏ qua web search vì chưa cấu hình SearXNG hoặc công cụ lỗi."
            ),
            "action_reason": "Corpus nội bộ chưa có nguồn trực tiếp cho chủ thể câu hỏi; web search được đánh dấu external để verifier và citation trace phân biệt.",
            "duration_ms": int((time.perf_counter() - start_time) * 1000),
            "status": status,
            "output": {
                "web_result_count": len(web_chunks),
                "configured": bool(settings.SEARXNG_BASE_URL),
            },
        }
    )

    return {
        "retrieved_chunks": merged,
        "web_search_performed": True,
        "current_step": state["current_step"] + 1,
        "agent_trace": trace,
    }


async def timeline_node(state: AgentState) -> dict[str, Any]:
    """Temporal and chronology alignment agent."""
    query = state["query"]
    queries = state.get("timeline_queries") or [query]
    trace = list(state.get("agent_trace", []))
    logger.info("agent_timeline_node_running", queries=queries)

    events = []
    try:
        from app.services.timeline.timeline_service import TimelineService  # noqa: PLC0415
        timeline_svc = TimelineService()
        async with get_db_context() as db:
            for q in queries:
                matching, _ = await timeline_svc.get_events(db, search=q, page_size=6)
                for ev in matching:
                    events.append(
                        {
                            "title": ev.title,
                            "year": ev.year,
                            "month": ev.month,
                            "day": ev.day,
                            "description": ev.description,
                        }
                    )
            
            # Deduplicate events by title
            seen = set()
            deduped = []
            for ev in events:
                if ev["title"] not in seen:
                    seen.add(ev["title"])
                    deduped.append(ev)
            events = deduped
    except Exception as exc:
        logger.error("agent_timeline_failed", error=str(exc))

    trace.append(
        {
            "agent": "Timeline Agent",
            "action": f"Tra cứu niên biểu hoàn tất. Tìm thấy {len(events)} sự kiện mốc thời gian phù hợp.",
            "status": "success",
        }
    )

    return {
        "timeline_events": events,
        "current_step": state["current_step"] + 1,
        "agent_trace": trace,
    }


async def graph_node(state: AgentState) -> dict[str, Any]:
    """Entity relationship graph traversal agent using Neo4j with GraphReasoner fallback."""
    from app.core.config import settings
    query = state["query"]
    slugs = state.get("graph_slugs") or []
    trace = list(state.get("agent_trace", []))

    if not settings.ENABLE_GRAPH:
        trace.append(
            {
                "agent": "Graph Agent",
                "action": "Duyệt đồ thị Neo4j/NetworkX bị vô hiệu hóa (ENABLE_GRAPH = False).",
                "status": "success",
            }
        )
        return {
            "graph_entities": [],
            "current_step": state["current_step"] + 1,
            "agent_trace": trace,
        }

    logger.info("agent_graph_node_running", slugs=slugs)

    # Fallback if slugs are completely empty
    if not slugs:
        terms = [t.strip() for t in query.split() if len(t.strip()) > 3]
        slugs = [term.lower().replace(",", "").replace(".", "") for term in terms[:3]]

    entities = []
    neo4j_success = False
    action_msg = ""
    try:
        neo4j_svc = Neo4jService()
        connected = await neo4j_svc.check_connection()
        if connected:
            for slug in slugs:
                try:
                    res = await neo4j_svc.get_neighbors(slug, depth=1)
                    if res and res.get("neighbors"):
                        entities.extend(res["neighbors"])
                except Exception:
                    continue
            
            # Deduplicate neighbors by node_slug
            seen = set()
            deduped = []
            for ent in entities:
                if ent.get("node_slug") not in seen:
                    seen.add(ent.get("node_slug"))
                    deduped.append(ent)
            entities = deduped
            neo4j_success = True
            action_msg = f"Duyệt đồ thị Neo4j hoàn tất. Tìm được {len(entities)} quan hệ thực thể lân cận."
    except Exception as exc:
        logger.warning("neo4j_service_failed_falling_back_to_postgres", error=str(exc))

    if not neo4j_success:
        logger.info("falling_back_to_graph_reasoner_networkx")
        from app.services.graph.graph_reasoner import GraphReasoner
        reasoner = GraphReasoner()
        try:
            async with get_db_context() as db:
                for slug in slugs:
                    try:
                        res = await reasoner.get_neighbors(db, slug, depth=1)
                        if res and res.get("neighbors"):
                            entities.extend(res["neighbors"])
                    except Exception as e:
                        logger.warning("graph_reasoner_fallback_failed_for_slug", slug=slug, error=str(e))
                        continue
                
                # Deduplicate neighbors by node_slug
                seen = set()
                deduped = []
                for ent in entities:
                    if ent.get("node_slug") not in seen:
                        seen.add(ent.get("node_slug"))
                        deduped.append(ent)
                entities = deduped
                action_msg = f"Neo4j offline. Đã kích hoạt cơ chế dự phòng NetworkX. Khôi phục thành công {len(entities)} quan hệ thực thể từ PostgreSQL."
        except Exception as exc:
            logger.error("graph_reasoner_fallback_failed", error=str(exc))
            action_msg = "Không thể duyệt đồ thị (cả Neo4j và dự phòng NetworkX đều gặp lỗi)."

    trace.append(
        {
            "agent": "Graph Agent",
            "action": action_msg,
            "status": "success" if entities else "warning",
        }
    )

    return {
        "graph_entities": entities,
        "current_step": state["current_step"] + 1,
        "agent_trace": trace,
    }



async def evidence_builder_node(state: AgentState) -> dict[str, Any]:
    """Normalize retrieved chunks, timeline events, and graph facts into a stable evidence set."""
    import time

    start = time.perf_counter()
    trace = list(state.get("agent_trace", []))
    evidence: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []

    focused_chunks = _focus_chunks_for_query(state["query"], state.get("retrieved_chunks", []))

    for idx, chunk in enumerate(focused_chunks[:8], 1):
        source_id = f"S{idx}"
        evidence.append(
            {
                "source_id": source_id,
                "kind": "document_chunk",
                "chunk_id": chunk.get("chunk_id", ""),
                "document_id": chunk.get("document_id", ""),
                "document_title": chunk.get("document_title") or "Wikipedia",
                "source_url": chunk.get("source_url") or "",
                "section_title": chunk.get("section_title") or "",
                "content": chunk.get("content") or "",
                "score": float(chunk.get("score", chunk.get("rerank_score", 0)) or 0),
            }
        )
        citations.append(
            {
                "document_id": chunk.get("document_id", ""),
                "document_title": "Wikipedia" if chunk.get("document_title", "Unknown") == "Unknown" else chunk.get("document_title", "Wikipedia"),
                "source_url": chunk.get("source_url", ""),
                "chunk_id": chunk.get("chunk_id", ""),
                "section_title": chunk.get("section_title", ""),
                "excerpt": str(chunk.get("content") or "")[:120] + "...",
                "score": chunk.get("score", chunk.get("rerank_score", 0.9)),
            }
        )

    for idx, ev in enumerate(state.get("timeline_events", [])[:6], 1):
        evidence.append(
            {
                "source_id": f"T{idx}",
                "kind": "timeline_event",
                "title": ev.get("title"),
                "year": ev.get("year"),
                "month": ev.get("month"),
                "day": ev.get("day"),
                "content": ev.get("description") or ev.get("title") or "",
                "score": 0.75,
            }
        )

    for idx, ent in enumerate(state.get("graph_entities", [])[:6], 1):
        evidence.append(
            {
                "source_id": f"G{idx}",
                "kind": "graph_relation",
                "node_name": ent.get("node_name"),
                "edge_type": ent.get("edge_type"),
                "direction": ent.get("direction"),
                "content": f"{ent.get('node_name', '')} ({ent.get('edge_type', 'relation')})",
                "score": 0.70,
            }
        )

    trace.append(
        {
            "agent": "Evidence Builder",
            "action": f"Chuẩn hóa {len(evidence)} bằng chứng từ retrieval/timeline/graph để đưa vào reasoning và verifier.",
            "status": "success",
            "duration_ms": int((time.perf_counter() - start) * 1000),
            "output": {
                "evidence_count": len(evidence),
                "citation_count": len(citations),
            },
        }
    )

    return {
        "evidence": evidence,
        "citations": citations,
        "agent_trace": trace,
    }


async def reasoning_node(state: AgentState) -> dict[str, Any]:
    """Synthesizer agent: compiles raw text, graph, and timeline context into grounded response."""
    query = state["query"]
    trace = list(state.get("agent_trace", []))
    logger.info("agent_reasoning_node_running", query=query[:50])

    # Format synthesized context
    context_blocks = []
    for idx, item in enumerate(state.get("evidence", []), 1):
        if item.get("kind") == "document_chunk":
            context_blocks.append(f" [Nguồn {idx}] VĂN BẢN: {item.get('content', '')} (Nguồn: {item.get('source_url', 'Wiki')})")

    for ev in state.get("timeline_events", []):
        date_str = f"{ev['year']}-{ev.get('month', 1)}-{ev.get('day', 1)}"
        context_blocks.append(f" NIÊN BIỂU [{date_str}]: {ev['title']} - {ev['description']}")

    for ent in state.get("graph_entities", []):
        dir_str = "->" if ent["direction"] == "outgoing" else "<-"
        context_blocks.append(f" ĐỒ THỊ QUAN HỆ: {state['query']} {dir_str} {ent['node_name']} ({ent['edge_type']})")

    context = "\n".join(context_blocks[:20])

    # Adaptive token budget by execution mode (budget-aware agentic)
    from app.agents.complexity_classifier import TOKEN_BUDGET
    mode = state.get("execution_mode", "agentic")
    max_tokens = TOKEN_BUDGET.get(mode, 1500)

    # Run answer synthesis
    answer_text = ""
    citations = []
    status = "success"

    try:
        llm = get_llm_client()

        # Lightweight path for greetings / no-context queries
        if not context_blocks:
            has_retrieval_runs = bool(state.get("retrieval_queries")) or len(state.get("plan", [])) > 0
            if not has_retrieval_runs:
                # Phân biệt câu hỏi "bạn là ai / you are" vs câu chào khác
                query_lower_g = query.lower().strip()
                is_identity_question = any(kw in query_lower_g for kw in [
                    "bạn là ai", "who are you", "what is your name", "tên gì",
                    "bạn tên gì", "mày là ai", "historiai là gì", "giới thiệu bản thân",
                ])
                if is_identity_question:
                    answer_text = (
                        "Mình là **HistoriAI** — trợ lý nghiên cứu Lịch sử Việt Nam giai đoạn 1945–1975, "
                        "được xây dựng trên nền tảng Agentic RAG kết hợp Knowledge Graph.\n\n"
                        "Mình có thể giúp bạn:\n"
                        "- Tra cứu sự kiện, nhân vật, chiến dịch lịch sử từ kho tài liệu gốc\n"
                        "- Xây dựng dòng thời gian và so sánh các giai đoạn lịch sử\n"
                        "- Trích dẫn nguồn minh bạch với xác thực NLI tự động\n\n"
                        "Bạn muốn tìm hiểu sự kiện hay nhân vật lịch sử nào?"
                    )
                else:
                    answer_text = (
                        "Xin chào! Mình là **HistoriAI**, trợ lý nghiên cứu Lịch sử Việt Nam 1945–1975.\n\n"
                        "Bạn muốn tìm hiểu về sự kiện hay nhân vật lịch sử nào hôm nay?"
                    )
            else:
                prompt = (
                    f"Yêu cầu của người dùng: \"{query}\"\n\n"
                    "Hướng dẫn xử lý:\n"
                    "- Nếu đây là câu hỏi thường thức tổng quá (lập trình, toán học, khoa học, ngôn ngữ, thể thao, chào hỏi xã giao, v.v.) và không đòi hỏi nguồn tài liệu nội bộ của hệ thống, hãy dùng kiến thức nền của bạn để trả lời một cách trực tiếp, hữu ích và đầy đủ.\n"
                    "- Chỉ khi đây là một câu hỏi lịch sử Việt Nam cụ thể mà cơ sở dữ liệu hiện tại chưa có tài liệu tương ứng, hãy giải thích lịch sự rằng hệ thống chưa tìm thấy tài liệu liên quan trong kho dữ liệu và gợi ý họ nạp thêm tài liệu lịch sử."
                )
                answer_text = await llm.generate(prompt, system="Bạn là HistoriAI, chuyên gia nghiên cứu lịch sử sẵn lòng hỗ trợ toàn diện các lĩnh vực thường thức khác.", max_tokens=600)
        else:
            world_model_context = ""

            question_type = (state.get("planner_result") or {}).get("query_type") or _infer_question_type(query)
            query_lower = query.lower()
            if _is_date_factoid(query_lower):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Factoid mốc thời gian):\n"
                    "- Trả lời trực tiếp bằng 1-2 câu ngắn.\n"
                    "- Nêu đúng mốc năm/ngày nếu nguồn có thông tin.\n"
                    "- Mỗi câu có thông tin lịch sử cụ thể phải có citation nguồn dạng [S1], [S2].\n"
                    "- Không mở rộng thành bối cảnh, diễn biến, ý nghĩa hoặc niên biểu nếu người dùng chỉ hỏi mốc thời gian."
                )
                max_tokens = min(max_tokens, 220)
            elif question_type in {"causal", "multihop"}:
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Phân tích nhân quả/Đa bước):\n"
                    "- Ở đầu câu trả lời, bắt đầu bằng một blockquote tóm tắt ngắn gọn: `> **Tóm tắt:** [Tóm tắt ngắn gọn 1-2 câu về bối cảnh lớn và hệ quả cốt lõi].`\n"
                    "- Bắt buộc sử dụng các tiêu đề lớn sau để cấu trúc câu trả lời:\n"
                    "  ## Bối cảnh & Nguyên nhân sâu xa\n"
                    "  ## Sự kiện ngòi nổ & Điểm kích hoạt\n"
                    "  ## Diễn biến & Bước ngoặt trọng đại\n"
                    "  ## Kết quả trực tiếp & Ý nghĩa lâu dài\n"
                    "- Trình bày chi tiết mạch lạc, phân tích logic giữa các sự kiện và nhân vật lịch sử dựa trên bằng chứng thu thập được.\n"
                    "- Kết thúc bằng phần takeaways: `### Điểm cần ghi nhớ` chứa 2-3 gạch đầu dòng tóm tắt thông điệp quan trọng nhất."
                )
            elif any(k in query_lower for k in ["so sánh", "khác nhau", "giống nhau", "đối chiếu", "phân biệt", " vs ", "versus"]):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (So sánh/Đối chiếu):\n"
                    "- Ở đầu câu trả lời, bắt đầu bằng một blockquote tóm tắt ngắn gọn: `> **Tóm tắt:** [Tóm tắt ngắn gọn 1-2 câu chứa nhận xét so sánh cốt lõi].`\n"
                    "- Bắt buộc sử dụng bảng Markdown để so sánh giữa các đối tượng theo các tiêu chí rõ ràng (ví dụ: Tiêu chí, Đối tượng A, Đối tượng B).\n"
                    "- Nêu tóm tắt điểm tương đồng và khác biệt chính dưới dạng gạch đầu dòng.\n"
                    "- Nêu rõ mục '## Đánh giá / Ý nghĩa lịch sử'.\n"
                    "- Kết thúc bằng phần takeaways: `### Điểm cần ghi nhớ` chứa 2-3 gạch đầu dòng tóm tắt thông điệp quan trọng nhất."
                )
            elif any(k in query_lower for k in ["tiểu sử", "ai là", "thân thế", "sự nghiệp", "cuộc đời", "đóng góp", "vai trò của", "tướng", "lãnh đạo", "nhân vật"]):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Nhân vật lịch sử):\n"
                    "- Ở đầu câu trả lời, bắt đầu bằng một blockquote tóm tắt ngắn gọn: `> **Tóm tắt:** [Tóm tắt ngắn gọn 1-2 câu về vai trò lớn nhất của nhân vật và thời kỳ hoạt động].`\n"
                    "- Hãy chia thành các mục rõ ràng sau:\n"
                    "  ## Tiểu sử & Thân thế\n"
                    "  ## Vai trò & Đóng góp lịch sử (Liệt kê các mốc hoạt động dạng gạch đầu dòng, sử dụng `- **[Thời gian]:**` nếu có niên biểu)\n"
                    "  ## Đánh giá lịch sử\n"
                    "- Kết thúc bằng phần takeaways: `### Điểm cần ghi nhớ` chứa 2-3 gạch đầu dòng tóm tắt thông điệp quan trọng nhất."
                )
            elif _is_event_list_query(query_lower):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Liệt kê sự kiện đúng trọng tâm):\n"
                    "- Nếu câu hỏi dùng cách nói mở như `có những gì`, `gồm những gì`, `gồm những nội dung gì`, `nội dung chính`, hãy hiểu là người dùng muốn danh sách các điểm/sự kiện/nội dung chính, không phải bài phân tích nguyên nhân.\n"
                    "- Trả lời trực tiếp các sự kiện/mốc chính của đúng chủ thể được hỏi; không mở rộng sang chiến dịch, hiệp định hoặc kế hoạch khác.\n"
                    "- Bắt đầu bằng một câu tóm tắt ngắn dạng blockquote: `> **Tóm tắt:** ...`.\n"
                    "- Sau đó dùng tiêu đề `## Các nội dung chính` nếu người dùng hỏi `nội dung`; còn lại dùng `## Các sự kiện chính`. Liệt kê theo trình tự thời gian khi có mốc.\n"
                    "- Mỗi bullet dùng định dạng: `- **[Thời gian]:** [Sự kiện ngắn gọn, đúng nội dung nguồn] [Sn]`.\n"
                    "- TUYỆT ĐỐI KHÔNG dùng các mục `Bối cảnh & Nguyên nhân`, `Bối cảnh lịch sử`, `Diễn biến chính`, `Kết quả & Ý nghĩa lịch sử`, `Đánh giá lịch sử`, `Điểm cần ghi nhớ` trừ khi người dùng hỏi phân tích."
                )
                max_tokens = min(max_tokens, 650)
            elif any(k in query_lower for k in ["niên biểu", "diễn biến", "tiến trình", "quá trình", "lịch trình", "mốc thời gian", "ngày", "năm", "khi nào"]):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Niên biểu/Diễn biến):\n"
                    "- Ở đầu câu trả lời, bắt đầu bằng một blockquote tóm tắt ngắn gọn: `> **Tóm tắt:** [Tóm tắt ngắn gọn 1-2 câu chứa mốc thời gian cốt lõi và kết quả của tiến trình].`\n"
                    "- Trình diễn biến theo trình tự thời gian dưới dạng danh sách gạch đầu dòng thoáng đãng, mỗi sự kiện cách nhau một dòng trống.\n"
                    "- Sử dụng định dạng: `- **[Ngày/Tháng/Năm hoặc Thời gian]:** [Mô tả ngắn gọn sự kiện diễn ra].`\n"
                    "- Chia câu trả lời thành:\n"
                    "  ## Bối cảnh lịch sử\n"
                    "  ## Diễn biến cột mốc\n"
                    "  ## Kết quả & Ý nghĩa lịch sử\n"
                    "- Kết thúc bằng phần takeaways: `### Điểm cần ghi nhớ` chứa 2-3 gạch đầu dòng tóm tắt thông điệp quan trọng nhất."
                )
            else:
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Sự kiện/Khái niệm):\n"
                    "- Ở đầu câu trả lời, bắt đầu bằng một blockquote tóm tắt ngắn gọn: `> **Tóm tắt:** [Tóm tắt ngắn gọn 1-2 câu chứa bối cảnh lớn và kết quả cốt lõi của sự kiện].`\n"
                    "- Chia câu trả lời thành:\n"
                    "  ## Bối cảnh & Nguyên nhân\n"
                    "  ## Diễn biến chính (Nếu có từ 3 mốc thời gian trở lên, bắt buộc liệt kê dạng: `- **[Thời gian]:** [Sự kiện].` cách nhau một dòng trống)\n"
                    "  ## Kết quả & Ý nghĩa lịch sử\n"
                    "- Kết thúc bằng phần takeaways: `### Điểm cần ghi nhớ` chứa 2-3 gạch đầu dòng tóm tắt thông điệp quan trọng nhất."
                )

            system_prompt = (
                "Bạn là HistoriAI, trợ lý nghiên cứu lịch sử thông minh, chuyên nghiệp và có tư duy trình bày xuất sắc như Claude.\n\n"
                "Nhiệm vụ của bạn là tổng hợp câu trả lời dựa trên dữ liệu nghiên cứu được cung cấp.\n\n"
                "QUY TẮC ĐÚNG TRỌNG TÂM VÀ GROUNDING:\n"
                "0. Câu trả lời phải bám CHÍNH XÁC chủ thể trong câu hỏi. Nếu người dùng hỏi `Chiến dịch Hồ Chí Minh`, không được trả lời bằng nội dung của `Chiến dịch Điện Biên Phủ`, `Kế hoạch Navarre` hoặc sự kiện khác, kể cả khi nguồn đó xuất hiện trong context.\n"
                "0a. Chỉ dùng nguồn có tiêu đề/chủ đề khớp trực tiếp với chủ thể được hỏi. Nếu context không có nguồn khớp, hãy nói chưa có đủ evidence thay vì suy diễn.\n"
                "0b. Không biến mọi câu hỏi thành bài phân tích cố định. Hãy chọn cấu trúc theo intent của câu hỏi: hỏi sự kiện thì liệt kê sự kiện; hỏi năm thì trả lời năm; hỏi nguyên nhân/ý nghĩa mới phân tích.\n\n"
                "QUY TẮC TRÌNH BÀY (UX/UI & Readability):\n"
                "1. BẮT ĐẦU BẰNG TÓM TẮT CÔ ĐỌNG:\n"
                "   - Luôn bắt đầu bằng khối tóm tắt dạng blockquote (`> **Tóm tắt:** ...`).\n"
                "   - Tóm tắt phải cực kỳ ngắn gọn, CHỈ 1-2 CÂU (tối đa 40 từ), cô đọng giá trị cốt lõi nhất.\n"
                "2. BỐ CỤC PHÂN PHẲNG RÕ RÀNG (Hierarchy):\n"
                "   - Phân chia câu trả lời thành các phần rõ ràng sử dụng tiêu đề cấp 2 (##).\n"
                "   - Tránh hiện tượng 'bức tường chữ'. Các đoạn văn không viết dài quá 3 dòng.\n"
                "3. NHẤN NHÁ TRỰC QUAN CỰC KỲ CHỌN LỌC (Selective Formatting):\n"
                "   - Chỉ in đậm (`**từ khóa**`) cho các thực thể hoặc sự kiện quan trọng nhất (tổng cộng tối đa 5-8 cụm từ cho toàn bài). Tránh lạm dụng gây nhiễu thị giác.\n"
                "   - Trình bày diễn biến/niên biểu bắt buộc dùng gạch đầu dòng dạng: `- **[Thời gian]:** [Mô tả].` cách nhau một dòng trống để dễ quét đọc.\n"
                "4. TRÁNH DẪN DÒNG (Conciseness):\n"
                "   - Đi thẳng vào nội dung câu trả lời. Tuyệt đối KHÔNG viết các câu xã giao, dẫn nhập dài dòng (ví dụ: 'Dưới đây là...', 'Để hiểu rõ...').\n"
                "5. TUYỆT ĐỐI KHÔNG SỬ DỤNG EMOJI:\n"
                "   - Không được sử dụng bất kỳ biểu tượng emoji nào (ví dụ: 📅, 📌, 📚, 🗓️, 🎯) trong toàn bộ câu trả lời để giữ văn phong nghiên cứu học thuật nghiêm túc.\n"
                "6. MỤC TÓM TẮT ĐIỂM GHI NHỚ Ở CUỐI:\n"
                "   - Chỉ thêm `### Điểm cần ghi nhớ` khi hướng dẫn cụ thể của intent yêu cầu. Với câu hỏi liệt kê như `có những gì`, `gồm những gì`, `sự kiện chính`, không thêm mục này.\n"
                "7. DẪN NGUỒN TRONG VĂN BẢN (In-text citations):\n"
                "   - Mỗi khi trích dẫn hoặc sử dụng thông tin từ [Nguồn 1], [Nguồn 2], [Nguồn 3], [Nguồn 4], bắt buộc kết thúc câu hoặc ý đó bằng ký hiệu tương ứng dạng [S1], [S2], [S3], [S4].\n"
                "   - Ví dụ: 'Ngày 3/2/1994, Hoa Kỳ chính thức gỡ bỏ cấm vận thương mại đối với Việt Nam [S2].'\n"
                "   - Tuyệt đối không tự bịa đặt các số nguồn lớn hơn số lượng nguồn được cung cấp."
            )

            prompt = (
                f"Câu hỏi nghiên cứu: {query}\n\n"
                f"{world_model_context}"
                f"Dữ liệu bối cảnh nghiên cứu thu thập được:\n{context}\n\n"
                f"{template_instruction}\n\n"
                f"Hãy biên soạn câu trả lời hoàn thiện đáp ứng đúng quy tắc trình bày và hướng dẫn cụ thể trên."
            )
            answer_text = await llm.generate(prompt, system=system_prompt, max_tokens=max_tokens)
        
        if _is_llm_unavailable_sentinel(answer_text):
            answer_text = _extractive_answer_from_evidence(query, state.get("evidence", []))
            status = "fallback"

        citations = state.get("citations", [])
    except Exception as exc:
        logger.error("agent_reasoning_synthesis_failed", error=str(exc))
        answer_text = _extractive_answer_from_evidence(query, state.get("evidence", []))
        status = "fallback" if state.get("evidence") else "failed"

    # ── Post-process: strip stray CJK characters from LLM output ──────
    try:
        from app.services.ingestion.cleaner import ContentCleaner
        _cleaner = ContentCleaner(min_content_length=0)
        answer_text = _cleaner.remove_cjk_characters(answer_text)
    except Exception:
        pass  # Non-critical: never break answer delivery

    trace.append(
        {
            "agent": "Reasoning Agent",
            "action": (
                "Generated final comprehensive response combining chronological sequences and causal graph paths."
                if status == "success"
                else "LLM tạm thời không khả dụng; dùng fallback extractive từ evidence đã truy xuất."
            ),
            "status": status,
        }
    )

    return {
        "draft_answer": answer_text,
        "answer": answer_text,
        "citations": citations,
        "extractive_fallback": status == "fallback",
        "agent_trace": trace,
    }


async def claim_extractor_node(state: AgentState) -> dict[str, Any]:
    """Extract atomic claims from the draft answer for claim-level verification."""
    import time

    start = time.perf_counter()
    trace = list(state.get("agent_trace", []))
    draft_answer = state.get("draft_answer") or state.get("answer") or ""
    claims = ClaimExtractor().extract_claims(draft_answer)

    trace.append(
        {
            "agent": "Claim Extractor",
            "action": f"Tách câu trả lời nháp thành {len(claims)} claim nguyên tử để kiểm chứng.",
            "status": "success",
            "duration_ms": int((time.perf_counter() - start) * 1000),
            "output": {"total_claims": len(claims)},
        }
    )

    return {
        "claims": claims,
        "agent_trace": trace,
    }


async def citation_verifier_node(state: AgentState) -> dict[str, Any]:
    """Verify every generated claim against retrieved source chunks."""
    import asyncio
    import time
    from app.core.config import settings

    start = time.perf_counter()
    trace = list(state.get("agent_trace", []))
    draft_answer = state.get("draft_answer") or state.get("answer") or ""
    chunks = state.get("retrieved_chunks", [])

    status = "success"
    try:
        verification = await asyncio.wait_for(
            CitationVerifier().verify(draft_answer, chunks),
            timeout=settings.CITATION_VERIFICATION_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "agent_citation_verifier_timeout",
            timeout_seconds=settings.CITATION_VERIFICATION_TIMEOUT_SECONDS,
        )
        verification = {
            "verified_answer": draft_answer,
            "claims": [],
            "needs_rewrite": False,
            "timed_out": True,
            "error": f"citation verification exceeded {settings.CITATION_VERIFICATION_TIMEOUT_SECONDS:.1f}s",
        }
        status = "degraded"
    except Exception as exc:
        logger.error("agent_citation_verifier_failed", error=str(exc))
        verification = {
            "verified_answer": draft_answer,
            "claims": [
                {
                    "sentence": "Citation verifier unavailable",
                    "status": "unsupported",
                    "matched_source": None,
                    "score": 0.0,
                }
            ],
            "needs_rewrite": True,
            "error": str(exc),
        }
        status = "failed"

    claims = verification.get("claims", [])
    supported = [c for c in claims if c.get("status") == "supported"]
    partial = [c for c in claims if c.get("status") == "partially_supported"]
    unsupported = [c for c in claims if c.get("status") == "unsupported"]
    total = len(claims)
    claim_support_rate = (len(supported) / total) if total else 1.0
    unsupported_texts = [str(c.get("sentence", "")) for c in unsupported]

    verification_result = {
        "total_claims": total,
        "supported_claims": len(supported),
        "partial_claims": len(partial),
        "unsupported_claims": unsupported_texts,
        "claim_support_rate": round(claim_support_rate, 4),
        "needs_rewrite": bool(verification.get("needs_rewrite")) or bool(unsupported),
        "claims": claims,
    }
    if verification.get("error"):
        verification_result["error"] = verification["error"]
    if verification.get("timed_out"):
        verification_result["timed_out"] = True

    verified_answer = verification.get("verified_answer") or draft_answer

    trace.append(
        {
            "agent": "Citation Verifier",
            "action": (
                (
                    "Verifier vượt timeout nên trả lời bằng bản nháp đã có citation; "
                    "trace đánh dấu degraded để không treo luồng phản hồi."
                )
                if verification.get("timed_out")
                else (
                    f"Kiểm chứng {total} claim: {len(supported)} supported, "
                    f"{len(partial)} partial, {len(unsupported)} unsupported. "
                    f"Support rate={claim_support_rate:.2f}."
                )
            ),
            "status": status,
            "duration_ms": int((time.perf_counter() - start) * 1000),
            "output": verification_result,
        }
    )

    return {
        "draft_answer": verified_answer,
        "claims": claims,
        "verification_result": verification_result,
        "unsupported_claims": unsupported_texts,
        "claim_support_rate": claim_support_rate,
        "agent_trace": trace,
    }


async def critic_node(state: AgentState) -> dict[str, Any]:
    """Critic agent: self-reflection, verifies references, claims logic, triggers replanning."""
    query = state["query"]
    answer = state.get("draft_answer") or state.get("answer") or ""
    retry_count = state.get("retry_count", state.get("replanning_count", 0))
    trace = list(state.get("agent_trace", []))

    logger.info("agent_critic_node_running", query=query[:50])

    verification_result = state.get("verification_result") or {}
    unsupported_claims = state.get("unsupported_claims") or verification_result.get("unsupported_claims") or []
    claim_support_rate = float(state.get("claim_support_rate") or verification_result.get("claim_support_rate") or 0.0)
    evidence = state.get("evidence") or []
    avg_score = sum(float(item.get("score", 0) or 0) for item in evidence) / len(evidence) if evidence else 0.0

    answer_addresses_question = bool(answer.strip()) and "không thể tổng hợp" not in answer.lower()
    temporal_consistency_ok = True
    if unsupported_claims:
        temporal_consistency_ok = not any("năm" in claim.lower() or any(ch.isdigit() for ch in claim) for claim in unsupported_claims)

    critic_pass = (
        bool(evidence)
        and claim_support_rate >= 0.85
        and len(unsupported_claims) == 0
        and answer_addresses_question
        and temporal_consistency_ok
    )

    if verification_result:
        quality_score = _quality_score(
            claim_support_rate=claim_support_rate,
            has_evidence=bool(evidence),
            unsupported_count=len(unsupported_claims),
        )
        if critic_pass:
            critic_result = {
                "pass": True,
                "quality_score": max(quality_score, 0.85),
                "decision": "pass",
                "reason": "Tất cả claim quan trọng đều được nguồn hỗ trợ và câu trả lời qua quality gate.",
                "issues": [],
                "repair_plan": [],
                "unsupported_claims": [],
                "next_action": "final_answer",
                "claim_support_rate": claim_support_rate,
                "average_evidence_score": round(avg_score, 4),
            }
            trace.append(
                _trace_event(
                    agent_name="Critic Agent",
                    node_name="critic_node",
                    action=f"Quality gate passed: support rate={claim_support_rate:.2f}, unsupported=0.",
                    decision="pass",
                    decision_reason=critic_result["reason"],
                    selected_tool="final_answer_gate",
                    input_summary=f"claims={len(state.get('claims') or [])}; evidence={len(evidence)}",
                    output_summary="Câu trả lời đủ điều kiện publish.",
                    output=critic_result,
                )
            )
            return {
                "critic_result": critic_result,
                "replanning_required": False,
                "critic_feedback": None,
                "agent_trace": trace,
            }

        reason_parts = []
        if not evidence:
            reason_parts.append("không có bằng chứng")
        if claim_support_rate < 0.85:
            reason_parts.append(f"support rate thấp ({claim_support_rate:.2f})")
        if unsupported_claims:
            reason_parts.append(f"{len(unsupported_claims)} claim unsupported")
        if not answer_addresses_question:
            reason_parts.append("câu trả lời chưa đúng trọng tâm hoặc bị lỗi")
        if not temporal_consistency_ok:
            reason_parts.append("có rủi ro sai mốc thời gian")

        # Determine max retries based on mode
        mode = state.get("execution_mode", "agentic")
        max_retries = 2 if mode == "deep_research" else 1
        
        if retry_count < max_retries:
            next_action = "retrieve_more"
        else:
            next_action = "safe_fallback"
        issues = []
        if not evidence:
            issues.append(
                {
                    "type": "missing_evidence",
                    "claim": None,
                    "reason": "Không có evidence đủ dùng để kiểm chứng câu trả lời.",
                }
            )
        for claim in unsupported_claims:
            issues.append(
                {
                    "type": "missing_evidence",
                    "claim": claim,
                    "reason": "Claim chưa có nguồn trực tiếp hỗ trợ từ retrieved chunks.",
                }
            )
        if claim_support_rate < 0.85 and not unsupported_claims:
            issues.append(
                {
                    "type": "low_support_rate",
                    "claim": None,
                    "reason": f"Claim support rate chỉ đạt {claim_support_rate:.2f}, dưới ngưỡng 0.85.",
                }
            )
        if not temporal_consistency_ok:
            issues.append(
                {
                    "type": "weak_timeline",
                    "claim": None,
                    "reason": "Có claim chứa mốc thời gian chưa được nguồn hỗ trợ chắc chắn.",
                }
            )
        repair_plan = []
        if next_action == "retrieve_more":
            repair_plan.append(
                {
                    "action": "retrieve_more",
                    "tool": "hybrid_search",
                    "query": (
                        f"Tìm nguồn kiểm chứng cho claim lịch sử: {unsupported_claims[0]}"
                        if unsupported_claims
                        else f"Bổ sung bằng chứng lịch sử cho câu hỏi: {query}"
                    ),
                    "reason": "Cần evidence trực tiếp hơn để nâng support rate.",
                }
            )
            if not temporal_consistency_ok or any(issue["type"] == "weak_timeline" for issue in issues):
                repair_plan.append(
                    {
                        "action": "retrieve_timeline",
                        "tool": "timeline_search",
                        "query": query,
                        "reason": "Cần kiểm tra lại mốc thời gian và trình tự sự kiện.",
                    }
                )
            repair_plan.append(
                {
                    "action": "rewrite_answer",
                    "tool": "critic",
                    "instruction": "Loại bỏ hoặc làm mềm các claim chưa đủ căn cứ sau khi retrieve bổ sung.",
                }
            )
        else:
            repair_plan.append(
                {
                    "action": "safe_fallback",
                    "tool": "final_answer_gate",
                    "instruction": "Không publish draft answer; trả lời rằng hệ thống chưa có đủ căn cứ.",
                }
            )
        critic_result = {
            "pass": False,
            "quality_score": quality_score,
            "decision": "replan" if next_action == "retrieve_more" else "safe_fallback",
            "reason": "; ".join(reason_parts) or "Không đạt quality gate.",
            "issues": issues,
            "repair_plan": repair_plan,
            "unsupported_claims": unsupported_claims,
            "next_action": next_action,
            "claim_support_rate": claim_support_rate,
            "average_evidence_score": round(avg_score, 4),
        }
        trace.append(
            _trace_event(
                agent_name="Critic Agent",
                node_name="critic_node",
                action=f"Quality gate failed: {critic_result['reason']}. Next action={next_action}.",
                status="failed" if next_action == "retrieve_more" else "warning",
                decision=critic_result["decision"],
                decision_reason=critic_result["reason"],
                selected_tool=repair_plan[0].get("tool") if repair_plan else None,
                input_summary=f"support_rate={claim_support_rate:.2f}; unsupported={len(unsupported_claims)}",
                output_summary=f"issues={len(issues)}; repair_steps={len(repair_plan)}",
                output=critic_result,
            )
        )
        return {
            "critic_result": critic_result,
            "replanning_required": False,
            "critic_feedback": critic_result["reason"],
            "agent_trace": trace,
        }


async def query_rewrite_node(state: AgentState) -> dict[str, Any]:
    """Rewrite retrieval queries from unsupported claims and route back to retrieval."""
    import time

    start = time.perf_counter()
    query = state["query"]
    trace = list(state.get("agent_trace", []))
    retry_count = state.get("retry_count", 0) + 1
    unsupported_claims = state.get("unsupported_claims") or []

    rewritten_queries = []
    for claim in unsupported_claims[:3]:
        clean = str(claim).replace("[S1]", "").replace("[S2]", "").strip()
        if clean:
            rewritten_queries.append(f"Tìm nguồn kiểm chứng cho claim lịch sử: {clean}")

    if not rewritten_queries:
        rewritten_queries = [f"Bổ sung bằng chứng lịch sử cho câu hỏi: {query}"]

    trace.append(
        {
            "agent": "Query Rewrite Agent",
            "action": f"Retry lần {retry_count}: viết lại {len(rewritten_queries)} truy vấn để bổ sung bằng chứng thiếu.",
            "status": "success",
            "duration_ms": int((time.perf_counter() - start) * 1000),
            "output": {"rewritten_queries": rewritten_queries, "retry_count": retry_count},
        }
    )

    return {
        "retry_count": retry_count,
        "replanning_count": retry_count,
        "replanning_required": False,
        "critic_feedback": None,
        "plan": ["retrieval_node"],
        "current_step": 0,
        "retrieval_queries": rewritten_queries,
        "timeline_queries": [],
        "graph_slugs": state.get("graph_slugs", []),
        "evidence": [],
        "citations": [],
        "world_model_analysis": None,
        "draft_answer": None,
        "verification_result": None,
        "unsupported_claims": [],
        "claim_support_rate": 0.0,
        "critic_result": None,
        "final_quality_gate": None,
        "agent_trace": trace,
    }


async def final_answer_node(state: AgentState) -> dict[str, Any]:
    """Final quality gate: publish only verified/safe answer text."""
    import time

    start = time.perf_counter()
    trace = list(state.get("agent_trace", []))
    draft_answer = state.get("draft_answer") or state.get("answer") or ""
    critic_result = state.get("critic_result") or {}
    verification_result = state.get("verification_result") or {}
    unsupported_claims = state.get("unsupported_claims") or []
    extractive_fallback = bool(state.get("extractive_fallback"))
    has_grounded_fallback = extractive_fallback and bool(draft_answer.strip()) and bool(
        state.get("citations") or state.get("evidence")
    )
    claim_support_rate = float(state.get("claim_support_rate") or verification_result.get("claim_support_rate") or 0.0)
    has_grounded_verified_answer = (
        bool(draft_answer.strip())
        and bool(verification_result)
        and bool(state.get("citations") or state.get("evidence"))
        and claim_support_rate >= 0.75
    )

    passed = bool(critic_result.get("pass")) and not unsupported_claims
    if passed:
        answer = draft_answer
        reason = "Câu trả lời đã qua critic và claim-level verification."
    elif has_grounded_fallback:
        answer = draft_answer
        reason = (
            "LLM/verifier không đạt quality gate đầy đủ, nhưng câu trả lời là fallback extractive "
            "được rút trực tiếp từ evidence có citation nên vẫn publish thay vì trả lỗi chung."
        )
    elif has_grounded_verified_answer:
        answer = draft_answer
        reason = (
            "Verifier còn một số claim chưa match hoàn toàn, nhưng đã có bản trả lời được rút gọn/kiểm chứng "
            f"với support rate={claim_support_rate:.2f}; publish bản đã verifier thay vì fallback chung."
        )
    elif unsupported_claims:
        total_claims = int(verification_result.get("total_claims") or len(state.get("claims") or []))
        supported_claims = int(verification_result.get("supported_claims") or 0)
        unsupported_count = len(unsupported_claims)
        answer = (
            "Mình chưa tìm thấy đủ bằng chứng đã kiểm chứng để trả lời chắc chắn câu hỏi này. "
            f"Trace cho thấy verifier chỉ xác nhận được {supported_claims}/{total_claims or supported_claims + unsupported_count} claim, "
            f"còn {unsupported_count} claim chưa được nguồn truy xuất hỗ trợ. "
            "Bạn có thể thử hỏi hẹp hơn theo một mốc, nhân vật hoặc nạp thêm tư liệu liên quan đến chủ đề này."
        )
        reason = "Safe fallback vì còn claim chưa được nguồn hỗ trợ."
    elif draft_answer and verification_result:
        answer = draft_answer
        reason = "Câu trả lời đã được rút gọn theo verifier; vẫn còn hạn chế bằng chứng nên trả lời thận trọng."
    else:
        answer = (
            "Mình chưa tìm thấy đủ bằng chứng đã kiểm chứng để trả lời chắc chắn câu hỏi này. "
            "Bạn có thể thử hỏi hẹp hơn theo nhân vật, sự kiện, địa danh hoặc mốc năm cụ thể."
        )
        reason = "Safe fallback vì không đủ bằng chứng kiểm chứng."

    final_quality_gate = {
        "pass": passed or has_grounded_fallback or has_grounded_verified_answer,
        "reason": reason,
        "extractive_fallback": extractive_fallback,
        "partial_verification_publish": has_grounded_verified_answer and not passed,
        "claim_support_rate": claim_support_rate,
        "unsupported_claims": unsupported_claims,
        "verification": verification_result,
    }

    trace.append(
        {
            "agent": "Final Answer Gate",
            "action": f"Hoàn tất quality gate cuối. Pass={passed}.",
            "status": "success" if answer else "failed",
            "duration_ms": int((time.perf_counter() - start) * 1000),
            "output": final_quality_gate,
        }
    )

    return {
        "answer": answer,
        "final_quality_gate": final_quality_gate,
        "agent_trace": trace,
    }


async def memory_consolidation_node(state: AgentState) -> dict[str, Any]:
    """Memory Consolidation agent: extracts discoveries, contradictions, updates long-term memory."""
    query = state["query"]
    answer = state.get("answer", "")
    trace = list(state.get("agent_trace", []))

    logger.info("agent_memory_consolidation_running", query=query[:50])

    prompt = (
        f"Đọc câu trả lời nghiên cứu lịch sử sau:\n{answer}\n\n"
        f"Hãy trích xuất những mối quan hệ thực thể lịch sử mới phát hiện, hoặc mâu thuẫn tri thức mới.\n"
        f"Trả về JSON dạng:\n"
        f"{{\n"
        f"  \"drafts\": [\n"
        f"    {{\n"
        f"      \"change_type\": \"add_node\" hoặc \"add_edge\" hoặc \"contradiction\",\n"
        f"      \"draft_data\": {{\n"
        f"         # nếu node: node_type, name, slug, description\n"
        f"         # nếu edge: source_slug, target_slug, edge_type, description, weight\n"
        f"         # nếu contradiction: entity_slug, field, old_value, new_value, description\n"
        f"      }}\n"
        f"    }}\n"
        f"  ]\n"
        f"}}"
    )

    llm = get_llm_client()
    drafts = []
    status = "success"
    try:
        resp = await llm.generate(prompt, system="You are a knowledge extraction agent.", max_tokens=1000)
        if resp.startswith("[Phản hồi từ bộ nhớ tạm"):
            status = "failed"
        parsed = parse_llm_json(resp)
        drafts = parsed.get("drafts", [])
    except Exception as exc:
        logger.error("agent_memory_consolidation_extraction_failed", error=str(exc))
        status = "failed"

    # Persist draft proposals into PostgreSQL knowledge_drafts table
    saved_count = 0
    if drafts and status == "success":
        try:
            async with get_db_context() as db:
                for d in drafts:
                    draft_obj = KnowledgeDraft(
                        change_type=d.get("change_type", "add_node"),
                        status="pending",
                        draft_data=d.get("draft_data", {}),
                        source_info={"query": query, "session_id": state.get("session_id")},
                    )
                    db.add(draft_obj)
                saved_count = len(drafts)
        except Exception as exc:
            logger.error("agent_memory_consolidation_saving_failed", error=str(exc))

    trace.append(
        {
            "agent": "Memory Consolidation Agent",
            "action": f"Phân tích hoàn tất. Trích xuất {saved_count} đề xuất tri thức lịch sử đưa vào hàng chờ kiểm duyệt (HITL)." if status == "success" else "Lỗi kết nối LLM khi phân tích đề xuất tri thức lịch sử.",
            "status": status,
        }
    )

    return {
        "draft_knowledge": drafts,
        "agent_trace": trace,
    }


# ------------------------------------------------------------------
# Conditional Routing Logic
# ------------------------------------------------------------------


def route_supervisor(state: AgentState) -> str:
    """Decides what the next node is based on plan step and execution_mode."""
    plan = state.get("plan", [])
    current_step = state.get("current_step", 0)
    mode = state.get("execution_mode", "agentic")

    if not state.get("planner_result"):
        return "planner_node"

    if _should_run_web_search_fallback(state):
        return "web_search_node"

    if current_step < len(plan):
        return plan[current_step]

    if not state.get("evidence") and (
        state.get("retrieved_chunks") or state.get("timeline_events") or state.get("graph_entities")
    ):
        return "evidence_builder_node"

    # Plan exhausted — decide next phase by mode
    return "reasoning_node"


def route_after_reasoning(state: AgentState) -> str:
    """After reasoning, always extract and verify claims before critic/final gate."""
    return "claim_extractor_node"


def route_critic(state: AgentState) -> str:
    """Routes based on strict critic result and retry budget."""
    critic_result = state.get("critic_result") or {}
    if critic_result.get("next_action") == "retrieve_more":
        return "query_rewrite_node"
    return "final_answer_node"


async def route_supervisor_async(state: AgentState) -> str:
    """Avoid LangGraph dispatching the synchronous router to a thread executor."""
    return route_supervisor(state)


async def route_after_reasoning_async(state: AgentState) -> str:
    return route_after_reasoning(state)


async def route_critic_async(state: AgentState) -> str:
    return route_critic(state)


# ------------------------------------------------------------------
# LangGraph Workflow Construction
# ------------------------------------------------------------------
# Three execution paths via execution_mode:
#
#  fast    → supervisor → retrieval → reasoning → memory_consolidation → END
#  graph   → supervisor → retrieval → graph → timeline → reasoning → memory → END
#  agentic → supervisor → retrieval → graph → timeline → world_model → reasoning → critic → memory → END
# ------------------------------------------------------------------

workflow = StateGraph(AgentState)

# Register Nodes
workflow.add_node("supervisor_node", supervisor_node)
workflow.add_node("planner_node", planner_node)
workflow.add_node("retrieval_node", retrieval_node)
workflow.add_node("web_search_node", web_search_node)
workflow.add_node("timeline_node", timeline_node)
workflow.add_node("graph_node", graph_node)
workflow.add_node("evidence_builder_node", evidence_builder_node)
workflow.add_node("reasoning_node", reasoning_node)
workflow.add_node("claim_extractor_node", claim_extractor_node)
workflow.add_node("citation_verifier_node", citation_verifier_node)
workflow.add_node("critic_node", critic_node)
workflow.add_node("query_rewrite_node", query_rewrite_node)
workflow.add_node("final_answer_node", final_answer_node)
workflow.add_node("memory_consolidation_node", memory_consolidation_node)

# Entry point
workflow.set_entry_point("supervisor_node")

# Supervisor: conditional routing by plan step + mode
workflow.add_conditional_edges(
    "supervisor_node",
    route_supervisor_async,
    {
        "planner_node": "planner_node",
        "retrieval_node": "retrieval_node",
        "web_search_node": "web_search_node",
        "timeline_node": "timeline_node",
        "graph_node": "graph_node",
        "evidence_builder_node": "evidence_builder_node",
        "reasoning_node": "reasoning_node",      # fast + graph shortcut
    },
)

# Search nodes loop back to supervisor
workflow.add_edge("planner_node", "supervisor_node")
workflow.add_edge("retrieval_node", "supervisor_node")
workflow.add_edge("web_search_node", "supervisor_node")
workflow.add_edge("timeline_node", "supervisor_node")
workflow.add_edge("graph_node", "supervisor_node")
workflow.add_edge("evidence_builder_node", "supervisor_node")

# Reasoning: route to critic (agentic) OR memory_consolidation (fast/graph)
workflow.add_conditional_edges(
    "reasoning_node",
    route_after_reasoning_async,
    {
        "claim_extractor_node": "claim_extractor_node",
    },
)

workflow.add_edge("claim_extractor_node", "citation_verifier_node")
workflow.add_edge("citation_verifier_node", "critic_node")

# Critic: replanning (agentic) OR memory consolidation
workflow.add_conditional_edges(
    "critic_node",
    route_critic_async,
    {
        "query_rewrite_node": "query_rewrite_node",
        "final_answer_node": "final_answer_node",
    },
)

workflow.add_edge("query_rewrite_node", "supervisor_node")
# final_answer_node ends the graph; memory consolidation runs as a background task
# in the orchestrator (non-blocking) to avoid adding 4-6s to user-facing latency.
workflow.add_edge("final_answer_node", END)

# Memory consolidation is registered as a node so orchestrator can invoke it separately
# as a fire-and-forget background task after streaming the answer.

# Compile with checkpointing to prevent unbounded memory growth from accumulated state.
# Without a checkpointer, LangGraph accumulates checkpoints indefinitely across invocations.
checkpointer = MemorySaver()
agent_graph = workflow.compile(checkpointer=checkpointer)
