"""Stable public result contract and architecture adapters."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from typing import Any, Literal, Mapping


@dataclass(slots=True)
class PublicAgentResult:
    answer: str
    citations: list[dict[str, Any]]
    mode: str
    trace: dict[str, Any]
    intent: str = ""
    chunks: list[dict[str, Any]] | None = None
    safety_info: dict[str, Any] = field(default_factory=dict)
    architecture_version: Literal["v1", "v2"] = "v1"
    requested_mode: str | None = None
    executed_mode: str | None = None
    fallback_reason: str | None = None


def _as_mapping(result: Any) -> Mapping[str, Any]:
    if isinstance(result, Mapping):
        return result
    if is_dataclass(result):
        return asdict(result)
    return vars(result)


def adapt_result(result: Any, *, architecture_version: Literal["v1", "v2"]) -> PublicAgentResult:
    """Convert internal V1/V2 output without changing the HTTP/SSE surface."""
    data = _as_mapping(result)
    return PublicAgentResult(
        answer=str(data.get("answer") or data.get("final_answer") or ""),
        citations=list(data.get("citations") or []),
        mode=str(data.get("mode") or data.get("execution_mode") or "adaptive"),
        trace=dict(data.get("trace") or {}),
        intent=str(data.get("intent") or ""),
        chunks=data.get("chunks"),
        safety_info=dict(data.get("safety_info") or {}),
        architecture_version=architecture_version,
        requested_mode=data.get("requested_mode"),
        executed_mode=data.get("executed_mode"),
        fallback_reason=data.get("fallback_reason"),
    )
