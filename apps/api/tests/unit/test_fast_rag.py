"""Tests for the single-pass Fast RAG grounding contract."""

from app.agents.fast_rag import (
    build_fast_rag_prompt,
    citation_indices,
    ground_answer,
)


def _chunks():
    return [
        {
            "chunk_id": "c1",
            "document_id": "d1",
            "document_title": "Điện Biên Phủ",
            "source_url": "https://example.test/1",
            "content": "Chiến dịch Điện Biên Phủ kết thúc ngày 7 tháng 5 năm 1954. Đây là thắng lợi quân sự quan trọng.",
            "rerank_score": 0.9,
        },
        {
            "chunk_id": "c2",
            "document_id": "d2",
            "document_title": "Hiệp định Genève",
            "source_url": "https://example.test/2",
            "content": "Hiệp định Genève về Đông Dương được ký kết trong tháng 7 năm 1954.",
            "rerank_score": 0.8,
        },
    ]


def test_prompt_uses_stable_source_ids_and_bounded_context():
    chunks = _chunks()
    chunks[0]["content"] = chunks[0]["content"] * 500
    prompt = build_fast_rag_prompt("Điện Biên Phủ kết thúc khi nào?", chunks)

    assert "[S1]" in prompt.user
    assert "[S2]" in prompt.user
    assert len(prompt.user) < 10_500
    assert prompt.max_tokens <= 220


def test_ground_answer_filters_to_cited_sources():
    grounded = ground_answer(
        "Chiến dịch kết thúc ngày 7 tháng 5 năm 1954 [S1].",
        "Chiến dịch kết thúc khi nào?",
        _chunks(),
        repair_invalid=False,
    )

    assert grounded.citation_validation_passed is True
    assert grounded.used_source_indices == (1,)
    assert [item["source_index"] for item in grounded.citations] == [1]


def test_invalid_marker_is_not_published_as_a_source_card():
    grounded = ground_answer(
        "Thông tin không có trong nguồn [S9].",
        "Câu hỏi",
        _chunks(),
        repair_invalid=False,
    )

    assert grounded.citation_validation_passed is False
    assert grounded.citations == []


def test_blocking_path_repairs_missing_citations_with_extractive_evidence():
    grounded = ground_answer(
        "Một câu trả lời không có citation.",
        "Điện Biên Phủ kết thúc khi nào?",
        _chunks(),
        repair_invalid=True,
    )

    assert grounded.extractive_fallback is True
    assert grounded.citation_validation_passed is True
    assert citation_indices(grounded.answer)
    assert grounded.citations