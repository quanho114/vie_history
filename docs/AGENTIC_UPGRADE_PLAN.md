# Plan Nâng Cấp: HistoriAI → Agentic AI Tra Cứu Lịch Sử Việt Nam

**Phiên bản:** 1.0  
**Ngày:** 2026-07-12  
**Nguyên tắc:** Cải tiến sâu lõi, **không mở rộng surface** (không Wiki/Graph UI/Admin). Ưu tiên **latency thấp**, kỹ thuật **nhẹ nhưng hiệu quả**, bám stack V2 hiện có.

---

## 0. Bối cảnh & mục tiêu

### 0.1 Hiện trạng (điểm xuất phát)

HistoriAI đã có skeleton **Agentic RAG V2** đúng hướng:

```text
Gateway (safety / domain / complexity)
  → fast_rag | adaptive loop
       research → hybrid_search → evidence ledger
       → compose → claim verify → repair(1) → final/abstain
```

| Đã có | Còn non |
|--------|---------|
| Vòng decide–act–observe có budget | Planner heuristic, gần 1 tool |
| Hybrid retrieval (Meili + Qdrant + RRF + rerank) | Sufficiency “có chunk = covered” |
| Quality gate + abstain | Verifier chủ yếu token-overlap |
| Repair + re-verify | Rewrite repair còn thô (strip dòng) |
| Trace SSE | Streaming phase còn thô |

**Chẩn đoán:** Architecture agentic **đã đúng**; thiếu **độ sâu quyết định + grounding + routing chi phí**, không thiếu module product.

### 0.2 Mục tiêu sản phẩm

Xây **trợ lý Agentic AI hỗ trợ tra cứu lịch sử Việt Nam** (trọng tâm 1945–1975, mở rộng corpus khi có) với:

1. Trả lời **có citation**, bám tư liệu nguồn  
2. **Abstain** khi thiếu bằng chứng (không hallucinate mốc/năm)  
3. **Tự điều chỉnh** retrieval khi evidence yếu (corrective / rewrite query)  
4. **Nhanh**: phần lớn câu factoid < ~3–5s (warm), agentic phức tạp < ~8–12s budget  
5. Trace rõ cho demo/seminar (research → retrieve → verify → gate)

### 0.3 Non-goals (cấm trong plan này)

- Wiki browser, timeline UI, knowledge graph UI, Brain Builder, multi-agent crew  
- Full Self-RAG fine-tune reflection tokens  
- GraphRAG / Neo4j multi-hop nặng  
- Memory dài hạn tự ghi tri thức từ answer  
- Thêm nhiều tool “cho có vẻ agentic”

### 0.4 Nguyên tắc thiết kế (latency-first)

Rút từ thực tiễn production 2025–2026 (Adaptive RAG, CRAG, bounded agentic loops):

| Nguyên tắc | Ý nghĩa với HistoriAI |
|------------|------------------------|
| **Adaptive effort** | Factoid → 1 hop; causal/multihop → loop ngắn |
| **Cheap before expensive** | Heuristic/rerank score trước; LLM chỉ khi cần |
| **Corrective, không multi-agent** | 1 agent + tool + grader; không crew |
| **Bounded autonomy** | Max rounds/tools/LLM calls cứng |
| **Selective verification** | Verify claim critical; không NLI full mọi câu |
| **Classic RAG vẫn thắng latency** | Router phải **thường xuyên** chọn fast path |

Tham chiếu hướng: Adaptive-RAG (route by complexity), CRAG (retrieval evaluator → correct/rewrite/web), Self-RAG *ý tưởng* reflection nhưng **không** train reflection tokens (dùng rule + light judge).

---

## 1. Kiến trúc đích: “Latency-Aware Adaptive Agentic RAG”

### 1.1 Tên pattern nội bộ

**LA³-RAG** — *Latency-Aware Adaptive Agentic RAG*

Ba chế độ (đã gần giống complexity classifier hiện tại, làm **thật** end-to-end):

