"""Attachment-aware intent routing tests."""

from __future__ import annotations

import pytest

from app.agents.conversation_gateway.classify import classify_chat
from app.agents.conversation_gateway.context_resolver import (
    _attachment_fields_from_filters,
    load_session_context,
)
from app.agents.conversation_gateway.router import route_chat
from app.agents.conversation_gateway.rules import classify_rules
from app.agents.conversation_gateway.schema import SessionContext


def test_attachment_fields_from_filters() -> None:
    fields = _attachment_fields_from_filters(
        {"document_id": "doc-1", "document_title": "Mô tả.pdf"}
    )
    assert fields["has_attachment"] is True
    assert fields["attached_document_id"] == "doc-1"
    assert fields["attached_document_title"] == "Mô tả.pdf"


def test_rules_file_this_with_attachment_routes_source() -> None:
    ctx = SessionContext(
        has_attachment=True,
        attached_document_id="doc-xyz",
        attached_document_title="Mô tả.pdf",
    )
    res = classify_rules("file này nói về gì", ctx)
    assert res is not None
    assert res.intent_family == "source_query"
    assert res.context_relation == "refers_attachment"
    assert res.resolved_query is not None
    assert "Mô tả" in res.resolved_query or "tài liệu" in res.resolved_query.lower()
    assert route_chat(res) == "history_pipeline"


def test_rules_file_this_without_attachment_not_forced() -> None:
    res = classify_rules("file này nói về gì", SessionContext())
    # Without attachment context, may be None/unclear/history — must not pretend refers_attachment
    if res is not None:
        assert res.context_relation != "refers_attachment" or res.intent_family == "unclear"


@pytest.mark.asyncio
async def test_classify_chat_attachment_short_circuit(monkeypatch) -> None:
    async def boom(*a, **k):
        raise AssertionError("LLM should not be required for attachment phrase + filters")

    monkeypatch.setattr(
        "app.agents.conversation_gateway.llm_classifier.classify_with_llm",
        boom,
    )
    ctx = SessionContext(
        has_attachment=True,
        attached_document_id="doc-1",
        attached_document_title="Mô tả.pdf",
    )
    c = await classify_chat("file này nói về gì", session_ctx=ctx)
    assert c.intent_family == "source_query"
    assert c.context_relation == "refers_attachment"
    assert route_chat(c) == "history_pipeline"


@pytest.mark.asyncio
async def test_load_session_context_reads_filters_without_db() -> None:
    ctx = await load_session_context(
        None,
        None,
        filters={"document_id": "abc", "filename": "note.pdf"},
    )
    assert ctx.has_attachment is True
    assert ctx.attached_document_id == "abc"
    assert ctx.attached_document_title == "note.pdf"
