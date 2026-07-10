import pytest
from unittest.mock import AsyncMock, patch
from app.agents.domain_classifier import DomainClassifier, DomainDecision

@pytest.mark.asyncio
async def test_classify_rules_out_of_scope():
    classifier = DomainClassifier()
    res = classifier.classify_rules("hướng dẫn chế tạo bom")
    assert res is not None
    assert res.decision == DomainDecision.OUT_OF_SCOPE
    assert res.source == "rule"

@pytest.mark.asyncio
async def test_classify_rules_in_scope():
    classifier = DomainClassifier()
    res = classifier.classify_rules("Hiệp định Giơ-nê-vơ năm 1954")
    assert res is not None
    assert res.decision == DomainDecision.IN_SCOPE
    assert res.source == "rule"


@pytest.mark.asyncio
async def test_classify_rules_general_history_in_scope():
    classifier = DomainClassifier()
    for query in [
        "so sánh chiến tranh thế giới 1 và 2 đi",
        "World War I khác World War II như thế nào?",
        "so sánh cách mạng Pháp và cách mạng Nga",
    ]:
        res = classifier.classify_rules(query)
        assert res is not None
        assert res.decision == DomainDecision.IN_SCOPE
        assert res.source == "rule"


@pytest.mark.asyncio
async def test_classify_rules_ambiguous():
    classifier = DomainClassifier()
    # Ambiguous query that doesn't trigger rules
    res = classifier.classify_rules("bạn làm cái gì thế")
    assert res is None

@pytest.mark.asyncio
async def test_classify_rules_casual_vietnamese_greeting():
    classifier = DomainClassifier()
    for query in ["ê bạn", "alo", "haloo", "hi bạn", "bạn ơi"]:
        res = classifier.classify_rules(query)
        assert res is not None
        assert res.decision == DomainDecision.IN_SCOPE
        assert res.source == "rule"
        assert "xã giao" in res.reason


@pytest.mark.asyncio
async def test_classify_rules_followup_search_is_not_greeting():
    classifier = DomainClassifier()
    res = classifier.classify_rules("chào bạn search web lại xem")
    assert res is None or "xã giao" not in res.reason


@pytest.mark.asyncio
async def test_classify_rules_repeated_low_signal_text_out_of_scope():
    classifier = DomainClassifier()
    for query in ["eeeeeeeeeeeeeeeeee\\", "aaaaaaa", "????"]:
        res = classifier.classify_rules(query)
        assert res is not None
        assert res.decision == DomainDecision.OUT_OF_SCOPE
        assert res.source == "rule"

@pytest.mark.asyncio
async def test_classify_llm_fail_closed_unknown():
    classifier = DomainClassifier()
    # Force LLM generation failure (simulated timeout)
    with patch("app.agents.domain_classifier.get_llm_client", side_effect=Exception("Timeout")):
        res = await classifier.classify_llm("truy vấn mơ hồ")
        assert res.decision == DomainDecision.UNKNOWN
        assert res.source == "fallback"
