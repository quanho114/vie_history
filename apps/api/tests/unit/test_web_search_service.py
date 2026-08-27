from __future__ import annotations

import pytest


def test_build_web_search_queries_removes_chat_intent_and_preserves_subjects() -> None:
    from app.services.retrieval.web_search import build_web_search_queries

    queries = build_web_search_queries("giúp tui so sánh Magna Carta và Tuyên ngôn Nhân quyền 1789 nha")

    assert queries[0] == "Magna Carta Tuyên ngôn Nhân quyền 1789"
    assert "giúp tui" not in queries[0].lower()
    assert queries[-1] == "giúp tui so sánh Magna Carta và Tuyên ngôn Nhân quyền 1789 nha"


def test_build_web_search_queries_expands_current_event_shorthand() -> None:
    from app.services.retrieval.web_search import build_web_search_queries

    queries = build_web_search_queries("messi có vô địch wc2026 k")

    assert queries[0] == "messi vô địch World Cup 2026"


@pytest.mark.asyncio
async def test_web_search_tries_rewritten_queries_before_raw_query(monkeypatch) -> None:
    from app.services.retrieval.web_search import WebSearchService

    seen_queries: list[str] = []

    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class FakeClient:
        def __init__(self, timeout, headers=None):
            self.timeout = timeout
            self.headers = headers

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def get(self, url, params):
            seen_queries.append(params["q"])
            if params["q"] == "Magna Carta Tuyên ngôn Nhân quyền 1789":
                return FakeResponse(
                    {
                        "results": [
                            {
                                "title": "Magna Carta",
                                "url": "https://www.britannica.com/event/Magna-Carta",
                                "content": "Magna Carta was issued in 1215.",
                                "score": 0.4,
                            }
                        ]
                    }
                )
            return FakeResponse({"results": []})

    monkeypatch.setattr("app.services.retrieval.web_search.httpx.AsyncClient", FakeClient)

    chunks = await WebSearchService(base_url="http://searxng.local").search(
        "giúp tui so sánh Magna Carta và Tuyên ngôn Nhân quyền 1789 nha",
        max_results=2,
    )

    assert "Magna Carta Tuyên ngôn Nhân quyền 1789" in seen_queries
    assert "giúp tui so sánh Magna Carta và Tuyên ngôn Nhân quyền 1789 nha" in seen_queries
    assert chunks[0]["document_title"] == "Magna Carta"


@pytest.mark.asyncio
async def test_searxng_web_search_converts_results_to_chunks(monkeypatch) -> None:
    from app.services.retrieval.web_search import WebSearchService

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "results": [
                    {
                        "title": "World War I",
                        "url": "https://example.org/ww1",
                        "content": "World War I lasted from 1914 to 1918.",
                        "score": 0.8,
                    },
                    {
                        "title": "World War II",
                        "url": "https://example.org/ww2",
                        "content": "World War II lasted from 1939 to 1945.",
                        "score": 0.7,
                    },
                ]
            }

    class FakeClient:
        def __init__(self, timeout, headers=None):
            self.timeout = timeout
            self.headers = headers

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def get(self, url, params):
            assert url == "http://searxng.local/search"
            assert params["format"] == "json"
            assert params["q"] == "world wars"
            return FakeResponse()

    monkeypatch.setattr("app.services.retrieval.web_search.httpx.AsyncClient", FakeClient)

    chunks = await WebSearchService(base_url="http://searxng.local").search("world wars", max_results=2)

    assert len(chunks) == 2
    assert chunks[0]["source_type"] == "external_web"
    assert chunks[0]["source_url"] == "https://example.org/ww1"
    assert chunks[0]["document_title"] == "World War I"
    assert "1914" in chunks[0]["content"]


@pytest.mark.asyncio
async def test_web_search_returns_empty_when_unconfigured(monkeypatch) -> None:
    from unittest.mock import AsyncMock
    from app.services.retrieval.web_search import WebSearchService

    monkeypatch.setattr(WebSearchService, "_wikipedia_api_search", AsyncMock(return_value=[]))
    assert await WebSearchService(base_url="").search("anything") == []

@pytest.mark.asyncio
async def test_web_search_prefers_trusted_sources_and_filters_weak_domains(monkeypatch) -> None:
    from app.services.retrieval.web_search import WebSearchService

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "results": [
                    {
                        "title": "SEO summary",
                        "url": "https://dinhnghia.vn/chien-dich-ho-chi-minh.html",
                        "content": "Generic study summary.",
                        "score": 20.0,
                    },
                    {
                        "title": "Social result",
                        "url": "https://facebook.com/example/post",
                        "content": "Social snippet.",
                        "score": 19.0,
                    },
                    {
                        "title": "Official archive",
                        "url": "https://tulieuvankien.dangcongsan.vn/ho-so-su-kien",
                        "content": "Official document snippet.",
                        "score": 0.4,
                    },
                    {
                        "title": "Wikipedia",
                        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_H%E1%BB%93_Ch%C3%AD_Minh",
                        "content": "Encyclopedic snippet.",
                        "score": 0.3,
                    },
                ]
            }

    class FakeClient:
        def __init__(self, timeout, headers=None):
            self.timeout = timeout
            self.headers = headers

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def get(self, url, params):
            return FakeResponse()

    monkeypatch.setattr("app.services.retrieval.web_search.httpx.AsyncClient", FakeClient)

    chunks = await WebSearchService(base_url="http://searxng.local").search(
        "chiến dịch hồ chí minh",
        max_results=4,
    )

    urls = [chunk["source_url"] for chunk in chunks]
    assert urls == [
        "https://tulieuvankien.dangcongsan.vn/ho-so-su-kien",
        "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_H%E1%BB%93_Ch%C3%AD_Minh",
    ]
    assert chunks[0]["score"] > 3


@pytest.mark.asyncio
async def test_web_search_uses_wikipedia_fallback_for_world_wars_when_searxng_empty(monkeypatch) -> None:
    from app.services.retrieval.web_search import WebSearchService

    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class FakeClient:
        def __init__(self, timeout, headers=None):
            self.timeout = timeout
            self.headers = headers

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def get(self, url, params=None):
            if url == "http://searxng.local/search":
                return FakeResponse({"results": []})
            if "World_War_II" in url:
                return FakeResponse(
                    {
                        "title": "World War II",
                        "extract": "World War II was a global conflict involving most of the world's countries.",
                        "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/World_War_II"}},
                    }
                )
            if "World_War_I" in url:
                return FakeResponse(
                    {
                        "title": "World War I",
                        "extract": "World War I was a global conflict between two coalitions.",
                        "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/World_War_I"}},
                    }
                )
            raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr("app.services.retrieval.web_search.httpx.AsyncClient", FakeClient)

    chunks = await WebSearchService(base_url="http://searxng.local").search(
        "so sánh chiến tranh thế giới thứ nhất và thứ hai",
        max_results=4,
    )

    assert [chunk["document_title"] for chunk in chunks] == ["World War I", "World War II"]
    assert all(chunk["source_type"] == "external_web" for chunk in chunks)
