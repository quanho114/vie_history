# Báo cáo đánh giá: Bugs / Code Smells / Performance — HistoriAI

> **Phạm vi:** audit & đánh giá codebase only. **Không coding, không refactor.**  
> **Đối tượng:** `apps/api`, `apps/web`, workers, config liên quan.

---

## 1. Bối cảnh hệ thống

**HistoriAI** là Agentic RAG tra cứu lịch sử Việt Nam:

| Layer | Stack |
|-------|--------|
| Frontend | React + Zustand + SSE chat |
| API | FastAPI + SQLAlchemy async |
| Agent | LangGraph (v1 mặc định; v2 flag `AGENT_ARCH_V2`) |
| Retrieval | Qdrant (vector) + Meilisearch (BM25) + optional Neo4j |
| ML | Embedder, cross-encoder reranker, optional NLI (mDeBERTa) |

Đường nóng: `Chat → /query/stream → Orchestrator → agent_graph → hybrid search → verify → SSE tokens`.

---

## 2. Phương pháp đánh giá

- Rà cấu trúc + file lớn (god files)
- Grep pattern rủi ro (SSRF, JWT, secrets, except rộng, retry, pickle, KEYS…)
- Đọc sâu hot path: auth, query stream, LLM client, rate limit, ingest, cache, agent graph
- Đối chiếu FE (localStorage keys, SSE, login fallback)

Mức độ:

| Level | Ý nghĩa |
|-------|---------|
| **Critical** | Có thể khai thác / mất an toàn nghiêm trọng |
| **High** | Bug correctness, IDOR, DoS, reliability rõ |
| **Medium** | Smell + perf + race có impact thực tế |
| **Low** | Debt, maintainability, polish |

---

## 3. Critical

### C1. SSRF qua URL LLM do client điều khiển
- **File:** `apps/api/app/services/llm/client.py`, `apps/api/app/api/routes/auth.py` (detect-models), headers trong `query.py`
- **Vấn đề:** `X-Ollama-Url` / `X-OpenAI-Base-Url` / `X-Router-Url` được server gọi HTTP **không allowlist / không SSRF check**
- **Rủi ro:** Quét nội bộ (metadata cloud, Redis, admin UI); lộ response qua lỗi / model list
- **Đánh giá:** Critical — classic SSRF trên authenticated surface

### C2. Rate limiter decode JWT không verify chữ ký
- **File:** `apps/api/app/core/rate_limiter.py` (~87–91) — `verify_signature: False`
- **Vấn đề:** Giả mạo `sub` để chia bucket rate-limit hoặc “đổ” limit lên user khác; Redis lỗi → fail-open
- **Đánh giá:** Critical — rate limit gần như vô hiệu với attacker

### C3. API keys trên client + header mỗi request + plaintext DB
- **File:**  
  - FE: `apps/web/src/lib/services/api.ts`, `authStore.ts`, Sidebar  
  - BE: `User.settings` JSONB (`models/user.py`)
- **Vấn đề:** Keys trong `localStorage`, gửi `X-*-Key` mỗi query; lưu plaintext JSONB; XSS/proxy/log = lộ key
- **Đánh giá:** Critical (đặc biệt production multi-user)

---

## 4. High

### H1. Access token sống 30 ngày + default SECRET yếu
- **File:** `apps/api/app/core/config.py`
- Access ≈ refresh (30 ngày); `SECRET_KEY = "change-me-in-production"`
- Stolen JWT còn valid rất lâu

### H2. IDOR documents / ingest jobs (không filter owner)
- **File:** `api/routes/documents.py` list/get không theo `created_by`; `ingest.py` jobs global
- Mọi user auth đọc/xóa/retry job & tài liệu của người khác (trừ khi product cố ý shared corpus)
- **Cần làm rõ product intent:** shared corpus vs multi-tenant private

### H3. Ingest SSRF còn residual
- **File:** `url_validator.py` (resolve 1 lần), `extractor.py` (`follow_redirects=True`)
- Redirect + DNS rebinding có thể bypass blocklist ban đầu

