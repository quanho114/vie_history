# Retrieval Data Plane Work Status

**Ngày cập nhật:** 2026-07-13  
**Trạng thái tổng thể:** Đang triển khai, chưa đạt Corpus Readiness Gate  
**Ước lượng còn lại:** Khoảng 30-35%  
**Phạm vi:** Chỉ ingestion, chunking, embedding, Qdrant, Meilisearch/BM25, reconciliation và retrieval-only smoke.

## 1. Giới hạn phạm vi bắt buộc

Trong công việc này không được:

- Thay topology Agent V2.
- Tối ưu prompt Research Agent, Composer hoặc Verifier.
- Chỉnh benchmark threshold hoặc Final Gate để che lỗi retrieval.
- Chạy acceptance benchmark 150-200 câu trước khi data plane đạt readiness gate.
- Tự động xóa collection Qdrant cũ.
- Tuyên bố hoàn tất khi chưa có fresh reconciliation và candidate-directed smoke report.

## 2. Baseline và backup đã hoàn thành

### Backup PostgreSQL

- File: `storage/backups/vie_history_pre_data_plane_20260713.dump`
- Định dạng: PostgreSQL custom archive.
- Đã kiểm tra bằng `pg_restore --list`.
- Archive có 211 TOC entries.

### Baseline trước khi sửa

- PostgreSQL documents: 5.
- PostgreSQL chunks: 313.
- Approved documents: 5.
- Qdrant legacy collection: 0 points.
- Meilisearch/BM25: 313 documents.
- Chunk lớn nhất theo whitespace token cũ: 873 tokens.
- Dense retrieval gần như không hoạt động do Qdrant không có point.

## 3. Phần nền tảng đã hoàn thành và từng được kiểm chứng

Các mục trong phần này đã được triển khai trước reviewer hardening pass và đã có bằng chứng chạy/test.

### Embedding runtime safety

- `hashing` bị từ chối ngoài `APP_ENV=testing`.
- Có cấu hình rõ ràng cho:
  - embedding backend;
  - model ID;
  - dimension;
  - normalization;
  - embedding version.
- Đường dẫn đọc `apps/api/.env` đã chuyển sang absolute path, tránh sai dimension do chạy từ cwd khác nhau.

### Qdrant versioning cơ bản

- Có versioned collection name.
- Có active alias riêng cho query path.
- Ingestion ghi vào collection versioned.
- Query path đọc từ `historiai_chunks__active`.
- Point ID dùng UUIDv5 ổn định theo document, revision, chunk và content hash.
- Không còn `delete_collection()` trong application flow và migration flow đã rà soát trước đó.

### Chunker và provenance cơ bản

- Chunker tách độc lập theo section.
- Sử dụng tokenizer offsets của embedding model thay cho whitespace count.
- Có hard max token.
- Có overlap token metadata.
- Có các metadata:
  - `section_path`;
  - `paragraph_ids`;
  - `char_start`, `char_end`;
  - `token_start`, `token_end`;
  - stable chunk ID;
  - stable content hash.

### Wikipedia safety cơ bản

- Response vượt giới hạn được đánh `is_truncated`.
- Truncated document fail closed tại quality gate.
- Có page ID, revision ID, revision timestamp, retrieved timestamp và canonical URL.
- Có raw HTML hash và canonical text hash.
- Raw snapshot được lưu riêng với sanitized HTML.
- LLM normalization không thay canonical Wikipedia body.

### Schema và lifecycle

- Migration đã thêm provenance/index fields:
  - `apps/api/alembic/versions/b12f3a9c4d01_add_retrieval_data_plane_provenance.py`
- Database hiện đã ở revision `b12f3a9c4d01 (head)` tại lần kiểm tra gần nhất.
- Document approval phụ thuộc reconciliation.
- Có lifecycle states cho parsed/chunked/indexing/reconciled/failure.

### Indexing và reconciliation cơ bản

- Có resumable batch indexing.
- Có checkpoint attempted/succeeded/failed/skipped/last processed ID.
- Có reconciliation theo chunk ID, hash, revision và embedding version.
- Không chỉ so count.
- Document chỉ được approved sau reconciliation thành công.

