# Thiết Kế Chi Tiết: Tối Ưu Hóa & Tinh Gọn Luồng Agentic AI (HistoriAI)

* **Ngày tài liệu:** 2026-07-09
* **Tác giả:** Antigravity Agent
* **Trạng thái:** Bản phác thảo Thiết kế kỹ thuật

---

## 1. Bối cảnh & Mục tiêu

Hệ thống Agentic RAG hiện tại của HistoriAI (`agent_graph.py`) áp dụng mô hình đồ thị có tính chu kỳ (cyclical graph) điều phối bởi LangGraph. Dù mô hình này cung cấp khả năng tự kiểm chứng (Self-Reflection) và rẽ nhánh tốt, nó hiện đang gặp một số vấn đề về hiệu suất, độ trễ (latency) và chi phí tài nguyên do thiết kế bị phân tán, chồng chéo chức năng:
* **Chi phí LLM cố định cao:** Node `world_model_node` hoạt động độc lập ngốn thêm 1 cuộc gọi LLM riêng biệt để trích xuất cấu trúc phân tích nhân quả.
* **Double Rewrite Loop (Trùng lặp & Dễ gây Timeout):** Cả `CitationVerifier` (NLI-based) và `critic_node` (Academic LLM) đều có thể kích hoạt các cuộc gọi LLM sửa đổi độc lập hoặc lặp lại. Nếu Critic bác bỏ, hệ thống lại quay về lặp lại từ đầu.
* **Trùng lặp nhiệm vụ:** `critic_node` gọi LLM để rà soát lại các mâu thuẫn thời gian và hallucination vốn đã được Verifier giải quyết triệt để thông qua Entity & Numeric Matching.

**Mục tiêu thiết kế mới:** 
* Tinh giản số cuộc gọi LLM xuống mức tối thiểu (giảm 2-3 calls đối với các câu hỏi phức tạp).
* Giữ nguyên độ chính xác, tỷ lệ khớp bằng chứng và khả năng kiểm chứng trích dẫn nguồn.
* Đơn giản hoá cấu trúc đồ thị, đảm bảo không có vòng lặp vô hạn ở môi trường Production.

---

## 2. Kiến trúc Luồng Đề xuất (Tối Ưu & Tinh Gọn)

### 2.1 Sơ đồ chuyển đổi nút (Node Transition Graph)

```
[Khởi động] → gateway_node/orchestrator
                 ↓ (Phân loại bằng Heuristics)
[planner_node] (nếu cần lập kế hoạch - luồng agentic)
                 ↓
[supervisor_node] ⇄ [retrieval_node / graph_node / timeline_node] (Truy xuất song song)
                 ↓ (Sau khi thu thập đủ dữ liệu)
[evidence_builder_node] (Chuẩn hóa)
                 ↓
[reasoning_node] (Tích hợp phân tích nhân quả & Sinh đáp án)
                 ↓
[claim_extractor_node] 
                 ↓
[citation_verifier_node] (Nếu Verifier phát hiện lỗi, chạy LLM Rewrite đúng 1 lần duy nhất)
                 ↓
[critic_node (Heuristic - 0 Token LLM)] 
        ├── Đúng tiêu chí ──→ [final_answer_node] → [memory_consolidation_node] → [END]
        └── Sai tiêu chí ───→ [final_answer_node] (Xuất bản bản rút gọn/báo lỗi hoặc Safe Fallback) → [END]
```

### 2.2 Các thay đổi kiến trúc chính

#### A. Loại bỏ `world_model_node`
* **Lý do:** Tách rời phân tích bối cảnh chỉ làm tăng thêm 1 cuộc gọi LLM cố định.
* **Cách thực hiện:** Xóa node này khỏi đồ thị. Tích hợp prompt hướng dẫn phân tích Causality (Nguyên nhân sâu xa/trực tiếp/bước ngoặt/hệ quả) trực tiếp vào `reasoning_node` khi phân loại câu hỏi là `causal` hoặc `multihop`.

#### B. Chuyển đổi `critic_node` thành Heuristics Node (0 Token LLM)
* **Lý do:** `critic_node` cũ dùng LLM để rà lại những gì verifier đã tính toán.
* **Cách thực hiện:** Thay thế LLM call bằng kiểm duyệt tĩnh (static checks) dựa trên chỉ số trả về từ `verification_result`:
  ```python
  critic_pass = (
      claim_support_rate >= 0.85 
      and len(unsupported_claims) == 0
      and temporal_consistency_ok
  )
  ```
  Nếu pass, chuyển tới sinh câu trả lời cuối. Nếu không, chuyển thẳng tới `final_answer_node` để phát hành phiên bản tin cậy nhất của verifier hoặc thông tin cảnh báo (Safe Fallback) thay vì cho phép quay lặp lại vô hạn về supervisor.

#### C. Bẻ gãy vòng lặp tự sửa đổi vô hạn (Breaking loops)
* Node `query_rewrite_node` và cạnh chuyển tiếp quay trở lại `supervisor` từ `critic` sẽ bị loại bỏ hoặc vô hiệu hóa trong luồng xử lý chuẩn để phòng ngừa trễ và timeout.
* Verifier chỉ sửa lỗi đúng 1 lần. Nếu đáp án sau sửa lỗi có chất lượng tốt (`claim_support_rate >= 0.75`), nó được xuất bản ở chế độ "một phần kiểm chứng" kèm theo cảnh báo đầy đủ trong `final_answer_node`, giúp giao diện hiển thị vết rõ ràng.

---

## 3. Kế hoạch Triển khai (Implementation Steps)

1. **Bước 1 (Cơ cấu lại đồ thị):** Sửa đổi định nghĩa các node và cạnh trong `agent_graph.py`. Xóa nút `world_model_node` và điều hướng trực tiếp từ `reasoning_node` sang `claim_extractor_node`.
2. **Bước 2 (Chuyển đổi Critic):** Sửa đổi logic của hàm `critic_node` trong `agent_graph.py` để hoạt động hoàn toàn bằng Heuristics dựa trên trạng thái `verification_result`, loại bỏ hoàn toàn LLM call.
3. **Bước 3 (Nâng cấp Reasoning Node):** Tích hợp kỹ năng phân tích nhân quả lịch sử (World Causal Model) vào prompt sinh đáp án của `reasoning_node` cho các câu hỏi causality.
4. **Bước 4 (Cập nhật Verifier & Gateway):** Đảm bảo Verifier và Gateway không rẽ nhánh lặp lại nhiều lần nếu cấu hình chế độ sản xuất yêu cầu độ trễ thấp.
