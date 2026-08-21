"""Best-effort gateway metrics recording."""

from __future__ import annotations

from app.agents.conversation_gateway.schema import ChatClassification, WorkflowId


def record_gateway(classification: ChatClassification, workflow: WorkflowId) -> None:
    try:
        from app.core.metrics import GATEWAY_FALLBACK_TOTAL, GATEWAY_TOTAL, WORKFLOW_TOTAL

        GATEWAY_TOTAL.labels(
            intent_family=classification.intent_family,
            answer_policy=classification.answer_policy,
            source=classification.source,
        ).inc()
        WORKFLOW_TOTAL.labels(workflow=workflow).inc()
        if classification.source == "fallback":
            GATEWAY_FALLBACK_TOTAL.labels(reason=classification.reason_code or "unknown").inc()
    except Exception:
        pass


def record_history_pipeline(complexity_mode: str) -> None:
    try:
        from app.core.metrics import HISTORY_PIPELINE_TOTAL

        HISTORY_PIPELINE_TOTAL.labels(complexity_mode=complexity_mode).inc()
    except Exception:
        pass
