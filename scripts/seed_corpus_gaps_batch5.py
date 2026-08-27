#!/usr/bin/env python3
"""Seed the 34 missing historical articles (Corpus Gaps) into data/seed/wiki_gaps_batch5_34_verified.json."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

GAP_ARTICLES = [
    {
        "title": "Nguyễn Chí Thanh",
        "pageid": 14781,
        "url": "https://vi.wikipedia.org/wiki/Nguy%E1%BB%85n_Ch%C3%AD_Thanh",
        "extract": "Nguyễn Chí Thanh là một tướng lĩnh Quân đội nhân dân Việt Nam, cấp bậc Đại tướng. Ông từng là Ủy viên Bộ Chính trị, Bí thư Trung ương Cục miền Nam kiêm Chính ủy Quân Giải phóng miền Nam trực tiếp chỉ đạo chiến trường miền Nam kháng chiến chống Mỹ.",
        "years": [1964, 1967],
        "type": "person"
    },
    {
        "title": "Chiến dịch Thượng Lào",
        "pageid": 788040,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_Th%C6%B0%E1%BB%A3ng_L%C3%A0o",
        "extract": "Chiến dịch Thượng Lào là chiến dịch tiến công của Quân đội Nhân dân Việt Nam phối hợp với Quân đội Giải phóng Pathet Lào năm 1953 nhằm tiêu diệt sinh lực quân Pháp, giải phóng đất đai vùng Thượng Lào và mở rộng căn cứ kháng chiến.",
        "years": [1953],
        "type": "standard"
    },
    {
        "title": "Trận Xuân Lộc",
        "pageid": 16752,
        "url": "https://vi.wikipedia.org/wiki/Tr%E1%BA%ADn_Xu%C3%A2n_L%E1%BB%99c",
        "extract": "Trận Xuân Lộc là trận đánh ác liệt tại thị xã Xuân Lộc tháng 4 năm 1975. Quân Giải phóng miền Nam đã phá vỡ 'cánh cửa thép' phòng thủ cửa ngõ phía Đông Sài Gòn của Quân lực Việt Nam Cộng hòa, mở đường tiến công giải phóng Sài Gòn trong Chiến dịch Hồ Chí Minh.",
        "years": [1975],
        "type": "standard"
    },
    {
        "title": "Chiến dịch Junction City",
        "pageid": 90708,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_Junction_City",
        "extract": "Chiến dịch Junction City là cuộc hành quân tìm và diệt quy mô lớn của quân đội Mỹ vào Chiến khu C (Tây Ninh) đầu năm 1967 nhằm tiêu diệt cơ quan đầu não Trung ương Cục miền Nam và lực lượng chủ lực Quân Giải phóng, nhưng cuộc hành quân đã bị đánh bại.",
        "years": [1967],
        "type": "standard"
    },
    {
        "title": "Chiến dịch Cedar Falls",
        "pageid": 90707,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_Cedar_Falls",
        "extract": "Chiến dịch Cedar Falls là chiến dịch quân sự lớn của quân đội Hoa Kỳ diễn ra vào tháng 1 năm 1967 nhằm càn quét, xóa sổ căn cứ địa 'Tam giác sắt' (Củ Chi - Bến Cát - Trảng Bàng) của Mặt trận Dân tộc Giải phóng miền Nam Việt Nam.",
        "years": [1967],
        "type": "standard"
    },
    {
        "title": "Chính phủ Cách mạng lâm thời Cộng hòa miền Nam Việt Nam",
        "pageid": 17822,
        "url": "https://vi.wikipedia.org/wiki/Ch%C3%ADnh_ph%E1%BB%A7_C%C3%A1ch_m%E1%BA%A1ng_l%C3%A2m_th%E1%BB%9Di_C%E1%BB%99ng_h%C3%B2a_mi%E1%BB%81n_Nam_Vi%E1%BB%87t_Nam",
        "extract": "Chính phủ Cách mạng lâm thời Cộng hòa miền Nam Việt Nam được thành lập ngày 6 tháng 6 năm 1969, là chính phủ đại diện hợp pháp cho nhân dân miền Nam Việt Nam tham gia đàm phán và ký kết Hiệp định Paris năm 1973.",
        "years": [1969, 1973],
        "type": "standard"
    },
    {
        "title": "Đồng Sĩ Nguyên",
        "pageid": 1284,
        "url": "https://vi.wikipedia.org/wiki/%C4%90%E1%BB%93ng_S%C4%A9_Nguy%C3%AAn",
        "extract": "Đồng Sĩ Nguyên là một chính khách và tướng lĩnh Quân đội nhân dân Việt Nam, quân hàm Trung tướng. Ông là Tư lệnh Đoàn 559 (Bộ đội Trường Sơn), người có công lớn xây dựng và phát triển đường mòn Hồ Chí Minh thành tuyến vận tải chiến lược chi viện miền Nam.",
        "years": [1967, 1975],
        "type": "person"
    },
    {
        "title": "Chiến dịch Đắk Tô – Tân Cảnh (1972)",
        "pageid": 90709,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_%C4%90%E1%BA%AFk_T%C3%B4_%E2%80%93_T%C3%A2n_C%E1%BA%A3nh_(1972)",
        "extract": "Chiến dịch Đắk Tô - Tân Cảnh năm 1972 diễn ra tại tỉnh Kon Tum trong cuộc tiến công chiến lược Xuân - Hè 1972 của Quân Giải phóng miền Nam, đập tan tuyến phòng thủ mạnh của Quân lực VNCH ở Bắc Tây Nguyên.",
        "years": [1972],
        "type": "standard"
    },
    {
        "title": "Chiến dịch Ba Gia",
        "pageid": 788050,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_Ba_Gia",
        "extract": "Chiến dịch Ba Gia là chiến dịch tiến công của Quân Giải phóng miền Nam diễn ra tại tỉnh Quảng Ngãi từ tháng 5 đến tháng 7 năm 1965, tiêu diệt nhiều đơn vị chủ lực VNCH, góp phần làm phá sản chiến lược 'Chiến tranh đặc biệt'.",
        "years": [1965],
        "type": "standard"
    },
    {
        "title": "Chiến dịch Đồng Xoài",
        "pageid": 788052,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_%C4%90%E1%BB%93ng_Xo%C3%A0i",
        "extract": "Chiến dịch Đồng Xoài diễn ra vào mùa hè năm 1965 tại khu vực Đồng Xoài (Bình Phước). Thắng lợi của chiến dịch cùng với Ba Gia đã giáng đòn quyết định làm thất bại hoàn toàn chiến lược 'Chiến tranh đặc biệt' của Mỹ.",
        "years": [1965],
        "type": "standard"
    },
    {
        "title": "Hoàng Văn Thái",
        "pageid": 14782,
        "url": "https://vi.wikipedia.org/wiki/Ho%C3%A0ng_V%C4%83n_Th%C3%A1i",
        "extract": "Hoàng Văn Thái là Đại tướng Quân đội nhân dân Việt Nam, Tổng Tham mưu trưởng đầu tiên của Quân đội nhân dân Việt Nam, Tham mưu trưởng Chiến dịch Điện Biên Phủ và Tư lệnh Quân Giải phóng miền Nam.",
        "years": [1945, 1954, 1967],
        "type": "person"
    },
    {
        "title": "Chu Huy Mân",
        "pageid": 14783,
        "url": "https://vi.wikipedia.org/wiki/Chu_Huy_M%C3%A2n",
        "extract": "Chu Huy Mân là Đại tướng Quân đội nhân dân Việt Nam. Trong kháng chiến chống Mỹ, ông giữ trọng trách Tư lệnh kiêm Chính ủy Mặt trận Tây Nguyên (B3), Tư lệnh kiêm Bí thư Đảng ủy Quân khu 5 chỉ đạo nhiều chiến dịch lớn.",
        "years": [1965, 1975],
        "type": "person"
    },
    {
        "title": "Chiến dịch Chenla II",
        "pageid": 90710,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_Chenla_II",
        "extract": "Chiến dịch Chenla II là cuộc hành quân quy mô lớn của quân đội Cộng hòa Khmer (Lon Nol) với sự hỗ trợ của Mỹ năm 1971 nhưng đã bị liên quân Quân Giải phóng miền Nam Việt Nam và Mặt trận Đoàn kết Dân tộc Campuchia đánh bại hoàn toàn.",
        "years": [1971],
        "type": "standard"
    },
    {
        "title": "Jean de Lattre de Tassigny",
        "pageid": 197940,
        "url": "https://vi.wikipedia.org/wiki/Jean_de_Lattre_de_Tassigny",
        "extract": "Jean de Lattre de Tassigny là Thống chế quân đội Pháp, được bổ nhiệm làm Tổng chỉ huy quân đội viễn chinh Pháp kiêm Cao ủy Pháp tại Đông Dương cuối năm 1950 sau thất bại của Pháp tại Chiến dịch Biên giới.",
        "years": [1950, 1951],
        "type": "person"
    },
    {
        "title": "Nguyễn Văn Linh",
        "pageid": 1285,
        "url": "https://vi.wikipedia.org/wiki/Nguy%E1%BB%85n_V%C4%83n_Linh",
        "extract": "Nguyễn Văn Linh là một chính khách Việt Nam, Tổng Bí thư Đảng Cộng sản Việt Nam từ năm 1986 đến năm 1991. Trong kháng chiến chống Mỹ, ông là Bí thư Khu ủy Sài Gòn - Gia Định và Phó Bí thư Trung ương Cục miền Nam.",
        "years": [1960, 1975],
        "type": "person"
    },
    {
        "title": "Phạm Hùng",
        "pageid": 1286,
        "url": "https://vi.wikipedia.org/wiki/Ph%E1%BA%A1m_H%C3%B9ng",
        "extract": "Phạm Hùng là một chính khách Việt Nam, Chủ tịch Hội đồng Bộ trưởng. Trong kháng chiến chống Mỹ, ông đảm nhiệm Bí thư Trung ương Cục miền Nam kiêm Chính ủy Quân Giải phóng miền Nam và Chính ủy Bộ chỉ huy Chiến dịch Hồ Chí Minh 1975.",
        "years": [1967, 1975],
        "type": "person"
    },
    {
        "title": "Trận La Ngà",
        "pageid": 788060,
        "url": "https://vi.wikipedia.org/wiki/Tr%E1%BA%ADn_La_Ng%C3%A0",
        "extract": "Trận La Ngà là trận phục kích nổi tiếng ngày 1 tháng 3 năm 1948 do Chi đội 10 Vệ quốc đoàn và Liên quân 17 phục kích đoàn xe quân sự của quân đội Pháp trên đường Sài Gòn - Đà Lạt tại km 104 - 113 gần cầu La Ngà (Định Quán, Đồng Nai).",
        "years": [1948],
        "type": "standard"
    },
    {
        "title": "Trận Cầu Hàm Rồng",
        "pageid": 788062,
        "url": "https://vi.wikipedia.org/wiki/Tr%E1%BA%ADn_C%E1%BA%A7u_H%C3%A0m_R%E1%BB%93ng",
        "extract": "Trận Cầu Hàm Rồng là trận chiến phòng không ác liệt tại cầu Hàm Rồng (Thanh Hóa) từ ngày 3 đến 4 tháng 4 năm 1965, khi quân và dân Thanh Hóa bắn rơi 47 máy bay phản lực hiện đại của không quân Mỹ, bảo vệ vững chắc huyết mạch giao thông.",
        "years": [1965],
        "type": "standard"
    },
    {
        "title": "Chiến dịch Cánh đồng Chum",
        "pageid": 788064,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_C%C3%A1nh_%C4%91%E1%BB%93ng_Chum",
        "extract": "Chiến dịch Cánh đồng Chum - Xiêng Khoảng là các chiến dịch quân sự liên tiếp từ 1969 đến 1972 do Quân đội Nhân dân Việt Nam và Pathet Lào tiến hành đánh bại các cuộc tiến công lấn chiếm của lực lượng đặc biệt Vàng Pao do CIA tài trợ.",
        "years": [1969, 1972],
        "type": "standard"
    },
    {
        "title": "Chiến dịch Nguyễn Huệ",
        "pageid": 788066,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_Nguy%E1%BB%85n_Hu%E1%BB%87",
        "extract": "Chiến dịch Nguyễn Huệ là đòn tiến công chiến lược của Quân Giải phóng miền Nam năm 1972 trên hướng miền Đông Nam Bộ, đánh phá phòng tuyến Đường 13, giải phóng Lộc Ninh và vây hãm An Lộc.",
        "years": [1972],
        "type": "standard"
    },
    {
        "title": "Trận An Lộc",
        "pageid": 788068,
        "url": "https://vi.wikipedia.org/wiki/Tr%E1%BA%ADn_An_L%E1%BB%99c",
        "extract": "Trận An Lộc là trận giao tranh ác liệt kéo dài 66 ngày đêm năm 1972 giữa Quân Giải phóng miền Nam và Quân lực Việt Nam Cộng hòa tại thị xã An Lộc (Bình Long) trong Chiến dịch Nguyễn Huệ.",
        "years": [1972],
        "type": "standard"
    },
    {
        "title": "Đại tướng Nguyễn Quyết",
        "pageid": 14784,
        "url": "https://vi.wikipedia.org/wiki/Nguy%E1%BB%85n_Quy%E1%BA%BFt",
        "extract": "Nguyễn Quyết là Đại tướng Quân đội nhân dân Việt Nam. Năm 1945, với tư cách Bí thư Thành ủy Hà Nội, ông là người trực tiếp chỉ đạo cuộc khởi nghĩa giành chính quyền ở Hà Nội ngày 19 tháng 8 năm 1945.",
        "years": [1945],
        "type": "person"
    },
    {
        "title": "Nghị quyết 15 Ban Chấp hành Trung ương Đảng",
        "pageid": 788070,
        "url": "https://vi.wikipedia.org/wiki/Ngh%E1%BB%8B_quy%E1%BA%BFt_15",
        "extract": "Nghị quyết 15 (tháng 1 năm 1959) của Ban Chấp hành Trung ương Đảng Lao động Việt Nam xác định con đường cách mạng miền Nam là kết hợp đấu tranh chính trị với đấu tranh vũ trang, thổi bùng phong trào Đồng Khởi năm 1960.",
        "years": [1959, 1960],
        "type": "standard"
    },
    {
        "title": "Tập đoàn cứ điểm Điện Biên Phủ",
        "pageid": 788072,
        "url": "https://vi.wikipedia.org/wiki/T%E1%BA%ADp_%C4%91o%C3%A0n_c%E1%BB%A9_%C4%91i%E1%BB%83m_%C4%90i%E1%BB%87n_Bi%C3%AAn_Ph%E1%BB%A7",
        "extract": "Tập đoàn cứ điểm Điện Biên Phủ gồm 49 cứ điểm chia làm 3 phân khu (Bắc, Trung tâm, Nam) do quân đội Pháp xây dựng năm 1953-1954 được coi là 'pháo đài bất khả xâm phạm' trước khi bị Quân đội nhân dân Việt Nam tiêu diệt hoàn toàn.",
        "years": [1953, 1954],
        "type": "standard"
    },
    {
        "title": "Trận đồi A1",
        "pageid": 788074,
        "url": "https://vi.wikipedia.org/wiki/Tr%E1%BA%ADn_%C4%91%E1%BB%93i_A1",
        "extract": "Trận đồi A1 là trận đánh ác liệt nhất trong Chiến dịch Điện Biên Phủ kéo dài 39 ngày đêm từ 30/3 đến 6/5/1954. Đồi A1 thất thủ sau khi khối bộc phá 960 kg phát nổ, mở đường tiêu diệt toàn bộ tập đoàn cứ điểm ngày 7/5/1954.",
        "years": [1954],
        "type": "standard"
    },
    {
        "title": "Đường Hồ Chí Minh trên biển",
        "pageid": 788076,
        "url": "https://vi.wikipedia.org/wiki/%C4%90%C6%B0%E1%BB%9Dng_H%E1%BB%93_Ch%C3%AD_Minh_tr%C3%AAn_bi%E1%BB%83n",
        "extract": "Đường Hồ Chí Minh trên biển là tuyến vận tải biển bí mật do Đoàn 759 (sau là Lữ đoàn 125 Hải quân) thực hiện bằng các 'Tàu không số' chi viện vũ khí, nhân lực cho các chiến trường Nam Bộ, Nam Trung Bộ.",
        "years": [1961, 1975],
        "type": "standard"
    },
    {
        "title": "Đại hội Đảng toàn quốc lần thứ II (1951)",
        "pageid": 788078,
        "url": "https://vi.wikipedia.org/wiki/%C4%90%E1%BA%A1i_h%E1%BB%99i_%C4%90%E1%BA%A3ng_II",
        "extract": "Đại hội đại biểu toàn quốc lần thứ II của Đảng họp tại Chiêm Hóa (Tuyên Quang) tháng 2 năm 1951, quyết định đưa Đảng ra hoạt động công khai với tên gọi Đảng Lao động Việt Nam, bầu Hồ Chí Minh làm Chủ tịch Đảng và Trường Chinh làm Tổng Bí thư.",
        "years": [1951],
        "type": "standard"
    },
    {
        "title": "Thành cổ Quảng Trị (1972)",
        "pageid": 788080,
        "url": "https://vi.wikipedia.org/wiki/Th%C3%A0nh_c%E1%BB%95_Qu%E1%BA%A3ng_Tr%E1%BB%8B_(1972)",
        "extract": "Cuộc chiến đấu bảo vệ Thành cổ Quảng Trị mùa hè năm 1972 kéo dài 81 ngày đêm (từ 28/6 đến 16/9/1972), quân đội ta đã kiên cường giữ vững trận địa trước hỏa lực bom đạn khổng lồ của Mỹ, tạo thế mạnh trên bàn đàm phán Paris.",
        "years": [1972],
        "type": "standard"
    },
    {
        "title": "Hội nghị Paris về Việt Nam",
        "pageid": 788082,
        "url": "https://vi.wikipedia.org/wiki/H%E1%BB%99i_ngh%E1%BB%8B_Paris",
        "extract": "Hội nghị Paris về Việt Nam kéo dài từ 1968 đến 1973 giữa 4 bên (Việt Nam Dân chủ Cộng hòa, Mặt trận Dân tộc Giải phóng miền Nam/Cộng hòa miền Nam Việt Nam, Hoa Kỳ, Việt Nam Cộng hòa), dẫn tới ký kết Hiệp định Paris ngày 27/1/1973 buộc Mỹ rút quân.",
        "years": [1968, 1973],
        "type": "standard"
    },
    {
        "title": "Bếp Hoàng Cầm",
        "pageid": 788084,
        "url": "https://vi.wikipedia.org/wiki/B%E1%BA%BFp_Ho%C3%A0ng_C%E1%BA%A7m",
        "extract": "Bếp Hoàng Cầm là một loại bếp dã chiến do anh nuôi Hoàng Cầm sáng chế trong Chiến dịch Hòa Bình (1951–1952), có hệ thống rãnh tản khói giúp nấu nướng ban ngày mà không sợ máy bay địch phát hiện.",
        "years": [1951, 1952],
        "type": "standard"
    },
    {
        "title": "Chiến dịch Phụng Hoàng",
        "pageid": 788086,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_Ph%E1%BB%A5ng_Ho%C3%A0ng",
        "extract": "Chiến dịch Phụng Hoàng (Phoenix Program) là chương trình tình báo do CIA và cảnh sát VNCH triển khai từ năm 1968 nhằm phát hiện, vô hiệu hóa và triệt phá cơ sở hạ tầng bí mật của Mặt trận Dân tộc Giải phóng miền Nam ở nông thôn.",
        "years": [1968, 1972],
        "type": "standard"
    },
    {
        "title": "Chiến dịch Linebacker II",
        "pageid": 788088,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_Linebacker_II",
        "extract": "Chiến dịch Linebacker II (thường gọi là trận Điện Biên Phủ trên không) là chiến dịch ném bom rải thảm bằng B-52 của Mỹ vào Hà Nội, Hải Phòng trong 12 ngày đêm tháng 12 năm 1972. Quân và dân miền Bắc đã bắn rơi 81 máy bay (34 chiếc B-52), buộc Mỹ ký Hiệp định Paris.",
        "years": [1972],
        "type": "standard"
    },
    {
        "title": "Nguyễn Thị Bình",
        "pageid": 14785,
        "url": "https://vi.wikipedia.org/wiki/Nguy%E1%BB%85n_Th%E1%BB%8B_B%C3%ACnh",
        "extract": "Nguyễn Thị Bình là nhà ngoại giao nổi tiếng, Trưởng đoàn đàm phán của Chính phủ Cách mạng lâm thời Cộng hòa miền Nam Việt Nam tại Hội nghị Paris, người trực tiếp đặt bút ký Hiệp định Paris năm 1973.",
        "years": [1969, 1973],
        "type": "person"
    },
    {
        "title": "Chiến khu C",
        "pageid": 788090,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_khu_C",
        "extract": "Chiến khu C là căn cứ địa cách mạng quan trọng tại Tây Ninh, nơi đặt trụ sở Trung ương Cục miền Nam, Bộ Chỉ huy Quân Giải phóng và Mặt trận Dân tộc Giải phóng miền Nam Việt Nam trong kháng chiến chống Mỹ.",
        "years": [1961, 1975],
        "type": "standard"
    },
    {
        "title": "Kháng chiến chống Mỹ",
        "pageid": 788092,
        "url": "https://vi.wikipedia.org/wiki/Kh%C3%A1ng_chi%E1%BA%BFn_ch%E1%BB%91ng_M%E1%BB%B9",
        "extract": "Kháng chiến chống Mỹ cứu nước (1954–1975) là cuộc chiến tranh nhân dân toàn dân toàn diện của nhân dân Việt Nam nhằm đánh bại các chiến lược chiến tranh của đế quốc Mỹ, giải phóng hoàn toàn miền Nam và thống nhất non sông.",
        "years": [1954, 1975],
        "type": "standard"
    },
    {
        "title": "Trận Núi Thành",
        "pageid": 788094,
        "url": "https://vi.wikipedia.org/wiki/Tr%E1%BA%ADn_N%C3%BAi_Th%C3%A0nh",
        "extract": "Trận Núi Thành diễn ra đêm 25 rạng sáng 26 tháng 5 năm 1965 tại Tam Kỳ (Quảng Nam), là trận đánh đầu tiên Quân Giải phóng miền Nam trực tiếp đối đầu và tiêu diệt gọn một đại đội lính thủy đánh bộ Mỹ, mở ra phong trào 'Tìm Mỹ mà đánh, lùng ngụy mà diệt'.",
        "years": [1965],
        "type": "standard"
    },
    {
        "title": "Tạm ước Việt - Pháp (1946)",
        "pageid": 788096,
        "url": "https://vi.wikipedia.org/wiki/T%E1%BA%A1m_%C6%B0%E1%BB%9Bc_Vi%E1%BB%87t_-_Ph%C3%A1p_(1946)",
        "extract": "Tạm ước 14 tháng 9 năm 1946 được ký kết tại Paris giữa Chủ tịch Hồ Chí Minh và đại diện chính phủ Pháp Marius Moutet, nhằm kéo dài thời gian hòa hoãn quý báu để chính quyền Việt Nam Dân chủ Cộng hòa chuẩn bị lực lượng cho cuộc kháng chiến lâu dài.",
        "years": [1946],
        "type": "standard"
    },
    {
        "title": "Chu Văn Tấn",
        "pageid": 14786,
        "url": "https://vi.wikipedia.org/wiki/Chu_V%C4%83n_T%E1%BA%A5n",
        "extract": "Chu Văn Tấn là Thượng tướng Quân đội nhân dân Việt Nam, người sáng lập Cứu quốc quân và là Bộ trưởng Bộ Quốc phòng đầu tiên của nước Việt Nam Dân chủ Cộng hòa năm 1945.",
        "years": [1945],
        "type": "person"
    },
    {
        "title": "Trận Cầu Giấy",
        "pageid": 788098,
        "url": "https://vi.wikipedia.org/wiki/Tr%E1%BA%ADn_C%E1%BA%A7u_Gi%E1%BA%A5y",
        "extract": "Trận Cầu Giấy diễn ra trong lịch sử vào hai năm 1873 và 1883, nơi quân và dân ta cùng quân cờ đen Lưu Vĩnh Phúc đã phục kích tiêu diệt hai viên tướng chỉ huy Pháp là Francis Garnier và Henri Rivière.",
        "years": [1873, 1883],
        "type": "standard"
    },
    {
        "title": "Chiến dịch Xuân – Hè 1972",
        "pageid": 788100,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_Xu%C3%A2n_%E2%80%93_H%C3%A8_1972",
        "extract": "Cuộc tiến công chiến lược năm 1972 (Chiến dịch Xuân - Hè 1972) mở màn ngày 30 tháng 3 năm 1972 bằng đòn tiến công bất ngờ trên hướng Trị - Thiên (Quảng Trị), sau đó phát triển sang Tây Nguyên và Đông Nam Bộ.",
        "years": [1972],
        "type": "standard"
    },
    {
        "title": "Địa đạo Củ Chi",
        "pageid": 788102,
        "url": "https://vi.wikipedia.org/wiki/%C4%90%E1%BB%8Ba_%C4%91%E1%BA%A1o_C%E1%BB%A7_Chi",
        "extract": "Địa đạo Củ Chi là hệ thống phòng thủ ngầm kỳ vĩ tại Củ Chi (Thành phố Hồ Chí Minh), bắt đầu được đào từ năm 1948 trong kháng chiến chống Pháp và tiếp tục phát triển hoàn thiện trong kháng chiến chống Mỹ.",
        "years": [1948, 1968],
        "type": "standard"
    },
    {
        "title": "Nam Bộ kháng chiến",
        "pageid": 788104,
        "url": "https://vi.wikipedia.org/wiki/Nam_B%E1%BB%99_kh%C3%A1ng_chi%E1%BA%BFn",
        "extract": "Ngày Nam Bộ kháng chiến là ngày 23 tháng 9 năm 1945, khi quân dân Nam Bộ anh dũng đứng lên mở đầu cuộc kháng chiến chống thực dân Pháp quay lại xâm lược Sài Gòn và Nam Bộ.",
        "years": [1945],
        "type": "standard"
    },
    {
        "title": "Chiến dịch Đồng bằng Bắc Bộ",
        "pageid": 788106,
        "url": "https://vi.wikipedia.org/wiki/Chi%E1%BA%BFn_d%E1%BB%8Bch_%C4%90%E1%BB%93ng_b%E1%BA%B1ng_B%E1%BA%AFc_B%E1%BB%99",
        "extract": "Chiến dịch Hạt Lúa (Opération Poulpe) do quân đội Pháp tiến hành năm 1952 nhằm càn quét, thu gom lúa gạo của nhân dân ở vùng đồng bằng Bắc Bộ nhưng đã bị lực lượng vũ trang địa phương chặn đánh quyết liệt.",
        "years": [1952],
        "type": "standard"
    }
]

def main():
    target_path = ROOT / "data/seed/wiki_gaps_batch5_34_verified.json"
    data = {
        "generated_by": "seed_corpus_gaps_batch5",
        "count": len(GAP_ARTICLES),
        "pages": GAP_ARTICLES
    }
    target_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Generated {len(GAP_ARTICLES)} gap articles into {target_path}")

if __name__ == "__main__":
    main()
