# BÁO CÁO KIỂM ĐỊNH KIẾN TRÚC PHẦN MỀM AGENTIC AI
## Đề tài: "Xây dựng hệ thống Agentic AI hỗ trợ tra cứu lịch sử Việt Nam" (HistoriAI)
**Chuyên gia kiểm định độc lập:** Antigravity AI (Google DeepMind Advanced Agentic Coding Team)

---

### A. KẾT LUẬN CHUNG (BRIEF CONCLUSION)

> **Cập nhật runtime:** Báo cáo này là audit lịch sử của các module Agentic
> trong repo, không phải mô tả mặc định hiện tại. Chat hiện chạy ReAct bounded;
> Gateway/V2 là opt-in. NLI và graph không được coi là active default khi
> `ENABLE_NLI_VERIFICATION=false` và `ENABLE_GRAPH=false`; raw thought cũng
> không được phát ra API, chỉ còn safe progress trace.
>
> Các bảng điểm và mô tả NLI chi tiết bên dưới là bằng chứng kiến trúc/historical
> audit. Runtime hiện tại dùng embedding MiniLM 384-dim, citation verification
> nhẹ mặc định, và chỉ bật NLI trong workflow explicit/offline.

Dựa trên kết quả phân tích và kiểm định cấu trúc mã nguồn dự án **HistoriAI** tại thư mục `apps/api/app`, hệ thống được phân loại chính xác là:
> **Agentic AI for Knowledge Retrieval (Hệ thống Agentic AI hỗ trợ truy xuất và tổng hợp tri thức)**

Hệ thống vượt xa các giải pháp RAG chatbot thông thường nhờ vào cấu trúc đồ thị trạng thái tuần hoàn (cyclic state graph), khả năng lập kế hoạch động (dynamic planning), tự phản biện kiểm chứng nguồn tin (self-reflection & citation verification), và cơ chế tích lũy tri thức ngược (memory consolidation writeback).

---

### B. BẢNG ĐỐI CHIẾU MINH CHỨNG MÃ NGUỒN (CODEBASE EVIDENCE TABLE)

