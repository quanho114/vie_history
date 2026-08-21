"""Shared handler result contract."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class GatewayHandlerResult:
    answer: str
    citations: list[dict[str, Any]] = field(default_factory=list)
    mode: str = "gateway"
    intent: str = ""
    trace: dict[str, Any] = field(default_factory=dict)
    chunks: list[dict[str, Any]] | None = None