### Live corpus trước reviewer hardening pass

Trước khi đổi collection identity lần cuối, live state đã đạt:

- 5 approved documents.
- 5 reconciled documents.
- 0 approved truncated documents.
- 0 documents thiếu Wikipedia page ID.
- 338 PostgreSQL chunks.
- 338 Qdrant points.
- 338 Meilisearch documents.
- Max model tokens: 450.
- 0 chunks thiếu provenance bắt buộc.

Active alias tại thời điểm đó:

```text
historiai_chunks__active
→ historiai_chunks__aiteamvn_vietnamese_embedding_v2__d1024__v1
```

Lưu ý: collection trên là identity cũ, chưa chứa backend và normalization trong tên. Sau reviewer hardening, bắt buộc rebuild sang tên collection mới.

### Retrieval smoke gần nhất trước reviewer hardening

- Dataset: 25 queries, giới hạn trong 5 documents hiện tại.
- Relevant document hit rate@5: 0.88.
- Recall@5: 0.88.
- MRR@10: 0.8533.
- Có 3 misses.
- Có 4 temporal heuristic flags.

Do còn temporal flags và report chưa bind chặt với candidate collection, smoke này không được dùng để activation cuối.

### Verification gần nhất trước reviewer hardening

- 104 focused ingestion/retrieval tests passed.
- Full unit suite: 204 passed trước khi dừng tại 3 Agent/Conversation failures có sẵn và không thuộc data plane.
- `pip check`: sạch.
- Bandit: chỉ có low-severity findings cũ hoặc findings trong administrative scripts.

## 4. Reviewer findings và trạng thái hiện tại

Reviewer kết luận `not ready to merge`. Bảng dưới đây là trạng thái chính xác sau phiên làm việc hiện tại.

| # | Finding | Trạng thái | Ghi chú |
|---|---|---|---|
| 1 | Smoke phải query trực tiếp candidate collection trước alias swap | Chưa làm | `scripts/eval_retrieval.py` vẫn mặc định query active alias; chưa có `--collection` hoàn chỉnh. |
| 2 | Activation phải bind report, kiểm freshness/count/IDs/metrics/temporal/dimension | Đang làm, chưa verify | Đã draft validation và tests trong activation script; smoke report hiện chưa xuất đủ schema mà activation mới yêu cầu. |
| 3 | `reset_search_indexes.py` không được ghi payload thiếu hoặc update lifecycle theo count | Chưa xong | Mới thêm guard yêu cầu rebuild cả Qdrant và Meili cùng lúc; script vẫn còn direct payload path và global status update cần xóa/viết lại. |
| 4 | Rebuild không được báo ready sau failed/partial run | Đang làm, chưa verify | Đã thêm `readiness_from_run`; report vẫn thiếu full corpus digests và live index facts. |
| 5 | Stale checkpoint phải reset và dọn records theo document | Đang làm, chưa verify | Đã thêm checkpoint normalization và chunk-set/chunker/tokenizer identity; chưa chạy regression suite. |
| 6 | Collection identity phải gồm backend và normalization | Đang làm, chưa verify live | Code name mới đã draft; chưa rebuild collection mới, chưa smoke và chưa alias swap. |
| 7 | Wikipedia REST failure không được generic fallback | Đang làm, chưa verify | Đã đổi sang fail closed và thêm regression test. |
| 8 | Chunk boundary không được bắt đầu/kết thúc giữa từ | Đang làm, chưa verify | Đã thêm word-boundary alignment; cần chạy toàn bộ chunk invariants và re-ingest để kiểm max token. |
| 9 | Hashing tests phải hermetic, không tải Hugging Face tokenizer | Đang làm, chưa verify | Pipeline đã draft dùng whitespace tokenizer khi backend là hashing. |
| 10 | Giữ `rrf_score` qua `QueryService._normalize()` | Đang làm, chưa verify | Field đã được thêm lại và có regression test. |
| 11 | Cleanup destructive không được để stale searchable content | Đang làm, chưa verify | Đã thêm guard `--execute` bắt buộc đi với `--reindex`; cần test CLI và failure behavior. |
| 12 | Mở rộng administrative safety tests | Đang làm | Đã thêm test file bước đầu; còn thiếu coverage đầy đủ cho candidate smoke/report binding/reset failure/live activation. |

