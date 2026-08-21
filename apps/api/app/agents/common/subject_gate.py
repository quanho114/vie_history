"""Subject / entity gates for retrieval evidence.

Systemic rules:
1. Person factoids ("X là ai") require evidence that mentions the person name.
2. Multi-token proper names in the query must appear substantially in evidence.
3. Prevents open-RAG extractive dumps of unrelated top-k BM25 hits.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

_PERSON_QUERY_MARKERS = (
    "là ai",
    "la ai",
    "who is",
    "who was",
    "tiểu sử",
    "tieu su",
    "quê quán",
    "que quan",
    "sinh năm",
    "sinh nam",
)

_STRIP_PREFIX = re.compile(
    r"^(ê|ê bạn|alo|alô|này|này bạn|bạn ơi|ơi|uhm|à|ạ)[,\s]+",
    re.IGNORECASE,
)
_STRIP_QUESTION = re.compile(
    r"\b(là ai|la ai|who is|who was|tiểu sử|tieu su|của ai|sinh năm nào|mất năm nào)\b[?.!]*",
    re.IGNORECASE,
)

_QUERY_NOISE = {
    "cac",
    "cua",
    "cho",
    "duoc",
    "dung",
    "gi",
    "la",
    "lai",
    "mot",
    "nao",
    "nay",
    "nhung",
    "nhu",
    "the",
    "thi",
    "trong",
    "va",
    "ve",
    "voi",
    "ai",
    "ban",
    "e",
    "oi",
    "uhm",
}


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", (text or "").lower())
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return normalized.replace("đ", "d")


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", _fold(text))


def is_person_factoid_query(query: str) -> bool:
    q = _fold(query)
    return any(m in q for m in _PERSON_QUERY_MARKERS)


def extract_focus_entity(query: str) -> str | None:
    """Pull likely person/entity surface form from a short factoid query."""
    q = (query or "").strip()
    if not q:
        return None
    q = _STRIP_PREFIX.sub("", q).strip(" .,!?:;")
    q = _STRIP_QUESTION.sub(" ", q)
    q = re.sub(r"\s+", " ", q).strip(" .,!?:;")
    # Drop leftover noise tokens
    parts = [p for p in q.split() if _fold(p) not in _QUERY_NOISE and len(p) > 1]
    if not parts:
        return None
    # Prefer 2–5 token names (Vietnamese full names)
    if len(parts) > 5:
        parts = parts[:5]
    if len(parts) < 1:
        return None
    return " ".join(parts)


def entity_name_tokens(entity: str) -> list[str]:
    toks = [t for t in _tokens(entity) if t not in _QUERY_NOISE and len(t) > 1]
    # Keep distinctive tokens; drop single-letter
    return toks


def blob_contains_entity(blob: str, entity: str, *, min_ratio: float = 0.67) -> bool:
    """True if the entity is mentioned in blob (title/content).

    Prefer full-phrase match. For short Vietnamese personal names (2–4 tokens),
    require ALL name tokens — partial overlap ("Văn" in many names) is not enough.
    """
    name_toks = entity_name_tokens(entity)
    if not name_toks:
        return True
    folded_entity = re.sub(r"\s+", " ", _fold(entity)).strip()
    folded_blob = re.sub(r"\s+", " ", _fold(blob)).strip()
    if folded_entity and folded_entity in folded_blob:
        return True
    blob_toks = set(_tokens(blob))
    # Personal / short names: all tokens required (avoid Văn / Minh collisions)
    if 2 <= len(name_toks) <= 4:
        return all(t in blob_toks for t in name_toks)
    hit = sum(1 for t in name_toks if t in blob_toks)
    need = max(1, int(round(len(name_toks) * min_ratio)))
    return hit >= need


def item_matches_entity(item: dict[str, Any], entity: str) -> bool:
    blob = " ".join(
        [
            str(item.get("content") or ""),
            " ".join(item.get("section_path") or []),
            str(item.get("document_title") or item.get("title") or ""),
        ]
    )
    return blob_contains_entity(blob, entity)


def filter_items_by_entity(
    items: list[dict[str, Any]], entity: str | None
) -> list[dict[str, Any]]:
    if not entity or not items:
        return list(items or [])
    return [it for it in items if item_matches_entity(it, entity)]


def query_requires_entity_evidence(query: str) -> str | None:
    """If query mentions a specific historical entity, return focus entity that evidence must mention."""
    q_lower = (query or "").lower()
    # Check for historical figures or specific entities in query
    for kw in ["quang trung", "nguyễn huệ", "bạch đằng", "lam sơn", "lê lợi", "ngô quyền", "trần hưng đạo"]:
        if kw in q_lower:
            return kw

    if not is_person_factoid_query(query):
        entity = extract_focus_entity(query)
        if entity and 2 <= len(entity.split()) <= 4 and len(query.split()) <= 8:
            if not any(
                k in _fold(query)
                for k in ("chien dich", "hiep dinh", "tran ", "su kien", "tai sao", "y nghia")
            ):
                return entity
        return None
    return extract_focus_entity(query)
