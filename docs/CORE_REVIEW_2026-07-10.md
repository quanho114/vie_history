# HistoriAI Core Review — 2026-07-10

## Kết luận

> **Trạng thái sau review (2026-08-27):** Chat UI hiện chọn ReAct làm default
> duy nhất; adaptive Gateway/V2 là explicit opt-in. PostgreSQL là source of
> truth và Qdrant/Meilisearch được rebuild + đối chiếu count bằng
> `scripts/reset_search_indexes.py --all`. Raw thought không còn đi qua SSE.

Core có nhiều kỹ thuật tốt (hybrid retrieval, provenance, citation verifier, eval datasets, SSE, observability), nhưng kiến trúc runtime trước review bị over-engineered: một câu hỏi phổ biến có thể đi qua domain classifier, complexity classifier, LLM planner, nhiều retrieval tool, reasoning LLM, claim extraction, verifier, critic và một retry loop. Chuỗi tuần tự này không phù hợp SLA 20 giây và làm lỗi khó khoanh vùng.

Thay đổi trong đợt review chuyển default runtime sang single-pass adaptive RAG có budget. Deep research graph vẫn còn nhưng là opt-in.

## Phát hiện ưu tiên

### P0 — Không có hard latency budget end-to-end

LLM client từng cho phép 4 attempts với backoff và timeout 20–25 giây mỗi attempt. Một request có thể vượt SLA nhiều lần trước khi fallback. Reranker đồng bộ chạy trực tiếp trên async event loop, làm nghẽn các request khác.

Đã xử lý: LLM timeout 12 giây, retry mặc định 0; retrieval 4 giây; reranker chạy qua thread với timeout 2 giây và fallback RRF; agent graph non-stream có deadline 18 giây. Benchmark nay fail process khi p95 >= 20 giây hoặc TTFB >= 3 giây.

### P0 — Auto-routing quá nhiều câu hỏi vào agent loop

Chỉ cần có từ `tại sao`, `nguyên nhân`, `so sánh`, `diễn biến`, `giai đoạn` là request vào graph nhiều bước. Đây là phần lớn câu hỏi lịch sử thực tế, trái với comment “80–90% fast traffic”.

Đã xử lý: khi `ENABLE_AUTONOMOUS_AGENT_LOOP=False` (default), các intent này vẫn được classifier nhận diện nhưng execution policy đưa về fast RAG. Chỉ deep-research explicit đi tuyến đắt.

### P0 — Có thể sinh answer khi retrieval rỗng

Fast path vẫn gọi LLM với context rỗng, tạo điều kiện hallucination.

Đã xử lý: dừng sớm bằng `fast_rag_no_evidence`, không gọi LLM và không cache câu fallback.

### P1 — Nhiều implementation active/legacy bị nhân bản

`agent_graph.py` và `agent_graph_v1.py` đều khoảng 98 KB và hiện có cùng kích thước; `orchestrator.py` và `orchestrator_v1.py` tổng cộng hơn 160 KB. Feature flag runtime giữ cả hai dependency trees. Điều này tăng chi phí sửa lỗi và nguy cơ fix một bản nhưng quên bản kia.

Đã xử lý: xóa `AGENT_ARCH_V2` rollback path cùng `orchestrator_v1.py` và `agent_graph_v1.py`. Không tạo V3; lịch sử rollback thuộc version control, không nằm trên production import path.

### P1 — Orchestrator vi phạm single responsibility

`orchestrator.py` hơn 1.500 dòng, chứa route policy, prompt dài, citation construction, sync/stream duplication, cache, safety và fallback. Prompt fast RAG bị copy giữa `answer` và `answer_stream`, dễ drift.

Khuyến nghị: tách một `FastRAGPipeline` dùng chung, trả async event stream; endpoint non-stream chỉ collect events. Prompt chuyển sang module versioned, citation builder là hàm thuần.

### P1 — Streaming không đồng nhất

Fast RAG stream là provider streaming thật. Agent graph đợi reasoning/verifier/critic hoàn tất rồi mới chia answer theo từ và sleep 10 ms; đây là fake streaming và TTFB cao.

Khuyến nghị: deep research phát stage/progress event trong lúc chạy, nhưng không gọi phần answer là token streaming cho tới final gate; frontend cần phân biệt `progress` và `token`. Không sleep giả token.

### P1 — Citation quality của fast path chưa có publish gate đủ mạnh

Prompt yêu cầu `[Sn]`. Trước review, trace fast path gắn `citation_validation_passed=True` vô điều kiện và trả mọi focused chunk thành citation card, kể cả nguồn model không dùng.

Đã xử lý một phần: validator deterministic nay yêu cầu có marker và mọi marker nằm trong range nguồn; trace phản ánh kết quả thật. Việc còn lại: lọc citation cards theo marker thực sự dùng và chuyển answer thiếu citation sang extractive fallback/repair có budget. Chỉ bật NLI cho offline eval hoặc request deep research vì chi phí latency.

### P2 — Domain guardrail có thể thêm một LLM call trước RAG

Truy vấn mơ hồ có thể gọi LLM domain classifier rồi mới gọi synthesis, phá quy tắc một LLM call trên default path.

Khuyến nghị: rule classifier nên fail-open vào retrieval cho truy vấn có tín hiệu tiếng Việt/lịch sử; chỉ reject khi out-of-scope confidence cao. Retrieval rỗng đã là guardrail an toàn hơn một classifier LLM.

### P2 — Benchmark/eval chưa là release gate

Script latency cũ chỉ báo average và đánh giá theo TTFB, không fail khi total latency >20 giây. Golden/eval tooling nhiều nhưng chưa thấy CI gate nối metric với release.

Đã xử lý một phần: benchmark có p50/p95, hard SLA và exit code. Cần chạy trên service thật với corpus warm/cold và lưu artifact CI.

## Kiến trúc đích ngắn hạn

Giữ một default path: rules/cache → parallel hybrid retrieval → RRF → bounded rerank → one streaming synthesis → deterministic citation validation. Deep graph là opt-in. Background-only cho cache write, analytics và memory consolidation. PostgreSQL là source of truth; indexes là derived state.

Chi tiết invariant và quy tắc thay đổi nằm ở root `AGENTS.md`.

## Trạng thái xác minh

- Python syntax/bytecode compile: pass cho các file đã sửa và test files.
- API benchmark live: chưa chạy được vì `localhost:12701` không phản hồi.
- Pytest: chưa chạy được trong môi trường hiện tại vì không có `pytest` và `pydantic-settings`; không tự cài dependency để tránh thay đổi môi trường ngoài scope.
