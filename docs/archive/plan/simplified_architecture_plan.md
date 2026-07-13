# Kế Hoạch Tái Cấu Trúc & Đơn Giản Hóa Kiến Trúc HistoriAI V2

Bản kế hoạch này trình bày thiết kế chi tiết hoàn thiện để tái cấu trúc hệ thống agentic core của **HistoriAI** nhằm khắc phục các lỗi kỹ thuật đã được xác định trong phạm vi refactor.

---

## 1. Kết Quả Kiểm Toán Hệ Thống (Audit Findings)

### 1.1 Khảo sát hiện trạng (Working Behavior)
- **Hybrid Search & Rerank**: Sự kết hợp giữa Meilisearch (BM25) và Qdrant (Dense), được tăng cường bằng RRF (trọng số động) và Cross-Encoder (boost triều đại 20%), mang lại hiệu năng truy xuất ổn định.
- **Can Chi & Entity Expansion**: Tiện ích `historical_utils.py` chạy ổn định, ánh xạ chính xác các năm âm lịch và danh xưng lịch sử Việt Nam đặc thù.
- **Complexity Classifier**: Bộ phân luồng nhanh hoạt động tốt ở mức gateway, giúp bộ lọc nhanh (Keyword-based) hoạt động tốt ở mức gateway để phân loại sơ bộ các truy vấn đơn giản với *negligible local routing latency*.

### 1.2 Nhận diện điểm trùng lặp, code thừa và lỗi kiến trúc
- **Trùng lặp điều hướng**: Cấu trúc V1 sử dụng cả `supervisor_node` và `planner_node` độc lập gây lặp lại logic phân tích câu hỏi. Cần được hợp nhất thành một `Research Agent` duy nhất.
- **Deep Research "giả"**: Chế độ `deep_research` hiện tại chỉ đi chung luồng với `agentic` (chỉ khác ở tham số retry). Nó thiếu cơ chế tách nhỏ subquestions và merge bằng chứng thực sự.
- **Lỗi logic kiểm chứng & sửa lỗi (Blocker)**: Targeted Repair ở V1 thực hiện rewrite xong đi thẳng tới Final Gate mà **không thông qua kiểm chứng lại** (re-verification). Điều này vi phạm nghiêm trọng nguyên lý an toàn thông tin sử liệu.
- **Lỗi khái niệm metric (Blocker)**: Hệ thống nhầm lẫn giữa F1 score (metric đánh giá toàn bộ dataset) với `claim_support_rate` (metric đánh giá từng câu trả lời đơn lẻ).
- **Trạng thái lưu trữ checkpoint (Blocker)**: Việc sử dụng `MemorySaver` trong cấu hình LangGraph production gây rủi ro mất toàn bộ ngữ cảnh phiên chat khi tiến trình (process) restart.
- **Thiếu Provenance độc lập (Blocker)**: Verifier kiểm tra claim dựa trên chính context truyền vào Answer Composer thay vì đối chiếu chéo lại với source span và content hash gốc trong DB.
- **Xử lý Tác vụ nền (Background Worker Audit)**: Hiện tại `arq_tasks.py` chịu trách nhiệm xử lý các tác vụ nền. Trong V2.0, để tránh việc tự động nạp câu trả lời do LLM sinh ra vào cơ sở dữ liệu làm ô nhiễm tri thức, hệ thống sẽ **tắt hoàn toàn cơ chế ghi nhớ các tri thức tự sinh này (answer-derived memory consolidation)**. Mọi giao dịch với Arq worker chỉ truyền persistent IDs (kèm idempotency keys), tuyệt đối không gửi toàn bộ LangGraph state qua queue.