### H4. Upload không giới hạn size ở HTTP boundary
- **File:** `api/routes/ingest.py` — `await upload.read()` trước khi check `MAX_UPLOAD_SIZE_MB`
- DoS memory/disk

### H5. Stream giữ DB session suốt pipeline LLM
- **File:** `api/routes/query.py` `query_stream` + `Depends(get_db)`
- Prod `NullPool` (`database.py`) → churn connection; concurrent stream dễ cạn pool

### H6. Exception nội bộ trả về client
- **File:** `query.py` SSE `error: str(e)`; detect-models detail
- Lộ hostname, stack fragment, URL provider

### H7. Query cache không gắn user
- **File:** `services/cache/query_cache.py`
- Key = query + filters + provider/model — **không** `user_id`
- OK nếu corpus public shared; rủi ro nếu answer có ngữ cảnh/user-specific safety

### H8. Job refresh embedding hỏng logic
- **File:** `workers/arq_tasks.py` ~174–175  
  `chunk.vector_id = str(embedding.shape[0])  # placeholder`  
  Embedding tính xong **bỏ**, không index Qdrant → waste CPU + có thể loop reprocess

---

## 5. Medium

| ID | Vấn đề | File | Loại |
|----|--------|------|------|
| M1 | Redis deserialize bằng `pickle` | `core/cache_v2.py` | Security |
| M2 | Redis `KEYS` (block under load) | `core/cache.py` | Perf |
| M3 | Session list load full `messages` chỉ để đếm | `api/routes/sessions.py` | Perf |
| M4 | Document detail load all chunks (không page) | `api/routes/documents.py` | Perf |
| M5 | Audit queue prepend vô hạn khi flush fail | `core/audit.py` | Reliability |
| M6 | Circuit breaker cleanup `create_task` từ thread khác | `safety/circuit_breaker.py` | Bug |
| M7 | Auto-xóa session trống ~3s (race multi-tab) | `AppShell.tsx` | Race |
| M8 | Login fallback `mock-token-fallback` set authenticated | `LoginPage.tsx` | Bug UX/auth |
| M9 | Hybrid search retry mọi `Exception` ×3 | `query_service.py` | Perf |
| M10 | CSP `script-src 'unsafe-inline'` | `security_headers.py` | Security smell |
| M11 | `MemorySaver` in-process (không multi-worker) | `agent_graph.py` | Scale |
| M12 | Default embed `hashing` vs docs ST 1024-dim | `config.py` | Quality |
| M13 | Rebuild BM25 full mỗi startup API | `factory.py` | Boot perf |
| M14 | Embed/rerank/NLI chạy trong process API | nhiều file | Latency/RAM |

---

## 6. Low / Code smells (nợ kỹ thuật)

1. **God file trùng byte:** `agent_graph.py` ≡ `agent_graph_v1.py` (2236 dòng, cùng hash).  
   Gần trùng: `orchestrator.py` / `orchestrator_v1.py`. Thêm `v1/`, `v2/`, `langgraph_orchestrator.py` → dễ sửa nhầm nhánh.

2. **Dual workers:** `app/worker/` (Arq) + `app/workers/` (RQ); compose dùng RQ.

3. **Dead/legacy:** `elasticsearch_bm25.py`, wiki/timeline/graph services còn sau khi prune UI; metrics/comment vẫn nói ES.

4. **`except Exception` rộng + silent** ở cache, telemetry, auth DB fallback, metrics — che lỗi production.

5. **Config provider lặp 3 nơi:** FE headers ↔ BE contextvars ↔ `user.settings`.

6. **Port/docs lệch:** Vite proxy vs Makefile vs docs `12701` — “API not found” local.

7. **V2 `astream` giả stream:** `v2/workflow.py` gọi full `ainvoke` rồi yield 1 lần — khác v1 token stream.

8. **Magic numbers** rải rác (char cap, poll 4s, retry, model defaults FE/BE).

9. **Frontend:** `storage.ts` local conversation có vẻ dead; parse `localStorage` không đồng nhất try/catch.

10. **SSE client không idle timeout** (khác `fetchWithTimeout` 30s) — stream treo → `isStreaming` kẹt.

---

## 7. Hotspot performance (tóm tắt)

