"""Vietnamese Historical Search Utilities: Entity Normalization and Calendar Expansion."""

import re
import unicodedata

# Map of historical figure aliases to their group of normalized names
HISTORICAL_ALIASES = {
    "nguyen hue": ["Nguyễn Huệ", "Quang Trung", "Bắc Bình Vương", "Hồ Thơm"],
    "quang trung": ["Nguyễn Huệ", "Quang Trung", "Bắc Bình Vương", "Hồ Thơm"],
    "ho thom": ["Nguyễn Huệ", "Quang Trung", "Bắc Bình Vương", "Hồ Thơm"],
    "bac binh vuong": ["Nguyễn Huệ", "Quang Trung", "Bắc Bình Vương", "Hồ Thơm"],
    
    "ly thuong kiet": ["Lý Thường Kiệt", "Ngô Tuấn"],
    "ngo tuan": ["Lý Thường Kiệt", "Ngô Tuấn"],
    
    "tran hung dao": ["Trần Hưng Đạo", "Trần Quốc Tuấn", "Hưng Đạo Đại Vương"],
    "tran quoc tuan": ["Trần Hưng Đạo", "Trần Quốc Tuấn", "Hưng Đạo Đại Vương"],
    "hung dao dai vuong": ["Trần Hưng Đạo", "Trần Quốc Tuấn", "Hưng Đạo Đại Vương"],
    
    "ho chi minh": ["Hồ Chí Minh", "Nguyễn Ái Quốc", "Bác Hồ", "Nguyễn Tất Thành", "Nguyễn Sinh Cung"],
    "nguyen ai quoc": ["Hồ Chí Minh", "Nguyễn Ái Quốc", "Bác Hồ", "Nguyễn Tất Thành", "Nguyễn Sinh Cung"],
    "bac ho": ["Hồ Chí Minh", "Nguyễn Ái Quốc", "Bác Hồ", "Nguyễn Tất Thành", "Nguyễn Sinh Cung"],
    
    "vo nguyen giap": ["Võ Nguyên Giáp", "Đại tướng Võ Nguyên Giáp", "Anh Văn"],
    "anh van": ["Võ Nguyên Giáp", "Đại tướng Võ Nguyên Giáp", "Anh Văn"],

    "gia long": ["Gia Long", "Nguyễn Ánh"],
    "nguyen anh": ["Gia Long", "Nguyễn Ánh"],

    "van tien dung": ["Văn Tiến Dũng", "Đại tướng Văn Tiến Dũng"],
    "tran van tra": ["Trần Văn Trà", "Thượng tướng Trần Văn Trà"],
    "hoang van thai": ["Hoàng Văn Thái", "Đại tướng Hoàng Văn Thái"],
    "nguyen chi thanh": ["Nguyễn Chí Thanh", "Đại tướng Nguyễn Chí Thanh"],
    "le trong tan": ["Lê Trọng Tấn", "Đại tướng Lê Trọng Tấn"],
    "le duan": ["Lê Duẩn", "Tổng Bí thư Lê Duẩn", "Ba Duẩn"],
    "truong chinh": ["Trường Chinh", "Tổng Bí thư Trường Chinh"],
    "pham van dong": ["Phạm Văn Đồng", "Thủ tướng Phạm Văn Đồng"],
    "bao dai": ["Bảo Đại", "Nguyễn Phúc Vĩnh Thụy", "Quốc trưởng Bảo Đại"],
    "ngo dinh diem": ["Ngô Đình Diệm", "Tổng thống Ngô Đình Diệm"],
    "nguyen van thieu": ["Nguyễn Văn Thiệu", "Tổng thống Nguyễn Văn Thiệu"],
    "duong van minh": ["Dương Văn Minh", "Đại tướng Dương Văn Minh", "Tổng thống Dương Văn Minh"],
    "henri navarre": ["Henri Navarre", "Tướng Navarre", "Kế hoạch Navarre"],
    "christian de castries": ["Christian de Castries", "Đờ Cát", "Tướng De Castries"],
    "de castries": ["Christian de Castries", "Đờ Cát", "Tướng De Castries"],

    "chien dich viet bac": ["Chiến dịch Việt Bắc", "Việt Bắc Thu - Đông 1947", "Cuộc hành quân Léa", "Hành quân Léa"],
    "hanh quan lea": ["Chiến dịch Việt Bắc", "Việt Bắc Thu - Đông 1947", "Cuộc hành quân Léa"],
    "chien dich bien gioi": ["Chiến dịch Biên giới", "Chiến dịch Lê Hồng Phong 2", "Lê Hồng Phong 2", "Biên giới 1950"],
    "le hong phong 2": ["Chiến dịch Biên giới", "Chiến dịch Lê Hồng Phong 2", "Biên giới 1950"],
    "chien dich hoa binh": ["Chiến dịch Hòa Bình", "Hòa Bình 1951", "Hòa Bình 1951-1952"],
    "chien dich tay bac": ["Chiến dịch Tây Bắc", "Tây Bắc 1952", "Xứ Thái tự trị"],
    "chien dich thuong lao": ["Chiến dịch Thượng Lào", "Thượng Lào 1953"],
    "chien dich dien bien phu": ["Chiến dịch Điện Biên Phủ", "Điện Biên Phủ", "Trận Điện Biên Phủ"],
    "dien bien phu": ["Chiến dịch Điện Biên Phủ", "Điện Biên Phủ", "Trận Điện Biên Phủ"],
    "hiep dinh geneve": ["Hiệp định Genève", "Hiệp định Giơ-ne-vơ", "Geneva 1954", "Hiệp định Genève 1954"],
    "hiep dinh gio ne vo": ["Hiệp định Genève", "Hiệp định Giơ-ne-vơ", "Geneva 1954", "Hiệp định Genève 1954"],
    "hiep dinh geneva": ["Hiệp định Genève", "Hiệp định Giơ-ne-vơ", "Geneva 1954", "Hiệp định Genève 1954"],
    "hiep dinh paris": ["Hiệp định Paris", "Hiệp định Pa-ri", "Paris 1973", "Hiệp định Paris 1973"],
    "hiep dinh pa ri": ["Hiệp định Paris", "Hiệp định Pa-ri", "Paris 1973", "Hiệp định Paris 1973"],
    "chien dich duong 9 khe sanh": ["Chiến dịch Đường 9 – Khe Sanh", "Chiến dịch Khe Sanh", "Khe Sanh 1968"],
    "khe sanh": ["Chiến dịch Đường 9 – Khe Sanh", "Chiến dịch Khe Sanh", "Khe Sanh 1968"],
    "chien dich lam son 719": ["Chiến dịch Lam Sơn 719", "Đường 9 - Nam Lào", "Lam Sơn 719"],
    "duong 9 nam lao": ["Chiến dịch Lam Sơn 719", "Đường 9 - Nam Lào", "Lam Sơn 719"],
    "tet mau than": ["Sự kiện Tết Mậu Thân", "Tổng tiến công Tết Mậu Thân", "Tết Mậu Thân 1968"],
    "dong khoi": ["Phong trào Đồng khởi", "Đồng khởi Bến Tre", "Đồng khởi 1960"],
    "mat tran dan toc giai phong": ["Mặt trận Dân tộc Giải phóng miền Nam Việt Nam", "Mặt trận Giải phóng miền Nam"],
    "chien dich tay nguyen": ["Chiến dịch Tây Nguyên", "Trận Buôn Ma Thuột", "Tây Nguyên 1975", "Duyên hải Nam Trung Bộ và Tây Nguyên"],
    "buon ma thuot": ["Trận Buôn Ma Thuột", "Chiến dịch Tây Nguyên 1975", "Duyên hải Nam Trung Bộ và Tây Nguyên"],
    "chien dich hue da nang": ["Chiến dịch Huế – Đà Nẵng", "Huế Đà Nẵng 1975", "Huế"],
    "tran xuan loc": ["Trận Xuân Lộc", "Chiến dịch Xuân Lộc", "Xuân Lộc 1975", "phòng tuyến Xuân Lộc"],
    "phong tuyen xuan loc": ["Trận Xuân Lộc", "Chiến dịch Xuân Lộc", "Xuân Lộc 1975", "phòng tuyến Xuân Lộc"],
    "tran doi a1": ["Trận đồi A1", "Chiến dịch Điện Biên Phủ", "Điện Biên Phủ"],
    "doi a1": ["Trận đồi A1", "Chiến dịch Điện Biên Phủ", "Điện Biên Phủ"],
    "thanh co quang tri": ["Quảng Trị", "Trận Thành cổ Quảng Trị"],
    "nghi quyet 15": ["Phong trào Đồng khởi", "Nghị quyết 15"],
    "duong ho chi minh tren bien": ["Đường Trường Sơn", "Hồ Chí Minh"],
    "nguyen quyet": ["Cách mạng Tháng Tám", "Nguyễn Quyết"],
    "nguyen thi binh": ["Hiệp định Paris 1973", "Nguyễn Thị Bình"],
    "chien dich phung hoang": ["Chiến dịch Phụng Hoàng", "Phoenix Program"],
    "phoenix program": ["Chiến dịch Phụng Hoàng", "Phoenix Program"],
    "viet nam hoa chien tranh": ["Việt Nam hóa chiến tranh", "Sự kiện Tết Mậu Thân"],
    "chien tranh dac biet": [
        "Chiến tranh đặc biệt",
        "Chiến tranh cục bộ (Chiến tranh Việt Nam)",
    ],
    "chien tranh cuc bo": [
        "Chiến tranh cục bộ (Chiến tranh Việt Nam)",
        "Chiến tranh đặc biệt",
    ],
    "dai hoi ii": ["Đại hội II", "Đảng Cộng sản Việt Nam", "Đảng Lao động Việt Nam"],
    "khang chien chong my": ["Kháng chiến chống Mỹ", "Chiến tranh nhân dân", "Kháng chiến chống Mỹ cứu nước"],
    "tran nui thanh": ["Trận Núi Thành", "Núi Thành"],
    "tam uoc 14 9": ["Tạm ước Việt - Pháp (1946)", "Tạm ước 14/9/1946"],
    "chu van tan": ["Chu Văn Tấn", "Bộ trưởng Quốc phòng đầu tiên"],
    "tran cau giay": ["Trận Cầu Giấy", "Cầu Giấy"],
    "xuan he 1972": ["Chiến dịch Xuân – Hè 1972", "Cuộc tiến công chiến lược năm 1972"],
    "dia dao cu chi": ["Địa đạo Củ Chi", "Củ Chi"],
    "nam bo khang chien": ["Nam Bộ kháng chiến", "Ngày Nam Bộ kháng chiến"],
    "hat lua": ["Chiến dịch Đồng bằng Bắc Bộ", "Chiến dịch Hạt Lúa", "Opération Poulpe"],
    "chien dich ho chi minh": ["Chiến dịch Hồ Chí Minh", "Chiến dịch giải phóng Sài Gòn", "30 tháng 4 năm 1975"],
    "duong truong son": ["Đường Trường Sơn", "Đường mòn Hồ Chí Minh", "Đoàn 559"],
    "duong mon ho chi minh": ["Đường Trường Sơn", "Đường mòn Hồ Chí Minh", "Đoàn 559"]
}