### 1.3 Xác thực tính Calibration
- Quy trình kiểm chứng claim của hệ thống được tối ưu hóa tham số thông qua chạy lưới (grid search) trên tập validation `verification_calibration_dataset.json`. Tuy nhiên, do chưa thực hiện đo lường các chỉ số xác suất thực tế (như Expected Calibration Error - ECE, Brier Score hay vẽ biểu đồ độ tin cậy Reliability Diagram), chúng tôi sẽ sử dụng thuật ngữ chính xác hơn về mặt khoa học: **"Validation-tuned Hybrid Claim Verification"**.

---

## 2. Sơ Đồ Kiến Trúc Mới (Mermaid Diagram)

```mermaid
flowchart TD
    %% Khởi đầu luồng truy vấn
    U[Query] --> P[Safety and Domain Policy]
    P --> R{3-Mode Router}

    %% 1. Fast Grounded QA (Deterministic & Grounded)
    R -->|Fast| F1[Hybrid Retrieval + Rerank]
    F1 --> F2[Fast Answer Composer]
    F2 --> F3[Lightweight Citation Check]
    F3 --> FG[Final Gate]

    %% 2. Adaptive Research (Core Loop V2.0)
    R -->|Adaptive| A[Research Agent]
    A -->|Call tools| T[Deterministic Tool Executor]
    T --> E[Evidence Builder]
    E --> A

    %% Nhánh rẽ phân luồng quyết định tiếp theo
    A -->|next_action = abstain| SA[Safe Abstention / Không đủ dữ liệu]
    SA --> FG

    %% Nhánh kết thúc Loop hoặc budget exhausted sang Composer
    A -->|next_action = compose / budget exhausted with evidence| C[Answer Composer]
    C --> V[Claim Extractor + Verifier]
    V --> Q{Quality Gate Result}

    %% Kiểm tra kết quả Quality Gate
    Q -->|Pass| FG
    Q -->|Fail, repair available| RP[Create Targeted Repair Plan]
    RP -->|Need more evidence| T
    RP -->|Evidence available| RW[Local Rewrite]
    T --> E
    E --> RW
    RW --> RV[Re-verify Affected Claims]
    RV --> PQG{Post-Repair Quality Gate}
    
    PQG -->|Pass| FG
    PQG -->|Fail| SF[Extractive Fallback or Abstention]

    %% Thất bại hoàn toàn từ vòng đầu
    Q -->|Fail, no repair| SF
    SF --> FG

    %% 3. Deep Research (Behind Flag & Phase V2.1)
    R -->|Deep enabled| D[Experimental Deep Research]
    R -->|Deep disabled| A

    %% Quyết định xuất bản cuối cùng
    FG --> O[Public Result + Structured Execution Trace]
```

---

## 3. Cấu Trúc State Schema Mới (V2 State)

Cấu trúc V2 phân tách hoàn toàn với State V1 cũ. Dữ liệu đầu ra của cả hai luồng sẽ được convert thông qua một Adapter chung sang `PublicAgentResult`.

