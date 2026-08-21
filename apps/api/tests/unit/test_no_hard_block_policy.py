"""System-wide demo-safe policy: no per-question hard blocks."""

from __future__ import annotations

from app.agents.common.no_hard_block import (
    is_full_history_question,
    is_hard_block_answer,
    prefer_compose_action,
    should_keep_original_query,
    soft_empty_answer,
)
from app.agents.conversation_gateway.context_resolver import resolve_classification
from app.agents.conversation_gateway.rules import classify_rules
from app.agents.conversation_gateway.router import route_chat
from app.agents.conversation_gateway.schema import SessionContext


def test_hard_block_markers_detected() -> None:
    assert is_hard_block_answer(
        "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để trả lời câu hỏi này."
    )
    assert not is_hard_block_answer(soft_empty_answer())
    assert not is_hard_block_answer("Tết Mậu Thân 1968 là bước ngoặt [1].")


def test_full_history_questions_detected() -> None:
    samples = [
        "Sự kiện Tết Mậu Thân 1968 có ý nghĩa như thế nào?",
        "Nội dung cốt lõi của Hiệp định Giơ-né-vơ 1954",
        "Tóm tắt diễn biến chính chiến dịch Điện Biên Phủ 1954 theo các giai đoạn.",
        "Hiệp định Paris 1973 nội dung gì?",
        "Võ Nguyên Giáp là ai?",
        "Chiến dịch Hồ Chí Minh diễn ra khi nào?",
    ]
    for q in samples:
        assert is_full_history_question(q), q


def test_full_history_not_rewritten_by_gateway() -> None:
    qs = [
        "Sự kiện Tết Mậu Thân 1968 có ý nghĩa như thế nào?",
        "Nội dung cốt lõi của Hiệp định Giơ-né-vơ 1954",
        "Tại sao Việt Nam thắng ở Điện Biên Phủ năm 1954?",
        "Hiệp định Paris 1973 nội dung chính là gì?",
    ]
    # Even with prior session memory, full questions stay history_pipeline with original text
    ctx = SessionContext(
        last_user_queries=["Hiệp định Genève 1954"],
        has_previous_answer=True,
        active_topic="Hiệp định Genève 1954",
        last_citations=[{"document_title": "Hiệp định Genève 1954"}],
    )
    for q in qs:
        c = classify_rules(q, ctx)
        assert c is not None, q
        c = resolve_classification(q, c, ctx)
        assert c.resolved_query == q or (
            c.resolved_query and q in c.resolved_query and "Ý nghĩa của Sự kiện" not in (c.resolved_query or "")
        ), (q, c.resolved_query, c.reason_code)
        # Must not become doubled-meaning template
        assert "Ý nghĩa của Sự kiện Tết Mậu Thân 1968 có ý nghĩa" not in (c.resolved_query or "")
        assert route_chat(c) in {"history_pipeline", "contextual_answer"}


def test_should_keep_original_on_destructive_rewrite() -> None:
    o = "Sự kiện Tết Mậu Thân 1968 có ý nghĩa như thế nào?"
    bad = "Ý nghĩa của Sự kiện Tết Mậu Thân 1968 có ý nghĩa như thế nào? là gì?"
    assert should_keep_original_query(o, bad)


def test_prefer_compose_when_ledger_exists() -> None:
    assert prefer_compose_action({"next_action": "abstain", "evidence_ledger": [{"x": 1}]}) == "compose"
    assert prefer_compose_action({"next_action": "abstain", "evidence_ledger": []}) == "abstain"
