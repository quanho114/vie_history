"""Unit tests for vector search metadata filters."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services.retrieval.vector_search import VectorSearch


class _FakeQueryResult:
    points: list = []


class _FakeClient:
    def __init__(self) -> None:
        self.last_filter = None

    def query_points(self, **kwargs):
        self.last_filter = kwargs.get("query_filter")
        return _FakeQueryResult()


class _FakeCollectionClient:
    def __init__(self, existing_size: int | None) -> None:
        self.existing_size = existing_size
        self.deleted: list[str] = []
        self.created: list[dict] = []

    def get_collections(self):
        return SimpleNamespace(collections=[SimpleNamespace(name="historiai_chunks")])

    def get_collection(self, collection_name: str):
        return SimpleNamespace(
            config=SimpleNamespace(
                params=SimpleNamespace(
                    vectors=SimpleNamespace(size=self.existing_size),
                ),
            ),
        )

    def delete_collection(self, collection_name: str) -> None:
        self.deleted.append(collection_name)

    def create_collection(self, **kwargs) -> None:
        self.created.append(kwargs)


@pytest.mark.asyncio
async def test_vector_search_without_year_filter_does_not_limit_to_1945_1975(monkeypatch) -> None:
    search = VectorSearch()
    fake_client = _FakeClient()
    search._client = fake_client

    async def no_connect() -> None:
        return None

    monkeypatch.setattr(search, "connect", no_connect)

    await search.search([0.1, 0.2], filters={})

    assert fake_client.last_filter is None


@pytest.mark.asyncio
async def test_vector_search_applies_explicit_year_filter(monkeypatch) -> None:
    search = VectorSearch()
    fake_client = _FakeClient()
    search._client = fake_client

    async def no_connect() -> None:
        return None

    monkeypatch.setattr(search, "connect", no_connect)

    await search.search([0.1, 0.2], filters={"year_from": 40, "year_to": 43})

    assert fake_client.last_filter is not None
    dumped = fake_client.last_filter.model_dump()
    assert dumped["must"][0]["range"]["gte"] == 40
    assert dumped["must"][0]["range"]["lte"] == 43


def test_ensure_collection_recreates_when_vector_size_mismatches() -> None:
    search = VectorSearch(collection_name="historiai_chunks", vector_size=384)
    fake_client = _FakeCollectionClient(existing_size=1024)
    search._client = fake_client

    search._ensure_collection_sync()

    assert fake_client.deleted == ["historiai_chunks"]
    assert len(fake_client.created) == 1
    assert fake_client.created[0]["collection_name"] == "historiai_chunks"
    assert fake_client.created[0]["vectors_config"].size == 384


def test_ensure_collection_keeps_matching_vector_size() -> None:
    search = VectorSearch(collection_name="historiai_chunks", vector_size=384)
    fake_client = _FakeCollectionClient(existing_size=384)
    search._client = fake_client

    search._ensure_collection_sync()

    assert fake_client.deleted == []
    assert fake_client.created == []
