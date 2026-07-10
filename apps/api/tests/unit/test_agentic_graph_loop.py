"""Unit tests for the explicit agentic loop in agent_graph."""

from __future__ import annotations

from typing import Any

import pytest


def _base_state(**overrides: Any) -> dict[str, Any]:
    state: dict[str, Any] = {
        "query": "Ai chỉ huy Chiến dịch Điện Biên Phủ và kết thúc năm nào?",
        "session_id": "session-1",
        "filters": None,
        "execution_mode": "agentic",
        "plan": [],
        "current_step": 0,
        "retrieved_chunks": [],
        "timeline_events": [],
        "graph_entities": [],
        "reasoning_steps": [],
        "critic_feedback": None,
        "replanning_required": False,
        "replanning_count": 0,
        "answer": None,
        "citations": [],
        "draft_answer": None,
        "claims": [],
        "verification_result": None,
        "unsupported_claims": [],
        "claim_support_rate": 0.0,
        "critic_result": None,
        "retry_count": 0,
        "final_quality_gate": None,
        "extractive_fallback": False,
        "planner_result": None,
        "selected_tools": [],
        "subquestions": [],
        "evidence": [],
        "draft_knowledge": [],
        "agent_trace": [],
        "retrieval_queries": [],
        "timeline_queries": [],
        "graph_slugs": [],
        "web_search_performed": False,
        "world_model_analysis": None,
    }
    state.update(overrides)
    return state


def test_tool_registry_maps_selected_tools_to_nodes() -> None:
    from app.services.agent.tool_registry import TOOL_REGISTRY, selected_tool_nodes

    nodes = selected_tool_nodes(["hybrid_search", "entity_graph", "timeline_search", "citation_verifier"])

    assert nodes == ["retrieval_node", "graph_node", "timeline_node"]
    for tool_name in ["hybrid_search", "timeline_search", "citation_verifier"]:
        tool = TOOL_REGISTRY[tool_name]
        assert tool["name"] == tool_name
        assert tool["input_schema"]
        assert tool["output_schema"]
        assert tool["risk_level"] in {"safe", "review_required", "dangerous"}
        assert tool["failure_mode"]


def test_tool_registry_preserves_web_search_node() -> None:
    from app.services.agent.tool_registry import selected_tool_nodes

    nodes = selected_tool_nodes(["hybrid_search", "web_search", "entity_graph"])

    assert nodes == ["retrieval_node", "web_search_node", "graph_node"]


@pytest.mark.asyncio
async def test_web_search_node_adds_external_chunks_when_enabled(monkeypatch) -> None:
    from app.agents import agent_graph
    from app.core.config import settings

    class FakeWebSearchService:
        async def search(self, query: str, *, max_results: int | None = None):
            assert "chiến tranh thế giới" in query.lower()
            return [
                {
                    "chunk_id": "web::ww1",
                    "document_id": "web::example",
                    "document_title": "World War I",
                    "source_url": "https://example.org/ww1",
                    "section_title": "External web search",
                    "content": "World War I lasted from 1914 to 1918.",
                    "score": 0.72,
                    "source_type": "external_web",
                }
            ]

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")
    monkeypatch.setattr(agent_graph, "WebSearchService", FakeWebSearchService)

    result = await agent_graph.web_search_node(
        _base_state(
            query="so sánh chiến tranh thế giới thứ nhất và thứ hai",
            retrieved_chunks=[
                {
                    "chunk_id": "tet-1",
                    "document_title": "Tết Mậu Thân 1968",
                    "content": "Tết Mậu Thân có nhắc thoáng qua Hưu chiến đêm Giáng sinh.",
                }
            ],
        )
    )

    assert result["web_search_performed"] is True
    assert result["current_step"] == 1
    assert any(chunk.get("source_type") == "external_web" for chunk in result["retrieved_chunks"])
    assert result["agent_trace"][-1]["selected_tool"] == "web_search"


