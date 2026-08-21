"""Open history routing: diverse questions go to RAG with original wording."""

from __future__ import annotations

from app.agents.common.no_hard_block import should_open_rag
from app.agents.conversation_gateway.rules import classify_rules
from app.agents.conversation_gateway.router import route_chat
from app.agents.conversation_gateway.schema import SessionContext


def test_diverse_history_questions_route_to_rag() -> None:
    ctx = SessionContext()
    questions = [
        "Sự kiện Tết Mậu Thân 1968 có ý nghĩa như thế nào?",
        "Ai chỉ huy quân ta ở Điện Biên Phủ?",
        "Vịnh Bắc Bộ năm 1964 liên quan gì đến Mỹ?",
        "So sánh Hiệp định Genève 1954 và Paris 1973",
        "Đường mòn Hồ Chí Minh dùng để làm gì?",
        "Ngô Đình Diệm nắm quyền miền Nam như thế nào?",
        "Phong trào Đồng khởi diễn ra ở đâu?",
        "Chiến tranh Việt Nam giai đoạn 1965-1968 có gì nổi bật?",
        "Vì sao Pháp thua ở Đông Dương?",
        "Nội dung Hiệp định Paris nói gì về rút quân Mỹ?",
    ]
    for q in questions:
        c = classify_rules(q, ctx)
        assert c is not None, q
        assert c.intent_family == "history_query", (q, c.intent_family, c.reason_code)
        assert c.resolved_query == q or c.resolved_query == q.strip()
        assert route_chat(c) == "history_pipeline", q
        assert should_open_rag(q)


def test_pure_social_not_forced_to_rag() -> None:
    ctx = SessionContext()
    for q in ("ê bạn", "cảm ơn nha", "ok"):
        c = classify_rules(q, ctx)
        assert c is not None
        assert route_chat(c) == "direct_response", (q, c.intent_family)


def test_health_chitchat_stays_direct() -> None:
    ctx = SessionContext()
    c = classify_rules("tui bị nhức đầu", ctx)
    assert c is not None
    assert c.answer_policy == "direct_response"
