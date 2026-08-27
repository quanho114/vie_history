"""Freshness classification for web-required queries."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Literal


FreshnessKind = Literal["historical", "current", "future", "latest", "unknown"]

_LATEST_SIGNALS = (
    "mới nhất",
    "mới đây",
    "gần đây",
    "hiện tại",
    "hôm nay",
    "bây giờ",
    "latest",
    "recent",
    "today",
    "now",
    "current",
)
_YEAR_PATTERN = re.compile(r"(?<!\d)(1\d{3}|20\d{2})(?!\d)")


@dataclass(frozen=True)
class FreshnessAssessment:
    """Validated temporal status used by the routing gate."""

    kind: FreshnessKind
    requires_web: bool
    reason: str
    web_query: str | None = None


def assess_freshness(query: str, *, now: datetime | None = None) -> FreshnessAssessment:
    """Classify whether a query requires current external evidence."""
    normalized = " ".join((query or "").casefold().split())
    current_time = now or datetime.now()

    if any(signal in normalized for signal in _LATEST_SIGNALS):
        return FreshnessAssessment(
            kind="latest",
            requires_web=True,
            reason="relative_current_request",
            web_query=query.strip(),
        )

    years = [int(year) for year in _YEAR_PATTERN.findall(normalized)]
    if not years:
        return FreshnessAssessment(kind="unknown", requires_web=False, reason="no_temporal_signal")

    latest_year = max(years)
    if latest_year > current_time.year:
        kind: FreshnessKind = "future"
        reason = "explicit_future_year"
    elif latest_year == current_time.year:
        kind = "current"
        reason = "explicit_current_year"
    else:
        kind = "historical"
        reason = "explicit_historical_year"

    return FreshnessAssessment(
        kind=kind,
        requires_web=kind in {"current", "future"},
        reason=reason,
        web_query=query.strip() if kind in {"current", "future"} else None,
    )
