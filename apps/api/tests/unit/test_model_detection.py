"""Tests for explicit credentials in model detection."""

from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.api.routes.auth import DetectModelsRequest, detect_models
from app.models.user import User


@pytest.mark.asyncio
@pytest.mark.parametrize("submitted_key", ["", "   ", "••••••••", "********"])
async def test_detect_models_requires_key_from_current_request(submitted_key: str) -> None:
    user = User(
        id="user-001",
        email="test@example.com",
        username="test-user",
        hashed_password="unused",
        role="user",
        settings={"router_key": "previously-saved-key"},
    )
    request = DetectModelsRequest(
        provider="9router",
        api_key=submitted_key,
        base_url="http://localhost:20128/v1",
    )

    with patch("app.api.routes.auth.httpx.AsyncClient") as async_client:
        with pytest.raises(HTTPException) as exc_info:
            await detect_models(request, user)

    assert exc_info.value.status_code == 400
    assert "API key" in str(exc_info.value.detail)
    async_client.assert_not_called()

