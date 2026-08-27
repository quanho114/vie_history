from __future__ import annotations

import json
from pathlib import Path
from app.services.retrieval.historical_utils import expand_historical_query

# Fallback alias mapping in case entity_aliases.json is not found
HISTORICAL_ALIASES: dict[str, list[str]] = {
    "quang trung": ["Nguyễn Huệ", "Bắc Bình Vương", "nhà Tây Sơn"],
    "nguyễn huệ": ["Quang Trung", "Bắc Bình Vương", "tây sơn tam kiệt"],
    "gia long": ["Nguyễn Ánh", "Nguyễn Vương", "Gia Long đế"],
    "nguyễn ánh": ["Gia Long", "Nguyễn Vương"],
    "nguyễn trãi": ["Ức Trai", "Lam Sơn khởi nghĩa"],
    "hồ chí minh": ["Nguyễn Ái Quốc", "Bác Hồ", "Nguyễn Tất Thành", "Chủ tịch Hồ Chí Minh"],
    "võ nguyên giáp": ["Đại tướng Võ Nguyên Giáp", "Anh Văn"],
    "điện biên phủ": ["Chiến dịch Điện Biên Phủ", "trận Điện Biên Phủ"],
    "việt bắc": ["Chiến dịch Việt Bắc", "Hành quân Léa", "Thu - Đông 1947"],
    "biên giới": ["Chiến dịch Biên giới", "Lê Hồng Phong 2", "Thu Đông 1950"],
    "hòa bình": ["Chiến dịch Hòa Bình", "Hòa Bình 1951-1952"],
    "tây bắc": ["Chiến dịch Tây Bắc", "Xứ Thái tự trị"],
    "khe sanh": ["Chiến dịch Đường 9 – Khe Sanh", "Khe Sanh 1968"],
    "lam sơn 719": ["Chiến dịch Lam Sơn 719", "Đường 9 - Nam Lào"],
    "mậu thân": ["Sự kiện Tết Mậu Thân", "Tổng tiến công Tết Mậu Thân", "1968"],
    "đồng khởi": ["Phong trào Đồng khởi", "Đồng khởi Bến Tre", "1960"],
    "tây nguyên": ["Chiến dịch Tây Nguyên", "Trận Buôn Ma Thuột", "1975"],
    "xuân lộc": ["Trận Xuân Lộc", "cánh cửa thép Xuân Lộc", "1975"],
    "hồ chí minh 1975": ["Chiến dịch Hồ Chí Minh", "30 tháng 4 năm 1975"],
    "genève": ["Hiệp định Genève 1954", "Hiệp định Giơ-ne-vơ", "Geneva 1954"],
    "paris": ["Hiệp định Paris 1973", "Hiệp định Pa-ri"]
}


class QueryExpansionAgent:
    """Agent for expanding Vietnamese historical search queries with domain aliases."""

    def __init__(self):
        self.aliases = dict(HISTORICAL_ALIASES)
        self._load_external_aliases()

    def _load_external_aliases(self) -> None:
        """Attempt to load extra aliases from data/entity_aliases.json if available."""
        try:
            alias_path = Path(__file__).resolve().parents[5] / "data" / "entity_aliases.json"
            if alias_path.exists():
                with open(alias_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for key, values in data.items():
                        k_lower = key.lower()
                        existing = self.aliases.get(k_lower, [])
                        self.aliases[k_lower] = list(dict.fromkeys(existing + values))
        except Exception:
            pass

    def expand(self, query: str) -> str:
        """Expand query with historical aliases and entity context."""
        if not query:
            return query

        # Use centralized historical utility expansion first
        expanded = expand_historical_query(query)

        q_lower = query.lower()
        extra_terms: list[str] = []
        for key, aliases in self.aliases.items():
            if key in q_lower:
                for alias in aliases:
                    if alias.lower() not in q_lower and alias not in extra_terms:
                        extra_terms.append(alias)

        if extra_terms:
            return f"{expanded} ({', '.join(extra_terms[:4])})"
        return expanded
