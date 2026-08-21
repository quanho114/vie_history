"""Person factoid subject gate — systemic, not name-specific."""

from __future__ import annotations

from app.agents.common.subject_gate import (
    blob_contains_entity,
    extract_focus_entity,
    is_person_factoid_query,
    item_matches_entity,
    query_requires_entity_evidence,
)
from app.agents.v2.evidence_grade import grade_evidence, partition_evidence_items


def test_extract_entity_from_chatty_person_query() -> None:
    assert is_person_factoid_query("ê, chu văn biên là ai")
    entity = extract_focus_entity("ê, chu văn biên là ai")
    assert entity is not None
    low = entity.casefold()
    assert "chu" in low or "biên" in low or "bien" in low
    assert "là ai" not in low


def test_entity_gate_rejects_off_topic_chunks() -> None:
    q = "Chu Văn Biên là ai?"
    entity = query_requires_entity_evidence(q)
    assert entity
    good = {
        "content": "Chu Văn Biên (1912–2006) là nhà cách mạng Việt Nam.",
        "document_title": "Chu Văn Biên",
    }
    bad = {
        "content": "Trung tướng Dương Văn Minh, Chủ tịch Hội đồng Quân nhân Cách mạng.",
        "document_title": "Dương Văn Minh",
    }
    assert item_matches_entity(good, entity)
    assert not item_matches_entity(bad, entity)

    rel, rej = partition_evidence_items(q, [good, bad])
    assert good in rel
    assert any(r["reason"] == "entity_mismatch" for r in rej)


def test_grade_does_not_soft_recover_person_offtopic() -> None:
    q = "Chu Văn Biên là ai?"
    junk = [
        {
            "content": "Chiến dịch Điện Biên Phủ năm 1954.",
            "document_title": "Chiến dịch Điện Biên Phủ",
            "rerank_score": 0.9,
        },
        {
            "content": "Việt Minh phát hành Ngũ tự kinh.",
            "document_title": "Việt Minh",
            "rerank_score": 0.88,
        },
    ]
    g = grade_evidence(q, junk)
    assert g["relevant_items"] == []
    assert g["evidence_grade"] == "Incorrect"


def test_blob_contains_entity_ratio() -> None:
    assert blob_contains_entity("Chu Văn Biên sinh năm 1912", "Chu Văn Biên")
    assert not blob_contains_entity("Dương Văn Minh đảo chính 1963", "Chu Văn Biên")