@pytest.mark.asyncio
async def test_web_search_node_advances_step_even_without_results(monkeypatch) -> None:
    from app.agents import agent_graph
    from app.core.config import settings

    class EmptyWebSearchService:
        async def search(self, query: str, *, max_results: int | None = None):
            return []

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")
    monkeypatch.setattr(agent_graph, "WebSearchService", EmptyWebSearchService)

    result = await agent_graph.web_search_node(
        _base_state(
            query="so sánh chiến tranh thế giới thứ nhất và thứ hai",
            current_step=1,
            plan=["retrieval_node", "web_search_node", "graph_node"],
            retrieved_chunks=[{"chunk_id": "internal-1", "content": "internal"}],
        )
    )

    assert result["web_search_performed"] is True
    assert result["current_step"] == 2
    assert len(result["retrieved_chunks"]) == 1


def test_route_supervisor_uses_web_fallback_for_external_history(monkeypatch) -> None:
    from app.agents.agent_graph import route_supervisor
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")

    route = route_supervisor(
        _base_state(
            query="so sánh chiến tranh thế giới thứ nhất và thứ hai",
            planner_result={"query_type": "comparison"},
            plan=["retrieval_node", "graph_node", "timeline_node"],
            current_step=1,
            retrieved_chunks=[
                {
                    "document_title": "Tết Mậu Thân 1968",
                    "content": "Hưu chiến đêm Giáng sinh trong Chiến tranh thế giới thứ nhất được nhắc như ví dụ.",
                }
            ],
            web_search_performed=False,
        )
    )

    assert route == "web_search_node"


def test_route_supervisor_runs_internal_retrieval_before_web_fallback(monkeypatch) -> None:
    from app.agents.agent_graph import route_supervisor
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")

    route = route_supervisor(
        _base_state(
            query="so sánh Magna Carta và Tuyên ngôn Nhân quyền 1789",
            planner_result={"query_type": "comparison"},
            plan=["retrieval_node", "graph_node", "timeline_node"],
            current_step=0,
            retrieved_chunks=[],
            web_search_performed=False,
        )
    )

    assert route == "retrieval_node"


def test_route_supervisor_uses_web_when_internal_retrieval_is_empty(monkeypatch) -> None:
    from app.agents.agent_graph import route_supervisor
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")

    route = route_supervisor(
        _base_state(
            query="so sánh Magna Carta và Tuyên ngôn Nhân quyền 1789",
            planner_result={"query_type": "comparison"},
            plan=["retrieval_node", "graph_node", "timeline_node"],
            current_step=1,
            retrieved_chunks=[],
            web_search_performed=False,
        )
    )

    assert route == "web_search_node"


def test_route_supervisor_uses_web_for_generic_off_topic_evidence(monkeypatch) -> None:
    from app.agents.agent_graph import route_supervisor
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")

    route = route_supervisor(
        _base_state(
            query="so sánh Magna Carta và Tuyên ngôn Nhân quyền 1789",
            planner_result={"query_type": "comparison"},
            plan=["retrieval_node", "graph_node", "timeline_node"],
            current_step=1,
            retrieved_chunks=[
                {
                    "document_title": "Tết Mậu Thân 1968",
                    "section_title": "Bối cảnh",
                    "content": "Nguồn này nói về cuộc tổng tiến công năm 1968 tại miền Nam Việt Nam.",
                    "score": 0.92,
                }
            ],
            web_search_performed=False,
        )
    )

    assert route == "web_search_node"


def test_route_supervisor_uses_web_when_comparison_covers_only_one_subject(monkeypatch) -> None:
    from app.agents.agent_graph import route_supervisor
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")

    route = route_supervisor(
        _base_state(
            query="so sánh Hiệp định Genève 1954 và Hiệp định Paris 1973",
            planner_result={"query_type": "comparison"},
            plan=["retrieval_node", "graph_node", "timeline_node"],
            current_step=1,
            retrieved_chunks=[
                {
                    "document_title": "Hiệp định Genève 1954",
                    "section_title": "Nội dung chính",
                    "content": "Hiệp định Genève năm 1954 quy định đình chỉ chiến sự ở Đông Dương.",
                    "score": 0.88,
                }
            ],
            web_search_performed=False,
        )
    )

    assert route == "web_search_node"