```python
from typing import TypedDict, Literal, Any

class ToolCall(TypedDict):
    call_id: str
    tool_name: str
    arguments: dict[str, Any]

class ToolResult(TypedDict):
    call_id: str
    tool_name: str
    status: Literal["success", "timeout", "error", "empty"]
    data: list[dict[str, Any]]
    duration_ms: int
    error_code: str | None

class EvidenceItem(TypedDict):
    evidence_id: str
    citation_key: str
    document_id: str
    chunk_id: str
    revision_id: str | None
    source_version: str | None
    ingested_at: str | None
    content_hash: str
    content: str
    source_url: str | None
    section_path: list[str]
    span_start: int | None
    span_end: int | None
    retrieval_score: float | None
    rerank_score: float | None
    source_type: str

class AtomicClaim(TypedDict):
    claim_id: str
    text: str
    claim_type: str
    importance: Literal["critical", "supporting"]
    citation_keys: list[str]
    status: Literal["supported", "partially_supported", "unsupported", "contradicted"]
    verification_score: float
    matched_evidence_ids: list[str]
    error_reason: str | None

class VerificationResult(TypedDict):
    citation_validity: bool
    provenance_validity: bool
    citation_coverage: float
    weighted_claim_support: float
    unsupported_critical_count: int
    contradiction_count: int

class RepairPlan(TypedDict):
    claim_ids: list[str]
    action: Literal["retrieve_more", "remove_claim", "rewrite_with_existing_evidence", "abstain"]
    search_queries: list[str]
    affected_sections: list[str]

class V2AgentState(TypedDict, total=False):
    # --- Context & Inputs ---
    original_query: str
    active_query: str
    execution_mode: Literal["adaptive", "deep"]
    filters: dict[str, Any] | None
    session_id: str | None
    
    # --- Budgets & Controls ---
    research_round: int
    tool_call_count: int
    repair_attempts: int
    
    # --- Dynamic Decisioning ---
    next_action: Literal["call_tools", "compose", "abstain"] | None
    research_questions: list[str]
    covered_questions: list[str]
    information_gaps: list[str]
    
    # --- Tool Coordination ---
    pending_tool_calls: list[ToolCall]
    tool_results: list[ToolResult]
    
    # --- Evidence Ledger ---
    evidence_ledger: list[EvidenceItem]
    evidence_conflicts: list[dict[str, Any]]
    evidence_sufficient: bool
    
    # --- Answer Generation ---
    draft_answer: str | None
    claims: list[AtomicClaim]
    unsupported_claims: list[AtomicClaim]
    verification_result: VerificationResult | None
    
    # --- Verification & Repair ---
    repair_plan: RepairPlan | None
    final_answer: str | None
    termination_reason: str | None
    trace: list[dict[str, Any]]
```

### Quản lý thông tin bao phủ của State (State Coverage Updates)
- `research_questions` (Danh sách câu hỏi nhỏ cần làm rõ): do **Research Agent** tạo ra.
- `covered_questions` (Danh sách câu hỏi đã tìm được bằng chứng): do **Evidence Builder** cập nhật sau mỗi vòng RAG.
- `information_gaps` (Các khoảng trống thông tin chưa thể bao phủ): được tính toán bởi **Deterministic Sufficiency Guard**.
- **Research Agent** sẽ đọc trực tiếp các trường này ở vòng tiếp theo để điều chỉnh kế hoạch tìm kiếm.

---

## 4. Bảng Phân Tách Nhiệm Vụ Node & Tool

| Tên Node / Tool | Loại | Inputs | Outputs | Trách nhiệm chính |
| :--- | :--- | :--- | :--- | :--- |
| **Research Agent** | LLM | `active_query`, `evidence_ledger`, `research_round`, `tool_call_count` | `pending_tool_calls`, `next_action`, `evidence_sufficient`, `termination_reason`, `research_questions` | Lập kế hoạch và quyết định chọn tool động. Trả về quyết định hành động tường minh `next_action: Literal["call_tools", "compose", "abstain"]`. |
| **Tool Executor** | Deterministic | `pending_tool_calls` | `tool_results` | Thực thi bất đồng bộ, độc lập song song. Thiết lập db session riêng cho từng DB task, kiểm soát timeout và ngân sách tool. |
| **Evidence Builder** | Deterministic | `tool_results`, `evidence_ledger` | `evidence_ledger`, `evidence_conflicts`, `covered_questions` | Hợp nhất ledger, khử trùng lặp, tính hash nội dung phục vụ kiểm tra chéo nguồn span và cập nhật `covered_questions`. |
| **Answer Composer** | LLM | `original_query`, `evidence_ledger` | `draft_answer` | Tổng hợp câu trả lời từ sổ cái ledger theo template định dạng tương ứng. |
| **Evaluator** | Hybrid | `draft_answer`, `evidence_ledger` | `claims`, `unsupported_claims`, `verification_result` | Tách claim, kiểm tra NLI và luật cứng (thực thể/số/năm) đối chiếu chéo lại DB gốc bằng content hash + span. |
| **Targeted Repair** | LLM | `draft_answer`, `unsupported_claims`, `evidence_ledger` | `draft_answer` (updated), `pending_tool_calls` (nếu cần), `repair_attempts` | Phân tích `RepairPlan`: nếu thiếu evidence sẽ chuyển hoá `search_queries` thành `ToolCall` có cấu trúc; ngược lại viết lại cục bộ vùng bị lỗi. |
| **Final Gate** | Deterministic | `claims`, `verification_result` | `final_answer` | Cổng xuất bản cuối: Thực thi bộ lọc xuất bản cứng dựa trên cấu hình (chi tiết tại Mục 6). |
| **Tool: `hybrid_search`**| Deterministic | `query`, `filters` | Chunks văn bản | Truy xuất văn bản lai BM25 + Qdrant, rerank chéo và boost dynasty 20%. |
| **Tool: `read_source`** | Deterministic | `document_id`, `chunk_id`, `span_start`, `span_end` | `SourceSpan` | Đọc span tài liệu gốc để phục vụ verification chéo độc lập ngữ cảnh. |
| **Tool: `timeline_search`**| Deterministic | `query` | Sự kiện dòng thời gian | Tìm kiếm dòng thời gian sự kiện trong PostgreSQL. |
| **Tool: `entity_graph`** | Deterministic | `entities` | Quan hệ thực thể | *(Optional)* Chỉ hoạt động khi `ENABLE_GRAPH_TOOL` là True. |
| **Tool: `web_search`** | Deterministic | `query` | Web snippets | *(Optional)* Gọi SearXNG nếu kết quả RAG rỗng. |

