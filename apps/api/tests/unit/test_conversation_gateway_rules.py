from app.agents.conversation_gateway.rules import classify_rules
from app.agents.conversation_gateway.schema import SessionContext


def test_greeting_rule() -> None:
    for q in ["ê bạn", "alo", "haloo", "chào bạn", "hello"]:
        res = classify_rules(q)
        assert res is not None
        assert res.intent_family == "social"
        assert res.task_type == "greeting"
        assert res.answer_policy == "direct_response"
        assert res.source == "rule"


def test_thanks_and_ack() -> None:
    thanks = classify_rules("cảm ơn nha")
    assert thanks is not None and thanks.task_type == "thanks"
    ack = classify_rules("ok")
    assert ack is not None and ack.task_type in {"acknowledgement", "greeting"}


def test_stop_rule() -> None:
    res = classify_rules("thôi không cần nữa")
    assert res is not None
    assert res.task_type == "stop"
    assert res.answer_policy == "direct_response"


def test_capability_rule() -> None:
    res = classify_rules("bạn làm được gì?")
    assert res is not None
    assert res.intent_family == "system_help"
    assert res.task_type == "capability"


def test_capability_question_is_not_treated_as_a_session_follow_up() -> None:
    """The current user message is persisted before the gateway classifies it."""
    res = classify_rules(
        "bạn là ai à",
        SessionContext(last_user_queries=["bạn là ai à"]),
    )
    assert res is not None
    assert res.intent_family == "system_help"
    assert res.task_type == "capability"


def test_transform_rule_needs_previous_answer() -> None:
    bare = classify_rules("viết ngắn lại còn 3 ý")
    assert bare is not None
    assert bare.intent_family == "answer_transform"
    assert bare.answer_policy == "transform_previous_answer"


def test_correction_rule() -> None:
    res = classify_rules("ý thứ hai sai rồi, kiểm tra lại")
    assert res is not None
    assert res.intent_family == "correction"
    assert res.task_type == "verify_again"


def test_multi_intent_history_beats_social() -> None:
    res = classify_rules("Cảm ơn nha, giờ so sánh Genève 1954 với Paris 1973 giúp tui.")
    if res is not None:
        assert res.intent_family == "history_query"
        assert res.task_type == "comparison"


def test_clear_history_factoid() -> None:
    res = classify_rules("Chiến thắng Điện Biên Phủ năm nào?")
    assert res is not None
    assert res.intent_family == "history_query"
    assert res.task_type in {"factoid", "definition", "timeline"}
    assert res.answer_policy in {"fast_grounded", "adaptive_research"}


def test_historical_event_without_generic_history_keyword_stays_grounded() -> None:
    res = classify_rules("Sài Gòn giải phóng năm nào?")

    assert res is not None
    assert res.intent_family == "history_query"
    assert res.answer_policy == "fast_grounded"


def test_historical_mobilization_slogan_stays_grounded() -> None:
    res = classify_rules("Phong trào tất cả cho tiền tuyến ở miền Bắc thể hiện điều gì?")

    assert res is not None
    assert res.intent_family == "history_query"
    assert res.answer_policy == "adaptive_research"


def test_causal_history() -> None:
    res = classify_rules("Vì sao Điện Biên Phủ thắng lợi?")
    assert res is not None
    assert res.intent_family == "history_query"
    assert res.task_type == "causal"


def test_learning_guidance_bypasses_history_retrieval() -> None:
    res = classify_rules("tui muốn học giỏi lịch sử mà ko biết bắt đầu từ đâu")
    assert res is not None
    assert res.intent_family == "social"
    assert res.task_type == "chitchat"
    assert res.answer_policy == "direct_response"


def test_general_question_bypasses_history_retrieval() -> None:
    res = classify_rules("tui bị nhức đầu")
    assert res is not None
    assert res.intent_family == "social"
    assert res.task_type == "chitchat"
    assert res.answer_policy == "direct_response"


def test_out_of_scope_coding_gets_a_direct_response() -> None:
    res = classify_rules("viết giúp tôi hàm python sort list")
    assert res is not None
    assert res.intent_family == "social"
    assert res.task_type == "chitchat"


def test_followup_search_not_greeting() -> None:
    res = classify_rules("chào bạn search web lại xem")
    assert res is None or res.intent_family != "social"


def test_low_signal_unclear_or_oos() -> None:
    res = classify_rules("??????")
    assert res is not None
    assert res.intent_family in {"unclear", "out_of_scope"}
