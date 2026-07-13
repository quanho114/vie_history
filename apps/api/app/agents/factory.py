"""Agent graph factory — V2 AdaptiveGraphRunner is the sole runtime."""

from __future__ import annotations

from typing import Any

_agent_graph_override: Any | None = None


def architecture_version() -> str:
    return "v2"


def get_agent_graph():
    if _agent_graph_override is not None:
        return _agent_graph_override
    from app.agents.v2.workflow import agent_graph

    return agent_graph


def set_agent_graph(graph: Any | None) -> None:
    """Install an application-lifespan-managed graph/runner."""
    global _agent_graph_override
    _agent_graph_override = graph
