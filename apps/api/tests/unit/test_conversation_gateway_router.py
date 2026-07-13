from app.agents.conversation_gateway.schema import ChatClassification
from app.agents.conversation_gateway.router import route_chat


def _c(**kwargs) -> ChatClassification:
    base = dict(
        intent_family="social",
        task_type="greeting",
        context_relation="standalone",
        resolved_query=None,
        referenced_entities=[],
        answer_policy="direct_response",
        confidence=0.99,
        reason_code="TEST",
        source="rule",
    )
    base.update(kwargs)
    return ChatClassification(**base)


def test_route_social_direct() -> None:
    assert route_chat(_c()) == "direct_response"


def test_route_unsafe_refusal() -> None:
    assert route_chat(_c(intent_family="unsafe", task_type="other", answer_policy="safe_refusal")) == "safe_refusal"


def test_route_unclear_clarification() -> None:
    assert route_chat(_c(intent_family="unclear", task_type="other", answer_policy="ask_clarification")) == "ask_clarification"


def test_route_out_of_scope_direct() -> None:
    assert route_chat(_c(intent_family="out_of_scope", task_type="other", answer_policy="direct_response")) == "direct_response"


def test_route_transform() -> None:
    assert (
        route_chat(
            _c(
                intent_family="answer_transform",
                task_type="summarize",
                context_relation="refers_previous_answer",
                answer_policy="transform_previous_answer",
            )
        )
        == "transform_previous_answer"
    )


def test_route_correction_reverify() -> None:
    assert (
        route_chat(
            _c(
                intent_family="correction",
                task_type="verify_again",
                context_relation="refers_previous_answer",
                answer_policy="reuse_previous_evidence",
            )
        )
        == "reverify_previous_answer"
    )


def test_route_followup_reuse_evidence() -> None:
    assert (
        route_chat(
            _c(
                intent_family="follow_up",
                task_type="citation_explanation",
                context_relation="follow_up",
                answer_policy="reuse_previous_evidence",
            )
        )
        == "contextual_answer"
    )


def test_route_followup_history() -> None:
    assert (
        route_chat(
            _c(
                intent_family="follow_up",
                task_type="causal",
                context_relation="follow_up",
                resolved_query="Nguyên nhân Hiệp định Genève 1954?",
                answer_policy="adaptive_research",
            )
        )
        == "history_pipeline"
    )


def test_route_history_pipeline() -> None:
    assert (
        route_chat(
            _c(
                intent_family="history_query",
                task_type="factoid",
                answer_policy="fast_grounded",
            )
        )
        == "history_pipeline"
    )


def test_route_source_query_history() -> None:
    assert (
        route_chat(
            _c(
                intent_family="source_query",
                task_type="source_lookup",
                answer_policy="adaptive_research",
            )
        )
        == "history_pipeline"
    )