def test_route_supervisor_does_not_use_web_for_direct_internal_evidence(monkeypatch) -> None:
    from app.agents.agent_graph import route_supervisor
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")

    route = route_supervisor(
        _base_state(
            query="Chiến dịch Hồ Chí Minh có những sự kiện chính nào?",
            planner_result={"query_type": "timeline"},
            plan=["retrieval_node", "timeline_node"],
            current_step=1,
            retrieved_chunks=[
                {
                    "document_title": "Chiến dịch Hồ Chí Minh",
                    "section_title": "Diễn biến",
                    "content": "Chiến dịch Hồ Chí Minh diễn ra cuối tháng 4 năm 1975 và kết thúc bằng sự kiện 30 tháng 4.",
                    "score": 0.84,
                }
            ],
            web_search_performed=False,
        )
    )

    assert route == "timeline_node"


def test_route_supervisor_ignores_incidental_world_war_mentions(monkeypatch) -> None:
    from app.agents.agent_graph import route_supervisor
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")

    route = route_supervisor(
        _base_state(
            query="tui muốn so sánh chiến tranh thế giới thứ nhất và chiến tranh thế giới thứ hai",
            planner_result={"query_type": "comparison"},
            plan=["retrieval_node", "graph_node", "timeline_node"],
            current_step=1,
            retrieved_chunks=[
                {
                    "document_title": "Sự kiện Tết Mậu Thân 1968",
                    "section_title": "Bối cảnh",
                    "content": (
                        "Nguồn này chỉ nhắc Chiến tranh thế giới thứ nhất và "
                        "Chiến tranh thế giới thứ hai như ngữ cảnh phụ."
                    ),
                    "score": 0.82,
                }
            ],
            web_search_performed=False,
        )
    )

    assert route == "web_search_node"


def test_route_supervisor_forces_web_for_world_history_even_with_internal_hits(monkeypatch) -> None:
    from app.agents.agent_graph import route_supervisor
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")

    for query in [
        "so sánh chiến tranh thế giới 1 và 2",
        "so sánh war1 và war2",
        "so sánh world war i và world war ii",
    ]:
        route = route_supervisor(
            _base_state(
                query=query,
                planner_result={"query_type": "comparison"},
                plan=["retrieval_node", "graph_node", "timeline_node"],
                current_step=1,
                retrieved_chunks=[
                    {
                        "document_title": "Hiệp định Genève 1954",
                        "section_title": "Bối cảnh quốc tế",
                        "content": "Nguồn nội bộ không phải tài liệu trực tiếp về hai cuộc chiến tranh thế giới.",
                        "score": 0.91,
                    }
                ],
                web_search_performed=False,
            )
        )

        assert route == "web_search_node"


def test_route_supervisor_does_not_repeat_web_when_external_chunks_exist(monkeypatch) -> None:
    from app.agents.agent_graph import route_supervisor
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", True)
    monkeypatch.setattr(settings, "SEARXNG_BASE_URL", "http://searxng.local")

    route = route_supervisor(
        _base_state(
            query="so sánh chiến tranh thế giới thứ nhất và thứ hai",
            planner_result={"query_type": "comparison"},
            plan=["retrieval_node", "graph_node", "timeline_node"],
            current_step=1,
            retrieved_chunks=[
                {
                    "document_title": "World War I",
                    "content": "External source about World War I.",
                    "source_type": "external_web",
                }
            ],
            web_search_performed=True,
        )
    )

    assert route == "graph_node"


@pytest.mark.asyncio
async def test_planner_node_outputs_tool_plan() -> None:
    from app.agents.agent_graph import planner_node

    result = await planner_node(_base_state(query="So sánh Hiệp định Genève và Paris"))

    planner_result = result["planner_result"]
    assert planner_result["question_type"] == "comparison"
    assert planner_result["goal"].startswith("Trả lời")
    assert planner_result["query_type"] == "comparison"
    assert planner_result["complexity"] == "agentic"
    assert planner_result["tool_plan"]
    assert planner_result["tool_plan"][0]["tool"] == "hybrid_search"
    assert planner_result["success_criteria"]
    assert planner_result["fallback_strategy"]


