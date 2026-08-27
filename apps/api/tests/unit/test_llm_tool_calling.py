"""Unit tests for LLM tool calling and generate_with_tools support."""

import json
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from app.services.llm.client import (
    BaseLLMClient,
    LLMClient,
    MockLLMClient,
    OpenAICompatibleClient,
    AnthropicClient,
    OllamaClient,
    get_llm_client,
)


@pytest.fixture
def sample_tools() -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": "search_history",
                "description": "Tìm kiếm tư liệu lịch sử Việt Nam",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Từ khóa tìm kiếm"},
                        "top_k": {"type": "integer", "default": 5},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "timeline_search",
                "description": "Tra cứu dòng thời gian và niên đại",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "entity": {"type": "string"},
                        "start_year": {"type": "integer"},
                        "end_year": {"type": "integer"},
                    },
                    "required": ["entity"],
                },
            },
        },
    ]


class TestMockLLMClientToolCalling:
    """Tests for MockLLMClient tool calling behavior."""

    @pytest.mark.asyncio
    async def test_mock_provider_returns_tool_calls_on_initial_query(self, sample_tools):
        client = MockLLMClient()
        messages = [
            {"role": "user", "content": "Tìm kiếm tư liệu về chiến thắng Bạch Đằng 938"}
        ]

        response = await client.generate_with_tools(
            messages=messages,
            tools=sample_tools,
            temperature=0.1,
        )

        assert isinstance(response, dict)
        assert response["finish_reason"] == "tool_calls"
        assert response["content"] is None
        assert response["thought"] is not None
        assert "Bạch Đằng" in response["thought"] or "tìm kiếm" in response["thought"].lower()
        assert len(response["tool_calls"]) == 1

        tool_call = response["tool_calls"][0]
        assert tool_call["name"] == "search_history"
        assert "query" in tool_call["args"]
        assert "Bạch Đằng" in tool_call["args"]["query"]

    @pytest.mark.asyncio
    async def test_mock_provider_selects_timeline_tool_for_timeline_queries(self, sample_tools):
        client = MockLLMClient()
        messages = [
            {"role": "user", "content": "Mốc thời gian và năm diễn ra khởi nghĩa Lam Sơn"}
        ]

        response = await client.generate_with_tools(
            messages=messages,
            tools=sample_tools,
        )

        assert response["finish_reason"] == "tool_calls"
        assert len(response["tool_calls"]) == 1
        assert response["tool_calls"][0]["name"] == "timeline_search"

    @pytest.mark.asyncio
    async def test_mock_provider_selects_entity_graph_tool_for_relation_queries(self, sample_tools):
        client = MockLLMClient()
        tools = sample_tools + [
            {
                "type": "function",
                "function": {
                    "name": "entity_graph",
                    "description": "Tra cứu mối quan hệ phả hệ",
                    "parameters": {"type": "object", "properties": {"entity": {"type": "string"}}},
                },
            }
        ]
        messages = [{"role": "user", "content": "Mối quan hệ nhân vật và gia phả vua Quang Trung"}]

        response = await client.generate_with_tools(
            messages=messages,
            tools=tools,
        )

        assert response["finish_reason"] == "tool_calls"
        assert len(response["tool_calls"]) == 1
        assert response["tool_calls"][0]["name"] == "entity_graph"

    @pytest.mark.asyncio
    async def test_mock_provider_returns_final_text_after_tool_observation(self, sample_tools):
        client = MockLLMClient()
        messages = [
            {"role": "user", "content": "Điện Biên Phủ"},
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "call_mock_1",
                        "type": "function",
                        "function": {"name": "search_history", "arguments": '{"query": "Điện Biên Phủ"}'},
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call_mock_1",
                "content": "Tài liệu lịch sử về chiến dịch Điện Biên Phủ năm 1954...",
            },
        ]

        response = await client.generate_with_tools(
            messages=messages,
            tools=sample_tools,
        )

        assert response["finish_reason"] == "stop"
        assert response["tool_calls"] == []
        assert response["content"] is not None
        assert "Điện Biên Phủ" in response["content"]
        assert response["thought"] is not None

    @pytest.mark.asyncio
    async def test_mock_provider_returns_final_text_when_no_tools_provided(self):
        client = MockLLMClient()
        messages = [{"role": "user", "content": "Cách mạng tháng Tám"}]

        response = await client.generate_with_tools(
            messages=messages,
            tools=[],
        )

        assert response["finish_reason"] == "stop"
        assert response["tool_calls"] == []
        assert response["content"] is not None
        assert "Cách mạng tháng Tám" in response["content"]

    @pytest.mark.asyncio
    async def test_mock_provider_queued_responses(self, sample_tools):
        client = MockLLMClient()
        client.add_mock_tool_response(
            thought="Step 1 reasoning",
            tool_calls=[{"id": "call_custom_1", "name": "search_history", "args": {"query": "custom query"}}],
            finish_reason="tool_calls",
        )
        client.add_mock_tool_response(
            thought="Step 2 reasoning",
            tool_calls=[],
            content="Final answer from custom mock queue",
            finish_reason="stop",
        )

        # Turn 1
        resp1 = await client.generate_with_tools(
            messages=[{"role": "user", "content": "Custom test"}],
            tools=sample_tools,
        )
        assert resp1["thought"] == "Step 1 reasoning"
        assert resp1["tool_calls"][0]["name"] == "search_history"
        assert resp1["finish_reason"] == "tool_calls"

        # Turn 2
        resp2 = await client.generate_with_tools(
            messages=[{"role": "user", "content": "Custom test"}],
            tools=sample_tools,
        )
        assert resp2["thought"] == "Step 2 reasoning"
        assert resp2["content"] == "Final answer from custom mock queue"
        assert resp2["finish_reason"] == "stop"