---

## 5. Kế Hoạch Thay Đổi Từng File (File-by-File Change Plan)

```
apps/api/app/core/config.py  (MODIFY: Add AGENT_ARCH_V2=False, ENABLE_DEEP_RESEARCH=False, ENABLE_GRAPH_TOOL=False)
apps/api/app/agents/orchestrator.py (MODIFY: Delegate requests via factory.py to maintain thin facade)
apps/api/app/workers/arq_tasks.py (MODIFY: Disable memory writes, enforce persistent IDs, add idempotency)
apps/api/app/agents/common/
├── contracts.py       (NEW: V1/V2 Public result schema & adapter)
├── trace.py           (NEW: Unified Structured Execution Trace structure)
└── cache.py           (NEW: Cache key versioning logic using architecture_version)
apps/api/app/agents/v1/
├── state.py           (NEW/COPY: Original app/agents/agent_state.py logic)
├── workflow.py        (NEW/COPY: Original app/agents/agent_graph.py logic)
└── orchestrator.py    (NEW/COPY: Original app/agents/orchestrator.py logic)
apps/api/app/agents/v2/
├── state.py           (NEW: Clean V2State without legacy bloat)
├── workflow.py        (NEW: LangGraph topology V2.0 with Post-Repair Quality Gate)
├── budgets.py         (NEW: Budget constants, limits, and timeout rules)
├── research_agent.py  (NEW: Single planner and dynamic tool decider)
├── tool_executor.py   (NEW: Safe parallel task executor with concurrent DB sessions)
├── evidence_builder.py(NEW: Ledger sync, deduplication and provenance hashing)
├── evaluator.py       (NEW: Claim verification with span-based check)
├── repair.py          (NEW: Targeted repair rewrite & targeted retrieval helper)
└── deep_research.py   (NEW: Phase 2.1 Deep Research pipeline)
apps/api/app/agents/complexity_classifier.py (MODIFY: Router output changed to fast/adaptive/deep)
apps/api/app/agents/factory.py (NEW: Agent factory loading V1 or V2 orchestrators)
```

---

## 6. Ngân Sách Thực Thi & Cấu Hợp Động (v2/budgets.py)

