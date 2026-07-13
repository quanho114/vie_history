from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.api.routes.query import (
    _is_followup_search_query,
    _is_retry_query,
    _is_reusable_history_query,
    resolve_effective_query,
)


def test_retry_query_detection() -> None:
    assert _is_retry_query("lại đi")
    assert _is_retry_query(" thử lại ")
    assert _is_retry_query("retry")
    assert not _is_retry_query("Chiến dịch Hồ Chí Minh gồm những nội dung gì")


def test_followup_search_query_detection() -> None:
    assert _is_followup_search_query("chào bạn search web lại xem")
    assert _is_followup_search_query("tìm trên web lại xem")
    assert not _is_followup_search_query("Chiến dịch Hồ Chí Minh gồm những nội dung gì")


def test_reusable_history_query_requires_history_signal() -> None:
    assert _is_reusable_history_query("chiến dịch hồ chí minh gồm những nội dung gì")
    assert _is_reusable_history_query("so sánh chiến tranh thế giới thứ nhất và chiến tranh thế giới thứ hai")
    assert not _is_reusable_history_query("chào bạn")
    assert not _is_reusable_history_query("lại đi")
    assert not _is_reusable_history_query("chào bạn search web lại xem")


@pytest.mark.asyncio
async def test_resolve_effective_query_uses_previous_history_query(monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", False)

    class Result:
        def scalars(self):
            return self

        def all(self):
            return [
                "lại đi",
                "chào bạn nha",
                "chiến dịch hồ chí minh có những nội dung gif v",
            ]

    db = AsyncMock()
    db.execute.return_value = Result()

    effective = await resolve_effective_query("lại đi", "session-1", db)

    assert effective == "chiến dịch hồ chí minh có những nội dung gif v"


@pytest.mark.asyncio
async def test_resolve_followup_search_uses_previous_history_query(monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", False)

    class Result:
        def scalars(self):
            return self

        def all(self):
            return [
                "chào bạn search web lại xem",
                "tui muốn so sánh chiến tranh thế giới thứ nhất và chiến tranh thế giới thứ hai",
            ]

    db = AsyncMock()
    db.execute.return_value = Result()

    effective = await resolve_effective_query("chào bạn search web lại xem", "session-1", db)

    assert "chiến tranh thế giới thứ nhất" in effective
    assert "web_search" in effective


@pytest.mark.asyncio
async def test_gateway_enabled_skips_route_level_rewrite(monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.settings.ENABLE_CONVERSATION_GATEWAY", True)
    db = AsyncMock()
    effective = await resolve_effective_query("làm lại", "session-1", db)
    assert effective == "làm lại"
    db.execute.assert_not_called()