| Mode | Khi nào | LLM calls (mục tiêu) | Tool calls | Latency target (p50 warm) |
|------|---------|----------------------|------------|---------------------------|
| **L0 Direct** | greeting / capability / out_of_scope | 0–1 | 0 | < 1s |
| **L1 Fast Grounded** | factoid, năm nào, là ai, 1 mốc | 1 (compose) | 1 hybrid | < 3–4s |
| **L2 Adaptive Agent** | tại sao, so sánh, diễn biến, đa bước, evidence yếu | 1–2 | 1–3 | < 8–12s |

> Deep research multi-hop web **không** là mode mặc định. Web chỉ là **fallback corrective** (CRAG-style), bật flag, timeout ngắn.

### 1.2 Sơ đồ luồng đích

```text
                    ┌─────────────────────┐
  Query ───────────►│ Gateway              │
                    │ safety · domain      │
                    │ complexity (0 LLM)   │
                    └──────────┬──────────┘
           L0 │         L1 │         L2 │
              ▼            ▼            ▼
           Direct      Fast path    Agent path
           reply       hybrid×1     ┌──────────────────┐
                       + compose    │ Research Policy   │
                       + light      │ (rule + scores)   │
                       cite check   └────────┬─────────┘
                                             │
                              ┌──────────────┼──────────────┐
                              ▼              ▼              ▼
                         hybrid_search  rewrite_query   web_fallback*
                              │              │              │
                              └──────┬───────┘──────────────┘
                                     ▼
                            Evidence Ledger
                            + Relevance Grade (CRAG-lite)
                                     │
                          grade bad? ──yes──► 1 corrective hop
                                     │ no
                                     ▼
                              Compose (1 LLM)
                                     ▼
                         Claim extract (rule)
                                     ▼
                      Verify (cheap → selective)
                                     │
                          fail? ──yes──► Repair×1 + re-verify
                                     │
                                     ▼
                            Final Gate / Abstain
                                     ▼
                              SSE + trace
```

`*` web_fallback: chỉ khi internal grade thấp **và** `ENABLE_WEB_SEARCH_FALLBACK` **và** query cho phép (lịch sử tổng quát / corpus miss).

### 1.3 Mapping vào code hiện có (không rewrite từ zero)

| Thành phần đích | File / module hiện tại | Hành động |
|-----------------|------------------------|-----------|
| Gateway | `orchestrator.py`, domain/complexity | Giữ; gọn; thống nhất mode L0/L1/L2 |
| Research policy | `v2/research_agent.py` | **Viết lại logic sufficiency** |
| Tools | `v2/tool_executor.py` | Wire `hybrid_search` + optional `rewrite` nội bộ + `web_search` flag |
| Evidence | `v2/evidence_builder.py` | + relevance grade, coverage theo subgoal |
| Compose | `synthesizer.py` | Giữ; prompt grounding chặt hơn |
| Verify | `v2/evaluator.py` | Calibrate + selective NLI optional |
| Repair | `v2/repair.py` | Local rewrite 1 claim set, re-verify |
| Budgets | `v2/budgets.py` | Per-mode budgets |
| Retrieval | `services/retrieval/query_service.py` | Dynamic top_k / skip HyDE on L1 |

---

## 2. Các “nâng cấp nhẹ – hiệu quả cao” (công nghệ hiện đại, không nặng)

### 2.1 Adaptive Routing (đã có classifier — làm “có răng”)

**Vấn đề:** complexity classifier đã 0-token nhưng L1/L2 chưa khác biệt rõ về budget tool/LLM.

**Giải pháp nhẹ:**

- Map rõ: `fast_rag` → L1, `agentic` → L2, greeting → L0  
- L1: **tắt** research loop; 1× hybrid (top_k=4–6), 1× compose, verify **light** (citation markers + numeric)  
- L2: loop tối đa 2 rounds, top_k=5–8, verify full weighted support  
- L1 **không** gọi provenance re-read DB mọi evidence (đắt); chỉ hash-check sample hoặc skip nếu ingest đã hash

