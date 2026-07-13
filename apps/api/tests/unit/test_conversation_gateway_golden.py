"""Golden utterances for Conversation Intent Gateway routing."""

from __future__ import annotations

import pytest

from app.agents.conversation_gateway.classify import classify_chat
from app.agents.conversation_gateway.router import route_chat
from app.agents.conversation_gateway.schema import SessionContext


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query,expected_family,expected_workflow",
    [
        ("ê bạn", "social", "direct_response"),
        ("cảm ơn nha", "social", "direct_response"),
        ("ok", "social", "direct_response"),
        ("thôi không cần nữa", "social", "direct_response"),
        ("bạn làm được gì?", "system_help", "direct_response"),
        ("viết giúp tôi hàm python sort list", "social", "direct_response"),
        ("tui muốn học giỏi lịch sử mà ko biết bắt đầu từ đâu", "social", "direct_response"),
        ("tui bị nhức đầu", "social", "direct_response"),
        ("??????", "unclear", "ask_clarification"),
        ("Chiến thắng Điện Biên Phủ năm nào?", "history_query", "history_pipeline"),
        ("Vì sao Điện Biên Phủ thắng lợi?", "history_query", "history_pipeline"),
    ],
)
async def test_golden_standalone_routes(query, expected_family, expected_workflow) -> None:
    c = await classify_chat(query)
    assert c.intent_family == expected_family
    assert route_chat(c) == expected_workflow


@pytest.mark.asyncio
async def test_golden_transform_with_session() -> None:
    ctx = SessionContext(
        has_previous_answer=True,
        last_assistant_answer="Hiệp định Genève 1954 có nhiều điểm...",
        active_topic="Hiệp định Genève 1954",
    )
    c = await classify_chat("viết ngắn lại còn 3 ý", session_ctx=ctx)
    assert c.intent_family == "answer_transform"
    assert route_chat(c) == "transform_previous_answer"


@pytest.mark.asyncio
async def test_golden_correction_with_session() -> None:
    ctx = SessionContext(
        has_previous_answer=True,
        has_previous_evidence=True,
        last_assistant_answer="...",
        last_citations=[{"citation_key": "S1"}],
    )
    c = await classify_chat("ý thứ hai sai rồi, kiểm tra lại", session_ctx=ctx)
    assert c.intent_family == "correction"
    assert route_chat(c) == "reverify_previous_answer"


@pytest.mark.asyncio
async def test_golden_followup_resolves_topic() -> None:
    ctx = SessionContext(
        has_previous_answer=True,
        last_assistant_answer="Nội dung Hiệp định Genève...",
        active_topic="Hiệp định Genève 1954",
        last_user_queries=["Hiệp định Genève có nội dung gì?"],
        last_entities=["Hiệp định Genève"],
    )
    c = await classify_chat("Còn nguyên nhân?", session_ctx=ctx)
    # rules may miss elliptical follow-up → llm/fallback; still should not be pure social
    assert c.intent_family in {"follow_up", "history_query", "unclear"}
    if c.resolved_query:
        low = c.resolved_query.lower()
        assert "genève" in low or "geneve" in low or "1954" in c.resolved_query or "nguyên nhân" in low


@pytest.mark.asyncio
async def test_golden_multi_intent_thanks_plus_compare() -> None:
    c = await classify_chat(
        "Cảm ơn nha, giờ so sánh Genève 1954 với Paris 1973 giúp tui."
    )
    assert c.intent_family == "history_query"
    assert c.task_type == "comparison"
    assert route_chat(c) == "history_pipeline"