class TestOpenAICompatibleClientToolCalling:
    """Tests for OpenAICompatibleClient tool calling parsing."""

    @pytest.mark.asyncio
    async def test_openai_client_parses_single_tool_call(self, sample_tools):
        client = OpenAICompatibleClient(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
            model="gpt-4o",
        )

        mock_payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_12345",
                                "type": "function",
                                "function": {
                                    "name": "search_history",
                                    "arguments": json.dumps({"query": "Chiến thắng Bạch Đằng 938", "top_k": 5}),
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_payload

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_http_client

        with patch("httpx.AsyncClient", return_value=mock_cm):
            result = await client.generate_with_tools(
                messages=[{"role": "user", "content": "Bạch Đằng 938"}],
                tools=sample_tools,
                temperature=0.1,
                system="Bạn là trợ lý lịch sử",
            )

        assert result["finish_reason"] == "tool_calls"
        assert result["content"] is None
        assert len(result["tool_calls"]) == 1
        assert result["tool_calls"][0] == {
            "id": "call_12345",
            "name": "search_history",
            "args": {"query": "Chiến thắng Bạch Đằng 938", "top_k": 5},
        }

        # Verify system message was prepended
        sent_body = mock_http_client.post.call_args[1]["json"]
        assert sent_body["messages"][0] == {"role": "system", "content": "Bạn là trợ lý lịch sử"}
        assert sent_body["tools"] == sample_tools
        assert sent_body["tool_choice"] == "auto"

    @pytest.mark.asyncio
    async def test_openai_client_parses_multiple_tool_calls(self, sample_tools):
        client = OpenAICompatibleClient(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
            model="gpt-4o",
        )

        mock_payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "search_history",
                                    "arguments": '{"query": "Trần Hưng Đạo"}',
                                },
                            },
                            {
                                "id": "call_2",
                                "type": "function",
                                "function": {
                                    "name": "timeline_search",
                                    "arguments": '{"entity": "Nhà Trần", "start_year": 1225, "end_year": 1400}',
                                },
                            },
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_payload

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_http_client

        with patch("httpx.AsyncClient", return_value=mock_cm):
            result = await client.generate_with_tools(
                messages=[{"role": "user", "content": "Trần Hưng Đạo và nhà Trần"}],
                tools=sample_tools,
            )

        assert len(result["tool_calls"]) == 2
        assert result["tool_calls"][0]["name"] == "search_history"
        assert result["tool_calls"][0]["args"] == {"query": "Trần Hưng Đạo"}
        assert result["tool_calls"][1]["name"] == "timeline_search"
        assert result["tool_calls"][1]["args"] == {
            "entity": "Nhà Trần",
            "start_year": 1225,
            "end_year": 1400,
        }

    @pytest.mark.asyncio
    async def test_openai_client_extracts_thought_from_think_tags(self, sample_tools):
        client = OpenAICompatibleClient(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
            model="qwen-2.5-72b",
        )

        mock_payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "<think>Tôi cần giải thích về khởi nghĩa Hai Bà Trưng vào năm 40.</think>Khởi nghĩa Hai Bà Trưng nổ ra năm 40 sau Công nguyên.",
                    },
                    "finish_reason": "stop",
                }
            ]
        }

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_payload

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_http_client

        with patch("httpx.AsyncClient", return_value=mock_cm):
            result = await client.generate_with_tools(
                messages=[{"role": "user", "content": "Hai Bà Trưng"}],
                tools=sample_tools,
            )

        assert result["thought"] == "Tôi cần giải thích về khởi nghĩa Hai Bà Trưng vào năm 40."
        assert result["content"] == "Khởi nghĩa Hai Bà Trưng nổ ra năm 40 sau Công nguyên."
        assert result["tool_calls"] == []
        assert result["finish_reason"] == "stop"

    @pytest.mark.asyncio
    async def test_openai_client_extracts_reasoning_content_field(self, sample_tools):
        client = OpenAICompatibleClient(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
            model="deepseek-r1",
        )

        mock_payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "reasoning_content": "DeepSeek R1 reasoning chain here",
                        "content": "Câu trả lời cuối cùng",
                    },
                    "finish_reason": "stop",
                }
            ]
        }

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_payload

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_http_client

        with patch("httpx.AsyncClient", return_value=mock_cm):
            result = await client.generate_with_tools(
                messages=[{"role": "user", "content": "Test"}],
                tools=sample_tools,
            )

        assert result["thought"] == "DeepSeek R1 reasoning chain here"
        assert result["content"] == "Câu trả lời cuối cùng"
        assert result["finish_reason"] == "stop"
    @pytest.mark.asyncio
    async def test_openai_client_handles_no_tool_calls_and_returns_content(self, sample_tools):
        client = OpenAICompatibleClient(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
            model="gpt-4o",
        )

        mock_payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Đây là câu trả lời trực tiếp không cần công cụ.",
                        "tool_calls": None,
                    },
                    "finish_reason": "stop",
                }
            ]
        }

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_payload

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_http_client

        with patch("httpx.AsyncClient", return_value=mock_cm):
            result = await client.generate_with_tools(
                messages=[{"role": "user", "content": "Chào bạn"}],
                tools=sample_tools,
            )

        assert result["finish_reason"] == "stop"
        assert result["tool_calls"] == []
        assert result["content"] == "Đây là câu trả lời trực tiếp không cần công cụ."