```python
MAX_RESEARCH_ROUNDS = 2
MAX_TOTAL_TOOL_CALLS = 4
MAX_REPAIR_ATTEMPTS = 1

# Ngưỡng kích thước State chống phình
MAX_EVIDENCE_ITEMS = 12
MAX_EVIDENCE_TOKENS = 8000
MAX_TRACE_EVENTS = 50

# Ngưỡng chất lượng vận hành tại Final Gate
MIN_CITATION_COVERAGE = 0.90
MIN_WEIGHTED_SUPPORT = 0.85

TOOL_TIMEOUT_SECONDS = {
    "hybrid_search": 4.0,
    "timeline_search": 3.0,
    "read_source": 3.0,
    "entity_graph": 4.0,
    "web_search": 6.0,
}
```

### Quy Tắc Chốt Cổng Xuất Bản (Final Gate Logic)
Quyết định xuất bản câu trả lời (`publish`) được quyết định một cách deterministic dựa trên cấu thức sau:
```python
publish = (
    verification_result["citation_validity"]
    and verification_result["provenance_validity"]
    and verification_result["citation_coverage"] >= MIN_CITATION_COVERAGE
    and verification_result["weighted_claim_support"] >= MIN_WEIGHTED_SUPPORT
    and verification_result["unsupported_critical_count"] == 0
    and verification_result["contradiction_count"] == 0
)
```

### Quy Tắc Rẽ Nhánh (Dynamic Routing & Sufficiency Guards)
- **Nếu hành động được đề xuất là `abstain`**: Chuyển hướng sang node Abstention.
- **Nếu hết ngân sách thực thi (`budget_exhausted` = True)**:
  - Nếu `evidence_ledger` **có dữ liệu**: Chuyển hướng sang node Composer (`compose`).
  - If `evidence_ledger` **trống**: Chuyển hướng sang node Abstention (`abstain`).
- **Quy tắc "Evidence Sufficient" (Sufficiency Guard)**:
  - Cho phép dừng (`compose`) nếu:
    - Có ít nhất một bằng chứng (evidence item) phù hợp trong ledger.
    - `information_gaps` trống (câu hỏi con `research_questions` đã được đối chiếu đầy đủ bởi `covered_questions`).
    - Không tồn tại xung đột dữ liệu/sử liệu chưa được phân giải trong ledger.

---

## 7. Lộ Trình Triển Khai (Ordered Implementation Tasks)

### 7.1 Phase 2.0: Core Adaptive Refactor
- **Task 0: Thiết lập Baseline & API Snapshots**:
  - Chạy bộ kiểm thử hiện tại. Ghi nhận latency và chất lượng baseline. Lưu snapshot API/SSE đầu ra của V1.
- **Task 1: Tạo cấu trúc thư mục mới & Compatibility Shim**:
  - Sao chép logic V1 vào `agents/v1/`. **Giữ nguyên các file gốc làm compatibility shim** chuyển tiếp import để tránh làm vỡ các module khác trước khi factory hoạt động ổn định. Default `AGENT_ARCH_V2` to `False`.
- **Task 2: Định nghĩa State V2 & Cache versioning**:
  - Viết `v2/state.py` và `common/contracts.py`. Tích hợp `architecture_version` vào Redis cache key.
- **Task 3: Phát triển luồng Tool Executor & Evidence Builder**:
  - Xây dựng `v2/tool_executor.py` (với Semaphore và session DB cô lập).
  - Xây dựng `v2/evidence_builder.py` để tạo ledger và hash nguồn độc lập.
- **Task 4: Phát triển Research Agent & Answer Composer**:
  - Thiết kế prompt Research Agent trả về `next_action`.
- **Task 5: Triển khai Evaluator & Targeted Repair (Re-verification)**:
  - Tách claim và xác thực chéo. Targeted Repair viết lại phân đoạn cục bộ kết hợp gọi lại Evaluator để tái xác thực.
- **Task 6: Lắp ráp LangGraph & Kết nối Persistent Checkpointer**:
  - Cấu hình PostgreSQL checkpointer với namespace `"historiai:v2"`.