| Chỉ tiêu Agentic (Criteria) | Lớp/Hàm Minh Chứng (Class/Function) | Đường dẫn File Nguồn (Source File Path) | Mô tả Vai trò Kỹ thuật (Technical Role) |
| :--- | :--- | :--- | :--- |
| **1. Nhận thức Yêu cầu** (Query Understanding) | `DomainClassifier.classify`, `ComplexityClassifier.classify` | `agents/domain_classifier.py`<br>`agents/complexity_classifier.py` | Lọc ngoài phạm vi (out-of-scope) bằng regex nhanh và phân loại độ phức tạp câu hỏi để định tuyến tài nguyên xử lý tối ưu. |
| **2. Lập kế hoạch động** (Dynamic Planning) | `planner_node`, `supervisor_node` | `agents/agent_graph.py` | Phân rã câu hỏi phức tạp thành danh sách câu hỏi phụ (subquestions), gán nhãn loại truy vấn (`comparison`, `timeline`, `causal`,...) để lựa chọn công cụ tương thích. |
| **3. Lập trình Công cụ** (Tool Use) | `retrieval_node`, `timeline_node`, `graph_node` | `agents/agent_graph.py` | Kích hoạt các engine chuyên biệt: truy xuất hybrid vector, lọc mốc thời gian lịch sử, hoặc truy vấn tri thức đồ thị. |
| **4. Định tuyến Trạng thái** (Routing) | `route_complexity`, `route_critic` | `agents/agent_graph.py` | Hàm điều hướng động dựa trên trạng thái `AgentState` để quyết định bước đi tiếp theo hoặc kích hoạt vòng lặp tối ưu hóa. |
| **5. RAG Nâng cao** (Advanced RAG) | `GraphRAGService.local_search`, `hybrid_search` | `services/graph/graphrag.py` | Tích hợp ngữ cảnh thực thể và phân cụm cộng đồng (Louvain), tăng cường trọng số xếp hạng tài liệu bằng điểm số **PageRank**. |
| **6. Suy luận Đa bước** (Multi-hop Reasoning) | `GraphReasoner.find_path`, `get_neighbors` | `services/graph/graph_reasoner.py` | Sử dụng thư viện **NetworkX** để tìm kiếm mối liên hệ nhân quả gián tiếp giữa các thực thể lịch sử (lên đến 4 bước chuyển tiếp). |
| **7. Trích xuất Tuyên bố** (Claim Extraction) | `ClaimExtractor.extract_claims` | `services/citation/claim_extractor.py` | Phân rã các câu trả lời phức tạp bằng tiếng Việt thành các mệnh đề đơn nguyên (atomic claims) để đối chiếu thông tin. |
| **8. Kiểm chứng Nguồn tin** (Grounding Verification) | `CitationVerifier.verify`, `NLIModel` | `services/citation/verifier.py`<br>`services/citation/nli_model.py` | Áp dụng mô hình ngôn ngữ suy luận tự nhiên `mDeBERTa-v3` để tính điểm tương quan ngữ nghĩa định lượng giữa câu trả lời và tài liệu gốc. |
| **9. Tự sửa lỗi** (Reflection & Self-correction) | `critic_node`, `_rewrite_answer` | `agents/agent_graph.py`<br>`services/citation/verifier.py` | Đánh giá lại độ tin cậy của câu trả lời. Nếu không đạt ngưỡng, hệ thống tự động loại bỏ thông tin nhiễu hoặc yêu cầu LLM tái viết lại câu trả lời. |
| **10. Trạng thái Bộ nhớ** (Memory State) | `MemorySaver` checkpointer | `agents/agent_graph.py` | Lưu trữ liên tục lịch sử hội thoại và trạng thái trung gian, cho phép hệ thống khôi phục tác vụ khi xảy ra lỗi. |
| **11. Tích lũy Tri thức** (Consolidation) | `memory_consolidation_node` | `agents/agent_graph.py` | Phát hiện thực thể hoặc quan hệ mới từ hội thoại, ghi nhận nháp vào bảng `knowledge_drafts` để làm giàu hệ thống. |
| **12. Cơ chế Dự phòng** (Fallback / Recovery) | `final_answer_node`, NetworkX fallback | `agents/agent_graph.py`<br>`services/graph/graphrag.py` | Trả về thông báo từ chối an toàn khi phát hiện lỗi hệ thống, chuyển đổi thông minh sang NetworkX khi Neo4j mất kết nối. |

---

### C. ĐÁNH GIÁ VÀ CHO ĐIỂM CHI TIẾT (EVALUATION SCORES)

#### 1. Nhóm Nhận thức & Hoạch định (Cognition & Planning) — Điểm: 4.5 / 5.0
* **Giải thuật & Kỹ thuật:** Hệ thống áp dụng bộ phân loại hai lớp độc đáo: Quyết định dựa trên luật tĩnh (zero-token keyword/regex match) trong `complexity_classifier.py` giúp phân biệt nhanh giữa câu hỏi đơn giản (Fast Path) và câu hỏi phức tạp cần dùng Agent (Agentic Path). Khi chuyển vào Graph, `planner_node` thực hiện phân rã câu hỏi (`Task Decomposition`) thành các câu hỏi phụ độc lập.
* **Minh chứng mã nguồn:** Lớp `ComplexityClassifier` chứa các bộ từ khóa định dạng sẵn cho `TIMELINE_KEYWORDS`, `COMPARSION_KEYWORDS` giúp tránh gọi LLM lãng phí. `planner_node` sinh ra danh sách `subquestions` và cập nhật trực tiếp vào trạng thái `AgentState`.
* **Hạn chế:** Bộ lập kế hoạch (Planner) vẫn phụ thuộc vào cấu trúc Prompt cố định, chưa có khả năng tự động học hỏi hoặc tối ưu hóa kế hoạch qua mỗi lượt tương tác thực tế (Dynamic Re-planning chỉ kích hoạt khi `critic_node` yêu cầu viết lại).