## 5. Code vừa được sửa nhưng chưa được xác nhận GREEN

Các thay đổi sau đang nằm trong working tree. Không được coi là hoàn tất cho tới khi test lại.

### Collection identity mới

File:

- `apps/api/app/services/retrieval/index_identity.py`
- `apps/api/app/services/retrieval/vector_search.py`
- `apps/api/tests/unit/test_index_identity.py`

Identity mới dự kiến:

```text
<prefix>__<backend>__<model_slug>__d<dimension>__norm<0|1>__<version>
```

Với cấu hình hiện tại, tên dự kiến:

```text
historiai_chunks__sentence_transformers__aiteamvn_vietnamese_embedding_v2__d1024__norm1__v1
```

Hệ quả:

- Phải tạo collection mới.
- Phải re-index toàn bộ 338 chunks hoặc số chunks mới sau word-aligned rechunk.
- Không được xóa collection cũ.
- Chỉ swap alias sau fresh reconciliation và smoke pass.

### Activation hardening draft

File:

- `scripts/activate_vector_collection.py`
- `apps/api/tests/unit/test_activate_vector_collection.py`

Validation draft yêu cầu:

- Reconciliation report fresh trong 24 giờ.
- Smoke report fresh trong 24 giờ.
- Exact five-document full-corpus scope.
- Không có failed jobs.
- Candidate collection giống nhau giữa hai reports.
- Full embedding identity giống nhau.
- Corpus count và ID digests giống nhau.
- Qdrant point count bằng corpus chunks.
- BM25 document count bằng corpus chunks.
- Qdrant dimension đúng.
- Ít nhất 20 smoke queries.
- Hit@5, Recall@5 và MRR@10 hợp lệ và qua threshold.
- Temporal gate đã evaluate và có 0 failures.
- Activation mở candidate với `ensure_collection=False`.
- Live point count/dimension được kiểm lại trước alias swap.

Blocker hiện tại: `scripts/eval_retrieval.py` và rebuild report chưa tạo đầy đủ các field mà validation này yêu cầu.

### Checkpoint hardening draft

File:

- `apps/api/app/services/ingestion/indexing.py`
- `apps/api/app/services/ingestion/service.py`
- `apps/api/tests/unit/test_resumable_indexing.py`

Checkpoint identity mới draft gồm:

- revision ID;
- chunk-set hash;
- chunker version;
- tokenizer identity;
- target/max/overlap token budgets;
- embedding version;
- collection name.

Nếu `last_processed_chunk_id` không còn tồn tại trong chunk set, checkpoint được reset và document-scoped records phải được xóa trước khi chạy lại.

### Word-boundary chunking draft

File:

- `apps/api/app/services/ingestion/chunker.py`
- `apps/api/tests/unit/test_ingestion_chunking.py`

Đã thêm logic chọn token boundary gần target nhưng không vượt hard max. Overlap có thể lệch nhẹ để bám word boundary. Cần đặc biệt kiểm tra:

- Không infinite loop.
- Không mất token giữa hai chunks.
- Non-overlap reconstruction vẫn phục hồi nội dung gốc.
- `token_count <= CHUNK_MAX_TOKENS` với tokenizer thật.
- Stable chunk ID/hash sau khi input và config không đổi.

### Wikipedia fail-closed draft

File:

- `apps/api/app/services/ingestion/extractor.py`
- `apps/api/tests/unit/test_wikipedia_provenance.py`

Wikipedia REST/API failure hiện draft raise quality failure thay vì gọi generic extractor, vì generic path không đảm bảo page/revision provenance.

### Hermetic hashing tokenizer draft

File:

- `apps/api/app/services/ingestion/pipeline.py`
- `apps/api/tests/unit/test_ingestion_chunking.py`

Khi backend là hashing trong test, pipeline dự kiến dùng whitespace tokenizer và không tải Hugging Face model/tokenizer.