- **Task 7: Tích hợp và Đánh giá (Evaluation)**:
  - Chạy tập test so so sánh với Baseline V1 để đo đạc chất lượng.

### 7.2 Phase 2.1: Deep Research Experimental
- **Task 8**: Chỉ kích hoạt khi Phase 2.0 vượt qua mọi Acceptance Gate. Triển khai phân rã câu hỏi, Merge ledger quy mô lớn và tổng hợp báo cáo nâng cao đằng sau cờ cấu hình `ENABLE_DEEP_RESEARCH`.

---

## 8. Kịch Bản Kiểm Thử & Chấp Nhận (Tests & Acceptance Gates)

### 8.1 Objective Metric Gates
- **Invalid tool call rate**: `0%`
- **Infinite loop rate**: `0%`
- **Unsupported critical claims**: `0%` published
- **Citation validity (Precision)**: $\ge 98\%$
- **Citation coverage (Recall)**: $\ge 90\%$
- **Targeted repair success rate**: $\ge 75\%$
- **Unnecessary tool calls rate**: $\le 10\%$
- **API/SSE contract regression count**: `0`

### 8.2 Tách biệt Đo lường Latency & Load Test
- **Quality Evaluation**: Đánh giá độ chính xác trên tập mẫu **150-200 câu truy vấn** thực tế chạy tuần tự trên V1 và V2 dưới điều kiện cấu hình tương đương; không chạy song song đồng thời để tránh tranh chấp tài nguyên làm sai lệch kết quả.
- **Latency Benchmark**: Đo lường riêng biệt các trường hợp warm/cold cache, chạy ở các mức concurrency cố định $1, 5, 10$ kết nối. Mục tiêu: Latency p95 của V2 không được chậm hơn V1 và số LLM call trung bình giảm tối thiểu 25%.
- **Load Test**: Đo lường throughput và error rate khi tăng dần lượng concurrency lên tải cao.
- **Kiểm định Thống kê**: Sử dụng kiểm định **McNemar's test** cho output nhị phân (Pass/Fail), yêu cầu báo cáo kèm theo:
  - Effect size & Confidence interval.
  - Số cặp thực tế V2 thắng/thua so với V1.
  - Đảm bảo không có hiện tượng regression ở citation và latency.

---

## 9. Quản Trị Rủi Ro & Chiến Lược Rollback (Risks & Rollback)

### 9.1 Rủi ro & Giải pháp
- **Xung đột Checkpoint cũ**: Checkpoint của V1 lưu trong DB không tương thích với schema V2.
  - *Giải pháp*: Tách biệt namespace của checkpointer trong PostgreSQL (`historiai:v2` và `historiai:v1`).
- **Nghẽn kết nối Database**: Tool Executor gọi song song nhiều tác vụ DB dẫn đến cạn kiệt connection pool.
  - *Giải pháp*: Mỗi DB task trong Tool Executor bắt buộc dùng một `AsyncSession` độc lập thông qua context manager `get_db_context()`.

### 9.2 Quy trình Rollback
Nếu phát hiện lỗi nghiêm trọng trên môi trường production:
1. Sửa đổi cấu hình môi trường hoặc file `.env`:
   ```env
   AGENT_ARCH_V2=false
   ```
2. Thực hiện reload hoặc restart tiến trình backend.
3. **Kết quả**: Factory sẽ chuyển hướng import và xử lý toàn bộ yêu cầu sang thư mục `app/agents/v1/`. Việc rollback hoàn tất sau khi backend reload, model warm-up và các health checks đạt yêu cầu (thời gian thực tế được đo đạc bằng rollback drill). Nếu người dùng yêu cầu Deep Mode khi flag tắt, hệ thống tự động thực thi Adaptive Research và trả về kết quả kèm theo metadata fallback rõ ràng:
   ```json
   {
     "requested_mode": "deep",
     "executed_mode": "adaptive",
     "fallback_reason": "deep_research_disabled"
   }
   ```
