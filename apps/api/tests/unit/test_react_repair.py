"""Unit tests for ReAct NLI Verification and 1-pass Self-Correction."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.agents.react.repair import verify_and_repair_answer
from app.agents.react.state import AgentScratchpad
from app.services.llm.client import BaseLLMClient


class MockLLMClientForRepair(BaseLLMClient):
    """Mock LLM client recording calls and returning configured responses."""

    def __init__(self, response: str = "Câu trả lời đã được hiệu chỉnh chính xác.") -> None:
        self.response = response
        self.generate_calls: list[dict[str, Any]] = []

    async def astream(self, prompt: str, **kwargs: Any):
        yield self.response

    async def generate(self, prompt: str, **kwargs: Any) -> str:
        self.generate_calls.append({"prompt": prompt, "kwargs": kwargs})
        return self.response

    async def generate_with_tools(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        return {"content": self.response}


class FailingLLMClient(BaseLLMClient):
    """Mock LLM client that always raises an exception."""

    async def astream(self, prompt: str, **kwargs: Any):
        raise RuntimeError("LLM API stream failed.")
        yield ""

    async def generate(self, prompt: str, **kwargs: Any) -> str:
        raise RuntimeError("LLM API connection timed out during repair.")
    async def generate_stream(self, prompt: str, **kwargs: Any):
        raise RuntimeError("LLM API stream failed.")

    async def generate_with_tools(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("LLM tool call failed.")


# ============================================================================
# 1. Edge Case: Empty Draft Answer or Empty Evidence Pool
# ============================================================================


@pytest.mark.asyncio
async def test_repair_no_draft_returns_early():
    """Test that empty draft answer returns early with note."""
    state = AgentScratchpad(user_query="Trận Bạch Đằng diễn ra năm nào?")
    state.draft_answer = ""
    state.evidence_pool = {"c1": {"content": "Trận Bạch Đằng năm 938."}}

    mock_client = MockLLMClientForRepair()
    answer, meta = await verify_and_repair_answer(state=state, client=mock_client)

    assert answer == ""
    assert meta["passed"] is True
    assert meta["note"] == "no_evidence_or_draft"
    assert len(mock_client.generate_calls) == 0
    assert state.repair_count == 0


@pytest.mark.asyncio
async def test_repair_no_evidence_returns_early():
    """Test that lack of evidence pool skips verification and returns draft."""
    state = AgentScratchpad(user_query="Hỏi đáp lịch sử")
    state.draft_answer = "Câu trả lời dựa trên suy luận thuần túy."
    state.evidence_pool = {}

    mock_client = MockLLMClientForRepair()
    answer, meta = await verify_and_repair_answer(state=state, client=mock_client)

    assert answer == "Câu trả lời dựa trên suy luận thuần túy."
    assert meta["passed"] is True
    assert meta["note"] == "no_evidence_or_draft"
    assert len(mock_client.generate_calls) == 0
    assert state.repair_count == 0


# ============================================================================
# 2. Pass Scenario: Answer Verified by CitationVerifier (Untouched)
# ============================================================================


@pytest.mark.asyncio
async def test_repair_pass_scenario_untouched(monkeypatch):
    """Test when CitationVerifier confirms all claims are supported, answer is untouched."""
    state = AgentScratchpad(user_query="Chiến dịch Điện Biên Phủ kết thúc khi nào?")
    draft = "Chiến dịch Điện Biên Phủ kết thúc thắng lợi ngày 7/5/1954 [S1]."
    state.draft_answer = draft
    state.evidence_pool = {
        "c1": {
            "chunk_id": "c1",
            "content": "Ngày 7/5/1954, lá cờ Quyết chiến Quyết thắng tung bay trên nóc hầm De Castries.",
            "document_title": "Chiến dịch Điện Biên Phủ 1954",
        }
    }

    class MockPassingVerifier:
        async def verify_answer(self, answer: str, context: str):
            return {
                "passed": True,
                "unsupported_claims": [],
                "claims": [
                    {
                        "sentence": draft,
                        "status": "supported",
                        "score": 0.95,
                    }
                ],
                "needs_rewrite": False,
            }

    monkeypatch.setattr(
        "app.agents.react.repair.CitationVerifier",
        MockPassingVerifier,
    )

    mock_client = MockLLMClientForRepair()
    answer, meta = await verify_and_repair_answer(state=state, client=mock_client)

    assert answer == draft
    assert meta["passed"] is True
    assert meta.get("repaired") is not True
    assert len(mock_client.generate_calls) == 0
    assert state.repair_count == 0


# ============================================================================
# 3. Fail Scenario: Unsupported Claim Detected -> LLM Repair Triggered
# ============================================================================


@pytest.mark.asyncio
async def test_repair_fail_scenario_triggers_llm_rewrite(monkeypatch):
    """Test that unsupported claim triggers prompt construction and LLM regeneration."""
    state = AgentScratchpad(user_query="Ai lãnh đạo khởi nghĩa Lam Sơn?")
    draft = "Lê Lợi lãnh đạo khởi nghĩa Lam Sơn [S1]. Ông lên ngôi năm 1945 [S2]."
    state.draft_answer = draft
    state.evidence_pool = {
        "c1": {
            "chunk_id": "c1",
            "content": "Năm 1418, Lê Lợi phất cờ khởi nghĩa Lam Sơn tại Thanh Hóa.",
            "document_title": "Khởi nghĩa Lam Sơn",
        }
    }

    class MockFailingVerifier:
        async def verify_answer(self, answer: str, context: str):
            return {
                "passed": False,
                "unsupported_claims": ["Ông lên ngôi năm 1945 [S2]."],
                "claims": [
                    {
                        "sentence": "Lê Lợi lãnh đạo khởi nghĩa Lam Sơn [S1].",
                        "status": "supported",
                        "score": 0.92,
                    },
                    {
                        "sentence": "Ông lên ngôi năm 1945 [S2].",
                        "status": "unsupported",
                        "score": 0.10,
                    },
                ],
                "needs_rewrite": True,
            }

    monkeypatch.setattr(
        "app.agents.react.repair.CitationVerifier",
        MockFailingVerifier,
    )

    repaired_expected = "Lê Lợi dựng cờ khởi nghĩa Lam Sơn năm 1418 tại vùng đất Lam Sơn, Thanh Hóa [S1]."
    mock_client = MockLLMClientForRepair(response=repaired_expected)

    answer, meta = await verify_and_repair_answer(state=state, client=mock_client)

    # 1. State repair count incremented
    assert state.repair_count == 1

    # 2. LLM was invoked with repair prompt containing unsupported claim
    assert len(mock_client.generate_calls) == 1
    call_prompt = mock_client.generate_calls[0]["prompt"]
    assert "NHIỆM VỤ TỰ HIỆU CHỈNH BẰNG CHỨNG" in call_prompt
    assert "Ông lên ngôi năm 1945" in call_prompt
    assert "[S1]" in call_prompt

    # 3. Correct answer and metadata returned
    assert answer == repaired_expected
    assert meta["passed"] is True
    assert meta["repaired"] is True
    assert meta["original_verification"]["passed"] is False

    # 4. State draft and final answer updated
    assert state.draft_answer == repaired_expected
    assert state.final_answer == repaired_expected


# ============================================================================
# 4. Fallback Scenario: LLM Repair Fails or Throws
# ============================================================================


@pytest.mark.asyncio
async def test_repair_llm_exception_fallback(monkeypatch):
    """Test that if the LLM client throws during repair, it gracefully falls back to draft."""
    state = AgentScratchpad(user_query="Vua Quang Trung mất năm nào?")
    draft = "Vua Quang Trung mất đột ngột năm 1792 [S1]."
    state.draft_answer = draft
    state.evidence_pool = {
        "c1": {
            "chunk_id": "c1",
            "content": "Năm 1792, vua Quang Trung đột ngột băng hà ở Phú Xuân.",
            "document_title": "Triều Tây Sơn",
        }
    }

    class MockFailingVerifier:
        async def verify_answer(self, answer: str, context: str):
            return {
                "passed": False,
                "unsupported_claims": ["Vua Quang Trung mất đột ngột năm 1792 [S1]."],
                "claims": [],
                "needs_rewrite": True,
            }

    monkeypatch.setattr(
        "app.agents.react.repair.CitationVerifier",
        MockFailingVerifier,
    )

    failing_client = FailingLLMClient()
    answer, meta = await verify_and_repair_answer(state=state, client=failing_client)

    # Fallback to draft answer without raising uncaught exception
    assert answer == draft
    assert meta["passed"] is False
    assert meta["repaired"] is False
    assert "timed out" in meta["error"]
    assert state.repair_count == 1


@pytest.mark.asyncio
async def test_repair_verifier_exception_fallback(monkeypatch):
    """Test that if CitationVerifier raises an unexpected error, it gracefully falls back."""
    state = AgentScratchpad(user_query="Sự kiện lịch sử")
    draft = "Dự thảo câu trả lời."
    state.draft_answer = draft
    state.evidence_pool = {"c1": {"content": "Tài liệu chứng minh."}}

    class BrokenVerifier:
        async def verify_answer(self, answer: str, context: str):
            raise ValueError("Embedding model corrupted or unavailable.")

    monkeypatch.setattr(
        "app.agents.react.repair.CitationVerifier",
        BrokenVerifier,
    )

    mock_client = MockLLMClientForRepair()
    answer, meta = await verify_and_repair_answer(state=state, client=mock_client)

    assert answer == draft
    assert meta["passed"] is True
    assert "verification_skipped_on_error" in meta["note"]
    assert len(mock_client.generate_calls) == 0


@pytest.mark.asyncio
async def test_repair_empty_llm_response_fallback_to_draft(monkeypatch):
    """Test that if LLM returns empty/whitespace string, draft answer is preserved."""
    state = AgentScratchpad(user_query="Câu hỏi kiểm tra")
    draft = "Dự thảo câu trả lời gốc [S1]."
    state.draft_answer = draft
    state.evidence_pool = {"c1": {"content": "Tài liệu [S1]"}}

    class MockFailingVerifier:
        async def verify_answer(self, answer: str, context: str):
            return {
                "passed": False,
                "unsupported_claims": ["Dự thảo câu trả lời gốc [S1]."],
                "claims": [],
                "needs_rewrite": True,
            }

    monkeypatch.setattr(
        "app.agents.react.repair.CitationVerifier",
        MockFailingVerifier,
    )

    mock_client = MockLLMClientForRepair(response="   ")
    answer, meta = await verify_and_repair_answer(state=state, client=mock_client)

    assert answer == draft
    assert meta["passed"] is True
    assert meta["repaired"] is True