class TestMalformedToolCallHandling:
    """Tests for handling malformed tool call JSON arguments gracefully."""

    @pytest.mark.asyncio
    async def test_handles_unclosed_json_arguments_via_parser(self, sample_tools):
        client = OpenAICompatibleClient(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
            model="gpt-4o",
        )

        # Unclosed JSON (common streaming/token truncation quirk)
        unclosed_json = '{"query": "Chiến dịch Tây Nguyên", "top_k": 5'

        mock_payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_bad_json",
                                "type": "function",
                                "function": {
                                    "name": "search_history",
                                    "arguments": unclosed_json,
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_payload

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_http_client

        with patch("httpx.AsyncClient", return_value=mock_cm):
            # Should not raise exception
            result = await client.generate_with_tools(
                messages=[{"role": "user", "content": "Chiến dịch Tây Nguyên"}],
                tools=sample_tools,
            )

        assert len(result["tool_calls"]) == 1
        tc = result["tool_calls"][0]
        assert tc["name"] == "search_history"
        assert isinstance(tc["args"], dict)
        assert tc["args"].get("query") == "Chiến dịch Tây Nguyên" or "raw_arguments" in tc["args"]

    @pytest.mark.asyncio
    async def test_handles_completely_invalid_arguments_string(self, sample_tools):
        client = OpenAICompatibleClient(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
            model="gpt-4o",
        )

        mock_payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_invalid",
                                "type": "function",
                                "function": {
                                    "name": "search_history",
                                    "arguments": "NOT_JSON_AT_ALL",
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_payload

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_http_client

        with patch("httpx.AsyncClient", return_value=mock_cm):
            result = await client.generate_with_tools(
                messages=[{"role": "user", "content": "Test"}],
                tools=sample_tools,
            )

        assert len(result["tool_calls"]) == 1
        tc = result["tool_calls"][0]
        assert tc["name"] == "search_history"
        assert isinstance(tc["args"], dict)
        assert "raw_arguments" in tc["args"]
        assert tc["args"]["raw_arguments"] == "NOT_JSON_AT_ALL"
    @pytest.mark.asyncio
    async def test_handles_empty_and_dict_arguments(self, sample_tools):
        client = OpenAICompatibleClient(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
            model="gpt-4o",
        )

        mock_payload = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_empty_args",
                                "type": "function",
                                "function": {
                                    "name": "search_history",
                                    "arguments": "",
                                },
                            },
                            {
                                "id": "call_dict_args",
                                "type": "function",
                                "function": {
                                    "name": "timeline_search",
                                    "arguments": {"entity": "Lê Lợi", "start_year": 1418},
                                },
                            },
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_payload

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_http_client

        with patch("httpx.AsyncClient", return_value=mock_cm):
            result = await client.generate_with_tools(
                messages=[{"role": "user", "content": "Test"}],
                tools=sample_tools,
            )

        assert len(result["tool_calls"]) == 2
        assert result["tool_calls"][0]["args"] == {}
        assert result["tool_calls"][1]["args"] == {"entity": "Lê Lợi", "start_year": 1418}



class TestOtherProvidersToolCalling:
    """Tests for AnthropicClient and OllamaClient generate_with_tools."""

    @pytest.mark.asyncio
    async def test_anthropic_client_parses_tool_use(self, sample_tools):
        client = AnthropicClient()

        mock_payload = {
            "content": [
                {"type": "thinking", "thinking": "Cần tra cứu tư liệu..."},
                {
                    "type": "tool_use",
                    "id": "toolu_01ABC",
                    "name": "search_history",
                    "input": {"query": "Nguyễn Huệ Quang Trung"},
                },
            ],
            "stop_reason": "tool_use",
        }

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_payload

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_http_client

        with patch("httpx.AsyncClient", return_value=mock_cm):
            result = await client.generate_with_tools(
                messages=[{"role": "user", "content": "Quang Trung"}],
                tools=sample_tools,
            )

        assert result["thought"] == "Cần tra cứu tư liệu..."
        assert result["finish_reason"] == "tool_calls"
        assert len(result["tool_calls"]) == 1
        assert result["tool_calls"][0] == {
            "id": "toolu_01ABC",
            "name": "search_history",
            "args": {"query": "Nguyễn Huệ Quang Trung"},
        }

    @pytest.mark.asyncio
    async def test_ollama_client_parses_tool_calls(self, sample_tools):
        client = OllamaClient(base_url="http://localhost:11434", model="llama3.1")

        mock_payload = {
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "function": {
                            "name": "search_history",
                            "arguments": {"query": "Chiến tranh Vệ quốc"},
                        }
                    }
                ],
            }
        }

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_payload

        mock_http_client = AsyncMock()
        mock_http_client.post.return_value = mock_response

        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_http_client

        with patch("httpx.AsyncClient", return_value=mock_cm):
            result = await client.generate_with_tools(
                messages=[{"role": "user", "content": "Chiến tranh"}],
                tools=sample_tools,
            )

        assert result["finish_reason"] == "tool_calls"
        assert len(result["tool_calls"]) == 1
        assert result["tool_calls"][0]["name"] == "search_history"
        assert result["tool_calls"][0]["args"] == {"query": "Chiến tranh Vệ quốc"}

    def test_llm_client_alias_and_interface(self):
        assert issubclass(MockLLMClient, BaseLLMClient)
        assert issubclass(OpenAICompatibleClient, BaseLLMClient)
        assert issubclass(AnthropicClient, BaseLLMClient)
        assert issubclass(OllamaClient, BaseLLMClient)
        assert LLMClient is BaseLLMClient
    def test_get_llm_client_mock_provider(self):
        from app.core.context import active_provider_var
        token = active_provider_var.set("mock")
        try:
            client = get_llm_client()
            assert isinstance(client, MockLLMClient)
            assert hasattr(client, "generate_with_tools")
        finally:
            active_provider_var.reset(token)
