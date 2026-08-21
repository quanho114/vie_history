"""Session memory + meta follow-up (friendly conversation continuity)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.conversation_gateway.context_resolver import (
    is_meta_recall_question,
    is_meta_sources_question,
    load_session_context,
    resolve_classification,
)
from app.agents.conversation_gateway.handlers.contextual import handle_contextual
from app.agents.conversation_gateway.router import route_chat
from app.agents.conversation_gateway.rules import classify_rules
from app.agents.conversation_gateway.schema import ChatClassification, SessionContext


def _msg(role: str, content: str, *, citations=None, trace=None):
    return SimpleNamespace(
        role=role,
        content=content,
        citations=citations or [],
        trace=trace or {},
        created_at=None,
    )


@pytest.mark.asyncio
async def test_load_session_keeps_research_after_social_turns() -> None:
    """Social/meta turns must not erase Genève research context."""
    messages = [
        _msg("user", "nãy tui vừa hỏi bạn cái gì á"),
        _msg("assistant", "À, hiện tại mình chưa tìm tài liệu nào vì tụi mình mới bắt đầu."),
        _msg("user", "tài liệu bạn vừa tìm ra là gì v"),
        _msg("assistant", "Chào bạn nhé! Mình là HistoriAI..."),
        _msg("user", "ê bạn"),
        _msg(
            "assistant",
            "Hiệp định Genève 1954 chấm dứt chiến sự tại Đông Dương [1]. Nội dung cốt lõi gồm "
            "đình chỉ chiến sự, phân chia tập kết tạm thời và cam kết độc lập chủ quyền [2].",
            citations=[
                {"document_title": "Hiệp định Genève 1954", "citation_key": "1"},
                {"document_title": "Việt Nam Dân chủ Cộng hòa", "citation_key": "2"},
            ],
            trace={"mode": "fast", "evidence_ledger": [{"content": "Genève 1954"}]},
        ),
        _msg("user", "Nội dung cốt lõi của Hiệp định Giơ-né-vơ 1954"),
    ]
    db = MagicMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = messages
    db.execute = AsyncMock(return_value=result)

    ctx = await load_session_context("sess-1", db)
    assert ctx.has_previous_answer
    assert ctx.has_previous_evidence
    assert "Genève" in (ctx.last_assistant_answer or "") or "Genève" in (ctx.active_topic or "")
    assert any("Giơ-né-vơ" in q or "Genève" in q or "geneve" in q.lower() for q in ctx.last_user_queries)
    assert ctx.last_citations
    assert "mới bắt đầu" not in (ctx.active_topic or "").lower()


def test_meta_phrases_detected() -> None:
    assert is_meta_recall_question("nãy tui vừa hỏi bạn cái gì á")
    assert is_meta_sources_question("tài liệu bạn vừa tìm ra là gì v")
    assert not is_meta_sources_question("file đính kèm này nói về gì")


def test_meta_rules_route_to_contextual_reuse() -> None:
    ctx = SessionContext(
        last_user_queries=["Nội dung cốt lõi của Hiệp định Giơ-né-vơ 1954"],
        last_assistant_answer="Hiệp định Genève 1954 ...",
        last_citations=[{"document_title": "Hiệp định Genève 1954"}],
        active_topic="Hiệp định Genève 1954",
        has_previous_answer=True,
        has_previous_evidence=True,
    )
    for q in (
        "nãy tui vừa hỏi bạn cái gì á",
        "tài liệu bạn vừa tìm ra là gì v",
    ):
        c = classify_rules(q, ctx)
        assert c is not None, q
        c = resolve_classification(q, c, ctx)
        assert c.answer_policy == "reuse_previous_evidence", q
        assert route_chat(c) == "contextual_answer", q


@pytest.mark.asyncio
async def test_meta_handlers_use_llm_with_session_memory() -> None:
    """Meta replies must go through LLM; session only supplies facts."""
    ctx = SessionContext(
        last_user_queries=["Nội dung cốt lõi của Hiệp định Giơ-né-vơ 1954"],
        last_assistant_answer="Hiệp định Genève 1954 chấm dứt chiến sự [1].",
        last_assistant_summary="Hiệp định Genève 1954...",
        last_citations=[
            {"document_title": "Hiệp định Genève 1954", "citation_key": "1"},
            {"document_title": "Việt Nam Dân chủ Cộng hòa", "citation_key": "2"},
        ],
        active_topic="Hiệp định Genève 1954",
        has_previous_answer=True,
        has_previous_evidence=True,
    )
    seen_prompts: list[str] = []

    async def gen(prompt, system=None, **kwargs):
        seen_prompts.append(prompt)
        if "nguồn" in prompt.lower() or "tài liệu" in prompt.lower() or "citations" in prompt.lower():
            return (
                "Nãy mình tra cứu từ wiki Hiệp định Genève 1954 và bài Việt Nam Dân chủ Cộng hòa. "
                "Bạn muốn mình giải thích nguồn nào kỹ hơn không?"
            )
        return (
            "Bạn vừa hỏi mình về nội dung cốt lõi Hiệp định Giơ-né-vơ 1954 đó. "
            "Mình đã tóm theo tư liệu trong phiên — muốn nghe lại ngắn hay đào sâu thêm?"
        )

    c_q = ChatClassification(
        intent_family="follow_up",
        task_type="other",
        context_relation="refers_previous_answer",
        answer_policy="reuse_previous_evidence",
        confidence=0.97,
        reason_code="META_RECALL_PREVIOUS_QUESTION",
        source="rule",
    )
    res_q = await handle_contextual("nãy tui vừa hỏi bạn cái gì á", c_q, ctx, llm_generate=gen)
    assert res_q is not None
    assert res_q.trace["synthesis"]["llm_called"] is True
    assert "Giơ-né-vơ" in res_q.answer or "Genève" in res_q.answer or "genève" in res_q.answer.lower()
    assert "Bùi Diễm" not in res_q.answer
    assert "Câu bạn vừa hỏi (mình đang bám theo)" not in res_q.answer  # no rigid template
    assert any("Giơ-né-vơ" in p or "Genève" in p for p in seen_prompts)

    c_s = ChatClassification(
        intent_family="follow_up",
        task_type="citation_explanation",
        context_relation="refers_previous_source",
        answer_policy="reuse_previous_evidence",
        confidence=0.96,
        reason_code="META_RECALL_PREVIOUS_SOURCES",
        source="rule",
    )
    res_s = await handle_contextual(
        "tài liệu bạn vừa tìm ra là gì v", c_s, ctx, llm_generate=gen
    )
    assert res_s is not None
    assert res_s.trace["synthesis"]["llm_called"] is True
    assert "Genève" in res_s.answer or "genève" in res_s.answer.lower()
    assert "mới bắt đầu" not in res_s.answer.lower()


@pytest.mark.asyncio
async def test_meta_handlers_fallback_without_llm() -> None:
    ctx = SessionContext(
        last_user_queries=["Nội dung cốt lõi của Hiệp định Giơ-né-vơ 1954"],
        last_assistant_answer="Hiệp định Genève 1954 chấm dứt chiến sự [1].",
        last_citations=[{"document_title": "Hiệp định Genève 1954"}],
        active_topic="Hiệp định Genève 1954",
        has_previous_answer=True,
        has_previous_evidence=True,
    )
    c = ChatClassification(
        intent_family="follow_up",
        task_type="other",
        context_relation="refers_previous_answer",
        answer_policy="reuse_previous_evidence",
        confidence=0.97,
        reason_code="META_RECALL_PREVIOUS_QUESTION",
        source="rule",
    )
    res = await handle_contextual("tui vừa hỏi bạn gì á ta", c, ctx, llm_generate=None)
    assert res is not None
    assert res.trace["synthesis"]["llm_called"] is False
    assert "Giơ-né-vơ" in res.answer or "Genève" in res.answer