@pytest.mark.asyncio
async def test_planner_node_includes_web_search_for_world_history(monkeypatch) -> None:
    from app.agents import agent_graph
    from app.agents.agent_graph import planner_node

    async def no_llm_plan(query: str, mode: str):
        return None

    monkeypatch.setattr(agent_graph, "_llm_planner_from_query", no_llm_plan)

    result = await planner_node(_base_state(query="so sánh chiến tranh thế giới thứ nhất và thứ hai"))

    assert "web_search" in result["selected_tools"]
    assert result["plan"][0:2] == ["retrieval_node", "web_search_node"]
    assert "hybrid_search" in result["selected_tools"]
    assert result["subquestions"]
    planner_trace = result["agent_trace"][-1]
    assert planner_trace["agent_name"] == "Planner Agent"
    assert planner_trace["node_name"] == "planner_node"
    assert planner_trace["decision"] == "plan_created"
    assert planner_trace["decision_reason"]
    assert planner_trace["selected_tool"] == "hybrid_search"
    assert planner_trace["input_summary"]
    assert planner_trace["output_summary"]
    assert isinstance(planner_trace["latency_ms"], int)


@pytest.mark.asyncio
async def test_planner_keeps_single_date_question_as_factoid() -> None:
    from app.agents.agent_graph import planner_node

    result = await planner_node(
        _base_state(query="Chiến thắng Điện Biên Phủ năm nào?", execution_mode="fast")
    )

    planner_result = result["planner_result"]
    assert planner_result["question_type"] == "factoid"
    assert planner_result["output_format"] == "short_answer"
    assert "timeline_search" not in result["selected_tools"]


@pytest.mark.asyncio
async def test_planner_treats_open_ended_campaign_listing_as_timeline() -> None:
    from app.agents.agent_graph import planner_node

    result = await planner_node(
        _base_state(query="chiến dịch hồ chí minh có những gì", execution_mode="graph")
    )

    planner_result = result["planner_result"]
    assert planner_result["question_type"] == "timeline"
    assert planner_result["output_format"] == "chronological"
    assert "timeline_search" in result["selected_tools"]


@pytest.mark.asyncio
async def test_planner_treats_campaign_content_listing_typo_as_timeline() -> None:
    from app.agents.agent_graph import planner_node

    result = await planner_node(
        _base_state(query="chiến dịch hồ chí minh gồm những nội dung gif", execution_mode="graph")
    )

    planner_result = result["planner_result"]
    assert planner_result["question_type"] == "timeline"
    assert planner_result["output_format"] == "chronological"
    assert "timeline_search" in result["selected_tools"]


@pytest.mark.asyncio
async def test_evidence_builder_normalizes_sources() -> None:
    from app.agents.agent_graph import evidence_builder_node

    result = await evidence_builder_node(
        _base_state(
            retrieved_chunks=[
                {
                    "chunk_id": "c1",
                    "document_id": "d1",
                    "document_title": "Điện Biên Phủ",
                    "source_url": "https://example.test/dbp",
                    "section_title": "Kết quả",
                    "content": "Chiến dịch Điện Biên Phủ kết thúc ngày 7/5/1954.",
                    "score": 0.91,
                }
            ]
        )
    )

    assert result["evidence"][0]["source_id"] == "S1"
    assert result["evidence"][0]["chunk_id"] == "c1"
    assert result["evidence"][0]["content"].startswith("Chiến dịch")
    assert result["citations"][0]["document_title"] == "Điện Biên Phủ"


@pytest.mark.asyncio
async def test_evidence_builder_prioritizes_exact_document_entity() -> None:
    from app.agents.agent_graph import evidence_builder_node

    result = await evidence_builder_node(
        _base_state(
            query="Chiến dịch Hồ Chí Minh đang có những sự kiện gì?",
            retrieved_chunks=[
                {
                    "chunk_id": "dbp",
                    "document_id": "d-dbp",
                    "document_title": "Chiến dịch Điện Biên Phủ",
                    "section_title": "Bối cảnh",
                    "content": "Kế hoạch Navarre liên quan đến Điện Biên Phủ.",
                    "score": 0.99,
                },
                {
                    "chunk_id": "hcm",
                    "document_id": "d-hcm",
                    "document_title": "Chiến dịch Hồ Chí Minh",
                    "section_title": "Đợt 1",
                    "content": "Ngày 26 tháng 4 năm 1975, chiến dịch bắt đầu.",
                    "score": 0.50,
                },
            ],
        )
    )

    assert result["evidence"][0]["document_title"] == "Chiến dịch Hồ Chí Minh"
    assert result["citations"][0]["document_title"] == "Chiến dịch Hồ Chí Minh"
    assert all(item["document_title"] == "Chiến dịch Hồ Chí Minh" for item in result["evidence"])


