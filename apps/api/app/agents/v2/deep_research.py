"""Experimental deep research mode kept behind ENABLE_DEEP_RESEARCH."""

from __future__ import annotations

from typing import Any


def resolve_deep_mode(requested_mode: str, *, enabled: bool) -> dict[str, Any]:
    if requested_mode == "deep" and not enabled:
        return {
            "requested_mode": "deep",
            "executed_mode": "adaptive",
            "fallback_reason": "deep_research_disabled",
        }
    return {"requested_mode": requested_mode, "executed_mode": requested_mode, "fallback_reason": None}