PROTECTED_ENTITY_PHRASES = {
    # This is a campaign title, not a query about the person Hồ Chí Minh, and shouldn't over-expand in simple query checks.
    "chien dich ho chi minh": {"ho chi minh", "nguyen ai quoc", "bac ho", "chien dich ho chi minh"},
}

# Known Can Chi historical years mapped to Solar year candidates
CAN_CHI_YEARS = {
    "ky dau": ["1789", "1909", "1969"],
    "mau than": ["1968"],
    "at dau": ["1945"],
    "canh ty": ["1960"],
    "giap ngo": ["1954"],
    "binh than": ["1956"],
    "nham tuat": ["1802"],
    "giap thin": ["1964"],
    "nham ty": ["1972"]
}


def normalize_vietnamese_text(text: str) -> str:
    """Lowercase and strip all Vietnamese diacritics / tone marks using unicodedata decomposition."""
    if not text:
        return ""
    # Normalize to NFD (Decomposition)
    nfd_form = unicodedata.normalize('NFD', text)
    # Remove combining diacritic marks (category 'Mn')
    cleaned = "".join([c for c in nfd_form if unicodedata.category(c) != 'Mn'])
    # Lowercase and convert specific characters like 'đ' -> 'd'
    t = cleaned.lower().strip()
    t = t.replace('đ', 'd')
    return t


