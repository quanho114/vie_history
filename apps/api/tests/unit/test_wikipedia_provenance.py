"""Wikipedia truncation and canonical-content safety tests."""

import hashlib

import httpx
import pytest

from app.services.ingestion.extractor import ContentExtractor
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.ingestion.wikipedia_parser import WikipediaParser


class _Response:
    def __init__(self, content: bytes) -> None:
        self._content = content
        self.headers = {
            "content-revision-id": "12345",
            "last-modified": "Mon, 13 Jul 2026 10:00:00 GMT",
            "content-location": "https://vi.wikipedia.org/wiki/Test",
        }

    def raise_for_status(self) -> None:
        return None

    async def aread(self) -> bytes:
        return self._content


class _Client:
    def __init__(self, response: _Response, **kwargs) -> None:
        self.response = response

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def get(self, url: str) -> _Response:
        return self.response


@pytest.mark.asyncio
async def test_oversized_wikipedia_response_is_marked_truncated(monkeypatch) -> None:
    content = b"x" * 101
    response = _Response(content)
    monkeypatch.setattr("app.services.ingestion.extractor.WIKIPEDIA_MAX_RESPONSE_BYTES", 100)
    monkeypatch.setattr(
        "app.services.ingestion.extractor.httpx.AsyncClient",
        lambda **kwargs: _Client(response, **kwargs),
    )

    result = await ContentExtractor()._fetch_wikipedia("Test", "https://vi.wikipedia.org/wiki/Test")

    assert result["is_truncated"] is True
    assert result["truncation_reason"] == "response_exceeds_max_bytes"
    assert result["original_size_bytes"] == 101
    assert result["revision_id"] == "12345"
    assert result["raw_html_hash"] == hashlib.sha256(content).hexdigest()


@pytest.mark.asyncio
async def test_page_id_is_extracted_before_html_sanitization(monkeypatch) -> None:
    content = (
        b'<html><head><meta property="mw:pageId" content="56428"/></head>'
        b'<body><p>Canonical article text.</p></body></html>'
    )
    response = _Response(content)
    monkeypatch.setattr(
        "app.services.ingestion.extractor.httpx.AsyncClient",
        lambda **kwargs: _Client(response, **kwargs),
    )

    result = await ContentExtractor()._fetch_wikipedia("Test", "https://vi.wikipedia.org/wiki/Test")

    assert result["page_id"] == "56428"
    assert 'property="mw:pageId"' in result["raw_snapshot_html"]
    assert 'property="mw:pageId"' not in result["html"]


@pytest.mark.asyncio
async def test_truncated_document_fails_pipeline_quality_gate(monkeypatch) -> None:
    pipeline = IngestionPipeline()

    async def truncated_fetch(url: str) -> dict:
        return {
            "html": "partial",
            "title": "Test",
            "source": "wikipedia_api",
            "is_truncated": True,
            "truncation_reason": "response_exceeds_max_bytes",
            "original_size_bytes": 10,
        }

    monkeypatch.setattr(pipeline.url_validator, "validate", lambda url: {"valid": True, "normalized": url})
    monkeypatch.setattr(pipeline.extractor, "fetch", truncated_fetch)

    result = await pipeline.process_url("https://vi.wikipedia.org/wiki/Test")

    assert result["success"] is False
    assert result["stage"] == "quality_validation"
    assert result["is_truncated"] is True


@pytest.mark.asyncio
async def test_llm_normalization_never_replaces_canonical_content(monkeypatch) -> None:
    raw = "# Nội dung gốc\n\nSự kiện lịch sử nguyên bản."

    monkeypatch.setattr("app.services.ingestion.wikipedia_parser.settings.ENABLE_WIKI_LLM_NORMALIZATION", True)

    normalized = await WikipediaParser().normalize_to_schema("Test", raw, "https://vi.wikipedia.org/wiki/Test")

    assert normalized == raw


@pytest.mark.asyncio
async def test_wikipedia_api_failure_does_not_fallback_without_revision_provenance(
    monkeypatch,
) -> None:
    class FailingClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url: str):
            raise httpx.ConnectError("offline")

    extractor = ContentExtractor()
    monkeypatch.setattr(
        "app.services.ingestion.extractor.httpx.AsyncClient",
        lambda **kwargs: FailingClient(),
    )
    generic_called = False

    async def generic(url: str):
        nonlocal generic_called
        generic_called = True
        return {"source": "generic"}

    monkeypatch.setattr(extractor, "_fetch_generic", generic)

    with pytest.raises(ValueError, match="Wikipedia provenance fetch failed"):
        await extractor._fetch_wikipedia("Test", "https://vi.wikipedia.org/wiki/Test")

    assert generic_called is False