**Chi phí:** 0 LLM thêm. **Lợi:** cắt 30–50% latency traffic factoid.

### 2.2 CRAG-lite: Retrieval Relevance Grade (không train model)

**Vấn đề:** agent compose cả khi chunk lệch chủ thể (classic RAG fail).

**Giải pháp nhẹ (production-proven CRAG idea, implementation rẻ):**

Sau hybrid + rerank, tính **EvidenceGrade** bằng signals đã có:

```text
grade = f(
  cross_encoder_score or rrf_score,
  title/subject token overlap với query,
  year match nếu query có năm,
  entity overlap (từ historical_utils nếu có)
)
```

Ngưỡng 3 mức (như CRAG):

| Grade | Hành động |
|-------|-----------|
| **Correct** | Compose luôn (L1) hoặc đủ → compose (L2) |
| **Ambiguous** | L2: rewrite query 1 lần (rule: thêm entity/năm; hoặc 1 LLM short rewrite **chỉ L2**) rồi retrieve lại |
| **Incorrect** | Abstain **hoặc** web_fallback (flag) **hoặc** “chưa đủ tư liệu nội bộ” |

**Không** cần classifier neural riêng nếu dùng cross-encoder score đã có từ pipeline.

### 2.3 Speculative / parallel path (mới, nhẹ, latency)

**Ý tưởng “mới mẻ” nhưng thực tế:**

Với L1 factoid:

1. Bắt đầu embed + hybrid **song song** với (optional) cache lookup  
2. Prefetch top_k nhỏ (4)  
3. Compose stream ngay khi có 3+ chunks grade ≥ threshold  

Với L2:

- Round 1 retrieve **không** chờ LLM plan  
- LLM chỉ vào compose (và rewrite optional)  

**Tránh:** plan LLM trước retrieve (tốn 1 RTT vô ích cho đa số câu VN lịch sử).

### 2.4 Subgoal coverage (planner thật, vẫn nhẹ)

**Vấn đề hiện tại:** `covered_questions = research_questions if ledger else []` → sufficiency giả.

**Giải pháp:**

1. **Rule decompose** (0 LLM) cho pattern VN:
   - “năm nào” → 1 subgoal  
   - “tại sao / nguyên nhân / hệ quả” → 2–3 subgoals template: bối cảnh, nguyên nhân, hệ quả  
   - “so sánh A và B” → 2 subgoals A, B  
2. Mỗi subgoal gắn **coverage score** = max token/entity overlap với evidence items  
3. Gap = subgoal coverage < τ → pending tool với **query = subgoal text**, không lặp original query  

Optional L2-only: 1 LLM JSON decompose **max_tokens thấp** chỉ khi rule không match và intent causal/multihop.

### 2.5 Selective verification cascade (rẻ → đắt)

```text
Layer 0 (luôn): citation markers [S#] hợp lệ, không claim không cite
Layer 1 (luôn): token + numeric + year match (hiện có, calibrate)
Layer 2 (chỉ critical claims / L2 fail L1): embedding entailment hoặc NLI nếu ENABLE_NLI
Layer 3 (không dùng mặc định): full LLM-as-judge
```

**Publish rule** (siết có kiểm soát):

- Critical unsupported → không publish narrative; extractive bullets hoặc abstain  
- Partial OK nếu weighted_support ≥ τ và không numeric contradiction  

### 2.6 One-shot targeted repair (giữ budget 1)

Thay strip dòng:

1. Lấy unsupported claims + matched evidence nearest  
2. Prompt ngắn: “Viết lại chỉ các claim sau, chỉ dùng evidence, hoặc bỏ”  
3. Merge vào draft  
4. **Bắt buộc** `evaluate_claims` lại  

Nếu vẫn fail → extractive top-3 evidence (đã có) — đúng an toàn lịch sử.

### 2.7 Semantic cache + answer cache (latency)

Đã có query cache — improve:

- Cache key: normalize VN (lowercase, bỏ dấu tùy chọn **cẩn thận** với tên riêng — chỉ normalize whitespace + punctuation)  
- Cache **L1** aggressive; **L2** cache khi gate pass  
- Partial cache: cache **retrieval results** 5–15 phút theo query hash (rẻ hơn full answer khi LLM đổi)

### 2.8 Streaming UX “cảm giác nhanh”

Dù backend L2 8s, UX cảm thấy nhanh nếu:

1. SSE stage ngay: classifying → retrieving (0–100ms)  
2. Stream tokens compose khi có (LLM astream)  
3. Trace steps song song (research_decision, evidence_built, claims_verified)

**Không** cần đợi full verify xong mới stream draft nếu dùng pattern:

- Stream draft  
- Verify  
- Nếu fail → SSE `revision` / replace bằng fallback (cần contract FE nhỏ)

Phase 1 có thể chỉ improve stage events; revision là Phase 2.

---

## 3. Lộ trình triển khai chi tiết (phased)

### Phase 0 — Baseline & SLOs (1–2 ngày)

**Mục tiêu:** Đo trước khi “cảm thấy” cải thiện.

| Việc | Chi tiết |
|------|----------|
| SLO latency | L0 p50 <1s; L1 p50 <4s; L2 p50 <10s (local warm) |
| SLO quality | citation_coverage ≥ 0.9; unsupported_critical = 0 khi publish; abstain rate trên empty corpus > 0.9 |
| Harness | Script eval 30–50 câu golden (đã có `evals/`) chạy L1/L2, log mode, ms, support, abstain |
| Trace schema | Chuẩn hóa event names: `route`, `retrieve`, `grade`, `compose`, `verify`, `repair`, `gate` |

**Done when:** 1 file report JSON baseline commit được.

---

### Phase 1 — Latency & Routing (tuần 1) — **ưu tiên #1**

**Không thêm LLM. Chỉ path & budget.**

| # | Task | File chạm | Kỳ vọng |
|---|------|-----------|---------|
| 1.1 | Chuẩn hóa mode L0/L1/L2 trong orchestrator + budgets | `orchestrator.py`, `budgets.py`, `complexity_classifier.py` | Factoid không vào loop 2 rounds |
| 1.2 | L1 path: hybrid top_k↓, skip HyDE nếu config, skip heavy provenance | `query_service` flags / orchestrator `_run_fast_rag` | −1–2s L1 |
| 1.3 | L2 budgets rõ: max 2 rounds, 3 tools, 1 repair, 1 compose LLM | `v2/*` | Không timeout vòng |
| 1.4 | Parallel: cache get ∥ domain rules (đã gần) | orchestrator | Micro-gain |
| 1.5 | SSE stages sớm + map V2 events | orchestrator stream | UX nhanh hơn |
| 1.6 | Đo lại vs baseline | evals | p50 L1 giảm ≥ 25% |

**Risk:** thấp. **Rollback:** flag `USE_L1_FAST_PATH=true`.

---

### Phase 2 — CRAG-lite Evidence Grade + Corrective hop (tuần 1–2)

| # | Task | Chi tiết |
|---|------|----------|
| 2.1 | `grade_evidence(query, ledger) -> Correct\|Ambiguous\|Incorrect` | Dùng rerank score + subject overlap |
| 2.2 | Wire vào `research_agent` / evidence_builder | Incorrect → abstain hoặc corrective |
| 2.3 | Corrective: **rule rewrite** query (thêm tên sự kiện/năm từ query) | 0 LLM |
| 2.4 | Optional: `web_search` tool **một lần**, timeout 4–6s, flag | SearXNG đã có hướng |
| 2.5 | Không web cho query in-scope corpus cao grade | Tránh chậm + nguồn kém tin |

**Done when:** queries “lệch corpus” abstain hoặc corrective; grade Correct không rewrite thừa.

---

### Phase 3 — Planner sufficiency & subgoals (tuần 2)

