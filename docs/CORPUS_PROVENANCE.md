# Corpus Provenance & Seed Data Catalog

## 1. Corpus Overview & Architecture Boundary

The **HistoriAI** retrieval engine operates over a curated, frozen dataset of **350 documents (1,420 chunks)** covering the 1945–1975 period in Vietnamese history.

* **Corpus Identifier**: `v2.1-1945-1975-curated`
* **Frozen Document Count**: 350 articles
* **Storage Location**: PostgreSQL `documents` + `document_chunks` tables, indexed in Meilisearch (`historiai_chunks`) and Qdrant vector store.
* **Cleaning Pipeline**: `cleaner.py` strips Wikipedia navboxes, infobox markup, and non-prose metadata.

---

## 2. Representative Sample of the 350 Indexed Historical Articles

Below is a verified sample of 30 representative articles indexed in the active database:

| Index # | Article Title in Database | Era | Category | Description |
|---|---|---|---|---|
| 1 | `Cách mạng Tháng Tám` | 1945 | Political / Revolution | Tổng khởi nghĩa giành chính quyền tháng 8/1945 |
| 2 | `Toàn quốc kháng chiến` | 1946 | Military / War | Lời kêu gọi ngày 19/12/1946 mở đầu kháng chiến chống Pháp |
| 3 | `Chiến dịch Việt Bắc` | 1947 | Military / Campaign | Phản công Thu - Đông 1947 bẻ gãy cuộc hành quân Léa |
| 4 | `Chiến dịch Biên giới` | 1950 | Military / Campaign | Chiến dịch Lê Hồng Phong 2 khai thông biên giới Việt - Trung |
| 5 | `Chiến dịch Hòa Bình` | 1951-1952 | Military / Campaign | Chiến dịch tiến công phá vỡ kế hoạch chiếm đóng Hòa Bình |
| 6 | `Chiến dịch Tây Bắc` | 1952 | Military / Campaign | Giải phóng vùng Tây Bắc Bắc Bộ |
| 7 | `Chiến dịch Điện Biên Phủ` | 1954 | Military / Battle | Đại thắng tiêu diệt tập đoàn cứ điểm Điện Biên Phủ |
| 8 | `Hiệp định Genève 1954` | 1954 | Diplomatic / Treaty | Hiệp định đình chiến tại Đông Dương chia cắt vĩ tuyến 17 |
| 9 | `Việt Nam Dân chủ Cộng hòa` | 1945-1976 | Political / State | Nhà nước VNDCCH từ sau Cách mạng Tháng Tám |
| 10 | `Phong trào Đồng khởi` | 1960 | Revolution / Insurgency | Phong trào nổi dậy phá chính quyền cơ sở bắt đầu từ Bến Tre |
| 11 | `Mặt trận Dân tộc Giải phóng miền Nam Việt Nam` | 1960 | Political / Front | Tổ chức chính trị - quân sự thành lập ngày 20/12/1960 |
| 12 | `Chiến dịch Đường 9 – Khe Sanh` | 1968 | Military / Campaign | Vây hãm cứ điểm Khe Sanh tại Quảng Trị năm 1968 |
| 13 | `Sự kiện Tết Mậu Thân` | 1968 | Military / Offensive | Tổng tiến công và nổi dậy Tết Mậu Thân 1968 |
| 14 | `Chiến dịch Lam Sơn 719` | 1971 | Military / Counter-offensive | Đánh bại cuộc hành quân của VNCH tại Đường 9 - Nam Lào |
| 15 | `Chiến dịch Tây Nguyên` | 1975 | Military / Campaign | Đòn then chốt Buôn Ma Thuột mở màn Xuân 1975 |
| 16 | `Chiến dịch Huế – Đà Nẵng` | 1975 | Military / Campaign | Giải phóng hoàn toàn Huế và Đà Nẵng tháng 3/1975 |
| 17 | `Trận Xuân Lộc` | 1975 | Military / Battle | Phá vỡ phòng tuyến thép cửa ngõ phía Đông Sài Gòn |
| 18 | `Chiến dịch Hồ Chí Minh` | 1975 | Military / Final Campaign | Chiến dịch giải phóng Sài Gòn ngày 30/4/1975 |
| 19 | `Sự kiện 30 tháng 4 năm 1975` | 1975 | Historic / Reunification | Ngày giải phóng miền Nam, thống nhất non sông |
| 20 | `Hiệp định Paris 1973` | 1973 | Diplomatic / Treaty | Hiệp định chấm dứt chiến tranh, buộc Mỹ rút quân |
| 21 | `Chính phủ Cách mạng lâm thời Cộng hòa miền Nam Việt Nam` | 1969 | Political / Government | Thành lập ngày 6/6/1969 đại diện cho miền Nam |
| 22 | `Hồ Chí Minh` | 1890-1969 | Biography / Leader | Chủ tịch nước đầu tiên của VNDCCH |
| 23 | `Võ Nguyên Giáp` | 1911-2013 | Biography / Commander | Đại tướng Tổng tư lệnh Quân đội Nhân dân Việt Nam |
| 24 | `Văn Tiến Dũng` | 1917-2002 | Biography / Commander | Tư lệnh Chiến dịch Hồ Chí Minh 1975 |
| 25 | `Lê Duẩn` | 1907-1986 | Biography / Leader | Tổng Bí thư Đảng Lao động Việt Nam |
| 26 | `Trường Chinh` | 1907-1988 | Biography / Leader | Tổng Bí thư thời kỳ kháng chiến chống Pháp |
| 27 | `Phạm Văn Đồng` | 1906-2000 | Biography / Diplomat | Trưởng đoàn VNDCCH tại Hội nghị Genève 1954 |
| 28 | `Henri Navarre` | 1898-1983 | Biography / General | Tổng chỉ huy quân đội Pháp đề ra Kế hoạch Navarre 1953 |
| 29 | `Christian de Castries` | 1902-1991 | Biography / General | Chỉ huy trưởng tập đoàn cứ điểm Điện Biên Phủ |
| 30 | `Dương Văn Minh` | 1916-2001 | Biography / President | Tổng thống cuối cùng của VNCH tuyên bố đầu hàng |

---

## 3. Cleaning Pipeline Example (Before & After)

**Before Cleaning (Raw Scraped Wikipedia)**:
```markdown
{{Bản mẫu:Infobox Trận đánh | tên = Chiến dịch Điện Biên Phủ | ngày = 13/3/1954 - 7/5/1954 }}
[[Tập tin:DienBienPhu1954.jpg|nhỏ|Ảnh Điện Biên Phủ]]
Trận Điện Biên Phủ, còn gọi là Chiến dịch Điện Biên Phủ [1], là trận đánh lớn nhất... [2][3]
```

**After Pipeline Execution (`cleaner.py`)**:
```markdown
# Chiến dịch Điện Biên Phủ

Trận Điện Biên Phủ, còn gọi là Chiến dịch Điện Biên Phủ, là trận đánh lớn nhất trong Chiến tranh Đông Dương...
```
