# Tối Ưu Hóa & Tinh Gọn Luồng Agentic AI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Loại bỏ các nút đồ thị dư thừa, hợp nhất phân tích nhân quả vào bước tổng hợp và chuyển đổi Critic Node thành Heuristics tĩnh tự động nhằm giảm thiểu 2-3 LLM calls dư thừa mà vẫn bảo toàn độ chính xác lịch sử của HistoriAI.

**Architecture:** 
1. Loại bỏ `world_model_node` khỏi `agent_graph.py` và cấu hình cạnh của LangGraph.
2. Tích hợp trực tiếp logic phân tích nhân quả lịch sử (Causal World Model) vào prompt sinh đáp án của `reasoning_node` cho các trường hợp câu hỏi kiểu `causal` hoặc `multihop`.
3. Tái cơ cấu hàm `critic_node` trong `agent_graph.py` để hoạt động hoàn toàn bằng Heuristics tĩnh dựa trên kết quả của Verifier, loại bỏ phần LLM Academic Reviewer.

**Tech Stack:** Python, LangGraph, LLM Client (Gemini/Ollama)

## Global Constraints

- Biên đổi chỉ áp dụng trên file `apps/api/app/agents/agent_graph.py` hoặc các liên kết trực tiếp trong `apps/api/app/agents/orchestrator.py`.
- Bảo toàn nguyên vẹn kiểu dữ liệu của `AgentState` để không phá vỡ tính tương thích ngược với API ngoài.
- Dẫn nguồn trích dẫn dạng `[n]` phải được bảo toàn qua các bước verifier.

---

### Task 1: Loại bỏ World Model Node và Cấu hình cạnh sinh của LangGraph

**Files:**
- Modify: `apps/api/app/agents/agent_graph.py`

**Interfaces:**
- Consumes: `AgentState`
- Produces: `route_supervisor` và `workflow` được định nghĩa lại không còn chứa `world_model_node`.

- [ ] **Step 1: Định vị và loại bỏ hàm `world_model_node`**
  Đọc file `apps/api/app/agents/agent_graph.py` và tiến hành xóa hàm `async def world_model_node(state: AgentState) -> dict[str, Any]` (khoảng dòng 1271-1332).

- [ ] **Step 2: Cập nhật hàm điều phối `route_supervisor`**
  Sửa logic hàm `route_supervisor` ở cuối file `apps/api/app/agents/agent_graph.py` để không trả về `"world_model_node"` nữa mà chuyển tiếp thẳng tới `"reasoning_node"`:
  ```python
  # Thay đổi từ:
  # if mode == "agentic" and not state.get("world_model_analysis"):
  #     return "world_model_node"
  # return "reasoning_node"

  # Thành:
  return "reasoning_node"
  ```

- [ ] **Step 3: Xóa node và cạnh của `world_model_node` trong định nghĩa `workflow`**
  Tại phần xây dựng `StateGraph` ở cuối file `apps/api/app/agents/agent_graph.py`:
  * Xóa dòng đăng ký node: `workflow.add_node("world_model_node", world_model_node)`
  * Xóa dòng cấu hình cạnh: `workflow.add_edge("world_model_node", "reasoning_node")`
  * Cập nhật từ điển mapping cạnh có điều kiện của `"supervisor_node"` để xóa `"world_model_node": "world_model_node"`.

- [ ] **Step 4: Chạy kiểm tra cú pháp**
  Chạy lệnh để đảm bảo file python không bị lỗi compile:
  Run: `python -m py_compile apps/api/app/agents/agent_graph.py`
  Expected: Không trả về lỗi cú pháp, biên dịch thành công.

---

### Task 2: Nâng cấp Reasoning Node để Tích Hợp Causal Reasoning (1 LLM Call)

**Files:**
- Modify: `apps/api/app/agents/agent_graph.py`

**Interfaces:**
- Consumes: Bằng chứng lịch sử trong `state["evidence"]` và loại câu hỏi `planner_result["query_type"]`.
- Produces: `draft_answer` được sinh ra tự động chứa cấu trúc nguyên nhân/kết quả.

