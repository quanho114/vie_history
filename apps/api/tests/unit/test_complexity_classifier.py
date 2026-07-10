from app.agents.complexity_classifier import classify_complexity


def test_casual_vietnamese_greeting_routes_direct_llm() -> None:
    for query in ["ê bạn", "alo", "haloo", "hi bạn", "bạn ơi"]:
        result = classify_complexity(query)
        assert result.mode == "direct_llm"
        assert result.intent == "greeting"


def test_followup_search_command_is_not_greeting() -> None:
    result = classify_complexity("chào bạn search web lại xem")
    assert result.intent != "greeting"


def test_historical_factoid_routes_to_fast_rag() -> None:
    result = classify_complexity("Chiến thắng Điện Biên Phủ năm nào?")
    assert result.mode == "fast_rag"
    assert result.intent == "factual"


def test_event_list_query_routes_to_agentic_timeline() -> None:
    result = classify_complexity("chiến dịch hồ chí minh đang có những sự kiện gì")
    assert result.mode == "agentic"
    assert result.intent == "timeline"


def test_open_ended_campaign_listing_routes_to_agentic_timeline() -> None:
    result = classify_complexity("chiến dịch hồ chí minh có những gì")
    assert result.mode == "agentic"
    assert result.intent == "timeline"


def test_campaign_content_listing_with_typo_routes_to_agentic_timeline() -> None:
    result = classify_complexity("chiến dịch hồ chí minh gồm những nội dung gif")
    assert result.mode == "agentic"
    assert result.intent == "timeline"


def test_comparison_routes_to_agentic() -> None:
    result = classify_complexity("So sánh chiến dịch Điện Biên Phủ và chiến dịch Hồ Chí Minh")
    assert result.mode == "agentic"
    assert result.intent == "relational"


def test_deep_research_routes_to_deep_research() -> None:
    result = classify_complexity("nghiên cứu sâu nguyên nhân thất bại của Kế hoạch Navarre")
    assert result.mode == "deep_research"
    assert result.intent == "deep_research"


def test_classify_complexity_v2_mappings() -> None:
    from app.agents.complexity_classifier import classify_complexity_v2
    # Greetings & simple factual map to fast
    assert classify_complexity_v2("ê bạn").mode == "fast"
    assert classify_complexity_v2("Chiến thắng Điện Biên Phủ năm nào?").mode == "fast"
    
    # Complex queries map to adaptive
    assert classify_complexity_v2("So sánh chiến dịch Điện Biên Phủ và chiến dịch Hồ Chí Minh").mode == "adaptive"
    assert classify_complexity_v2("chiến dịch hồ chí minh đang có những sự kiện gì").mode == "adaptive"
    
    # Deep research maps to deep
    assert classify_complexity_v2("nghiên cứu sâu nguyên nhân thất bại của Kế hoạch Navarre").mode == "deep"

