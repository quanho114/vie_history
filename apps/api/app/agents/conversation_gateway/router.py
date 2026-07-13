from __future__ import annotations

from app.agents.conversation_gateway.schema import ChatClassification, WorkflowId


def route_chat(result: ChatClassification) -> WorkflowId:
    if result.intent_family == "unsafe":
        return "safe_refusal"
    if result.intent_family == "unclear":
        return "ask_clarification"
    if result.intent_family == "out_of_scope":
        return "direct_response"
    if result.intent_family in {"social", "system_help", "feedback"}:
        return "direct_response"
    if result.intent_family == "answer_transform":
        return "transform_previous_answer"
    if result.intent_family == "correction":
        return "reverify_previous_answer"
    if result.intent_family == "follow_up":
        if result.answer_policy == "reuse_previous_evidence":
            return "contextual_answer"
        return "history_pipeline"
    if result.intent_family in {"history_query", "source_query"}:
        return "history_pipeline"
    return "scope_response"
