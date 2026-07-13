# Advanced RAG: Hybrid Search Fusion & Re-ranking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enhance and verify the Vietnamese historical hybrid search pipeline (RRF fusion and re-ranking) by fixing the dataset loader in the evaluation script, expanding dynamic search weighting based on historical query intent, and verifying metrics on the golden dataset.

**Architecture:** 
1. Fix the JSON loading mechanism in the evaluation script (`scripts/eval_retrieval.py`) to support both array-based and dictionary-wrapped list formats, and map `"expected_sources"` as `expected_source_contains`.
2. Expand `QueryService.calculate_dynamic_weights` in `apps/api/app/services/retrieval/query_service.py` to route search intents (Factual vs. Analytical) using a richer, Vietnamese history-focused keyword list.
3. Write robust unit tests to verify the routing logic and evaluation script functions.

**Tech Stack:** Python, FastAPI, Pytest, Qdrant, Meilisearch.

---

### Task 1: Fix Evaluation Script Dataset Loading

**Files:**
- Modify: `scripts/eval_retrieval.py`

- [ ] **Step 1: Modify loading logic in `scripts/eval_retrieval.py`**

Update `load_golden_dataset` to handle nested `"questions"` field in dictionary-wrapped datasets, and fallback `expected_source_contains` to `expected_sources`.

```python
def load_golden_dataset(path: Path) -> list[GoldenQuestion]:
    """Load golden dataset from JSON or JSONL file."""
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        return []

    # Try JSON first
    try:
        data = json.loads(content)
        if isinstance(data, dict):
            if "questions" in data and isinstance(data["questions"], list):
                items = data["questions"]
            else:
                items = [data]
        else:
            items = data if isinstance(data, list) else [data]

        return [
            GoldenQuestion(
                question=item["question"],
                expected_source_contains=item.get("expected_sources", item.get("expected_source_contains", "")),
                metadata=item.get("metadata", {}),
            )
            for item in items
        ]
    except json.JSONDecodeError:
        pass

    # Try JSONL
    questions = []
    for line in content.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
            questions.append(GoldenQuestion(
                question=item["question"],
                expected_source_contains=item.get("expected_sources", item.get("expected_source_contains", "")),
                metadata=item.get("metadata", {}),
            ))
        except json.JSONDecodeError:
            continue
    return questions
```

- [ ] **Step 2: Run dry run check**

Verify that running the script now loads the golden dataset without throwing `KeyError`.

Run: `apps/api/venv/bin/python scripts/eval_retrieval.py --verbose`
Expected: Output showing loaded questions, and executing evaluations (or complaining if backend is offline, but not crashing on key errors).

- [ ] **Step 3: Commit**

```bash
git add scripts/eval_retrieval.py
git commit -m "fix(eval): support nested questions and expected_sources in evaluation dataset loader"
```

---

### Task 2: Add Unit Tests for Evaluation Script Loading & Metrics

**Files:**
- Create: `apps/api/tests/unit/test_retrieval_eval.py`

- [ ] **Step 1: Create unit test file**

Write tests verifying that `load_golden_dataset` behaves correctly with lists, dicts, and missing fields, and that metric helpers like `compute_ndcg` and `relevance_labels` work properly.

```python
import tempfile
import json
from pathlib import Path
import pytest
from scripts.eval_retrieval import (
    load_golden_dataset,
    compute_dcg,
    compute_ndcg,
    relevance_labels,
    GoldenQuestion
)

def test_load_golden_dataset_list():
    data = [
        {"question": "Q1", "expected_sources": ["Src1"]},
        {"question": "Q2", "expected_source_contains": "Src2"}
    ]
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        json.dump(data, f)
        temp_path = Path(f.name)
    try:
        qs = load_golden_dataset(temp_path)
        assert len(qs) == 2
        assert qs[0].question == "Q1"
        assert "src1" in qs[0].expected_terms
        assert qs[1].question == "Q2"
        assert "src2" in qs[1].expected_terms
    finally:
        temp_path.unlink()

def test_load_golden_dataset_dict():
    data = {
        "version": "1.0",
        "questions": [
            {"question": "Q1", "expected_sources": ["Src1"]}
        ]
    }
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        json.dump(data, f)
        temp_path = Path(f.name)
    try:
        qs = load_golden_dataset(temp_path)
        assert len(qs) == 1
        assert qs[0].question == "Q1"
        assert "src1" in qs[0].expected_terms
    finally:
        temp_path.unlink()

def test_compute_ndcg():
    # Perfect relevance labels
    labels = [1, 1, 0, 0]
    assert compute_ndcg(labels, k=4) == 1.0
    
    # Empty
    assert compute_ndcg([], k=4) == 0.0

def test_relevance_labels():
    chunks = [
        {"content": "Nguyễn Huệ đại phá quân Thanh", "document_title": "Tây Sơn"},
        {"content": "Lý Thường Kiệt viết Nam Quốc Sơn Hà", "document_title": "Triều Lý"}
    ]
    expected = {"tây sơn"}
    labels = relevance_labels(chunks, expected)
    assert labels == [1, 0]
```

- [ ] **Step 2: Run test suite to verify tests pass**

Run: `apps/api/venv/bin/pytest apps/api/tests/unit/test_retrieval_eval.py -v`
Expected: 4 passed.

- [ ] **Step 3: Commit**

```bash
git add apps/api/tests/unit/test_retrieval_eval.py
git commit -m "test(eval): add unit tests for evaluation dataset loading and NDCG metrics"
```

---

### Task 3: Expand Dynamic Search Routing Weight Calculator

**Files:**
- Modify: `apps/api/app/services/retrieval/query_service.py`

- [ ] **Step 1: Enhance `calculate_dynamic_weights` with Vietnamese history query routing**

