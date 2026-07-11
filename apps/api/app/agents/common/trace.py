"""Bounded structured execution trace helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def append_trace(
    trace: list[dict[str, Any]],
    *,
    event: str,
    status: str = "success",
    details: dict[str, Any] | None = None,
    max_events: int = 50,
) -> list[dict[str, Any]]:
    updated = [
        *trace,
        {
            "event": event,
            "status": status,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "details": details or {},
        },
    ]
    return updated[-max_events:]