| # | Task | Chi tiết |
|---|------|----------|
| 3.1 | Rule-based subgoal templates (VN history) | `research_agent.py` |
| 3.2 | Coverage score per subgoal | evidence_builder / research |
| 3.3 | Tool query = gap subgoal, không lặp original | tool args |
| 3.4 | (Optional) LLM decompose chỉ L2 + unmatched patterns | max_tokens ≤ 200, JSON 2–4 subgoals |
| 3.5 | Unit tests coverage logic | không cần LLM |

**Done when:** “so sánh A và B” trigger 2 retrieves khác nhau hoặc 1 retrieve đủ cover 2; metric gap giảm trên set so sánh.

---

### Phase 4 — Verify & Repair quality (tuần 2–3)

| # | Task | Chi tiết |
|---|------|----------|
| 4.1 | Calibrate τ support/coverage trên `verification_calibration_dataset` / golden | budgets.py |
| 4.2 | Cascade L0–L1 verify; NLI optional critical only | evaluator + settings |
| 4.3 | Repair: local rewrite prompt + re-verify | repair.py + workflow |
| 4.4 | Final gate: never publish critical unsupported | already intent; harden tests |
| 4.5 | Extractive fallback format đẹp hơn (bullet + [S#] + URL) | workflow final_node |

**Done when:** 0 critical unsupported trong published answers trên golden; abstain đúng empty.

---

### Phase 5 — Observability & polish (tuần 3)

| # | Task |
|---|------|
| 5.1 | Trace chuẩn + metrics Prometheus: mode, tool_count, grade, gate_pass, latency_ms |
| 5.2 | FE LiveThinkingPanel map event names mới (minimal) |
| 5.3 | Docs ARCHITECTURE cập nhật LA³-RAG |
| 5.4 | Regression suite CI: unit v2 + 20 golden smoke |

---

## 4. Chi tiết thiết kế kỹ thuật then chốt

### 4.1 Budgets per mode

```python
MODE_BUDGETS = {
  "L0": {"llm": 1, "tools": 0, "repair": 0, "max_ms": 2000},
  "L1": {"llm": 1, "tools": 1, "repair": 0, "max_ms": 5000, "top_k": 5, "verify": "light"},
  "L2": {"llm": 2, "tools": 3, "repair": 1, "max_ms": 12000, "top_k": 6, "verify": "full"},
}
```

Hard stop: wall-clock budget → compose with what you have or abstain.

### 4.2 Research policy (pseudocode)

```python
def plan_research(state):
    if mode == L1:
        return compose_or_first_retrieve_once(state)

    gaps = uncovered_subgoals(state)
    grade = state.evidence_grade

    if not gaps and grade == "Correct":
        return "compose"
    if budget_exhausted:
        return "compose" if state.ledger else "abstain"
    if grade == "Incorrect" and can_web:
        return tool("web_search", state.query)
    if grade == "Ambiguous" or gaps:
        q = rewrite_rule(gaps[0] if gaps else state.query)
        return tool("hybrid_search", q)
    return "compose"
```

### 4.3 Evidence grade (lightweight)

```python
def grade_evidence(query, items) -> str:
    if not items: return "Incorrect"
    top = max(score(i) for i in items)
    subject = subject_overlap(query, items[:3])
    if top >= 0.35 and subject >= 0.25: return "Correct"
    if top >= 0.15 or subject >= 0.15: return "Ambiguous"
    return "Incorrect"
```

Thresholds calibrate on 50 labeled retrievals — **không** train model.

### 4.4 LLM call budget philosophy

| Call | L1 | L2 |
|------|----|----|
| Domain LLM | rare (ambiguous only) | rare |
| Compose | 1 | 1 |
| Rewrite query | 0 | 0–1 |
| Repair rewrite | 0 | 0–1 |
| Judge | 0 | 0 (default) |

**Tối đa ~2 LLM generations** cho hầu hết L2 — agentic nằm ở **control loop + tools**, không ở “nhiều agent LLM”.

### 4.5 Web research (optional, controlled)

Chỉ khi:

1. Flag on  
2. Grade Incorrect sau 1 internal hop  
3. Query không phải pure corpus hit  
4. Timeout 4–6s; max 3 snippets; mark `source_type=external_web`  
5. Verify **khắt khe hơn** với web (hoặc chỉ dùng web để gợi ý + disclaimer)

UI/trace: luôn ghi “nguồn web bổ sung, độ tin cậy khác tư liệu nội bộ”.

---

## 5. Eval & acceptance (định nghĩa “xong”)

### 5.1 Bộ đo

| Metric | Mục tiêu |
|--------|----------|
| L1 latency p50 / p95 | p50 < 4s; p95 < 7s (warm, local) |
| L2 latency p50 / p95 | p50 < 10s; p95 < 15s |
| Citation coverage (published) | ≥ 0.90 |
| Unsupported critical published | **0** |
| Abstain precision (should abstain) | ≥ 0.85 |
| Faithfulness (RAGAS or judge subset) | ≥ baseline + 5% hoặc ≥ 0.85 |
| Tool calls / query (mean L1) | ≤ 1.1 |
| Tool calls / query (mean L2) | ≤ 2.5 |

### 5.2 Golden sets

- Factoid năm/mốc (L1)  
- Causal “tại sao / ý nghĩa” (L2)  
- So sánh (L2)  
- Out-of-scope + empty evidence (abstain)  
- Adversarial: hỏi sự kiện A, corpus chỉ có B (không trôi sang B)

### 5.3 Gate merge PR

Mỗi phase: unit v2 + harness golden smoke + không tăng mean L1 latency > 10%.

---

## 6. Thứ tự ưu tiên nếu chỉ làm 2 tuần

```text
Week 1: Phase 0 + Phase 1 + Phase 2.1–2.3   ← latency + grade + corrective rule
Week 2: Phase 3 + Phase 4 + Phase 5.1       ← sufficiency + verify/repair + metrics
```

Web fallback (2.4) chỉ nếu corpus demo còn mỏng — **không** bắt buộc cho “agentic”.

---

## 7. Rủi ro & chống scope creep

| Rủi ro | Mitigation |
|--------|------------|
| Thêm LLM plan làm chậm | Plan mặc định rule; LLM optional L2 |
| NLI nặng | Chỉ critical + flag; cascade |
| Web spoils latency | Flag + timeout + 1 call max |
| Over-engineering multi-agent | **Cấm** — 1 policy function |
| Verifier quá gắt → abstain nhiều | Calibrate τ; partial publish policy |
| Orchestrator ngày càng phình | Tách `gateway.py` / `modes.py` khi Phase 1 |

---

## 8. Kết quả mong đợi (vision sau plan)

Người dùng hỏi lịch sử VN:

- Câu dễ → **nhanh**, grounded, cite  
- Câu khó → agent **tự retrieve thêm / rewrite**, vẫn trong budget thời gian  
- Không đủ nguồn → **từ chối trung thực** + gợi ý hỏi hẹp / nạp tài liệu  
- Demo → trace agentic rõ, không cần UI module mới  

Đây là **Agentic AI hỗ trợ tra cứu** theo nghĩa production:  
**tự chủ có kiểm soát**, không phải agent tự do tốn token.

---

## 9. Checklist bắt đầu implement

- [ ] Chốt SLO latency máy demo  
- [ ] Phase 0 baseline report  
- [ ] Phase 1 mode budgets (PR nhỏ)  
- [ ] Phase 2 evidence grade  
- [ ] Phase 3 subgoal coverage  
- [ ] Phase 4 verify/repair calibrate  
- [ ] Eval golden + cập nhật ARCHITECTURE.md  

---

## 10. Tóm một câu

**Nâng HistoriAI bằng Adaptive + CRAG-lite + bounded research loop — tối đa 1–2 LLM calls, tool chủ lực hybrid_search, verify rẻ–có chọn lọc — để vừa “đủ agentic” cho lịch sử, vừa đủ nhanh để dùng thật.**
