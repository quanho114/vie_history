"""Unit tests for deterministic query metadata extraction."""

import pytest

from app.services.retrieval.query_metadata_extractor import extract_query_metadata


@pytest.mark.asyncio
async def test_extract_query_metadata_rule_based() -> None:
    assert (await extract_query_metadata("Chính sách cải cách của nhà Hồ"))["dynasty"] == "Hồ"
    assert (await extract_query_metadata("Vua Gia Long triều Nguyễn làm gì?"))["dynasty"] == "Nguyễn"


@pytest.mark.asyncio
async def test_unknown_metadata_does_not_call_an_external_llm() -> None:
    result = await extract_query_metadata(
        "Chính sách cải cách đầu thế kỷ XV",
        api_key="must-not-be-used",
    )
    assert result == {"dynasty": None}