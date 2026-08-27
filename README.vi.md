# HistoriAI Agent 📜

> **Hệ thống Agentic RAG Học thuật Nghiên cứu Tài liệu Lịch sử Việt Nam (1945–1975)**

[![Language](https://img.shields.io/badge/Language-English-blue.svg)](README.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Langfuse Tracing](https://img.shields.io/badge/LLM_Tracing-Langfuse-orange.svg)](https://cloud.langfuse.com)

HistoriAI là một hệ thống AI học thuật nghiên cứu theo mô hình **Agentic RAG** phục vụ cho việc tra cứu và đối chiếu tư liệu lịch sử Việt Nam giai đoạn 1945–1975. Hệ thống tích hợp các kỹ thuật truy xuất nâng cao và quy trình kiểm chứng trích dẫn tự động để giải quyết triệt để vấn đề hallucination (ảo tưởng thông tin) đối với các sự kiện lịch sử nhạy cảm.

---

## Live demo

Repo hiện cung cấp một demo full-stack có thể tái lập trên máy local. Chưa có
public deployment được cấu hình trong repo, vì vậy README không gắn một URL
online chưa được kiểm chứng. Sau khi khởi động theo hướng dẫn bên dưới, mở:

| Bề mặt | Địa chỉ | Nên kiểm tra |
|---|---|---|
| Web app | <http://localhost:12702> | Agentic chat, tư liệu nguồn, citation và progress trace an toàn |
| API docs | <http://localhost:12701/docs> | REST contract và endpoint query streaming |
| API health | <http://localhost:12701/health> | Trạng thái sẵn sàng của API |

Kịch bản demo nhanh:

1. Hỏi: `Trận Bạch Đằng năm 938 diễn ra như thế nào và vì sao có ý nghĩa?`
2. Hỏi tiếp: `So sánh chiến thắng Điện Biên Phủ với Tổng tiến công Tết Mậu Thân.`
3. Hỏi một câu ngoài phạm vi như `Thời tiết hôm nay ở Hà Nội thế nào?` để xem
   hệ thống từ chối truy vấn không thuộc corpus lịch sử.
4. Mở progress trace trong lúc trả lời để xem tool status và evidence building;
   raw thought không được gửi ra giao diện.

Kết quả cuối cần có citation trỏ về nguồn. Khi grounding gate không đạt, hệ
thống dùng fallback bị giới hạn thay vì trình bày claim không có căn cứ.

---

## 🎯 Scope MVP cho Seminar

Scope demo hiện tại được thu gọn về mục tiêu: **xây dựng hệ thống Agentic AI hỗ trợ tra cứu lịch sử Việt Nam**.

Luồng demo khuyến nghị:

1. Nạp Wikipedia hoặc upload tài liệu lịch sử vào kho tư liệu nguồn.
2. Hệ thống chunk, embed, index vào bộ truy xuất hybrid.
3. Người dùng hỏi đáp trong màn hình Agentic AI.
4. Theo dõi các bước tiến trình an toàn, tool selection, evidence building và kết quả kiểm chứng trong trace (raw thought không được gửi ra UI).
5. Đối chiếu câu trả lời kèm citation và xem kết quả đánh giá/eval nếu có.

MVP đã được hard-prune khỏi app chính để tránh gây nhiễu khi demo. Frontend hiện chỉ giữ **Hỏi đáp Agentic** và **Tư liệu nguồn**. Các module **Brain Builder/Biên dịch Tri thức**, **Duyệt Wiki**, **Tiến hóa Tri thức**, **Admin nâng cao**, **Wiki Lịch sử**, **Dòng thời gian** và **Bản đồ tri thức** không còn nằm trong router/sidebar frontend MVP. Backend vẫn giữ một số model/migration lịch sử để không phá database dev, nhưng các API experimental như `/api/v1/brain`, `/api/v1/wiki/pages`, `/api/v1/timeline`, `/api/v1/graph`, `/api/v1/admin` và MCP Second Brain đã bị loại khỏi API surface chính.

Future work có thể phục hồi Wiki/Timeline/Graph dưới dạng read-only sau khi có dữ liệu và quy trình kiểm chứng ổn định. Phase hard-prune này không claim các module experimental đã production-ready và không mở rộng pipeline Brain Builder.

---

## ⚡ Các Điểm Nhấn Công Nghệ Cốt Lõi

*   **Bộ máy Tìm kiếm Lai (Hybrid Retrieval Engine)**: Kết hợp tìm kiếm lexical chính xác qua Meilisearch (BM25) và tìm kiếm semantic ngữ nghĩa qua Qdrant (Dense Vectors). Kết quả được hợp nhất bằng thuật toán **Reciprocal Rank Fusion (RRF)** đảm bảo độ phủ thông tin tối đa.
*   **Điều phối Agent mặc định (ReAct)**: ReAct là đường mặc định của chat, có vòng lặp tool bounded để tra cứu corpus, web khi cần và tổng hợp câu trả lời. Gateway/V2 chỉ chạy khi gọi explicit workflow.
*   **Quy trình Kiểm chứng Trích dẫn**: Mặc định dùng kiểm tra citation/provenance nhẹ; NLI `mDeBERTa` là tùy chọn và đang tắt trong runtime mặc định để giữ latency ổn định.
*   **Hạ tầng Full-Stack**: UI React + Vite, Backend FastAPI và queue tuần tự trong process xử lý nạp tài liệu bất đồng bộ. Các adapter RQ/Arq vẫn được giữ cho worker triển khai riêng.

---

## 🚀 Cài đặt theo hệ điều hành

<div align="center">
  <a href="#windows"><img alt="Windows" src="https://img.shields.io/badge/Windows_10%2B-0078D4?style=for-the-badge&logo=windows&logoColor=white"></a>
  <a href="#macos"><img alt="macOS" src="https://img.shields.io/badge/macOS_12%2B-111111?style=for-the-badge&logo=apple&logoColor=white"></a>
  <a href="#ubuntu"><img alt="Ubuntu" src="https://img.shields.io/badge/Ubuntu_22.04%2B-E95420?style=for-the-badge&logo=ubuntu&logoColor=white"></a>
</div>

Đường chạy nhanh được khuyến nghị là Docker Compose. Bạn không cần cài Python
hoặc Node.js nếu chỉ muốn chạy bản demo full-stack.

Yêu cầu chung: [Docker Desktop](https://docs.docker.com/desktop/) cho Windows/macOS,
hoặc [Docker Engine kèm Compose plugin](https://docs.docker.com/engine/install/ubuntu/)
cho Ubuntu. Python 3.11+ và Node.js 20+ chỉ cần khi chạy local development.

### Windows

Cài Docker Desktop với backend **WSL 2**, sau đó mở PowerShell. Nếu máy chưa có
các công cụ cần thiết, có thể dùng `winget`:

```powershell
winget install --id Git.Git -e
winget install --id Docker.DockerDesktop -e

git clone https://github.com/quanho114/vie_history.git
Set-Location Vie_history
Copy-Item .env.example .env
notepad .env
```

Khi Docker Desktop đã chạy:

```powershell
docker compose -f docker-compose.yml -f docker-compose.full.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.full.yml exec api alembic upgrade head
docker compose -f docker-compose.yml -f docker-compose.full.yml ps
```

Nếu PowerShell chặn script khi chạy local, mở quyền cho user hiện tại:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

### macOS

Cài Docker Desktop và Git bằng Homebrew, sau đó dùng Terminal:

```bash
brew install git
brew install --cask docker
open -a Docker

git clone https://github.com/quanho114/vie_history.git
cd Vie_history
cp .env.example .env
${EDITOR:-nano} .env
```

Khởi động full-stack:

```bash
docker compose -f docker-compose.yml -f docker-compose.full.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.full.yml exec api alembic upgrade head
docker compose -f docker-compose.yml -f docker-compose.full.yml ps
```

### Ubuntu

Cài Git và Docker Engine theo hướng dẫn chính thức của Docker cho phiên bản
Ubuntu đang dùng:

```bash
sudo apt update
sudo apt install -y git

git clone https://github.com/quanho114/vie_history.git
cd Vie_history
cp .env.example .env
${EDITOR:-nano} .env
```

Nếu user hiện tại chưa chạy Docker không cần `sudo`, chạy
`sudo usermod -aG docker "$USER"`, đăng xuất rồi đăng nhập lại. Sau đó:

```bash
docker compose -f docker-compose.yml -f docker-compose.full.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.full.yml exec api alembic upgrade head
docker compose -f docker-compose.yml -f docker-compose.full.yml ps
```

### Mở ứng dụng

Các hệ điều hành đều dùng chung địa chỉ:

- Web: <http://localhost:12702>
- API: <http://localhost:12701>
- API health: <http://localhost:12701/health>

Dừng hệ thống:

```bash
docker compose -f docker-compose.yml -f docker-compose.full.yml down
```

### 🛠️ Chạy code trực tiếp để phát triển (tuỳ chọn)

Khởi động dịch vụ core trước bằng `docker compose up -d`, sau đó cài dependency.

macOS / Ubuntu / WSL:

```bash
cd apps/api
python3 -m venv venv
source venv/bin/activate
pip install -e ".[dev]"
python -m alembic upgrade head
cd ../web
npm ci
```

Windows PowerShell:

```powershell
py -3.11 -m venv apps/api/venv
& .\apps\api\venv\Scripts\Activate.ps1
Set-Location apps/api
python -m pip install -e ".[dev]"
python -m alembic upgrade head
Set-Location ..\web
npm ci
```

### Nạp corpus mẫu (tuỳ chọn)

Sau khi cài dependency backend, chạy từ thư mục gốc để nạp tài liệu mẫu và
rebuild cả hai search index:

macOS / Ubuntu / WSL:

```bash
PYTHONPATH=apps/api:. python scripts/fast_populate_corpus.py
PYTHONPATH=apps/api:. python scripts/reset_search_indexes.py --meili --qdrant-embed
```

Windows PowerShell:

```powershell
$env:PYTHONPATH = "apps/api;."
python scripts/fast_populate_corpus.py
python scripts/reset_search_indexes.py --meili --qdrant-embed
```

---

## ⚙️ Chạy Môi Trường Phát Triển

Mở **3 cửa sổ Terminal** riêng biệt.

macOS / Ubuntu / WSL:

```bash
# Terminal 1: API
cd apps/api && source venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 12701 --reload

# Terminal 2: background worker
cd apps/api && source venv/bin/activate
rq worker ingest-queue --url redis://localhost:12704/0

# Terminal 3: frontend
cd apps/web
npm run dev
```

Windows PowerShell:

```powershell
# Terminal 1: API
Set-Location apps/api
& .\venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 0.0.0.0 --port 12701 --reload

# Terminal 2: background worker
Set-Location apps/api
& .\venv\Scripts\Activate.ps1
rq worker ingest-queue --url redis://localhost:12704/0

# Terminal 3: frontend
Set-Location apps/web
npm run dev
```

---

## 🗺️ Bản Đồ Kiến Trúc Hệ Thống

```
                     ┌───────────────────────────────────┐
                     │          React + Vite UI          │
                     │       http://localhost:12702      │
                     └─────────────────┬─────────────────┘
                                       │ HTTP / SSE
                     ┌─────────────────▼─────────────────┐
                     │          FastAPI Backend          │
                     │       http://localhost:12701      │
                     └─────────────────┬─────────────────┘
                                       │
            ┌──────────────────────────┴──────────────────────────┐
            │                                                     │
 ┌──────────▼──────────┐                               ┌──────────▼──────────┐
 │   Qdrant Vector     │                               │ Meilisearch (BM25)  │
 │ (Dense Embeddings)  │                               │  (Lexical Search)   │
 └─────────────────────┘                               └─────────────────────┘
```

Quy trình xử lý Query:
```
Query ──► Semantic/Freshness Preflight ──► Bounded ReAct Tool Loop
      ──► Hybrid Retrieval (Dense & BM25) ──► RRF Fusion
      ──► Metadata/Era Boost ──► Grounded Synthesizer
      ──► Citation/Provenance Gate ──► Safe SSE Progress + Answer
```

### Các điểm kiến trúc đáng chú ý

| Điểm | Cách triển khai | Giá trị |
|---|---|---|
| Agent có giới hạn | ReAct là default, V2 chỉ chạy khi gọi explicit | Tool use và latency có thể dự đoán |
| Retrieval hai nhánh | Qdrant dense + Meilisearch BM25, alias lịch sử, RRF và boost theo thời kỳ | Bắt được cả cách diễn đạt tiếng Việt lẫn tên riêng chính xác |
| Gate chống trả lời thiếu căn cứ | Citation/provenance check, NLI tuỳ chọn, extractive fallback | Giảm claim lịch sử không được nguồn hỗ trợ |
| Index là dữ liệu phát sinh | PostgreSQL là source of truth; Qdrant và Meilisearch được rebuild và đối chiếu | Không âm thầm dùng index thiếu hoặc stale |
| Trace an toàn | SSE chỉ gửi trạng thái và metadata evidence | Có khả năng quan sát mà không lộ raw thought |
| Scope theo workspace | JWT/RBAC và project scope cho document, ingestion job và query | Hạn chế đọc chéo dữ liệu giữa các project |

---

## 📊 Đánh Giá & Kiểm Thử (Evaluation)

Protocol retrieval hiện tại là `scripts/eval_retrieval_v3.py`. Luồng retrieval
đã kết hợp hybrid search với các truy vấn BM25 alias lịch sử ngắn trước khi
RRF fusion. Bộ đánh giá có
160 câu, trong đó **96 câu có tài liệu trong corpus** được dùng để đo ranking;
64 câu còn lại là corpus-gap hoặc out-of-scope nên không trộn vào điểm
retrieval.

Qrels hiện là **silver title qrels**: match exact title sau chuẩn hóa, không
substring/fuzzy, chưa được human annotation độc lập. Vì vậy đây là số đo
engineering nội bộ có thể tái lập, chưa phải claim SOTA.

```bash
GIT_COMMIT=$(git rev-parse HEAD) \\
  .venv/bin/python scripts/eval_retrieval_v3.py \\
  --output /tmp/historiai-retrieval-v3.json
```

Kết quả chạy ngày 2026-08-27 trên 96/96 câu thành công:

| Metric | Kết quả | Bootstrap 95% CI |
|---|---:|---:|
| Hit@5 | **83.3%** | 76.0–89.6% |
| Recall@5 | **72.9%** | 65.1–80.2% |
| nDCG@10 | **72.8%** | 65.4–79.8% |
| MRR@10 | **79.0%** | 71.9–87.3% |
| MAP@10 | **69.4%** | 61.6–76.7% |

Latency warm là **27.9 ms p50 / 67.4 ms p95**; cold start lần đầu **12.5 s**
do load model. Fix named-title anchor nâng Hit@5 từ **55.2% lên 66.7%**
(+11.5 điểm phần trăm) trên cùng protocol; anchor + focused alias nâng tiếp
từ **66.7% lên 83.3%** (+16.7 điểm phần trăm), bao gồm title filter an toàn
với dấu câu.

Benchmark v4 đóng băng qrels theo document ID và chia dev/test deterministic
theo category. Manifest hiện vẫn là silver qrels chưa human-review; test 20 câu
đạt **80.0% Hit@5**, dev 76 câu đạt **84.2%**. Vì giai đoạn tuning trước đó đã
dùng aggregate 96 câu của v3, test này là post-hoc sanity check, chưa phải
held-out sạch:

```bash
.venv/bin/python scripts/build_benchmark_v4.py
.venv/bin/python scripts/eval_retrieval_v4.py --split test \\
  --output /tmp/historiai-retrieval-v4-test.json
```

Khi đưa vào CV, cần ghi kèm số câu, split, model, trạng thái post-hoc và qrels;
đây không phải so sánh SOTA bên ngoài.

`evals/run_real_ragas_9router.py` hiện là custom LLM-judge harness, không phải
official RAGAS package; không dùng nó để công bố các số retrieval ở trên.

Chi tiết protocol và hạn chế: [docs/RETRIEVAL_BENCHMARKS.md](docs/RETRIEVAL_BENCHMARKS.md).

---

## 📋 Tra Cứu Lệnh Nhanh (Makefile Reference)

| Lệnh (Command) | Chức năng (Function) |
|---|---|
| `make dev-api` | Khởi động máy chủ backend API |
| `make dev-web` | Khởi động máy chủ frontend React |
| `make test-api` | Chạy toàn bộ suite kiểm thử backend pytest |
| `make db-migrate` | Cập nhật database schema thông qua Alembic |
| `make lint-api` | Kiểm tra định dạng code backend bằng Ruff |
| `make fmt-api` | Tự động sửa định dạng code backend bằng Ruff |
| `make clean` | Dọn dẹp cache, log và file rác phát sinh |

---

## 🔌 Danh Sách Các Cổng Dịch Vụ (Ports)

*   **FastAPI API**: `12701`
*   **React Frontend**: `12702`
*   **PostgreSQL**: `12703`
*   **Redis**: `12704`
*   **Qdrant**: `12705` (REST) | `12706` (gRPC)
*   **Meilisearch**: `12707`
*   **Langfuse**: `12708`
*   **Grafana**: `13000` (Tài khoản: `admin` / Mật khẩu: `historiai`)
*   **Prometheus**: `9090`

---

## 📄 Bản Quyền & Đóng Góp
Dự án được phân phối dưới giấy phép **MIT License**. Mọi đóng góp phát triển vui lòng tham khảo file `CONTRIBUTING.md`.
