"""Regression tests for intentionally pruned MVP API modules."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/wiki/pages/some-slug/context",
        "/api/v1/timeline/events",
        "/api/v1/graph/nodes",
        "/api/v1/brain/jobs",
        "/api/v1/admin/users",
        "/api/v1/mcp",
    ],
)
async def test_pruned_mvp_endpoints_are_not_public_routes(path: str) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.get(path)

    assert response.status_code == 404
