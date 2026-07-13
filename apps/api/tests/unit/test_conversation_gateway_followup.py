"""Follow-up ellipsis resolution tests (e.g. 'ý nghĩa của nó?')."""

from __future__ import annotations

import pytest

from app.agents.conversation_gateway.classify import classify_chat
from app.agents.conversation_gateway.context_resolver import resolve_classification
from app.agents.conversation_gateway.router import route_chat
from app.agents.conversation_gateway.rules import classify_rules
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext


def test_rules_meaning_followup_with_session() -> None:
    ctx = SessionContext(
        has_previous_answer=True,
        active_topic="Chiến thắng Điện Biên Phủ",
        last_user_queries=["Chiến thắng Điện Biên Phủ năm nào?"],
        last_entities=["Điện Biên Phủ"],
        last_assistant_answer="Chiến thắng Điện Biên Phủ diễn ra năm 1954...",
    )
    res = classify_rules("ý nghĩa của nó?", ctx)
    assert res is not None
    assert res.intent_family == "follow_up"
    assert res.context_relation == "follow_up"


def test_resolve_meaning_followup_fills_topic() -> None:
    ctx = SessionContext(
        has_previous_answer=True,
        active_topic="Chiến thắng Điện Biên Phủ năm 1954",
        last_user_queries=["Chiến thắng Điện Biên Phủ năm nào?"],
        last_entities=["Điện Biên Phủ"],
    )
    raw = ChatClassification(
        intent_family="follow_up",
        task_type="consequence",
        context_relation="follow_up",
        answer_policy="adaptive_research",
        confidence=0.93,
        reason_code="ELLIPSIS_FOLLOWUP",
        source="rule",
    )
    out = resolve_classification("ý nghĩa của nó?", raw, ctx)
    assert out.resolved_query is not None
    low = out.resolved_query.lower()
    assert "ý nghĩa" in low
    assert "điện biên" in low or "1954" in out.resolved_query
    assert route_chat(out) == "history_pipeline"


def test_promote_unclear_to_followup_when_session_exists() -> None:
    ctx = SessionContext(
        has_previous_answer=True,
        active_topic="Hiệp định Genève 1954",
        last_user_queries=["Hiệp định Genève có nội dung gì?"],
    )
    raw = ChatClassification(
        intent_family="unclear",
        task_type="other",
        context_relation="standalone",
        answer_policy="ask_clarification",
        confidence=0.4,
        reason_code="LOW",
        source="fallback",
    )
    out = resolve_classification("ý nghĩa của nó?", raw, ctx)
    assert out.intent_family == "follow_up"
    assert out.answer_policy != "ask_clarification"
    assert out.resolved_query
    assert "genève" in out.resolved_query.lower() or "Genève" in out.resolved_query


def test_topic_from_citation_title_when_no_gateway_trace() -> None:
    from app.agents.conversation_gateway.context_resolver import _topic_from_messages

    topic = _topic_from_messages(
        last_user_queries=["Chiến thắng Điện Biên Phủ năm nào?"],
        last_classification=None,
        last_assistant_answer="Một đoạn dài về chiến dịch...",
        last_citations=[{"document_title": "Chiến dịch Điện Biên Phủ"}],
    )
    assert topic is not None
    assert "điện biên" in topic.lower() or "Điện Biên" in topic


def test_generic_entities_do_not_hide_specific_citation_topic() -> None:
    from app.agents.conversation_gateway.context_resolver import _topic_from_messages

    topic = _topic_from_messages(
        last_user_queries=["Nội dung cốt lõi của Hiệp định Giơ-né-vơ 1954"],
        last_classification={
            "referenced_entities": ["Hiệp Định", "1954"],
            "resolved_query": "Nội dung cốt lõi của Hiệp định Giơ-né-vơ 1954",
        },
        last_assistant_answer="Hiệp định có các nội dung chính...",
        last_citations=[{"document_title": "Hiệp định Genève 1954"}],
    )

    assert topic == "Hiệp định Genève 1954"

    ctx = SessionContext(
        has_previous_answer=True,
        active_topic=topic,
        last_user_queries=["Nội dung cốt lõi của Hiệp định Giơ-né-vơ 1954"],
        last_entities=["Hiệp Định", "1954"],
    )
    raw = ChatClassification(
        intent_family="follow_up",
        task_type="consequence",
        context_relation="follow_up",
        answer_policy="adaptive_research",
        confidence=0.93,
        reason_code="ELLIPSIS_FOLLOWUP",
        source="rule",
    )

    resolved = resolve_classification("ý nghĩa của hiệp định này là gì", raw, ctx)

    assert resolved.resolved_query is not None
    assert "genève" in resolved.resolved_query.lower()


@pytest.mark.asyncio
async def test_classify_chat_meaning_followup_end_to_end(monkeypatch) -> None:
    async def boom(*a, **k):
        raise AssertionError("should short-circuit on rules for ellipsis follow-up")

    monkeypatch.setattr(
        "app.agents.conversation_gateway.llm_classifier.classify_with_llm",
        boom,
    )
    ctx = SessionContext(
        has_previous_answer=True,
        active_topic="Chiến thắng Điện Biên Phủ",
        last_user_queries=["Chiến thắng Điện Biên Phủ năm nào?"],
        last_assistant_answer="Năm 1954...",
        last_citations=[{"document_title": "Chiến dịch Điện Biên Phủ"}],
    )
    c = await classify_chat("ý nghĩa của nó?", session_ctx=ctx)
    assert c.intent_family == "follow_up"
    assert route_chat(c) == "history_pipeline"
    assert c.resolved_query
    assert "ý nghĩa" in c.resolved_query.lower()