@pytest.mark.asyncio
async def test_reasoning_node_uses_extractive_fallback_when_llm_unavailable(monkeypatch) -> None:
    from app.agents import agent_graph

    class UnavailableLLM:
        async def generate(self, *args, **kwargs):
            return "[Phản hồi từ bộ nhớ tạm: Dịch vụ LLM tạm thời không khả dụng. Vui lòng thử lại sau.]"

    monkeypatch.setattr(agent_graph, "get_llm_client", lambda: UnavailableLLM())

    result = await agent_graph.reasoning_node(
        _base_state(
            query="chiến dịch hồ chí minh có những sự kiện gì",
            execution_mode="graph",
            evidence=[
                {
                    "source_id": "S1",
                    "kind": "document_chunk",
                    "document_title": "Chiến dịch Hồ Chí Minh",
                    "section_title": "Các diễn biến chính trị, ngoại giao",
                    "content": "19 giờ ngày 28 tháng 4, ngay sau khi tân Tổng thống Dương Văn Minh vừa thu âm xong bản tuyên bố của mình với yêu cầu cả hai bên ngừng bắn.",
                },
                {
                    "source_id": "S2",
                    "kind": "document_chunk",
                    "document_title": "Chiến dịch Hồ Chí Minh",
                    "section_title": "Đợt 1",
                    "content": "7 giờ sáng ngày 26 tháng 4, một số đơn vị thám báo của Quân lực Việt Nam Cộng hòa tại cụm căn cứ Nước Trong - Long Thành có chạm súng với các đơn vị trinh sát.",
                },
            ],
            citations=[
                {
                    "document_title": "Chiến dịch Hồ Chí Minh",
                    "section_title": "Các diễn biến chính trị, ngoại giao",
                    "excerpt": "19 giờ ngày 28 tháng 4...",
                }
            ],
        )
    )

    assert "[Phản hồi từ bộ nhớ tạm" not in result["answer"]
    assert "## Các sự kiện chính" in result["answer"]
    assert "Bối cảnh & Nguyên nhân" not in result["answer"]
    assert "[1]" in result["answer"]
    assert result["agent_trace"][-1]["status"] == "fallback"


def test_extractive_fallback_prioritizes_timed_events_for_content_listing() -> None:
    from app.agents.agent_graph import _extractive_answer_from_evidence

    answer = _extractive_answer_from_evidence(
        "chiến dịch hồ chí minh gồm những nội dung gif",
        [
            {
                "kind": "document_chunk",
                "document_title": "Chiến dịch Hồ Chí Minh",
                "section_title": "Nguồn gốc tên gọi Chiến dịch Hồ Chí Minh",
                "content": "Đồng ý chiến dịch giải phóng Sài Gòn lấy tên là Chiến dịch Hồ Chí Minh do Bộ Chính trị Đảng Lao động Việt Nam quyết định.",
            },
            {
                "kind": "document_chunk",
                "document_title": "Chiến dịch Hồ Chí Minh",
                "section_title": "Các diễn biến chính trị, ngoại giao",
                "content": "19 giờ ngày 28 tháng 4, ngay sau khi tân Tổng thống Dương Văn Minh vừa thu âm xong bản tuyên bố của mình với yêu cầu cả hai bên ngừng bắn.",
            },
        ],
    )

    assert "## Các nội dung chính" in answer
    assert answer.index("19 giờ") < answer.index("Nguồn gốc tên gọi")
    assert "mốc/sự kiện chính" not in answer


