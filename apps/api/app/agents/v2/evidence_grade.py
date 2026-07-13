"""CRAG-lite evidence grading using retrieval signals already available."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Literal

from app.agents.v2.budgets import (
    GRADE_AMBIGUOUS_SCORE,
    GRADE_AMBIGUOUS_SUBJECT,
    GRADE_CORRECT_SCORE,
    GRADE_CORRECT_SUBJECT,
)

EvidenceGrade = Literal["Correct", "Ambiguous", "Incorrect"]

_QUERY_STOPWORDS = {
    "cac",
    "cot",
    "cua",
    "cho",
    "chien",
    "dinh",
    "duoc",
    "dung",
    "gi",
    "hiep",
    "la",
    "lich",
    "loi",
    "nghia",
    "nguyen",
    "nhan",
    "nao",
    "nam",
    "noi",
    "su",
    "tai",
    "theo",
    "the",
    "thang",
    "trong",
    "va",
    "viet",
}


def _tokenize(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKD", text.lower())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    normalized = normalized.replace("đ", "d")
    normalized = re.sub(r"\bgio[\s-]+ne[\s-]+vo\b", "geneve", normalized)
    normalized = re.sub(r"\bgeneva\b", "geneve", normalized)
    return {t for t in re.findall(r"\w+", normalized) if len(t) > 2}


def _item_score(item: dict[str, Any]) -> float:
    for key in ("rerank_score", "cross_encoder_score", "retrieval_score", "score"):
        val = item.get(key)
        if val is not None:
            try:
                return float(val)
            except (TypeError, ValueError):
                continue
    return 0.0


def _years(text: str) -> set[str]:
    return set(re.findall(r"\b(1[0-9]{3}|20[0-2][0-9])\b", text))


def partition_evidence_items(
    query: str, items: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Partition candidates using query subject anchors and explicit year conflicts."""
    query_years = _years(query)
    anchors = _tokenize(query) - _QUERY_STOPWORDS - query_years
    relevant: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for item in items:
        blob = " ".join(
            [
                str(item.get("content", "")),
                " ".join(item.get("section_path") or []),
                str(item.get("document_title") or ""),
            ]
        )
        item_years = _years(blob)
        if query_years and item_years and query_years.isdisjoint(item_years):
            rejected.append({"item": item, "reason": "year_conflict"})
            continue
        matched_anchors = anchors & _tokenize(blob)
        required_matches = min(2, len(anchors))
        if query.strip() and (
            not required_matches or len(matched_anchors) < required_matches
        ):
            rejected.append({"item": item, "reason": "subject_mismatch"})
            continue
        relevant.append(item)

    return relevant, rejected


def _subject_overlap(query: str, items: list[dict[str, Any]], top_n: int = 3) -> float:
    q_tokens = _tokenize(query)
    if not q_tokens or not items:
        return 0.0
    best = 0.0
    ranked = sorted(items, key=_item_score, reverse=True)[:top_n]
    for item in ranked:
        blob = " ".join(
            [
                str(item.get("content", "")),
                " ".join(item.get("section_path") or []),
                str(item.get("document_title") or ""),
            ]
        )
        ev = _tokenize(blob)
        if not ev:
            continue
        best = max(best, len(q_tokens & ev) / max(len(q_tokens), 1))
    return round(best, 4)


def _year_match_bonus(query: str, items: list[dict[str, Any]]) -> float:
    years = _years(query)
    if not years:
        return 0.0
    for item in items:
        content = str(item.get("content", ""))
        if any(y in content for y in years):
            return 0.1
    return 0.0


def _requires_location_answer(query: str) -> bool:
    normalized = unicodedata.normalize("NFKD", query.lower())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char)).replace("đ", "d")
    return any(phrase in normalized for phrase in ("o dau", "mien nao", "vung nao", "tinh nao", "dia phuong nao"))