### RRF score preservation draft

File:

- `apps/api/app/services/retrieval/query_service.py`
- `apps/api/tests/unit/test_eval_retrieval.py`

`rrf_score` đã được thêm vào normalized result để smoke serializer không nhận giá trị 0 giả.

### Administrative script guards draft

File:

- `scripts/rebuild_retrieval_corpus.py`
- `scripts/reset_search_indexes.py`
- `scripts/cleanup_data_store.py`
- `apps/api/tests/unit/test_index_admin_safety.py`

Đã draft:

- Partial `--document-id` rebuild không thể `ready=true`.
- Một failed job làm full run fail readiness.
- Reset chỉ cho phép dual-index rebuild, không cho một index riêng lẻ.
- Destructive cleanup bắt buộc `--reindex`.

Chưa xong:

- Xóa global lifecycle update khỏi reset script.
- Bỏ direct incomplete payload construction trong reset script.
- Reconcile từng document trong reset/reindex path.
- Verify failure propagation từ Meili/Qdrant.

## 6. Trạng thái test hiện tại

Lần chạy test gần nhất trong hardening pass:

```text
46 tests collected
3 collection errors
```

Ba lỗi lúc đó là RED tests cố ý vì các symbol chưa tồn tại:

- `validate_activation_reports`.
- `normalize_checkpoint`.
- `validate_args` trong administrative scripts.

Các symbol trên sau đó đã được draft thêm vào code, nhưng **chưa chạy lại test suite** vì phiên làm việc bị dừng giữa chừng.

Do đó trạng thái hiện tại là:

```text
Code compiles: chưa xác nhận
Focused tests GREEN: chưa xác nhận
Full suite GREEN: chưa xác nhận
Live rebuild: chưa chạy
Fresh reconciliation: chưa có
Candidate smoke: chưa có
Alias swap cuối: chưa thực hiện
```

## 7. Những việc bắt buộc còn lại

### A. Hoàn thiện RED/GREEN cho code vừa draft

1. Chạy focused tests hiện tại.
2. Sửa import, syntax, schema và behavioral failures.
3. Chạy riêng chunk tests với tokenizer giả và tokenizer model thật.
4. Chạy Wikipedia provenance tests.
5. Chạy checkpoint/resume tests.

### B. Hoàn thiện candidate-directed smoke

Sửa `scripts/eval_retrieval.py`:

- Thêm `--collection <candidate_name>`.
- Tạo `VectorSearch(collection_name=candidate, ensure_collection=False)`.
- Inject vector search này vào `QueryService`.
- Không query active alias khi đang đánh candidate.
- Thêm `--reconciliation-report` hoặc cơ chế bind corpus tương đương.
- Smoke report phải chứa:
  - exact candidate collection;
  - backend/model/dimension/normalize/version;
  - document count;
  - chunk count;
  - document ID digest;
  - chunk ID digest;
  - temporal gate summary;
  - top chunk stage scores thật.

### C. Hoàn thiện reconciliation report schema

Sửa `scripts/rebuild_retrieval_corpus.py` để report có:

```json
{
  "scope": {
    "type": "full_corpus",
    "expected_documents": 5
  },
  "embedding": {
    "backend": "sentence_transformers",
    "model_id": "...",
    "dimension": 1024,
    "normalize": true,
    "version": "v1",
    "collection": "..."
  },
  "corpus": {
    "documents": 5,
    "chunks": 338,
    "document_ids_sha256": "...",
    "chunk_ids_sha256": "..."
  },
  "qdrant": {
    "collection": "...",
    "points_count": 338,
    "dimension": 1024
  },
  "bm25": {
    "documents_count": 338
  },
  "failed_jobs": [],
  "ready": true
}
```

Số chunks thực tế có thể thay đổi sau word-boundary rechunk; không hard-code 338 trong validation.

### D. Viết lại reset path an toàn

`scripts/reset_search_indexes.py` vẫn là blocker.

Phương án ưu tiên:

- Không tự build payload riêng trong script.
- Load Document và DocumentChunk qua application models.
- Gọi một shared indexing/reconciliation service.
- Index cả Qdrant và BM25.
- Reconcile từng document.
- Không update toàn bộ documents thành `indexed`/`approved` dựa trên count.
- Không delete Qdrant collection.
- Nếu một document fail thì exit non-zero và report document ID cụ thể.

### E. Hoàn thiện cleanup safety

- Test `--execute` không có `--reindex` phải fail trước khi ghi DB/files.
- Nếu cleanup xóa document IDs, searchable records tương ứng phải bị xóa hoặc toàn corpus phải được reindexed/reconciled.
- Failure trong reindex phải làm cleanup command exit non-zero.

### F. Rebuild live corpus vào collection identity mới

Sau khi tests GREEN:

1. Re-ingest đúng 5 canonical sources.
2. Rechunk bằng word-aligned model tokenizer.
3. Embed bằng semantic model thật.
4. Index candidate Qdrant collection mới.
5. Index Meilisearch.
6. Reconcile toàn bộ document IDs, chunk IDs, hashes, revisions và embedding versions.
7. Ghi fresh reconciliation report.

Không xóa:

- legacy collection;
- collection identity cũ đang được active alias trỏ tới.

### G. Candidate retrieval smoke

1. Chạy 25-query retrieval-only dataset trực tiếp vào candidate collection.
2. Không đi qua Composer/Agent.
3. Xuất scores BM25/dense/RRF/rerank thật.
4. Điều tra 3 misses nếu vẫn còn.
5. Điều tra temporal distractor flags.
6. Temporal gate phải pass trước activation.

### H. Alias swap

Chỉ chạy activation khi:

- Reconciliation report fresh và ready.
- Smoke report fresh và pass.
- Hai report bind cùng candidate identity và corpus digest.
- Live Qdrant count/dimension vẫn khớp report.
- Temporal gate có 0 failures.

Sau alias swap phải giữ collection cũ để rollback.

### I. Final verification và review

1. Chạy focused ingestion/retrieval/admin tests.
2. Chạy full API suite và phân loại pre-existing unrelated failures.
3. Chạy compile/import checks.
4. Chạy Ruff/mypy nếu project config hỗ trợ.
5. Chạy `pip check`.
6. Chạy Bandit/security checks.
7. Query live PostgreSQL/Qdrant/Meili counts và IDs.
8. Re-request code review.
9. Không tuyên bố ready nếu reviewer còn critical finding.

## 8. Lệnh tiếp tục đề xuất

### Focused tests đầu tiên

```bash
apps/api/venv/bin/pytest \
  apps/api/tests/unit/test_index_identity.py \
  apps/api/tests/unit/test_activate_vector_collection.py \
  apps/api/tests/unit/test_resumable_indexing.py \
  apps/api/tests/unit/test_wikipedia_provenance.py \
  apps/api/tests/unit/test_ingestion_chunking.py \
  apps/api/tests/unit/test_eval_retrieval.py \
  apps/api/tests/unit/test_index_admin_safety.py \
  -q
```

### Rà các destructive Qdrant paths

```bash
rg -n "delete_collection|recreate_collection" apps/api scripts
```

### Rà global lifecycle updates trong admin scripts

```bash
rg -n "UPDATE documents|update_document_status|status =" \
  scripts/reset_search_indexes.py \
  scripts/rebuild_retrieval_corpus.py \
  scripts/cleanup_data_store.py
```

### Không chạy cho tới khi candidate reports hoàn chỉnh

```text
Không chạy activation alias.
Không chạy Agent benchmark 150-200 câu.
Không xóa collection cũ.
```

## 9. Corpus Readiness Gate cuối cùng

Chỉ đánh dấu hoàn tất khi tất cả điều kiện sau đúng:

- Production không dùng hashing embedding.
- Collection identity chứa backend/model/dimension/normalize/version.
- Qdrant points bằng PostgreSQL chunks.
- Meilisearch documents bằng PostgreSQL chunks.
- Chunk ID sets khớp hoàn toàn giữa ba stores.
- Hash, revision và embedding version khớp.
- 100% approved documents reconciled.
- Không truncated document nào approved.
- Chunk hard max được tuân thủ bằng tokenizer model thật.
- Không cross-section chunk.
- Không chunk boundary giữa từ, trừ trường hợp một từ đơn lẻ dài hơn hard max và có test/documented handling.
- Source span/hash/revision đầy đủ.
- Candidate-directed smoke qua metric gate.
- Temporal gate qua.
- Activation reports fresh và bind cùng corpus/candidate.
- Alias swap thành công và collection cũ vẫn còn để rollback.
- Fresh reviewer không còn critical finding.

## 10. Rủi ro và lưu ý

### Dirty worktree

Working tree hiện chứa rất nhiều thay đổi Agent/frontend của người dùng không thuộc data plane. Không được revert, reset hoặc commit gộp các thay đổi đó.

### Migration history

Migration provenance hiện phụ thuộc chuỗi migration benchmark/Agent đang untracked trong working tree. Database local đã upgrade an toàn, nhưng trước khi merge độc lập cần quyết định migration-history rõ ràng. Không tự ý rewrite migration của người dùng.

### Qdrant compatibility

Qdrant client khoảng 1.18 trong khi server khoảng 1.7 từng phát compatibility warning. Chức năng hiện chạy được nhưng đây vẫn là deployment risk cần ghi nhận.

### Smoke quality

Smoke gần nhất có metric tổng thể tốt nhưng còn 3 misses và 4 temporal flags. Không được tối ưu Agent prompt để che các lỗi này; nếu tái xuất hiện phải sửa retrieval, metadata filtering, fusion hoặc reranking data-plane logic.

## 11. Tài liệu liên quan

- Design: `docs/superpowers/specs/2026-07-13-retrieval-data-plane-readiness-design.md`
- Implementation plan: `docs/superpowers/plans/2026-07-13-retrieval-data-plane-readiness.md`
- Smoke dataset: `evals/retrieval_smoke_5doc.json`
- Backup: `storage/backups/vie_history_pre_data_plane_20260713.dump`

## 12. Cập nhật tiếp tục triển khai (2026-07-13)

### Code và test

- Đã sửa fixture activation để reconciliation và smoke không dùng chung mutable corpus dict.
- `scripts/eval_retrieval.py` đã có `--collection` cùng `--reconciliation-report`; candidate collection được inject trực tiếp vào `QueryService` với `ensure_collection=False`.
- Smoke report candidate nay có `target`, `corpus` digests và `temporal_gate`.
- `scripts/rebuild_retrieval_corpus.py` nay tạo schema report đầy đủ gồm full-corpus scope, embedding identity, ID digests và Qdrant/BM25 facts.
- `scripts/reset_search_indexes.py` đã bỏ direct payload/global lifecycle update; full reindex gọi shared rebuild/reconciliation service.
- Focused suite sau các thay đổi: **69 passed**.

### Live candidate state

- Đã tạo candidate collection mới:
  `historiai_chunks__sentence_transformers__aiteamvn_vietnamese_embedding_v2__d1024__norm1__v1`.
- Re-ingest 5 canonical Wikipedia documents đã hoàn tất; PostgreSQL có **338 chunks**, cả 5 documents `approved/reconciled`.
- Per-document Qdrant reconciliation là **338/338 IDs**, Meilisearch được cập nhật từng document.
- Raw Qdrant exact count đã ổn định ở **338**; số `318` đọc ngay sau write là statistic stale.
- Alias `historiai_chunks__active` **chưa đổi** và collection cũ vẫn giữ nguyên.

### Blocker còn lại

- Hai lần `rebuild_retrieval_corpus.py` bị execution harness kết thúc sau khi indexing/reconciliation nhưng trước khi ghi `storage/reports/reconciliation-20260713-candidate.json`.
- Do artifact reconciliation còn thiếu, chưa được chạy candidate-directed smoke và **không được chạy activation alias**.
- Qdrant container báo `unhealthy` chỉ vì healthcheck gọi binary `curl` không có trong image; API Qdrant vẫn trả collection/exact count. Đây vẫn là deployment risk cần sửa ngoài application code.