@pytest.mark.asyncio
async def test_final_gate_publishes_grounded_extractive_fallback_despite_partial_verification() -> None:
    from app.agents.agent_graph import final_answer_node

    draft = (
        "> **Tóm tắt:** Dựa trên nguồn đã truy xuất, **Chiến dịch Hồ Chí Minh** có các mốc/sự kiện chính sau.\n\n"
        "## Các sự kiện chính\n"
        "- **19 giờ:** Dương Văn Minh thu âm tuyên bố yêu cầu ngừng bắn. [1]"
    )

    result = await final_answer_node(
        _base_state(
            draft_answer=draft,
            answer=draft,
            extractive_fallback=True,
            citations=[{"document_title": "Chiến dịch Hồ Chí Minh", "section_title": "Các diễn biến chính trị, ngoại giao"}],
            evidence=[{"document_title": "Chiến dịch Hồ Chí Minh", "content": "19 giờ ngày 28 tháng 4..."}],
            critic_result={"pass": False, "next_action": "safe_fallback"},
            verification_result={"total_claims": 12, "supported_claims": 10, "claim_support_rate": 0.8333},
            unsupported_claims=["Một claim chưa match hoàn toàn.", "Một claim khác chưa match hoàn toàn."],
            claim_support_rate=0.8333,
        )
    )

    assert result["answer"] == draft
    assert "Mình chưa tìm thấy đủ bằng chứng" not in result["answer"]
    assert result["final_quality_gate"]["pass"] is True
    assert result["final_quality_gate"]["extractive_fallback"] is True


@pytest.mark.asyncio
async def test_final_gate_publishes_verified_answer_when_support_rate_is_high() -> None:
    from app.agents.agent_graph import final_answer_node

    verified_answer = (
        "> **Tóm tắt:** Chiến dịch Hồ Chí Minh có các mốc chính cuối tháng 4 năm 1975. [1]\n\n"
        "## Các sự kiện chính\n"
        "- **28 tháng 4:** Dương Văn Minh yêu cầu ngừng bắn. [1]"
    )

    result = await final_answer_node(
        _base_state(
            draft_answer=verified_answer,
            answer=verified_answer,
            extractive_fallback=False,
            citations=[{"document_title": "Chiến dịch Hồ Chí Minh", "section_title": "Các diễn biến chính trị, ngoại giao"}],
            evidence=[{"document_title": "Chiến dịch Hồ Chí Minh", "content": "19 giờ ngày 28 tháng 4..."}],
            critic_result={"pass": False, "next_action": "safe_fallback"},
            verification_result={"total_claims": 12, "supported_claims": 10, "claim_support_rate": 0.8333},
            unsupported_claims=["Một claim chưa match hoàn toàn.", "Một claim khác chưa match hoàn toàn."],
            claim_support_rate=0.8333,
        )
    )

    assert result["answer"] == verified_answer
    assert "Mình chưa tìm thấy đủ bằng chứng" not in result["answer"]
    assert result["final_quality_gate"]["pass"] is True
    assert result["final_quality_gate"]["partial_verification_publish"] is True


@pytest.mark.asyncio
async def test_citation_verifier_node_summarizes_claim_support(monkeypatch) -> None:
    from app.agents import agent_graph

    class FakeVerifier:
        async def verify(self, answer, chunks):
            return {
                "verified_answer": "Supported claim [S1].",
                "needs_rewrite": True,
                "claims": [
                    {"sentence": "Supported claim [S1].", "status": "supported", "matched_source": 0},
                    {"sentence": "Unsupported claim.", "status": "unsupported", "matched_source": None},
                ],
            }

    monkeypatch.setattr(agent_graph, "CitationVerifier", FakeVerifier)

    result = await agent_graph.citation_verifier_node(
        _base_state(
            draft_answer="Supported claim [S1]. Unsupported claim.",
            retrieved_chunks=[{"content": "Supported claim.", "document_title": "Doc"}],
        )
    )

    assert result["verification_result"]["total_claims"] == 2
    assert result["verification_result"]["supported_claims"] == 1
    assert result["claim_support_rate"] == 0.5
    assert result["unsupported_claims"] == ["Unsupported claim."]
    assert result["draft_answer"] == "Supported claim [S1]."