```
Agent critic/retry  →  nhân LLM + retrieval
Hybrid + retry×3    →  latency khi fan-out
CPU models (NLI/rerank/embed)  →  block loop nếu không executor
NullPool + long stream         →  connection churn
Session hydrate messages       →  chậm list chat dài
Zustand set mỗi token SSE      →  re-render storm
BM25 rebuild + warmup boot     →  chậm start / tốn RAM
Redis KEYS / pickle            →  ops risk
```

---

## 8. File nóng (đọc khi review sâu)

| Ưu tiên | Path | Lý do |
|---------|------|--------|
| ★★★ | `services/llm/client.py` | SSRF base URL |
| ★★★ | `core/rate_limiter.py` | JWT không verify |
| ★★★ | `api/routes/query.py` | Stream, headers keys, DB session |
| ★★★ | `web/.../api.ts` | Keys localStorage |
| ★★ | `api/routes/auth.py` | detect-models SSRF |
| ★★ | `api/routes/documents.py`, `ingest.py` | IDOR / upload |
| ★★ | `services/ingestion/url_validator.py`, `extractor.py` | SSRF ingest |
| ★★ | `workers/arq_tasks.py` | re-embed broken |
| ★★ | `agents/agent_graph.py` (+ v1 twin) | orchestration cost |
| ★ | `services/retrieval/query_service.py` | hybrid latency |
| ★ | `core/database.py`, `config.py`, `cache*.py` | pool / secrets / cache |

---

## 9. Điểm tốt (để cân bằng)

- V2 có **budget rõ** (`agents/v2/budgets.py`: tool calls, repair rounds)
- Ingest pipeline **có** URL validation (dù residual redirect)
- Sessions API **có** scope `user_id`
- Markdown FE dùng `react-markdown` (không raw HTML nguy hiểm)
- Password **bcrypt**; refresh token có `jti`
- Cache poison markers trên orchestrator (tránh cache câu lỗi)
- Embed path chính thường qua `embed_async` / executor (có ý thức event-loop)

---

## 10. Bảng xếp hạng tổng hợp

| Severity | ~Số lượng | Chủ đề chính |
|----------|-----------|--------------|
| Critical | 3 | SSRF LLM URL, rate-limit JWT forge, API key exposure |
| High | 8 | Token TTL, IDOR, ingest SSRF, upload DoS, stream+DB, exception leak, cache tenancy, re-embed broken |
| Medium | 14+ | pickle, KEYS, N+1, race, retry storm, MemorySaver, ML in-process |
| Low / smell | nhiều | graph trùng, dual worker, dead ES/wiki, silent except |

---

## 11. Kết luận đánh giá

Hệ thống **có nền tảng agentic/RAG khá hoàn chỉnh** (routing, hybrid search, citation verify, safety hooks), phù hợp nghiên cứu/demo thesis.

**Rủi ro production lớn nhất không nằm ở “thiếu feature agent”, mà ở:**

1. **Attack surface:** SSRF từ base URL LLM + rate limit JWT không verify  
2. **Secrets hygiene:** keys trên browser + plaintext settings  
3. **Multi-tenant boundary mơ hồ:** documents/jobs/cache global  
4. **Reliability/perf path:** stream giữ DB, upload unbounded, embedding job hỏng, god-file drift v1/v2  

**Đánh giá tổng thể (qualitative):**

| Trục | Mức |
|------|-----|
| Security (prod) | Yếu → cần harden trước public |
| Correctness agent | Trung bình–khá (có verify, có bound v2; v1 phức tạp) |
| Performance scale | Trung bình (CPU ML + long stream + NullPool) |
| Maintainability | Yếu (duplicate 2k-line graphs, dual workers, dead code) |
| Suitability demo/thesis | Khá tốt nếu scope local/shared corpus |

---

## 12. Ghi chú

- Báo cáo này **chỉ đánh giá** — không kèm PR plan implement, không sửa code.
- Một số issue phụ thuộc **product decision** (shared corpus vs private docs, server keys vs BYOK).
- Cần verify runtime thêm (load test, security pen-test) trước khi claim production-ready.
