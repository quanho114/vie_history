import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.exceptions import LLMInvocationError
from app.services.agent.safety.circuit_breaker import CircuitBreakerOpenError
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


@pytest.mark.asyncio
async def test_generate_isolates_circuit_breakers_by_endpoint_and_model():
    breaker_names = []

    class SuccessfulBreaker:
        async def execute(self, operation, fallback=None):
            return "ok"

    def get_breaker(name):
        breaker_names.append(name)
        return SuccessfulBreaker()

    first = OpenAICompatibleClient(
        api_key="test-key",
        base_url="http://localhost:20128/v1",
        model="model-a",
    )
    second = OpenAICompatibleClient(
        api_key="test-key",
        base_url="http://localhost:20128/v1",
        model="model-b",
    )
    third = OpenAICompatibleClient(
        api_key="test-key",
        base_url="http://localhost:30128/v1",
        model="model-a",
    )

    with patch("app.services.llm.client._get_circuit_breaker", side_effect=get_breaker):
        assert await first.generate("hello") == "ok"
        assert await second.generate("hello") == "ok"
        assert await third.generate("hello") == "ok"

    assert len(breaker_names) == 3
    assert len(set(breaker_names)) == 3
    assert "model-a" in breaker_names[0]
    assert "model-b" in breaker_names[1]


@pytest.mark.asyncio
async def test_generate_isolates_circuit_breakers_by_api_key():
    breaker_names = []

    class SuccessfulBreaker:
        async def execute(self, operation, fallback=None):
            return "ok"

    def get_breaker(name):
        breaker_names.append(name)
        return SuccessfulBreaker()

    first = OpenAICompatibleClient(
        api_key="first-user-key",
        base_url="http://localhost:20128/v1",
        model="shared-model",
    )
    second = OpenAICompatibleClient(
        api_key="second-user-key",
        base_url="http://localhost:20128/v1",
        model="shared-model",
    )

    with patch("app.services.llm.client._get_circuit_breaker", side_effect=get_breaker):
        assert await first.generate("hello") == "ok"
        assert await second.generate("hello") == "ok"

    assert len(breaker_names) == 2
    assert breaker_names[0] != breaker_names[1]
    assert "first-user-key" not in breaker_names[0]
    assert "second-user-key" not in breaker_names[1]


@pytest.mark.asyncio
async def test_generate_raises_typed_error_when_circuit_is_open():
    class OpenBreaker:
        async def execute(self, operation, fallback=None):
            raise CircuitBreakerOpenError("circuit is open")

    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="http://localhost:20128/v1",
        model="model-a",
    )

    with patch("app.services.llm.client._get_circuit_breaker", return_value=OpenBreaker()):
        with pytest.raises(LLMInvocationError) as exc_info:
            await client.generate("hello")

    assert exc_info.value.details["cause_type"] == "CircuitBreakerOpenError"
