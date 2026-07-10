import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.services.llm.client import OpenAICompatibleClient

@pytest.mark.asyncio
async def test_openai_compatible_client_auto_detect_model():
    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="http://localhost:20128/v1",
        model="auto"
    )
    
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "data": [
            {"id": "detected-model-123"},
            {"id": "other-model"}
        ]
    }
    
    mock_client = AsyncMock()
    mock_client.get.return_value = mock_response
    
    mock_context_manager = AsyncMock()
    mock_context_manager.__aenter__.return_value = mock_client
    
    with patch("httpx.AsyncClient", return_value=mock_context_manager):
        resolved = await client._resolve_model()
        assert resolved == "detected-model-123"
        mock_client.get.assert_called_once_with(
            "http://localhost:20128/v1/models",
            headers={"Authorization": "Bearer test-key"}
        )

@pytest.mark.asyncio
async def test_openai_compatible_client_explicit_model():
    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="http://localhost:20128/v1",
        model="explicit-model"
    )
    
    resolved = await client._resolve_model()
    assert resolved == "explicit-model"

@pytest.mark.asyncio
async def test_openai_compatible_client_auto_detect_fallback():
    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="http://localhost:20128/v1",
        model="auto"
    )
    
    # Simulate a network/endpoint failure
    with patch("httpx.AsyncClient", side_effect=Exception("Connection refused")):
        resolved = await client._resolve_model()
        assert resolved == "gpt-4o"


@pytest.mark.asyncio
async def test_openai_compatible_stream_suppresses_reasoning_until_answer():
    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="http://localhost:20128/v1",
        model="qwen-web/qwen3.7-max"
    )

    stream_lines = [
        'data: {"choices":[{"delta":{"reasoning_content":"Đang suy nghĩ"},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"content":"Xin chào"},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"content":" bạn"},"finish_reason":"stop"}]}',
        "data: [DONE]",
    ]

    class MockStreamResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            for line in stream_lines:
                yield line

    class MockStreamContext:
        async def __aenter__(self):
            return MockStreamResponse()

        async def __aexit__(self, exc_type, exc, tb):
            return None

    class MockAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        def stream(self, *args, **kwargs):
            return MockStreamContext()

    with patch("httpx.AsyncClient", return_value=MockAsyncClient()):
        tokens = [token.text async for token in client.astream("chào bạn")]

    assert tokens == ["Xin chào", " bạn", ""]


@pytest.mark.asyncio
async def test_openai_compatible_qwen_stream_requests_no_think_mode():
    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="http://localhost:20128/v1",
        model="qwen-web/qwen3.7-max"
    )
    captured_payload = {}

    class MockStreamResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}]}'

    class MockStreamContext:
        async def __aenter__(self):
            return MockStreamResponse()

        async def __aexit__(self, exc_type, exc, tb):
            return None

    class MockAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        def stream(self, *args, **kwargs):
            captured_payload.update(kwargs["json"])
            return MockStreamContext()

    with patch("httpx.AsyncClient", return_value=MockAsyncClient()):
        tokens = [token.text async for token in client.astream("chào bạn")]

    assert tokens == ["OK", ""]
    assert captured_payload["messages"][-1]["content"].endswith("/no_think")