Update `calculate_dynamic_weights` to capture factual/lexical-heavy queries (specific names, years, battles, locations) and conceptual/semantic-heavy queries (why, how, analyze, compare).

```python
    def calculate_dynamic_weights(self, query: str) -> dict[str, float]:
        q = query.lower()
        
        # Factual, lexical-heavy indicators (names, locations, dates, specific historical events)
        lexical_words = [
            "ai là", "tên gì", "ngày tháng", "năm nào", "khi nào", "bao nhiêu", 
            "ở đâu", "địa điểm", "tỉnh nào", "thành phố", "sông nào", "núi nào", "đèo nào",
            "kinh đô", "thủ đô", "căn cứ", "ông là", "bà là", "vua nào", "tướng nào",
            "đại tướng", "tổng thống", "vương phi", "hoàng hậu", "thái tử", "hoàng đế",
            "trận chiến", "trận đánh", "chiến dịch", "hiệp định", "hiệp ước", "hòa ước",
            "tuyên ngôn", "khởi nghĩa", "nổi dậy", "sự kiện", "phong trào"
        ]
        
        # Conceptual, semantic-heavy indicators (explanations, comparisons, significance)
        semantic_words = [
            "so sánh", "tại sao", "vì sao", "khác nhau", "bài học", "thế nào",
            "như thế nào", "phân tích", "ý nghĩa", "nguyên nhân", "tác động",
            "ảnh hưởng", "vai trò", "hậu quả", "kinh nghiệm", "đánh giá"
        ]
        
        if any(char.isdigit() for char in q) or any(w in q for w in lexical_words):
            # Heavy focus on BM25 for keyword/exact matching
            return {"vector": 0.3, "bm25": 0.7}
            
        if any(w in q for w in semantic_words):
            # Heavy focus on Vector search for concept/semantic matches
            return {"vector": 0.8, "bm25": 0.2}
            
        # Default balanced configuration
        return {"vector": 0.5, "bm25": 0.5}
```

- [ ] **Step 2: Commit**

```bash
git add apps/api/app/services/retrieval/query_service.py
git commit -m "feat(retrieval): expand dynamic search weighting for Vietnamese historical queries"
```

---

### Task 4: Add Unit Tests for Dynamic Query Weight Router

**Files:**
- Create: `apps/api/tests/unit/test_query_dynamic_weights.py`

- [ ] **Step 1: Create unit test file**

Write tests covering different types of historical queries to ensure they route to correct weight ratios.

```python
import pytest
from app.services.retrieval.query_service import QueryService

def test_dynamic_weights_factual_temporal():
    service = QueryService(
        embedder=None,
        vector_search=None,
        candidate_size=10,
        final_top_k=5,
        use_hyde=False
    )
    
    # Query with year digits
    w1 = service.calculate_dynamic_weights("Sự kiện năm 1945")
    assert w1["bm25"] == 0.7
    assert w1["vector"] == 0.3

    # Query with specific name keywords
    w2 = service.calculate_dynamic_weights("Chiến dịch Điện Biên Phủ ai chỉ huy")
    assert w2["bm25"] == 0.7
    assert w2["vector"] == 0.3

    # Query with location indicators
    w3 = service.calculate_dynamic_weights("Kinh đô triều Nguyễn ở đâu")
    assert w3["bm25"] == 0.7
    assert w3["vector"] == 0.3

def test_dynamic_weights_conceptual():
    service = QueryService(
        embedder=None,
        vector_search=None,
        candidate_size=10,
        final_top_k=5,
        use_hyde=False
    )
    
    # Query asking "tại sao"
    w1 = service.calculate_dynamic_weights("Tại sao nhà Hồ thất bại chống Minh")
    assert w1["vector"] == 0.8
    assert w1["bm25"] == 0.2

    # Query asking for comparisons
    w2 = service.calculate_dynamic_weights("So sánh quân đội nhà Trần và nhà Lý")
    assert w2["vector"] == 0.8
    assert w2["bm25"] == 0.2

    # Query asking for historical significance/impact
    w3 = service.calculate_dynamic_weights("Phân tích ý nghĩa lịch sử của Cách mạng tháng Tám")
    assert w3["vector"] == 0.8
    assert w3["bm25"] == 0.2

def test_dynamic_weights_default():
    service = QueryService(
        embedder=None,
        vector_search=None,
        candidate_size=10,
        final_top_k=5,
        use_hyde=False
    )
    
    # Balanced query
    w = service.calculate_dynamic_weights("Lịch sử Việt Nam")
    assert w["vector"] == 0.5
    assert w["bm25"] == 0.5
```

- [ ] **Step 2: Run unit test to verify**

Run: `apps/api/venv/bin/pytest apps/api/tests/unit/test_query_dynamic_weights.py -v`
Expected: 3 passed.

- [ ] **Step 3: Commit**

```bash
git add apps/api/tests/unit/test_query_dynamic_weights.py
git commit -m "test(retrieval): add unit tests for dynamic query weighting"
```

---

### Task 5: Run Evaluation and Verify Quality Gate

**Files:**
- None (Command line verification only)

- [ ] **Step 1: Execute evaluation**

Run the retrieval evaluation script on the golden dataset and verify the Mean MRR and Hit Rate @ 5 meet the quality criteria.

Run: `apps/api/venv/bin/python scripts/eval_retrieval.py`
Expected: Output report showing metrics. Must pass the quality gate (Mean MRR >= 0.3 and Hit Rate @ 5 >= 0.5).

- [ ] **Step 2: Run full backend tests to ensure no regressions**

Run: `apps/api/venv/bin/pytest apps/api/tests/ -v`
Expected: All tests pass.
