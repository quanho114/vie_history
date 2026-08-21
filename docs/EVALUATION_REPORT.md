# Comprehensive Evaluation & Quality Report

**Date**: 2026-08-21  
**Corpus Version**: `v2.1-1945-1975-curated` (350 articles, 1,420 chunks in PostgreSQL, Qdrant, Meilisearch)  
**Dataset**: `evals/golden_dataset_v2.json` ($N=160$ questions total, 96 grounded in-corpus, 34 known corpus gaps, 30 out-of-scope refusals)

---

## 1. Zero-Trust Evaluation Audit Summary

| Component | Test Harness | Sample Size | Status & Real Result |
|---|---|---|---|
| **Route & Contract Tests** | Automated Pytest | 493 collected | **492 passed, 1 skipped** (100% pass on active test paths) |
| **Grounded Retrieval Quality** | `eval_retrieval.py --grounded-only` | $N=96$ queries | **Hit@1 = 50.0% \| Hit@5 = 58.3% \| MRR = 0.530** (Quality Gate PASSED) |
| **Full Evaluation Set Retrieval** | `eval_retrieval.py` | $N=160$ queries | **Hit@1 = 30.0% \| Hit@5 = 35.0% \| MRR = 0.318** |
| **Out-of-Scope Rejection** | Deterministic Gate | $N=30$ queries | **100.0%** (30/30 non-history/trap queries rejected) |
| **Retrieval Latency** | Monotonic Timer | $N=96$ queries | **42.2 ms average search latency** |
| **Online RAGAS Evaluation** | `evals/run_ragas.py` | Requires API credit | *Pending live API quota (offline environment)* |

---

## 2. Technical Debugging Case Studies

### Case Study A: Label Mismatch vs. Retrieval Failure
* **Problem**: Early evaluations reported Hit@5 of only $\approx 23.8\%$.
* **Investigation**: Audit revealed that 67 out of 130 historical questions expected titles with minor string differences from the indexed Wikipedia catalog (e.g., `Chiến dịch Đường 9 - Khe Sanh` with standard hyphen vs. `Chiến dịch Đường 9 – Khe Sanh` with Unicode en-dash `\u2013`, or `Kế hoạch Navarre` vs. `Henri Navarre`).
* **Correction**: Grounded the expected sources to exact indexed document titles. On the 96 in-corpus questions, **Hit@1 jumped from 19.4% to 50.0%**, and **Hit@5 reached 58.3%**.

### Case Study B: Conversational Keyword Dilution in BM25
* **Problem**: Long, multi-word queries (*"Diễn biến chính của Cách mạng tháng Tám 1945 là gì?"*) caused Meilisearch BM25 to rank generic resistance articles higher than the target document due to token frequency overlap on words like *"Diễn biến"*, *"chính"*, *"của"*.
* **Solution**: Implemented query keyword normalization in `query_service.py` to strip conversational prefixes prior to passing the query to Meilisearch while preserving the full natural-language prompt for semantic vector search.
