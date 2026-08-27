"""Unit tests for query metadata boosting in QueryService."""

import pytest
from unittest.mock import AsyncMock, MagicMock
from app.services.retrieval.historical_utils import expand_historical_query
from app.services.retrieval.query_service import QueryService, has_strong_keyword_anchor


def test_bm25_anchor_gate_rejects_fuzzy_neighbor_without_named_anchor() -> None:
    candidate = {
        "document_title": "Trần Văn Hương",
        "section_title": "Tiểu sử",
        "content": "Một nhân vật lịch sử Việt Nam.",
    }

    assert has_strong_keyword_anchor("trận Bạch Đằng 1288", candidate) is False


def test_numeric_anchor_gate_does_not_accept_diacritics_collision() -> None:
    candidate = {
        "document_title": "Trần Vinh Ngọc",
        "content": "Ông là Bí thư Đảng ủy và một tướng lĩnh.",
    }

    assert has_strong_keyword_anchor("trận Bạch Đằng 1288", candidate) is False


def test_bm25_anchor_gate_accepts_exact_event_and_year() -> None:
    candidate = {
        "document_title": "Trận Bạch Đằng năm 1288",
        "section_title": "Diễn biến",
        "content": "Chiến thắng trên sông Bạch Đằng.",
    }

    assert has_strong_keyword_anchor("trận Bạch Đằng 1288", candidate) is True


def test_named_title_anchor_accepts_exact_multi_token_event_phrase() -> None:
    candidate = {
        "document_title": "Chiến dịch Hồ Chí Minh",
        "content": "Chiến dịch diễn ra trong tháng 4 năm 1975.",
    }

    assert has_strong_keyword_anchor(
        "Chiến dịch Hồ Chí Minh diễn ra vào thời gian nào và đạt kết quả gì?",
        candidate,
    ) is True


def test_alias_expansion_can_provide_a_strong_event_anchor() -> None:
    candidate = {
        "document_title": "Trận Buôn Ma Thuột",
        "content": "Mở đầu Chiến dịch Tây Nguyên năm 1975.",
    }

    assert has_strong_keyword_anchor(
        "Chiến dịch Tây Nguyên năm 1975 (Trận Buôn Ma Thuột, Tây Nguyên 1975)",
        candidate,
    ) is True


def test_alias_title_anchor_can_ignore_missing_year_in_alias_document() -> None:
    candidate = {
        "document_title": "Huế",
        "content": "Huế là một địa danh lịch sử.",
    }

    assert has_strong_keyword_anchor(
        "Chiến dịch Huế – Đà Nẵng diễn ra vào tháng nào năm 1975?",
        candidate,
    ) is True


def test_explicit_title_filter_accepts_canonical_alias_title() -> None:
    service = QueryService(use_hyde=False)
    results = [
        {"document_title": "Chiến dịch Đường 9 – Khe Sanh", "content": "Khe Sanh"},
        {"document_title": "Khe Sanh", "content": "Khe Sanh"},
    ]

    filtered = service._filter_to_explicit_document_title(
        "Trận Khe Sanh 1968 kéo dài bao nhiêu ngày? "
        "(Chiến dịch Đường 9 – Khe Sanh, Chiến dịch Khe Sanh)",
        results,
    )

    assert [item["document_title"] for item in filtered] == [
        "Chiến dịch Đường 9 – Khe Sanh",
        "Khe Sanh",
    ]


def test_historical_alias_expansion_tolerates_event_title_punctuation() -> None:
    expanded = expand_historical_query("Chiến dịch Huế – Đà Nẵng diễn ra năm nào?")

    assert "Huế Đà Nẵng 1975" in expanded


@pytest.mark.asyncio
async def test_focused_bm25_results_are_interleaved_by_rank(monkeypatch) -> None:
    service = QueryService(use_hyde=False)

    async def focused_search(query, top_k, filters):
        return [
            {"id": f"{query}-r1", "document_title": query, "content": query},
            {"id": f"{query}-r2", "document_title": query, "content": query},
        ]

    monkeypatch.setattr(service, "_bm25_search", focused_search)
    merged = await service._augment_bm25_results(
        focus_queries=["alias-a", "alias-b"],
        broad_results=[{"id": "broad-r1", "document_title": "Broad", "content": "Broad"}],
        candidate_size=10,
        filters=None,
    )

    assert [item["id"] for item in merged] == [
        "alias-a-r1",
        "alias-b-r1",
        "alias-a-r2",
        "alias-b-r2",
        "broad-r1",
    ]


@pytest.mark.asyncio
async def test_explicit_query_gate_rejects_dense_neighbour_without_anchor(monkeypatch) -> None:
    service = QueryService(use_hyde=False)

    async def first_stage(*args, **kwargs):
        return (
            [{
                "id": "dense-neighbour",
                "score": 0.42,
                "payload": {
                    "document_title": "Trần Văn Hương",
                    "content": "Một nhân vật lịch sử Việt Nam.",
                },
            }],
            [{
                "id": "lexical-neighbour",
                "score": 0.2,
                "document_title": "Trần Văn Hương",
                "content": "Một nhân vật lịch sử Việt Nam.",
            }],
        )

    monkeypatch.setattr(service, "_first_stage", first_stage)

    results = await service.hybrid_search(
        query="trận Bạch Đằng 1288",
        top_k=5,
        skip_rerank=True,
    )

    assert results == []

@pytest.mark.asyncio
async def test_metadata_aware_boosting(monkeypatch) -> None:
    # Mock search dependencies
    mock_embedder = MagicMock()
    mock_vector = MagicMock()
    mock_fusion = MagicMock()
    
    # Mock fusion output: two items, one with dynasty Nguyễn and one without
    mock_fusion.fuse.return_value = [
        {
            "id": "1",
            "document_id": "doc1",
            "document_title": "Doc 1",
            "content": "Content about Nguyễn dynasty",
            "rrf_score": 0.5,
            "score": 0.5,
            "dynasty": "Nguyễn"
        },
        {
            "id": "2",
            "document_id": "doc2",
            "document_title": "Doc 2",
            "content": "Content about Lý dynasty",
            "rrf_score": 0.8,
            "score": 0.8,
            "dynasty": "Lý"
        }
    ]

    service = QueryService(
        embedder=mock_embedder,
        vector_search=mock_vector,
        candidate_size=10,
        final_top_k=5,
        use_hyde=False
    )
    service.fusion = mock_fusion
    
    # Mock first stage to return empty lists since we mock fusion
    async def mock_first_stage(*args, **kwargs):
        return [], []
    monkeypatch.setattr(service, "_first_stage", mock_first_stage)
    
    # Search for something containing "Nguyễn"
    results = await service.hybrid_search(
        query="Kinh đô triều Nguyễn",
        top_k=2,
        skip_rerank=True
    )
    
    # Result "1" (Nguyễn) originally had score 0.5, with 1.2x boost it should be 0.6
    # Result "2" (Lý) originally had score 0.8, no boost
    # Thus, result 2 should still be first (0.8 vs 0.6)
    assert results[0]["chunk_id"] == "2"
    assert results[0]["score"] == 0.8
    assert results[1]["chunk_id"] == "1"
    assert abs(results[1]["score"] - 0.6) < 1e-5