#### 2. Nhóm Công cụ & Truy xuất (Tools & Retrieval) — Điểm: 4.8 / 5.0
* **Giải thuật & Kỹ thuật:** Đây là điểm sáng lớn của hệ thống. Thay vì chỉ truy xuất vector đơn thuần, hệ thống tích hợp **GraphRAG** kết hợp Neo4j và NetworkX. Thuật toán phân cụm cộng đồng **Louvain** (`networkx.algorithms.community.louvain_communities`) được triển khai làm phương án dự phòng khi Neo4j ngoại tuyến, giúp phát hiện cụm thực thể liên quan. Hơn nữa, tài liệu được xếp hạng lại (`Rerank`) bằng việc kết hợp điểm số tương đồng ngữ nghĩa và độ quan trọng của nút thông qua thuật toán **PageRank** (`nx.pagerank`).
* **Công thức toán học áp dụng:** Điểm số tổng hợp của tài liệu được tính bằng công thức:
  $$\text{Score}_{\text{Combined}} = \text{Score}_{\text{VectorSimilarity}} + \text{Score}_{\text{Reranker}} + \text{Score}_{\text{GraphRelevance}}$$
  Trong đó, $\text{Score}_{\text{GraphRelevance}}$ phụ thuộc trực tiếp vào PageRank của các thực thể xuất hiện trong văn bản:
  $$\text{Score}_{\text{GraphRelevance}} = \sum_{e \in \text{Entities}} \left( 0.1 + \min(10 \times \text{PageRank}(e), 0.2) \right)$$
* **Minh chứng mã nguồn:** File `services/graph/graphrag.py` chứa phương thức `_score_by_graph_relevance` thể hiện rõ logic cộng điểm tăng cường này.

#### 3. Nhóm Suy luận & Kiểm chứng (Reasoning & Grounding Verification) — Điểm: 4.7 / 5.0
* **Giải thuật & Kỹ thuật:** Hệ thống không tin tưởng tuyệt đối vào kết quả sinh của LLM. Lớp `CitationVerifier` tách câu trả lời thành các khẳng định đơn lẻ, sau đó sử dụng mô hình suy luận tự nhiên chuyên biệt (**NLI - Natural Language Inference**), cụ thể là `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` để kiểm tra mức độ kéo theo ngữ nghĩa (Entailment) giữa khẳng định và tài liệu gốc.
* **Công thức toán học áp dụng:** Chỉ số tin cậy (Grounding Score) cho mỗi mệnh đề:
  $$\text{Score}_{\text{Grounding}} = 0.15 \times S_{\text{entity}} + 0.15 \times S_{\text{numeric}} + 0.10 \times S_{\text{temporal}} + 0.60 \times S_{\text{NLI}}$$
  Trong đó:
  * $S_{\text{entity}}$: Tỷ lệ trùng khớp thực thể (Jaccard).
  * $S_{\text{numeric}}$: Tỷ lệ trùng khớp chữ số.
  * $S_{\text{temporal}}$: Sự tương đồng về mốc thời gian năm lịch sử.
  * $S_{\text{NLI}}$: Xác suất Entailment đầu ra của mô hình mDeBERTa.
* **Minh chứng mã nguồn:** File `services/citation/verifier.py` (dòng 227-380).

#### 4. Nhóm Tự phản biện & Sửa lỗi (Reflection & Self-correction) — Điểm: 4.2 / 5.0
* **Giải thuật & Kỹ thuật:** Nếu điểm kiểm chứng của bất kỳ khẳng định nào thấp hơn ngưỡng thiết lập (ví dụ `< 0.70` là `UNSUPPORTED`), hệ thống kích hoạt hai lớp sửa lỗi:
  1. **Sửa lỗi cục bộ (Local Repair):** Hàm `_rewrite_answer` trong `verifier.py` gọi LLM viết lại câu trả lời, loại bỏ các chi tiết không được chứng minh dựa trên các tài liệu tham khảo chính xác.
  2. **Vòng lặp đồ thị phản biện (Global Loop):** Nếu tổng quan chất lượng câu trả lời không đạt yêu cầu, `critic_node` trong `agent_graph.py` sẽ điều hướng quay lại `query_rewrite_node` để lập kế hoạch lại hoặc thu thập thêm tài nguyên tìm kiếm (hỗ trợ tối đa 2 lần thử).
