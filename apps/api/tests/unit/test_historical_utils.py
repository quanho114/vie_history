"""Unit tests for Vietnamese historical search expansion utilities."""

from app.services.retrieval.historical_utils import (
    normalize_vietnamese_text,
    expand_historical_query,
    historical_focus_queries,
)


def test_normalize_vietnamese_text() -> None:
    """Ensure tone marks and casing are successfully stripped."""
    assert normalize_vietnamese_text("Nguyễn Huệ") == "nguyen hue"
    assert normalize_vietnamese_text("Lý Thường Kiệt") == "ly thuong kiet"
    assert normalize_vietnamese_text("Mậu Thân") == "mau than"


def test_expand_historical_query_entity() -> None:
    """Ensure name aliases are expanded correctly in historical queries."""
    query = "Tiểu sử của Hồ Thơm"
    expanded = expand_historical_query(query)
    
    assert "Hồ Thơm" in expanded
    assert "Quang Trung" in expanded
    assert "Nguyễn Huệ" in expanded
    assert "Bắc Bình Vương" in expanded


def test_expand_historical_query_can_chi() -> None:
    """Ensure Can Chi calendar years are expanded to solar years in queries."""
    query = "Sự kiện năm Kỷ Dậu"
    expanded = expand_historical_query(query)
    
    assert "Kỷ Dậu" in expanded
    assert "1789" in expanded
    assert "1969" in expanded


def test_expand_historical_query_combined() -> None:
    """Ensure combined query expansions perform optimally."""
    query = "Chiến thắng năm Kỷ Dậu của Quang Trung"
    expanded = expand_historical_query(query)
    
    assert "Quang Trung" in expanded
    assert "Nguyễn Huệ" in expanded
    assert "Kỷ Dậu" in expanded
    assert "1789" in expanded


def test_expand_historical_query_does_not_expand_person_alias_inside_campaign_name() -> None:
    """Campaign names containing a person name must not become person-biography queries."""
    query = "Chiến dịch Hồ Chí Minh đang có những sự kiện gì?"
    expanded = expand_historical_query(query)

    assert expanded == query
    assert "Nguyễn Ái Quốc" not in expanded
    assert "Bác Hồ" not in expanded


def test_historical_focus_queries_keep_named_event_searches_short() -> None:
    queries = historical_focus_queries("Chiến dịch Huế – Đà Nẵng diễn ra năm 1975?")

    assert queries[:2] == ["Chiến dịch Huế – Đà Nẵng", "Huế Đà Nẵng 1975"]
    assert all(len(query.replace("–", "").split()) <= 5 for query in queries)


def test_historical_focus_queries_preserve_campaign_title_without_person_expansion() -> None:
    queries = historical_focus_queries("Chiến dịch Hồ Chí Minh diễn ra năm 1975?")

    assert "Chiến dịch Hồ Chí Minh" in queries
    assert "Nguyễn Ái Quốc" not in queries


def test_historical_focus_queries_keep_catalog_title_variants() -> None:
    queries = historical_focus_queries("So sánh Chiến tranh đặc biệt và Chiến tranh cục bộ")

    assert "Chiến tranh cục bộ (Chiến tranh Việt Nam)" in queries