def expand_historical_query(query: str) -> str:
    """
    Expand Vietnamese historical entity names and Can Chi calendar years to optimize search recall.
    
    Example:
      "Chiến dịch năm Mậu Thân của Nguyễn Huệ" ->
      "Chiến dịch năm Mậu Thân của Nguyễn Huệ (Quang Trung, Bắc Bình Vương, Hồ Thơm) (1788, 1908, 1968)"
    """
    if not query:
        return query
        
    expanded = query
    # Search aliases against a punctuation-tolerant form.  Event names in
    # the corpus and user queries commonly use different dash characters
    # (e.g. "Huế – Đà Nẵng" vs "Huế Đà Nẵng").
    normalized_query = re.sub(
        r"[^\w\s]",
        " ",
        normalize_vietnamese_text(query),
        flags=re.UNICODE,
    )
    normalized_query = " ".join(normalized_query.split())
    blocked_aliases: set[str] = set()
    for phrase, aliases in PROTECTED_ENTITY_PHRASES.items():
        if phrase in normalized_query:
            blocked_aliases.update(aliases)
    
    # 1. Expand historical entity aliases
    found_groups = []
    for alias_key, group in HISTORICAL_ALIASES.items():
        if alias_key in blocked_aliases:
            continue
        if alias_key in normalized_query:
            # Prevent duplicate group expansion
            if group not in found_groups:
                found_groups.append(group)
                # Filter out aliases already in the query
                new_aliases = [name for name in group if normalize_vietnamese_text(name) not in normalized_query]
                if new_aliases:
                    expanded += f" ({', '.join(new_aliases)})"
                    
    # 2. Expand Lunar Can Chi years to solar year candidates
    for can_chi, solar_years in CAN_CHI_YEARS.items():
        if can_chi in normalized_query:
            # Check if years are already written in query
            existing_years = [y for y in solar_years if y in query]
            if not existing_years:
                expanded += f" ({', '.join(solar_years)})"
                
    return expanded


