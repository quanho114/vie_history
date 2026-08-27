from datetime import datetime

from app.agents.conversation_gateway.freshness_gate import assess_freshness


def test_current_year_requires_web_verification() -> None:
    result = assess_freshness("World Cup năm 2026", now=datetime(2026, 8, 27))

    assert result.kind == "current"
    assert result.requires_web is True
    assert result.reason == "explicit_current_year"


def test_latest_request_requires_web_verification() -> None:
    result = assess_freshness("tin mới nhất về World Cup", now=datetime(2026, 8, 27))

    assert result.kind == "latest"
    assert result.requires_web is True


def test_historical_year_does_not_require_web() -> None:
    result = assess_freshness("Hiệp định Genève năm 1954", now=datetime(2026, 8, 27))

    assert result.kind == "historical"
    assert result.requires_web is False


async def test_preflight_forces_web_before_ambiguity_resolution() -> None:
    from app.agents.conversation_gateway.preflight import assess_preflight

    decision = await assess_preflight("năm 2026 nè", "factoid")

    assert decision.action == "web_required"
    assert decision.web_query == "năm 2026 nè"


def test_future_year_requires_web_verification() -> None:
    result = assess_freshness("sự kiện năm 2030", now=datetime(2026, 8, 27))

    assert result.kind == "future"
    assert result.requires_web is True


def test_temporally_unspecified_query_is_unknown() -> None:
    result = assess_freshness("giải thích chiến dịch Điện Biên Phủ")

    assert result.kind == "unknown"
    assert result.requires_web is False


async def test_selected_candidate_bypasses_reclassification() -> None:
    from app.agents.conversation_gateway.preflight import assess_preflight

    decision = await assess_preflight(
        "kể về trận đó",
        routing_context={"family_id": "bach-dang", "candidate_id": "bach-dang-1288"},
    )

    assert decision.action == "proceed"
    assert "bach-dang-1288" in (decision.enriched_query or "")


async def test_stale_candidate_context_is_rejected() -> None:
    from app.agents.conversation_gateway.preflight import assess_preflight

    decision = await assess_preflight(
        "kể về trận đó",
        routing_context={"family_id": "bach-dang", "candidate_id": "missing"},
    )

    assert decision.action == "refuse"
    assert decision.reason == "invalid_routing_context"