def _has_location_answer(items: list[dict[str, Any]]) -> bool:
    """Reject topic-only evidence for questions whose answer must be a place."""
    location_pattern = re.compile(
        r"\b(?:mien\s+(?:bac|nam|trung)|(?:bac|nam|trung)\s+bo|phia\s+(?:bac|nam)|"
        r"ha\s+noi|hai\s+phong|sai\s+gon|hue|da\s+nang|tinh|thanh\s+pho|huyen|xa|vung)\b"
    )
    for item in items:
        normalized = unicodedata.normalize("NFKD", str(item.get("content", "")).lower())
        normalized = "".join(char for char in normalized if not unicodedata.combining(char)).replace("đ", "d")
        if location_pattern.search(normalized):
            return True
    return False


def grade_evidence(
    query: str,
    evidence_ledger: list[dict[str, Any]],
    *,
    correct_score: float = GRADE_CORRECT_SCORE,
    correct_subject: float = GRADE_CORRECT_SUBJECT,
    ambiguous_score: float = GRADE_AMBIGUOUS_SCORE,
    ambiguous_subject: float = GRADE_AMBIGUOUS_SUBJECT,
    scoped_to_document: bool = False,
) -> dict[str, Any]:
    """Return grade + diagnostic signals for research policy.

    When ``scoped_to_document`` is True (chat attachment / document_id filter),
    subject-anchor rejection is skipped: the corpus is already limited to one file,
    so vague queries like "file này nói về gì" must not zero-out all chunks.
    """
    if scoped_to_document and evidence_ledger:
        relevant_items = list(evidence_ledger)
        rejected_items: list[dict[str, Any]] = []
        top_score = max(_item_score(i) for i in relevant_items)
        # Attachment scope already guarantees relevance; treat as Correct/Ambiguous.
        grade: EvidenceGrade = "Correct" if top_score >= ambiguous_score or top_score > 0 else "Ambiguous"
        return {
            "evidence_grade": grade,
            "top_score": round(top_score, 4),
            "subject_overlap": 1.0,
            "year_bonus": 0.0,
            "relevant_items": relevant_items,
            "rejected_items": rejected_items,
            "scoped_to_document": True,
        }

    relevant_items, rejected_items = partition_evidence_items(query, evidence_ledger)
    if not relevant_items:
        return {
            "evidence_grade": "Incorrect",
            "top_score": 0.0,
            "subject_overlap": 0.0,
            "year_bonus": 0.0,
            "relevant_items": [],
            "rejected_items": rejected_items,
        }

    top_score = max(_item_score(i) for i in relevant_items)
    subject = _subject_overlap(query, relevant_items)
    year_bonus = _year_match_bonus(query, relevant_items)
    adjusted_subject = min(1.0, subject + year_bonus)

    answer_shape_supported = not _requires_location_answer(query) or _has_location_answer(relevant_items)
    if not answer_shape_supported:
        grade = "Incorrect"
    elif top_score >= correct_score and adjusted_subject >= correct_subject:
        grade = "Correct"
    elif top_score >= ambiguous_score or adjusted_subject >= ambiguous_subject:
        grade = "Ambiguous"
    else:
        grade = "Incorrect"

    return {
        "evidence_grade": grade,
        "top_score": round(top_score, 4),
        "subject_overlap": adjusted_subject,
        "year_bonus": year_bonus,
        "answer_shape_supported": answer_shape_supported,
        "relevant_items": relevant_items,
        "rejected_items": rejected_items,
    }


def rule_rewrite_query(query: str, gap: str | None = None) -> str:
    """Zero-LLM corrective query rewrite: emphasize entities/years from gap or query."""
    base = (gap or query or "").strip()
    if not base:
        return query
    # Prefer gap text; append distinctive years from original query if missing
    years = re.findall(r"\b(1[0-9]{3}|20[0-2][0-9])\b", query)
    rewritten = base
    for y in years:
        if y not in rewritten:
            rewritten = f"{rewritten} {y}"
    # Light boost phrases for VN history retrieval
    if not any(k in rewritten.lower() for k in ("lịch sử", "chiến", "hiệp định", "cách mạng")):
        rewritten = f"{rewritten} lịch sử Việt Nam"
    return rewritten.strip()