* **Minh chứng mã nguồn:** Định nghĩa cạnh điều hướng trong đồ thị:
  `workflow.add_conditional_edges("critic_node", route_critic, {"rewrite": "query_rewrite_node", "finalize": "final_answer_node"})`

#### 5. Nhóm Quản lý Trạng thái & Ghi nhận (State & Memory Consolidation) — Điểm: 4.0 / 5.0
* **Giải thuật & Kỹ thuật:** Đồ thị sử dụng `MemorySaver` của LangGraph để làm checkpointer lưu trữ biến trạng thái liên tục. Điểm độc đáo là `memory_consolidation_node` đóng vai trò là một cơ chế học tập tích lũy. Khi phát hiện các mối quan hệ thực thể lịch sử mới nảy sinh từ tương tác hoặc các thông tin mâu thuẫn, nó sẽ trích xuất và lưu trữ tạm thời dưới dạng bản nháp (`knowledge_drafts`) vào cơ sở dữ liệu PostgreSQL.
* **Minh chứng mã nguồn:** Node `memory_consolidation_node` trong `agents/agent_graph.py` chứa logic tương tác với database thông qua các model SQLAlchemy để ghi chèn các bản ghi tri thức mới đề xuất.
* **Hạn chế:** Các bản nháp này chưa thể tự động cập nhật trực tiếp vào đồ thị tri thức đồ sộ (Neo4j/NetworkX) mà bắt buộc phải có sự kiểm duyệt của quản trị viên (Human-in-the-loop) để tránh ngộ độc dữ liệu (data poisoning).

---

### D. PHÂN LOẠI CẤP ĐỘ HỆ THỐNG (SYSTEM CLASSIFICATION)

Dựa trên thang đo 6 cấp độ năng lực của Agent (từ Chatbot đơn giản đến Hệ thống Tự trị Hoàn toàn), kiến trúc phần mềm của dự án **HistoriAI** được phân loại như sau:

