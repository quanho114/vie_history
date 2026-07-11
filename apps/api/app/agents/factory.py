"""Architecture selection for rollback-safe agent rollout."""

from __future__ import annotations

from typing import Any

from app.core.config import settings

_agent_graph_override: Any | None = None


def architecture_version() -> str:
    return "v2" if settings.AGENT_ARCH_V2 else "v1"


def create_legacy_orchestrator(*, enable_safety: bool = True, **kwargs: Any):
    from app.agents.v1.orchestrator import AgentOrchestrator

    return AgentOrchestrator(enable_safety=enable_safety, **kwargs)


def get_agent_graph():
    if _agent_graph_override is not None:
        return _agent_graph_override
    if settings.AGENT_ARCH_V2:
        from app.agents.v2.workflow import agent_graph
    else:
        from app.agents.v1.workflow import agent_graph
    return agent_graph


def set_agent_graph(graph: Any | None) -> None:
    """Install an application-lifespan-managed graph/checkpointer."""
    global _agent_graph_override
    _agent_graph_override = graph
