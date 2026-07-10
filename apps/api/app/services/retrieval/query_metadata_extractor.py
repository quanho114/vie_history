"""Deterministic metadata extraction for historical queries."""

from __future__ import annotations

DYNASTY_KEYWORDS = {
    "Hồ": ["nhà hồ", "hồ quý ly", "hồ hán thương"],
    "Nguyễn": [
        "nhà nguyễn", "triều nguyễn", "gia long", "minh mạng", "tự đức",
        "khải định", "thiệu trị", "đồng khánh", "bảo đại",
    ],
    "Lê": ["nhà lê", "triều lê", "lê lợi", "hậu lê", "tiền lê", "lê thánh tông"],
    "Trần": ["nhà trần", "triều trần", "trần hưng đạo", "trần nhân tông", "trần thái tông"],
    "Lý": ["nhà lý", "triều lý", "lý thái tổ", "lý thường kiệt", "lý thái tông"],
    "Tây Sơn": ["tây sơn", "quang trung", "nguyễn huệ"],
}


async def extract_query_metadata(query: str, api_key: str | None = None) -> dict:
    """Extract known metadata without adding an LLM call to retrieval latency."""
    normalized = query.casefold()
    dynasty = next(
        (
            name
            for name, keywords in DYNASTY_KEYWORDS.items()
            if any(keyword in normalized for keyword in keywords)
        ),
        None,
    )
    return {"dynasty": dynasty}