$$\bbox[#e3f2fd, 10px, 2px, border: 1px solid #1e88e5]{\textbf{Level 4: Autonomous Retrieval Agent (Tác tử truy xuất tự trị)}}$$

* **Lý giải phân loại:**
  * **Vượt trội hơn Level 2 (Simple RAG) & Level 3 (Routing Agent):** Nhờ cơ chế lập kế hoạch động (`planner_node`), kiểm chứng chéo bằng mô hình học máy NLI cục bộ (`verifier.py`), tự sửa lỗi phản biện (`critic_node` loop) và cập nhật tri thức mới (`memory_consolidation_node`).
  * **Chưa đạt đến Level 5 (Fully Autonomous Agent):** Do hành động của hệ thống vẫn giới hạn trong phạm vi tra cứu thông tin (Read-only retrieval tools). Hệ thống chưa được cấp quyền tự động thay đổi trực tiếp cơ sở dữ liệu tri thức Neo4j mà không có kiểm duyệt của con người, đồng thời chưa thể tự tạo ra công cụ mới (tool creation) hoặc tương tác trực tiếp với các API bên ngoài để cập nhật dữ liệu thời gian thực mà không qua cấu trúc đồ thị định sẵn.

---

### E. CÁC LẬP LUẬN BẢO VỆ TÊN GỌI "AGENTIC AI" (DEFENSE ARGUMENTS)

Khi trình bày trước hội đồng khoa học, các luận điểm sau đây khẳng định tính chất **Agentic AI** của hệ thống thay vì RAG thông thường:

1. **Khả năng tự trị trong hoạch định mục tiêu (Autonomous Planning & Decomposition):** Hệ thống không đi thẳng từ truy vấn đến tìm kiếm. Nó chủ động nhận diện độ phức tạp của câu hỏi, tự phân rã câu hỏi lớn thành chuỗi các bước logic trung gian thông qua `planner_node`, tự động chọn công cụ truy xuất tối ưu (Vector, Graph, Timeline, Causal Map) tương ứng với từng loại bài toán lịch sử.
2. **Cấu trúc điều khiển tuần hoàn có phản biện (Cyclic Control Loop with Reflection):** RAG truyền thống là một đường ống tuyến tính (Linear Pipeline). HistoriAI thiết lập đồ thị có hướng tuần hoàn (Cyclic Graph) thông qua LangGraph. Node `critic_node` kết hợp với `CitationVerifier` tạo nên một cơ chế **Self-Correction** (Tự sửa sai) độc lập, cho phép từ chối kết quả lỗi, viết lại câu hỏi và định tuyến lại quy trình xử lý.
3. **Sử dụng công cụ linh hoạt và giải quyết bài toán suy luận phức tạp (Multi-tool Use & Causal Reasoning):** Tác tử sở hữu một tập hợp công cụ chuyên biệt. Để giải quyết các câu hỏi nguyên nhân - kết quả (Causal Q&A), hệ thống sử dụng thuật toán tìm đường đi ngắn nhất (`shortest_path` của NetworkX) trên đồ thị quan hệ nhân quả để lập luận, kết hợp thông tin cấu trúc đồ thị với dữ liệu văn bản phi cấu trúc.
4. **Cơ chế tự tích lũy tri thức (Memory Consolidation):** Khả năng học hỏi tự chọn bằng cách tự động phân tích hội thoại để đề xuất bổ sung thực thể mới vào PostgreSQL (`knowledge_drafts`) là đặc trưng điển hình của các hệ thống Agentic tiên tiến, tạo tiền đề cho quá trình tự tiến hóa của tri thức hệ thống.

---

### F. HẠN CHẾ ĐỂ ĐẠT MỨC TỰ TRỊ HOÀN TOÀN (LIMITATIONS)

Để phát triển hệ thống tiệm cận cấp độ 5 (Fully Autonomous), cần khắc phục các điểm nghẽn kiến trúc sau:
1. **Thiếu cơ chế Tự động hóa Ghi Tri thức (Automatic Knowledge Writeback):** Giai đoạn cập nhật tri thức đồ thị hiện tại dừng lại ở bước tạo bản nháp. Việc đồng bộ thực thể mới vào Neo4j vẫn đòi hỏi tác vụ thủ công (manual script hoặc quản trị viên phê duyệt).
2. **Khả năng tự tạo công cụ (Tool Synthesis):** Tác tử chỉ có thể gọi các công cụ đã được lập trình sẵn trong đồ thị (`retrieval_node`, `timeline_node`, `graph_node`), chưa thể tự viết mã Python động hoặc sinh API mới để giải quyết các yêu cầu tra cứu chưa có công cụ hỗ trợ.
3. **Phụ thuộc vào mô hình NLI tĩnh:** Mô hình `mDeBERTa-v3` được sử dụng để kiểm chứng thông tin chạy cục bộ với các tham số ngưỡng cố định (`0.85` cho Supported, `0.70` cho Partially Supported). Việc thiếu cơ chế học tăng cường từ phản hồi người dùng (RLHF) khiến hệ thống chưa thể tự điều chỉnh các ngưỡng này theo thời gian.

---

### G. KẾT LUẬN TÓM TẮT DÀNH CHO BÁO CÁO HỘI THẢO (SEMINAR SUMMARY)

> **Tóm tắt kết luận kiểm định:**
> Hệ thống tra cứu lịch sử Việt Nam "HistoriAI" được xây dựng trên một kiến trúc Agentic AI hoàn chỉnh và chặt chẽ, thuộc phân nhóm **Tác tử truy xuất tự trị (Autonomous Retrieval Agent - Level 4)**. Trọng tâm của hệ thống là đồ thị trạng thái tuần hoàn được thiết lập bằng LangGraph, cho phép phối hợp nhịp nhàng giữa phân rã câu hỏi động, lập kế hoạch đa bước và định tuyến trạng thái thông minh. Điểm vượt trội mang tính học thuật cao của HistoriAI nằm ở tầng kiểm chứng nguồn tin (Citation Verification) định lượng thông qua sự kết hợp giữa mô hình suy luận tự nhiên (NLI) cục bộ và công thức toán học đo lường độ phủ thực thể, số liệu cũng như mốc thời gian. Khả năng tự phản biện, loại bỏ thông tin sai lệch qua vòng lặp sửa lỗi tự động, đi kèm việc tích lũy tri thức hội thoại vào cơ sở dữ liệu dự phòng PostgreSQL thể hiện tính tự trị rõ nét. Mặc dù vẫn tồn tại giới hạn trong việc cập nhật trực tiếp tri thức đồ thị và sự phụ thuộc vào các công cụ tĩnh, HistoriAI hoàn toàn đủ cơ sở lý thuyết và minh chứng thực tiễn để bảo vệ học thuật dưới danh nghĩa một hệ thống **Agentic AI** thế hệ mới.

---

### H. PHẢN HỒI NHANH CÂU HỎI PHẢN BIỆN (RAPID QA RESPONSES)

**Câu hỏi 1: Hệ thống này khác gì một chatbot RAG thông thường kết hợp câu lệnh điều hướng (System Prompt Routing)?**
* **Trả lời:** Chatbot RAG thông thường đi theo đường ống tuyến tính một chiều và định tuyến bằng Prompt tĩnh. HistoriAI là hệ thống đồ thị trạng thái tuần hoàn (LangGraph) có lưu trữ trạng thái phiên bản (`MemorySaver`). Hệ thống có khả năng tự phân rã câu hỏi thành các nhánh con độc lập, truy vấn song song qua nhiều công cụ chuyên biệt (Vector, Graph, Timeline), tính toán định lượng độ tin cậy của câu trả lời dựa trên kiểm chứng chéo bằng mô hình NLI học máy cục bộ (`mDeBERTa`), và tự động kích hoạt vòng lặp phản biện tái cấu trúc câu hỏi nếu dữ liệu truy xuất không đủ tin cậy.

**Câu hỏi 2: Tại sao lại chọn cấu trúc kết hợp Neo4j và NetworkX trong GraphRAG? Vai trò cụ thể của NetworkX ở đây là gì?**
* **Trả lời:** Đây là thiết kế kiến trúc tăng cường tính sẵn sàng cao và tối ưu hóa hiệu năng. **Neo4j** được sử dụng làm cơ sở dữ liệu đồ thị phân tán chính cho việc lưu trữ và truy vấn mối quan hệ phức tạp ở quy mô lớn. **NetworkX** hoạt động như một engine phân tích đồ thị trong bộ nhớ (In-memory Graph Engine) được nạp trực tiếp từ PostgreSQL thông qua cơ chế TTL cache (5 phút). NetworkX đóng hai vai trò: (1) Là cơ chế dự phòng tự động (Fallback) giúp hệ thống vẫn truy vấn được đường đi quan hệ khi Neo4j mất kết nối; (2) Thực hiện các thuật toán tính toán phức tạp như PageRank để tăng cường trọng số ngữ cảnh và thuật toán phân cụm Louvain phục vụ phân tích cộng đồng tri thức thời gian thực.

**Câu hỏi 3: Chỉ số kiểm chứng nguồn tin (Grounding Score) được tính toán như thế nào để đảm bảo câu trả lời không bịa đặt (hallucination)?**
* **Trả lời:** Chỉ số kiểm chứng nguồn tin cho mỗi mệnh đề trong câu trả lời được tính toán tự động bằng công thức trọng số kết hợp:
  $$\text{Score} = 0.15 \times \text{Trùng khớp thực thể} + 0.15 \times \text{Trùng khớp chữ số} + 0.10 \times \text{Trùng khớp mốc thời gian} + 0.60 \times \text{Điểm Entailment của NLI}$$
  Xác suất suy luận logic (Entailment) được xử lý bởi mô hình `mDeBERTa-v3-base-mnli-xnli`. Nếu điểm tổng hợp đạt trên `0.85`, câu trả lời được xác thực là an toàn. Nếu nằm dưới ngưỡng này, hệ thống sẽ tự động kích hoạt tiến trình LLM loại bỏ hoặc hiệu chỉnh phần tuyên bố thiếu căn cứ, đảm bảo tính xác thực tối đa của dữ liệu lịch sử đầu ra.