@pytest.mark.asyncio
async def test_citation_verifier_failure_forces_quality_gate_failure(monkeypatch) -> None:
    from app.agents import agent_graph

    class BrokenVerifier:
        async def verify(self, answer, chunks):
            raise RuntimeError("verifier unavailable")

    monkeypatch.setattr(agent_graph, "CitationVerifier", BrokenVerifier)

    verify_result = await agent_graph.citation_verifier_node(
        _base_state(
            draft_answer="Chiến dịch kết thúc năm 1954.",
            retrieved_chunks=[{"content": "Chiến dịch kết thúc năm 1954.", "score": 0.9}],
        )
    )
    critic_result = await agent_graph.critic_node(
        _base_state(
            draft_answer=verify_result["draft_answer"],
            evidence=[{"score": 0.9}],
            verification_result=verify_result["verification_result"],
            unsupported_claims=verify_result["unsupported_claims"],
            claim_support_rate=verify_result["claim_support_rate"],
        )
    )

    assert verify_result["verification_result"]["needs_rewrite"] is True
    assert verify_result["claim_support_rate"] == 0.0
    assert critic_result["critic_result"]["pass"] is False


@pytest.mark.asyncio
async def test_citation_verifier_timeout_degrades_without_blocking(monkeypatch) -> None:
    import asyncio
    from app.agents import agent_graph

    class SlowVerifier:
        async def verify(self, answer, chunks):
            await asyncio.sleep(0.05)
            return {"verified_answer": answer, "needs_rewrite": False, "claims": []}

    from app.core.config import settings

    monkeypatch.setattr(agent_graph, "CitationVerifier", SlowVerifier)
    monkeypatch.setattr(
        settings,
        "CITATION_VERIFICATION_TIMEOUT_SECONDS",
        0.01,
    )

    result = await agent_graph.citation_verifier_node(
        _base_state(
            draft_answer="Chiến dịch Điện Biên Phủ kết thúc năm 1954 [S1].",
            retrieved_chunks=[{"content": "Chiến dịch Điện Biên Phủ kết thúc năm 1954."}],
        )
    )

    assert result["verification_result"]["timed_out"] is True
    assert result["claim_support_rate"] == 1.0
    assert result["agent_trace"][-1]["status"] == "degraded"


@pytest.mark.asyncio
async def test_critic_fails_on_unsupported_claims() -> None:
    from app.agents.agent_graph import critic_node

    result = await critic_node(
        _base_state(
            draft_answer="Có claim chưa chắc.",
            evidence=[{"score": 0.9}],
            verification_result={"needs_rewrite": True},
            unsupported_claims=["Có claim chưa chắc."],
            claim_support_rate=0.5,
            retry_count=1,
        )
    )

    critic_result = result["critic_result"]
    assert critic_result["pass"] is False
    assert critic_result["next_action"] == "safe_fallback"
    assert critic_result["decision"] == "safe_fallback"
    assert critic_result["quality_score"] < 0.85
    assert critic_result["issues"][0]["type"] == "missing_evidence"
    assert critic_result["repair_plan"][0]["action"] == "safe_fallback"
    assert critic_result["repair_plan"][0]["tool"] == "final_answer_gate"
    assert result["replanning_required"] is False


@pytest.mark.asyncio
async def test_final_answer_gate_uses_verified_draft_when_passed() -> None:
    from app.agents.agent_graph import final_answer_node

    result = await final_answer_node(
        _base_state(
            draft_answer="Câu trả lời đã kiểm chứng [S1].",
            critic_result={"pass": True},
            verification_result={"needs_rewrite": False},
        )
    )

    assert result["answer"] == "Câu trả lời đã kiểm chứng [S1]."
    assert result["final_quality_gate"]["pass"] is True


@pytest.mark.asyncio
async def test_final_answer_gate_does_not_publish_unsupported_claims() -> None:
    from app.agents.agent_graph import final_answer_node

    result = await final_answer_node(
        _base_state(
            draft_answer="Claim chưa có nguồn được viết như sự thật.",
            critic_result={"pass": False},
            verification_result={"needs_rewrite": True},
            unsupported_claims=["Claim chưa có nguồn được viết như sự thật."],
            claim_support_rate=0.0,
        )
    )

    assert "Claim chưa có nguồn được viết như sự thật." in result["final_quality_gate"]["unsupported_claims"]
    assert result["answer"] != "Claim chưa có nguồn được viết như sự thật."
    assert result["final_quality_gate"]["pass"] is False