def historical_focus_queries(query: str, max_queries: int = 6) -> list[str]:
    """Return short lexical queries for historical aliases found in ``query``.

    The expanded query is useful for recall, but appending every alias to one
    BM25 request dilutes exact title matches.  These focused queries preserve
    the original expansion policy while allowing the lexical backend to rank
    a named event/entity on its own.
    """
    if not query or max_queries <= 0:
        return []

    normalized_query = re.sub(
        r"[^\w\s]",
        " ",
        normalize_vietnamese_text(query),
        flags=re.UNICODE,
    )
    normalized_query = " ".join(normalized_query.split())

    blocked_aliases: set[str] = set()
    for phrase, aliases in PROTECTED_ENTITY_PHRASES.items():
        if phrase in normalized_query:
            blocked_aliases.update(aliases)

    focused: list[str] = []
    seen: set[str] = set()
    for alias_key, group in HISTORICAL_ALIASES.items():
        if alias_key not in normalized_query:
            continue
        # Keep the explicit campaign title itself searchable while avoiding
        # person-name expansion inside "Chiến dịch Hồ Chí Minh".
        if alias_key in blocked_aliases and alias_key != "chien dich ho chi minh":
            continue
        for phrase in group:
            normalized_phrase = " ".join(normalize_vietnamese_text(phrase).split())
            if normalized_phrase in seen:
                continue
            phrase_tokens = re.findall(r"[\w]+", normalized_phrase)
            meaningful_tokens = [
                token for token in phrase_tokens if len(token) >= 3 or token.isdigit()
            ]
            if not meaningful_tokens:
                continue
            seen.add(normalized_phrase)
            focused.append(phrase)
            if len(focused) >= max_queries:
                return focused

    return focused