- [ ] **Step 1: Cập nhật câu lệnh rẽ nhánh prompt nhân quả trong `reasoning_node`**
  Tại hàm `reasoning_node`, tiến hành bổ sung/cập nhật nhánh kiểm tra `question_type` khớp với `causal` hoặc `multihop`:
  ```python
  elif question_type in {"causal", "multihop"}:
      template_instruction = (
          "HƯỚNG DẪN TRÌNH BÀY (Phân tích nhân quả/Đa bước):\n"
          "- Ở đầu câu trả lời, bắt đầu bằng một blockquote tóm tắt ngắn gọn: `> **Tóm tắt:** [Tóm tắt ngắn gọn 1-2 câu về bối cảnh lớn và hệ quả cốt lõi].`\n"
          "- Bắt buộc sử dụng các tiêu đề lớn sau để cấu trúc câu trả lời:\n"
          "  ## Bối cảnh & Nguyên nhân sâu xa\n"
          "  ## Sự kiện ngòi nổ & Điểm kích hoạt\n"
          "  ## Diễn biến & Bước ngoặt trọng đại\n"
          "  ## Kết quả trực tiếp & Ý nghĩa lâu dài\n"
          "- Trình bày chi tiết mạch lạc, phân tích logic giữa các sự kiện và nhân vật lịch sử dựa trên bằng chứng thu thập được.\n"
          "- Kết thúc bằng phần takeaways: `### Điểm cần ghi nhớ` chứa 2-3 gạch đầu dòng tóm tắt thông điệp quan trọng nhất."
      )
  ```

- [ ] **Step 2: Loại bỏ tham chiếu vĩ mô `world_model_context` dư thừa**
  Trong hàm `reasoning_node`, tìm đoạn code định nghĩa `world_model_context` (dòng ~1489-1491):
  ```python
  # Xóa bỏ đoạn:
  # world_model_context = ""
  # if state.get("world_model_analysis"):
  #     world_model_context = f"\nBẢN ĐỒ NHÂN QUẢ LỊCH SỬ (WORLD CAUSAL MODEL):\n{state['world_model_analysis']}\n\n"
  # và thay bằng biến rỗng hoặc trực tiếp bỏ khỏi prompt để tránh truyền None.
  world_model_context = ""
  ```

- [ ] **Step 3: Đảm bảo kiểm tra lỗi cú pháp và chạy thử**
  Run: `python -m py_compile apps/api/app/agents/agent_graph.py`
  Expected: Biến dịch thành công.

---

### Task 3: Chuyển đổi Critic Node thành Heuristics Gate (0 LLM Call)

**Files:**
- Modify: `apps/api/app/agents/agent_graph.py`

**Interfaces:**
- Consumes: Trạng thái `verification_result`, `unsupported_claims`, `claim_support_rate`, `evidence`.
- Produces: Quyết định `critic_result["pass"]` thuộc kiểu boolean qua quality gate mà không tốn Token/LLM call.

- [ ] **Step 1: Loại bỏ đoạn code gọi LLM thẩm định ở cuối `critic_node`**
  Trong hàm `critic_node`, tiến hành xóa bỏ toàn bộ khối lệnh gọi LLM từ khoảng dòng 1944 đến 2025. Đoạn này bao gồm định nghĩa `prompt`, `llm.generate`, `parse_llm_json` và rẽ nhánh `if not approved`.

- [ ] **Step 2: Đơn giản hóa cấu trúc trả về dựa trên Heuristics tĩnh**
  Bảo đảm hàm phát hiện trạng thái tĩnh `critic_pass` ở dòng ~1780 hoạt động ổn định và thay bằng trả về kết quả ngay lập tức:
  ```python
  if verification_result:
      quality_score = _quality_score(
          claim_support_rate=claim_support_rate,
          has_evidence=bool(evidence),
          unsupported_count=len(unsupported_claims),
      )
      
      # Thiết lập quyết định tĩnh cực kỳ nhanh chóng và chính xác
      critic_result = {
          "pass": critic_pass,
          "quality_score": quality_score if critic_pass else max(0.0, quality_score - 0.2),
          "decision": "pass" if critic_pass else "safe_fallback",
          "reason": (
              "Tất cả claim quan trọng đều được nguồn hỗ trợ và câu trả lời qua quality gate."
              if critic_pass else "; ".join(reason_parts) or "Không đạt quality gate tĩnh."
          ),
          "issues": issues if not critic_pass else [],
          "repair_plan": repair_plan if not critic_pass else [],
          "unsupported_claims": unsupported_claims,
          "next_action": "final_answer" if critic_pass else "safe_fallback",
          "claim_support_rate": claim_support_rate,
          "average_evidence_score": round(avg_score, 4),
      }
      
      trace.append(
          _trace_event(
              agent_name="Critic Agent (Heuristic)",
              node_name="critic_node",
              action=f"Quality gate hoàn tất (Heuristics): pass={critic_pass}. Reason: {critic_result['reason']}",
              status="success" if critic_pass else "warning",
              decision=critic_result["decision"],
              decision_reason=critic_result["reason"],
              selected_tool="final_answer_gate",
              input_summary=f"support_rate={claim_support_rate:.2f}; unsupported={len(unsupported_claims)}",
              output_summary=f"pass={critic_pass}; next_action={critic_result['next_action']}",
              output=critic_result,
          )
      )
      
      return {
          "critic_result": critic_result,
          "replanning_required": False, # Bẻ gãy vòng lặp vô hạn (không replan nữa)
          "critic_feedback": None if critic_pass else critic_result["reason"],
          "agent_trace": trace,
      }
  ```

- [ ] **Step 3: Cập nhật hàm `route_critic` để tương thích**
  Đảm bảo hàm `route_critic` điều phối chính xác về `final_answer_node` khi heuristics quyết định không lặp lại:
  ```python
  def route_critic(state: AgentState) -> str:
      """Always route to final_answer_node since loop is broken for safety."""
      return "final_answer_node"
  ```

- [ ] **Step 4: Chạy kiểm tra lỗi cú pháp và chạy thử**
  Run: `python -m py_compile apps/api/app/agents/agent_graph.py`
  Expected: Biên dịch thành công.
