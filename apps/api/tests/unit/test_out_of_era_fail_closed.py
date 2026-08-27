"""Unit tests to ensure out-of-corpus historical queries fail closed with 0 hallucinations."""

import pytest
from unittest.mock import MagicMock
from app.agents.orchestrator import AgentOrchestrator
from app.core.context import active_provider_var

@pytest.mark.asyncio
async def test_out_of_era_historical_query_fails_closed(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "ENABLE_REACT_AGENT", False)
    active_provider_var.set("mock")
    orchestrator = AgentOrchestrator(enable_safety=False)
    db_mock = MagicMock()

    # Query about ancient/feudal history outside the 1945-1975 indexed corpus
    res = await orchestrator.answer("Trận Bạch Đằng năm 938 ai chỉ huy và diễn biến ra sao", db=db_mock)
    
    # Must fail closed without citing unrelated 1945-1975 chunks
    assert res.citations == []
    assert len(res.chunks or []) == 0
    assert "chưa khớp được đoạn tư liệu" in res.answer or "chưa tìm thấy" in res.answer


@pytest.mark.asyncio
async def test_feudal_emperor_query_fails_closed_in_fast_rag(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "ENABLE_REACT_AGENT", False)
    active_provider_var.set("mock")
    orchestrator = AgentOrchestrator(enable_safety=False)
    db_mock = MagicMock()

    # Query about Tay Son dynasty (1789)
    res = await orchestrator.answer("Vua Quang Trung đại phá quân Thanh vào dịp Tết năm nào", db=db_mock)
    
    assert res.citations == []
    assert len(res.chunks or []) == 0
    assert "chưa tìm thấy đoạn tư liệu" in res.answer or "chưa khớp được" in res.answer


@pytest.mark.asyncio
async def test_medieval_lam_son_query_fails_closed_in_adaptive(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "ENABLE_REACT_AGENT", False)
    active_provider_var.set("mock")
    orchestrator = AgentOrchestrator(enable_safety=False)
    db_mock = MagicMock()

    # Query about Lam Son uprising (1418-1428)
    res = await orchestrator.answer("Khởi nghĩa Lam Sơn do ai lãnh đạo và kéo dài bao nhiêu năm", db=db_mock)
    
    assert res.citations == []
    assert len(res.chunks or []) == 0
    assert "chưa khớp được đoạn tư liệu" in res.answer or "chưa tìm thấy" in res.answer
