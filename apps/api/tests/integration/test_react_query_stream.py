"""Integration tests for ReAct Agent Query & Streaming Routes."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.agents.react.tools import ToolResult
from app.core.config import settings
from app.main import app
from app.models.session import Session
from app.models.user import User
from app.services.llm.client import BaseLLMClient


class MockLLMClientForTest(BaseLLMClient):
    """Configurable mock LLM client for testing ReAct execution scenarios."""

    def __init__(
        self,
        responses: list[dict[str, Any]] | None = None,
        generate_response: str = "Câu trả lời tổng hợp mô phỏng.",
    ) -> None:
        self.responses = list(responses or [])
        self.generate_response = generate_response
        self.generate_calls: list[dict[str, Any]] = []
        self.generate_with_tools_calls: list[dict[str, Any]] = []

    async def astream(self, prompt: str, **kwargs: Any):
        yield self.generate_response

    async def generate(self, prompt: str, **kwargs: Any) -> str:
        self.generate_calls.append({"prompt": prompt, "kwargs": kwargs})
        return self.generate_response

    async def generate_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float = 0.1,
        system: str | None = None,
    ) -> dict[str, Any]:
        self.generate_with_tools_calls.append({
            "messages": messages,
            "tools": tools,
            "temperature": temperature,
            "system": system,
        })
        if self.responses:
            return self.responses.pop(0)
        return {
            "thought": "Mặc định không có phản hồi cấu hình.",
            "tool_calls": [],
            "content": "Câu trả lời mặc định.",
            "finish_reason": "stop",
        }


class MockDBResult:
    def __init__(self, value: Any = None):
        self.value = value

    def scalar_one_or_none(self) -> Any:
        return self.value

    def scalar_one(self) -> Any:
        return self.value

    def scalar(self) -> Any:
        return self.value

    def scalars(self):
        val = self.value if isinstance(self.value, list) else ([self.value] if self.value is not None else [])
        mock = MagicMock()
        mock.all = MagicMock(return_value=val)
        return mock


def make_test_user() -> User:
    return User(
        id="test-react-user-id",
        email="test_react@example.com",
        username="test_react_user",
        hashed_password="mock_hashed_password",
        role="user",
        settings={},
    )


def auth_headers(user_id: str = "test-react-user-id") -> dict[str, str]:
    from datetime import datetime, timedelta, timezone
    from jose import jwt

    payload = {
        "sub": user_id,
        "email": f"{user_id}@example.com",
        "role": "user",
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        "type": "access",
    }
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def mock_db_session():
    db = AsyncMock()
    mock_session = Session(
        id="session-react-001",
        user_id="test-react-user-id",
        title="ReAct Query Test",
    )
    db.execute = AsyncMock(return_value=MockDBResult(mock_session))
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.refresh = AsyncMock()
    db.add = MagicMock()
    return db


@pytest.mark.asyncio
class TestReActQueryEndpoint:
    """Integration tests for POST /api/v1/query in ReAct mode."""

    async def test_react_query_synchronous_success(self, mock_db_session, monkeypatch):
        """Test POST /api/v1/query with mode='react' returns complete answer and citations."""
        from app.core.database import get_db
        from app.core.security import get_current_user
        from app.services.llm.client import get_llm_client

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db_session

        mock_llm = MockLLMClientForTest(
            responses=[
                # Step 1: LLM thoughts + calls search tool
                {
                    "thought": "Tôi cần tra cứu tài liệu lịch sử về người chỉ huy chiến dịch Điện Biên Phủ.",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "name": "search_history_corpus",
                            "args": {"query": "chỉ huy chiến dịch Điện Biên Phủ"},
                        }
                    ],
                    "content": None,
                },
                # Step 2: LLM produces final answer with citation [S1]
                {
                    "thought": "Đã có đủ chứng cứ từ tài liệu, tổng hợp câu trả lời.",
                    "tool_calls": [],
                    "content": "Đại tướng Võ Nguyên Giáp là Tổng tư lệnh kiêm Chỉ huy trưởng chiến dịch Điện Biên Phủ [S1].",
                },
            ]
        )
        monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda *a, **kw: mock_llm)
        monkeypatch.setattr("app.agents.react.engine.get_llm_client", lambda *a, **kw: mock_llm)

        # Mock tool execution
        async def mock_search_tool(*a, **kw):
            return [
                {
                    "chunk_id": "chunk_dbp_001",
                    "document_id": "doc_dbp_001",
                    "document_title": "Lịch sử Chiến dịch Điện Biên Phủ 1954",
                    "section_title": "Bộ chỉ huy chiến dịch",
                    "content": "Đại tướng Võ Nguyên Giáp trực tiếp chỉ huy toàn bộ chiến dịch Điện Biên Phủ.",
                    "score": 0.95,
                }
            ]

        monkeypatch.setattr("app.agents.react.tools.search_history_corpus", mock_search_tool)
        async def mock_repair_noop(state, client):
            return state.draft_answer or "", {"repaired": False}

        monkeypatch.setattr("app.agents.react.engine.verify_and_repair_answer", mock_repair_noop)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/query",
                json={
                    "query": "Ai là người chỉ huy chiến dịch Điện Biên Phủ?",
                    "mode": "react",
                },
                headers=auth_headers(),
            )

        app.dependency_overrides.clear()

        assert resp.status_code == 200
        data = resp.json()
        assert data["mode"] == "react"
        assert "Võ Nguyên Giáp" in data["answer"]
        assert len(data["citations"]) > 0
        assert data["citations"][0]["chunk_id"] == "chunk_dbp_001"
        assert data["citations"][0]["document_title"] == "Lịch sử Chiến dịch Điện Biên Phủ 1954"
        assert data["trace"]["workflow"] == "react_agent"
        assert data["trace"]["intent"] == "react"
        assert "search_history_corpus" in data["trace"]["tools_used"]

    async def test_react_query_direct_answer(self, mock_db_session, monkeypatch):
        """Test POST /api/v1/query with mode='react' when model answers directly."""
        from app.core.database import get_db
        from app.core.security import get_current_user

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db_session

        mock_llm = MockLLMClientForTest(
            responses=[
                {
                    "thought": "Đây là lời chào, tôi có thể trả lời trực tiếp.",
                    "tool_calls": [],
                    "content": "Xin chào! Tôi là HistoriAI, trợ lý nghiên cứu lịch sử Việt Nam.",
                }
            ]
        )
        monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda *a, **kw: mock_llm)
        monkeypatch.setattr("app.agents.react.engine.get_llm_client", lambda *a, **kw: mock_llm)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/query",
                json={
                    "query": "Xin chào trợ lý",
                    "mode": "react",
                },
                headers=auth_headers(),
            )

        app.dependency_overrides.clear()

        assert resp.status_code == 200
        data = resp.json()
        assert data["mode"] == "react"
        assert "HistoriAI" in data["answer"]

    async def test_react_multi_turn_session_context_injection(self, monkeypatch):
        """Test multi-turn ReAct conversation injects prior history into agent context."""
        from app.core.database import get_db
        from app.core.security import get_current_user
        from app.models.session import Message

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user

        stored_session = Session(
            id="session-react-multiturn-123",
            user_id=test_user.id,
            title="Chiến dịch Điện Biên Phủ",
        )
        stored_messages: list[Message] = []

        db = AsyncMock()
        db.add = MagicMock(side_effect=lambda obj: (
            stored_messages.append(obj) if isinstance(obj, Message) else None
        ))
        db.commit = AsyncMock()
        db.rollback = AsyncMock()
        db.refresh = AsyncMock()

        async def mock_execute(stmt):
            stmt_str = str(stmt)
            if "FROM messages" in stmt_str or "messages.session_id" in stmt_str:
                matching = [m for m in stored_messages if m.session_id == stored_session.id]
                return MockDBResult(matching)
            return MockDBResult(stored_session)

        db.execute = AsyncMock(side_effect=mock_execute)
        app.dependency_overrides[get_db] = lambda: db

        mock_llm = MockLLMClientForTest(
            responses=[
                # Turn 1: response to "Chiến dịch Điện Biên Phủ diễn ra năm nào?"
                {
                    "thought": "Chiến dịch Điện Biên Phủ diễn ra vào năm 1954.",
                    "tool_calls": [],
                    "content": "Chiến dịch Điện Biên Phủ diễn ra từ tháng 3 đến tháng 5 năm 1954.",
                },
                # Turn 2: response to "Ai là người chỉ huy chính của chiến dịch đó?"
                {
                    "thought": "Dựa vào lịch sử hội thoại về Chiến dịch Điện Biên Phủ 1954, người chỉ huy chính là Đại tướng Võ Nguyên Giáp.",
                    "tool_calls": [],
                    "content": "Người chỉ huy chính của chiến dịch Điện Biên Phủ là Đại tướng Võ Nguyên Giáp.",
                },
            ]
        )
        monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda *a, **kw: mock_llm)
        monkeypatch.setattr("app.agents.react.engine.get_llm_client", lambda *a, **kw: mock_llm)

        async def mock_repair_noop(state, client):
            return state.draft_answer or "", {"repaired": False}

        monkeypatch.setattr("app.agents.react.engine.verify_and_repair_answer", mock_repair_noop)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # First query
            resp1 = await client.post(
                "/api/v1/query",
                json={
                    "query": "Chiến dịch Điện Biên Phủ diễn ra năm nào?",
                    "session_id": "session-react-multiturn-123",
                    "mode": "react",
                },
                headers=auth_headers(),
            )
            assert resp1.status_code == 200
            data1 = resp1.json()
            assert "1954" in data1["answer"]

            # Second query on same session_id
            resp2 = await client.post(
                "/api/v1/query",
                json={
                    "query": "Ai là người chỉ huy chính của chiến dịch đó?",
                    "session_id": "session-react-multiturn-123",
                    "mode": "react",
                },
                headers=auth_headers(),
            )
            assert resp2.status_code == 200
            data2 = resp2.json()
            assert "Võ Nguyên Giáp" in data2["answer"]

        app.dependency_overrides.clear()

        # Verify conversational context injection in Turn 2
        assert len(mock_llm.generate_with_tools_calls) >= 2
        turn2_call = mock_llm.generate_with_tools_calls[1]
        turn2_messages = turn2_call["messages"]

        history_msgs = [
            m for m in turn2_messages
            if m.get("role") == "system" and "[LỊCH SỬ HỘI THOẠI TRƯỚC ĐÓ]" in m.get("content", "")
        ]
        assert len(history_msgs) == 1
        assert "Chiến dịch Điện Biên Phủ diễn ra năm nào?" in history_msgs[0]["content"]
        assert "1954" in history_msgs[0]["content"]

        user_msgs = [m for m in turn2_messages if m.get("role") == "user"]
        assert len(user_msgs) == 1
        assert user_msgs[0]["content"] == "Ai là người chỉ huy chính của chiến dịch đó?"


@pytest.mark.asyncio
class TestReActQueryStreamEndpoint:
    """Integration tests for POST /api/v1/query/stream in ReAct mode."""

    async def test_react_query_stream_full_event_lifecycle(self, mock_db_session, monkeypatch):
        """Test POST /api/v1/query/stream streams thought, action, observation, token, done."""
        from app.core.database import get_db
        from app.core.security import get_current_user

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db_session

        mock_llm = MockLLMClientForTest(
            responses=[
                # Step 1: thought + tool call
                {
                    "thought": "Tra cứu hiệp định Geneva 1954 để xác định ngày ký kết.",
                    "tool_calls": [
                        {
                            "id": "call_geneva",
                            "name": "lookup_timeline_sequence",
                            "args": {"topic": "Hiệp định Geneva 1954"},
                        }
                    ],
                    "content": None,
                },
                # Step 2: final answer
                {
                    "thought": "Đã có thông tin ngày ký kết hiệp định Geneva.",
                    "tool_calls": [],
                    "content": "Hiệp định Geneva được ký kết vào ngày 21 tháng 7 năm 1954 [S1].",
                },
            ]
        )
        monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda *a, **kw: mock_llm)
        monkeypatch.setattr("app.agents.react.engine.get_llm_client", lambda *a, **kw: mock_llm)

        # Mock timeline tool execution
        async def mock_timeline_tool(*a, **kw):
            return [
                {
                    "chunk_id": "chunk_geneva_01",
                    "document_id": "doc_geneva",
                    "document_title": "Hiệp định Geneva 1954",
                    "content": "Ngày 21/7/1954, Hiệp định Geneva về đình chỉ chiến sự ở Việt Nam được ký kết.",
                    "score": 0.98,
                }
            ]

        monkeypatch.setattr("app.agents.react.tools.lookup_timeline_sequence", mock_timeline_tool)
        async def mock_repair_noop(state, client):
            return state.draft_answer or "", {"repaired": False}

        monkeypatch.setattr("app.agents.react.engine.verify_and_repair_answer", mock_repair_noop)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/query/stream",
                json={
                    "query": "Hiệp định Geneva được ký vào ngày nào?",
                    "mode": "react",
                },
                headers=auth_headers(),
            )

        app.dependency_overrides.clear()

        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")

        events = []
        raw_lines = resp.text.strip().split("\n")
        for line in raw_lines:
            line = line.strip()
            if line.startswith("data: "):
                payload = line[6:]
                try:
                    events.append(json.loads(payload))
                except json.JSONDecodeError:
                    pass

        event_types = [ev.get("type") for ev in events]

        # Verify all essential event types are streamed
        assert "session" in event_types
        assert "progress" in event_types
        assert "thought" not in event_types
        assert "action" in event_types
        assert "observation" in event_types
        assert "token" in event_types
        assert "citations" in event_types
        assert "trace" in event_types
        assert "done" in event_types

        # Progress events are safe labels; raw model reasoning never crosses SSE.
        progress_events = [ev for ev in events if ev.get("type") == "progress"]
        assert len(progress_events) >= 1
        assert progress_events[0].get("message")
        assert "geneva" not in progress_events[0].get("message", "").lower()

        # Verify action event structure
        action_events = [ev for ev in events if ev.get("type") == "action"]
        assert len(action_events) >= 1
        assert action_events[0].get("tool") == "lookup_timeline_sequence"
        assert action_events[0].get("args", {}).get("topic") == "Hiệp định Geneva 1954"

        # Verify observation event structure
        obs_events = [ev for ev in events if ev.get("type") == "observation"]
        assert len(obs_events) >= 1
        assert obs_events[0].get("tool") == "lookup_timeline_sequence"
        assert len(obs_events[0].get("summary", "")) > 0

        # Verify tokens reconstruct final answer
        tokens = [ev.get("token") for ev in events if ev.get("type") == "token"]
        full_text = "".join(tokens)
        assert "21 tháng 7 năm 1954" in full_text

    async def test_react_query_stream_direct_answer(self, mock_db_session, monkeypatch):
        """Test POST /api/v1/query/stream with direct answer (no tools invoked)."""
        from app.core.database import get_db
        from app.core.security import get_current_user

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db_session

        mock_llm = MockLLMClientForTest(
            responses=[
                {
                    "thought": "Câu hỏi tổng quan, trả lời trực tiếp.",
                    "tool_calls": [],
                    "content": "HistoriAI sẵn sàng giải đáp thắc mắc lịch sử của bạn.",
                }
            ]
        )
        monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda *a, **kw: mock_llm)
        monkeypatch.setattr("app.agents.react.engine.get_llm_client", lambda *a, **kw: mock_llm)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/query/stream",
                json={
                    "query": "Chào bạn",
                    "mode": "react",
                },
                headers=auth_headers(),
            )

        app.dependency_overrides.clear()

        assert resp.status_code == 200
        events = []
        for line in resp.text.strip().split("\n"):
            line = line.strip()
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))

        event_types = [ev.get("type") for ev in events]
        assert "progress" in event_types
        assert "thought" not in event_types
        assert "token" in event_types
        assert "done" in event_types

        tokens = [ev.get("token") for ev in events if ev.get("type") == "token"]
        assert "HistoriAI" in "".join(tokens)
    async def test_react_query_stream_recovers_from_empty_clarification_args(self, mock_db_session, monkeypatch):
        """Test malformed clarification calls do not leave an empty assistant response."""
        from app.core.database import get_db
        from app.core.security import get_current_user

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db_session

        mock_llm = MockLLMClientForTest(
            responses=[
                {
                    "thought": "Câu hỏi có thể có nhiều cách hiểu.",
                    "tool_calls": [{"name": "ask_clarification", "args": {}}],
                    "content": None,
                },
                {
                    "thought": "Trả lời trực tiếp để không bỏ trống phản hồi.",
                    "tool_calls": [],
                    "content": "Trận Bạch Đằng được nhắc đến trong nhiều giai đoạn lịch sử Việt Nam.",
                },
            ]
        )
        monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda *a, **kw: mock_llm)
        monkeypatch.setattr("app.agents.react.engine.get_llm_client", lambda *a, **kw: mock_llm)
        async def mock_repair(state, client):
            return state.draft_answer or "", {"repaired": False}

        monkeypatch.setattr(
            "app.agents.react.engine.verify_and_repair_answer",
            mock_repair,
        )

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/query/stream",
                json={"query": "Bạn biết gì về trận Bạch Đằng?", "mode": "react"},
                headers=auth_headers(),
            )

        app.dependency_overrides.clear()

        events = [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]
        tokens = [ev.get("token", "") for ev in events if ev.get("type") == "token"]
        assert "Trận Bạch Đằng" in "".join(tokens)

    async def test_react_query_stream_with_repair_event(self, mock_db_session, monkeypatch):
        """Test POST /api/v1/query/stream yields 'repair' event when verification modifies answer."""
        from app.core.database import get_db
        from app.core.security import get_current_user

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db_session

        mock_llm = MockLLMClientForTest(
            responses=[
                {
                    "thought": "Tra cứu dữ liệu.",
                    "tool_calls": [
                        {
                            "id": "call_search",
                            "name": "search_history_corpus",
                            "args": {"query": "chiến dịch Hồ Chí Minh"},
                        }
                    ],
                    "content": None,
                },
                {
                    "thought": "Đưa ra câu trả lời ban đầu.",
                    "tool_calls": [],
                    "content": "Chiến dịch Hồ Chí Minh toàn thắng ngày 30/4/1975.",
                },
            ]
        )
        monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda *a, **kw: mock_llm)
        monkeypatch.setattr("app.agents.react.engine.get_llm_client", lambda *a, **kw: mock_llm)

        # Mock repair verification to simulate self-correction
        async def mock_repair(state, client):
            return "Chiến dịch Hồ Chí Minh kết thúc thắng lợi ngày 30/4/1975 [S1].", {
                "repaired": True,
                "repaired_claims": 1,
            }

        monkeypatch.setattr("app.agents.react.engine.verify_and_repair_answer", mock_repair)
        async def mock_search_tool(*a, **kw):
            return [
                {
                    "chunk_id": "chunk_hcm_001",
                    "document_id": "doc_hcm_001",
                    "document_title": "Chiến dịch Hồ Chí Minh",
                    "content": "Chiến dịch Hồ Chí Minh kết thúc ngày 30/4/1975.",
                    "score": 0.95,
                }
            ]

        monkeypatch.setattr("app.agents.react.tools.search_history_corpus", mock_search_tool)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/query/stream",
                json={
                    "query": "Chiến dịch Hồ Chí Minh kết thúc khi nào?",
                    "mode": "react",
                },
                headers=auth_headers(),
            )

        app.dependency_overrides.clear()

        assert resp.status_code == 200
        events = []
        for line in resp.text.strip().split("\n"):
            line = line.strip()
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))

        event_types = [ev.get("type") for ev in events]
        assert "repair" in event_types
        repair_events = [ev for ev in events if ev.get("type") == "repair"]
        assert len(repair_events) == 1
        assert "30/4/1975" in repair_events[0]["content"]

    async def test_react_query_stream_multi_turn_session_context_injection(self, monkeypatch):
        """Test multi-turn ReAct streaming injects prior history into agent context."""
        from app.core.database import get_db
        from app.core.security import get_current_user
        from app.models.session import Message

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user

        stored_session = Session(
            id="session-react-stream-multiturn-456",
            user_id=test_user.id,
            title="Chiến dịch Điện Biên Phủ",
        )
        stored_messages: list[Message] = []

        db = AsyncMock()
        db.add = MagicMock(side_effect=lambda obj: (
            stored_messages.append(obj) if isinstance(obj, Message) else None
        ))
        db.commit = AsyncMock()
        db.rollback = AsyncMock()
        db.refresh = AsyncMock()

        async def mock_execute(stmt):
            stmt_str = str(stmt)
            if "FROM messages" in stmt_str or "messages.session_id" in stmt_str:
                matching = [m for m in stored_messages if m.session_id == stored_session.id]
                return MockDBResult(matching)
            return MockDBResult(stored_session)

        db.execute = AsyncMock(side_effect=mock_execute)
        app.dependency_overrides[get_db] = lambda: db

        mock_llm = MockLLMClientForTest(
            responses=[
                # Turn 1: response to "Chiến dịch Điện Biên Phủ diễn ra năm nào?"
                {
                    "thought": "Chiến dịch Điện Biên Phủ diễn ra vào năm 1954.",
                    "tool_calls": [],
                    "content": "Chiến dịch Điện Biên Phủ diễn ra năm 1954.",
                },
                # Turn 2: response to "Ai là người chỉ huy chính của chiến dịch đó?"
                {
                    "thought": "Chỉ huy trưởng là Đại tướng Võ Nguyên Giáp.",
                    "tool_calls": [],
                    "content": "Người chỉ huy chính là Đại tướng Võ Nguyên Giáp.",
                },
            ]
        )
        monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda *a, **kw: mock_llm)
        monkeypatch.setattr("app.agents.react.engine.get_llm_client", lambda *a, **kw: mock_llm)

        async def mock_repair_noop(state, client):
            return state.draft_answer or "", {"repaired": False}

        monkeypatch.setattr("app.agents.react.engine.verify_and_repair_answer", mock_repair_noop)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Stream Turn 1
            resp1 = await client.post(
                "/api/v1/query/stream",
                json={
                    "query": "Chiến dịch Điện Biên Phủ diễn ra năm nào?",
                    "session_id": "session-react-stream-multiturn-456",
                    "mode": "react",
                },
                headers=auth_headers(),
            )
            assert resp1.status_code == 200

            # Stream Turn 2 on same session_id
            resp2 = await client.post(
                "/api/v1/query/stream",
                json={
                    "query": "Ai là người chỉ huy chính của chiến dịch đó?",
                    "session_id": "session-react-stream-multiturn-456",
                    "mode": "react",
                },
                headers=auth_headers(),
            )
            assert resp2.status_code == 200

        app.dependency_overrides.clear()

        # Verify history context injection in Turn 2 stream
        assert len(mock_llm.generate_with_tools_calls) >= 2
        turn2_call = mock_llm.generate_with_tools_calls[1]
        turn2_messages = turn2_call["messages"]

        history_msgs = [
            m for m in turn2_messages
            if m.get("role") == "system" and "[LỊCH SỬ HỘI THOẠI TRƯỚC ĐÓ]" in m.get("content", "")
        ]
        assert len(history_msgs) == 1
        assert "Chiến dịch Điện Biên Phủ diễn ra năm nào?" in history_msgs[0]["content"]
        assert "1954" in history_msgs[0]["content"]

    async def test_react_query_blocked_by_safety(self, mock_db_session, monkeypatch):
        """Test POST /api/v1/query and stream when query fails safety checks."""
        from app.core.database import get_db
        from app.core.security import get_current_user

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db_session

        # Mock safety check failure
        async def mock_safety_fail(*a, **kw):
            return False, {"reason": "Vi phạm chính sách an toàn nội dung"}
        monkeypatch.setattr("app.agents.orchestrator.AgentOrchestrator._safety_input_check", mock_safety_fail)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/query",
                json={
                    "query": "Câu hỏi độc hại",
                    "mode": "react",
                },
                headers=auth_headers(),
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["mode"] == "blocked"

            resp_stream = await client.post(
                "/api/v1/query/stream",
                json={
                    "query": "Câu hỏi độc hại",
                    "mode": "react",
                },
                headers=auth_headers(),
            )
            assert resp_stream.status_code == 200
            stream_events = []
            for line in resp_stream.text.strip().split("\n"):
                line = line.strip()
                if line.startswith("data: "):
                    stream_events.append(json.loads(line[6:]))

            stream_types = [ev.get("type") for ev in stream_events]
            assert "error" in stream_types

        app.dependency_overrides.clear()

    async def test_react_query_stream_clarification_event_flow(self, mock_db_session, monkeypatch):
        """Test POST /api/v1/query/stream streams clarification event when ask_clarification is called."""
        from app.core.database import get_db
        from app.core.security import get_current_user

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db_session

        clarification_payload = {
            "questions": [
                {
                    "id": "paris_agreement_choice",
                    "question": "Bạn muốn tìm hiểu về Hiệp định Paris nào trong lịch sử?",
                    "options": [
                        {
                            "id": "opt_1973",
                            "text": "Hiệp định Paris 1973 (về chấm dứt chiến tranh, lập lại hòa bình ở Việt Nam)",
                            "recommended": True,
                        },
                        {
                            "id": "opt_1787",
                            "text": "Hiệp ước Versailles / Paris 1787 (giữa Pháp và chúa Nguyễn Ánh)",
                        },
                    ],
                    "allow_custom": True,
                }
            ]
        }

        mock_llm = MockLLMClientForTest(
            responses=[
                {
                    "thought": "Câu hỏi 'Hiệp định Paris' có thể đề cập đến Hiệp định Paris 1973 hoặc các hiệp ước khác. Cần yêu cầu người dùng làm rõ.",
                    "tool_calls": [
                        {
                            "id": "call_clarify_paris",
                            "name": "ask_clarification",
                            "args": clarification_payload,
                        }
                    ],
                    "content": None,
                }
            ]
        )
        monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda *a, **kw: mock_llm)
        monkeypatch.setattr("app.agents.react.engine.get_llm_client", lambda *a, **kw: mock_llm)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/query/stream",
                json={
                    "query": "Hiệp định Paris",
                    "mode": "react",
                },
                headers=auth_headers(),
            )

        app.dependency_overrides.clear()

        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")

        events = []
        for line in resp.text.strip().split("\n"):
            line = line.strip()
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))

        event_types = [ev.get("type") for ev in events]
        assert "clarification" in event_types

        clarification_event = next(ev for ev in events if ev.get("type") == "clarification")
        assert "data" in clarification_event
        clarification_data = clarification_event["data"]
        assert "questions" in clarification_data
        questions = clarification_data["questions"]
        assert len(questions) == 1
        assert questions[0]["id"] == "paris_agreement_choice"
        assert len(questions[0]["options"]) == 2
        assert questions[0]["options"][0]["recommended"] is True

    async def test_react_query_clarification_followup_response(self, monkeypatch):
        """Test clarification follow-up query on same session runs with clarified context."""
        from app.core.database import get_db
        from app.core.security import get_current_user
        from app.models.session import Message

        test_user = make_test_user()
        app.dependency_overrides[get_current_user] = lambda: test_user

        stored_session = Session(
            id="session-react-clarification-multiturn-789",
            user_id=test_user.id,
            title="Hiệp định Paris",
        )
        stored_messages: list[Message] = []

        db = AsyncMock()
        db.add = MagicMock(side_effect=lambda obj: (
            stored_messages.append(obj) if isinstance(obj, Message) else None
        ))
        db.commit = AsyncMock()
        db.rollback = AsyncMock()
        db.refresh = AsyncMock()

        async def mock_execute(stmt):
            stmt_str = str(stmt)
            if "FROM messages" in stmt_str or "messages.session_id" in stmt_str:
                matching = [m for m in stored_messages if m.session_id == stored_session.id]
                return MockDBResult(matching)
            return MockDBResult(stored_session)

        db.execute = AsyncMock(side_effect=mock_execute)
        app.dependency_overrides[get_db] = lambda: db

        mock_llm = MockLLMClientForTest(
            responses=[
                # Turn 1: ask_clarification
                {
                    "thought": "Cần hỏi người dùng về Hiệp định Paris 1973 hay 1787.",
                    "tool_calls": [
                        {
                            "id": "call_clarify_paris",
                            "name": "ask_clarification",
                            "args": {
                                "questions": [
                                    {
                                        "id": "paris_select",
                                        "question": "Bạn muốn tìm hiểu về Hiệp định Paris nào?",
                                        "options": [
                                            {"id": "paris_1973", "text": "Hiệp định Paris 1973", "recommended": True},
                                            {"id": "paris_1787", "text": "Hiệp ước Versailles/Paris 1787"},
                                        ],
                                        "allow_custom": True,
                                    }
                                ]
                            },
                        }
                    ],
                    "content": None,
                },
                # Turn 2: answer following clarified response
                {
                    "thought": "Người dùng đã chọn Hiệp định Paris 1973. Trả lời chi tiết về hiệp định này.",
                    "tool_calls": [],
                    "content": "Hiệp định Paris về chấm dứt chiến tranh, lập lại hòa bình ở Việt Nam được ký kết ngày 27/01/1973 tại Paris.",
                },
            ]
        )
        monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda *a, **kw: mock_llm)
        monkeypatch.setattr("app.agents.react.engine.get_llm_client", lambda *a, **kw: mock_llm)

        async def mock_repair_noop(state, client):
            return state.draft_answer or "", {"repaired": False}

        monkeypatch.setattr("app.agents.react.engine.verify_and_repair_answer", mock_repair_noop)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Turn 1: initial ambiguous query triggers clarification
            resp1 = await client.post(
                "/api/v1/query/stream",
                json={
                    "query": "Hiệp định Paris",
                    "session_id": "session-react-clarification-multiturn-789",
                    "mode": "react",
                },
                headers=auth_headers(),
            )
            assert resp1.status_code == 200
            events1 = []
            for line in resp1.text.strip().split("\n"):
                line = line.strip()
                if line.startswith("data: "):
                    events1.append(json.loads(line[6:]))
            types1 = [ev.get("type") for ev in events1]
            assert "clarification" in types1

            # Turn 2: user responds with selected option / clarified text
            resp2 = await client.post(
                "/api/v1/query/stream",
                json={
                    "query": "Hiệp định Paris 1973 về lập lại hòa bình ở Việt Nam",
                    "session_id": "session-react-clarification-multiturn-789",
                    "mode": "react",
                },
                headers=auth_headers(),
            )
            assert resp2.status_code == 200
            events2 = []
            for line in resp2.text.strip().split("\n"):
                line = line.strip()
                if line.startswith("data: "):
                    events2.append(json.loads(line[6:]))
            tokens2 = [ev.get("token") for ev in events2 if ev.get("type") == "token"]
            full_answer2 = "".join(tokens2)
            assert "27/01/1973" in full_answer2

        app.dependency_overrides.clear()

        # Verify LLM was called with conversational history in Turn 2
        assert len(mock_llm.generate_with_tools_calls) >= 2
        turn2_call = mock_llm.generate_with_tools_calls[1]
        turn2_messages = turn2_call["messages"]

        history_msgs = [
            m for m in turn2_messages
            if m.get("role") == "system" and "[LỊCH SỬ HỘI THOẠI TRƯỚC ĐÓ]" in m.get("content", "")
        ]
        assert len(history_msgs) == 1
        assert "Hiệp định Paris" in history_msgs[0]["content"]

        user_msgs = [m for m in turn2_messages if m.get("role") == "user"]
        assert len(user_msgs) == 1
        assert "Hiệp định Paris 1973" in user_msgs[0]["content"]
