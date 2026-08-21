"""
Complexity Classifier — zero-token, keyword-based research-depth router.

When ENABLE_CONVERSATION_GATEWAY is on, Conversation Intent Gateway owns
social / help / transform / correction / OOS policy. This module should only
be called for history_pipeline queries to choose research depth:
  - fast_rag / fast
  - agentic / adaptive
  - deep_research / deep

Greeting and out_of_scope short-circuits remain for legacy path
(ENABLE_CONVERSATION_GATEWAY=false) and direct unit tests.
No LLM is ever called here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.logging import get_logger

logger = get_logger("complexity_classifier")

# ──────────────────────────────────────────────────────────────
# Budget constants (budget-aware agentic)
# ──────────────────────────────────────────────────────────────
MAX_REFLECTION_LOOPS = 1    # critic can trigger replanning at most once
MAX_GRAPH_DEPTH = 2         # Neo4j traversal depth cap
MAX_TOOL_CALLS = 5          # total LLM calls per agentic request
MAX_AGENT_STEPS = 3         # retrieval/graph/timeline nodes max

# Adaptive token budgets per mode
TOKEN_BUDGET: dict[str, int] = {
    "direct_llm": 400,
    "fast_rag": 450,
    "agentic": 1500,
    "deep_research": 2500,
}


@dataclass
class ComplexityResult:
    mode: str           # "fast" | "graph" | "agentic"
    intent: str         # original intent label
    confidence: float   # 0.0–1.0 — keyword signal strength


# ──────────────────────────────────────────────────────────────
# Keyword tables
# ──────────────────────────────────────────────────────────────

_GREETING_PATTERNS = [
    "chào", "hello", "hi", "xin chào", "cảm ơn", "thank", "bye",
    "tạm biệt", "hey", "hola", "good morning", "good evening",
    "chào buổi sáng", "chào buổi tối", "bạn khỏe", "how are you",
    "nice to meet", "rất vui", "giới thiệu bản thân", "tên gì",
    "bạn là ai", "what is your name", "who are you",
    "ê", "ê bạn", "alo", "alô", "halo", "haloo", "hallo", "bạn ơi", "này bạn", "ok", "okay",
]

_FACTUAL_PATTERNS = [
    "là ai", "là gì", "ở đâu", "năm nào", "khi nào", "bao giờ",
    "who is", "what is", "where is", "when was", "which year",
    "tên của", "thành lập", "thành lập năm", "ký kết", "ký năm",
    "sinh năm", "mất năm", "số lượng", "bao nhiêu",
]

_GRAPH_PATTERNS = [
    "so sánh", "compare", "khác nhau", "giống nhau", "giữa",
    "liên quan", "kết nối", "mối liên hệ", "quan hệ", "ảnh hưởng tới",
    "liên kết", "dẫn đến", "tiếp theo sau", "trước khi",
    "timeline", "diễn biến", "trình tự", "theo thứ tự",
    "niên biểu", "giai đoạn", "chuỗi sự kiện",
    "multi_hop", "chain",
]

_TIMELINE_LIST_PATTERNS = [
    "có những gì",
    "gồm những gì",
    "bao gồm những gì",
    "có gì nổi bật",
    "có gì chính",
    "gồm những nội dung",
    "bao gồm những nội dung",
    "nội dung gì",
    "nội dung gif",
    "nội dung chính",
    "các nội dung chính",
    "những nội dung chính",
    "có những sự kiện gì",
    "có các sự kiện gì",
    "các sự kiện gì",
    "những sự kiện gì",
    "sự kiện chính",
    "các sự kiện chính",
    "những sự kiện chính",
    "mốc chính",
    "các mốc chính",
    "những mốc chính",
    "mốc thời gian chính",
]

_AGENTIC_PATTERNS = [
    "tại sao", "vì sao", "nguyên nhân", "hệ quả", "kết quả",
    "why", "cause", "effect", "reason",
    "phân tích", "analyze", "analysis", "đánh giá",
    "địa chính trị", "geopolitical", "chiến lược", "strategy",
    "ảnh hưởng sâu", "tác động lâu dài", "bối cảnh quốc tế",
    "luận điểm", "lập luận", "chứng minh",
    "xác minh", "kiểm tra", "verify", "đúng không", "có phải",
    "mâu thuẫn", "contradiction", "phản bác",
    "suy luận", "reasoning", "inference",
    "đa chiều", "multi-hop", "nhiều góc độ",
]

_DEEP_RESEARCH_PATTERNS = [
    "nghiên cứu sâu", "deep research", "nghiên cứu kỹ", "phân tích chi tiết", "tra cứu chi tiết",
    "/research", "@research", "/deep_research", "@deep_research"
]

# Keep OOS narrow — broad tokens like "công nghệ" false-positive on military history.
_OUT_OF_SCOPE_PATTERNS = [
    "2025", "2026", "2027", "hiện nay", "bây giờ", "hôm nay", "hiện tại",
    "thời sự", "bóng đá", "kinh tế hiện đại", "covid-19", "ai tools",
    "chatgpt", "openai", "lập trình python", "lập trình javascript",
    "coding leetcode", "viết code", "viet code", "viết chương trình",
    "leetcode", "debug code", "cài đặt", "cấu hình", "hệ điều hành", "ubuntu",
    "docker compose", "kubernetes", "reactjs", "nextjs", "html css",
    "thời tiết hôm nay", "thời tiết", "chứng khoán", "crypto", "bitcoin", "nấu ăn",
    "cách nấu", "công thức làm", "công thức", "bánh chưng", "phở bò",
    "tỉ số bóng đá", "kết quả bóng đá", "quả bóng vàng", "champions league", "uefa",
    "fibonacci", "thuật toán", "phương trình", "toán học", "cảm cúm", "chữa bệnh", "thuốc gì",
    "bệnh tiểu đường", "triệu chứng", "tiktok", "mạng xã hội", "cây cảnh", "sâu bệnh",
    "doraemon", "hoạt hình", "quản lý tài chính", "vạn vật hấp dẫn", "newton", "einstein",
    "thuyết tương đối", "transformer trong trí tuệ", "màn hình xanh", "blue screen",
    "windows 11", "sửa lỗi 404", "website", "tiếng hàn", "học tiếng", "xe tăng t-90",
    "apollo 11", "thủ đô của nước úc", "sao hỏa", "sao kim", "người ngoài hành tinh",
    "giá cổ phiếu", "giá tiền điện thoại", "giá xăng", "bằng lái xe", "thi bằng lái",
    "oppenheimer", "review phim", "napoleon", "nước nga"
]

_HISTORY_HINTS = [
    "lịch sử", "việt nam", "điện biên", "hồ chí minh", "võ nguyên giáp",
    "kháng chiến", "chiến dịch", "cách mạng", "hiệp định", "geneve",
    "giơ-nê-vơ", "paris", "mậu thân", "chống pháp", "chống mỹ",
]


# ──────────────────────────────────────────────────────────────
# Classifier
# ──────────────────────────────────────────────────────────────

class ComplexityClassifier:
    """
    Keyword-based complexity classifier — zero LLM cost, ~0ms latency.

    Decision priority (highest → lowest):
      1. deep_research → deep_research
      2. out_of_scope  → direct_llm
      3. greeting      → direct_llm
      4. agentic       → agentic
      5. graph         → agentic
      6. factual       → fast_rag
    """

    def classify(self, query: str) -> ComplexityResult:
        q = query.lower().strip()
        word_count = len(q.split())

        # ── 0. Deep Research ──────────────────────────────────
        deep_research_hits = sum(1 for kw in _DEEP_RESEARCH_PATTERNS if kw in q)
        if deep_research_hits >= 1:
            logger.info("complexity_classified", mode="deep_research", intent="deep_research", query=query[:60])
            return ComplexityResult(mode="deep_research", intent="deep_research", confidence=0.99)

        # ── 1. Out of scope ──────────────────────────────────
        for kw in _OUT_OF_SCOPE_PATTERNS:
            if kw in q:
                logger.info("complexity_classified", mode="direct_llm", intent="out_of_scope", query=query[:60])
                return ComplexityResult(mode="direct_llm", intent="out_of_scope", confidence=0.95)

        # ── 1.5. Capability ──────────────────────────────────
        for kw in [
            "bạn làm được gì", "bạn có khả năng gì", "bạn là ai", "historiai là gì",
            "historiai dùng để làm gì", "hướng dẫn sử dụng", "làm sao sử dụng",
            "sử dụng như thế nào", "chức năng của bạn", "bạn giúp gì",
            "bạn có chức năng gì", "who are you", "what can you do",
            "what is historiai", "giới thiệu bản thân", "hướng dẫn dùng"
        ]:
            if kw in q:
                logger.info("complexity_classified", mode="direct_llm", intent="capability", query=query[:60])
                return ComplexityResult(mode="direct_llm", intent="capability", confidence=0.99)

        # ── 2. Agentic (check BEFORE greeting — causal/geopolitical wins) ─
        agentic_hits = sum(1 for kw in _AGENTIC_PATTERNS if kw in q)
        if agentic_hits >= 1:
            confidence = min(0.7 + agentic_hits * 0.1, 0.99)
            logger.info("complexity_classified", mode="agentic", intent="causal_analysis",
                       hits=agentic_hits, query=query[:60])
            return ComplexityResult(mode="agentic", intent="causal_analysis", confidence=confidence)

        # ── 3. List / "có những gì" → Fast RAG (not full agentic)
        # These are inventory/list questions; agentic was overkill and often fell
        # back to raw extractive dumps after a failed quality gate.
        timeline_hits = sum(1 for kw in _TIMELINE_LIST_PATTERNS if kw in q)
        if timeline_hits >= 1:
            confidence = min(0.75 + timeline_hits * 0.1, 0.98)
            logger.info(
                "complexity_classified",
                mode="fast_rag",
                intent="factual",
                hits=timeline_hits,
                query=query[:60],
            )
            return ComplexityResult(mode="fast_rag", intent="factual", confidence=confidence)

        graph_hits = sum(1 for kw in _GRAPH_PATTERNS if kw in q)
        if graph_hits >= 1:
            confidence = min(0.65 + graph_hits * 0.1, 0.95)
            logger.info("complexity_classified", mode="agentic", intent="relational",
                       hits=graph_hits, query=query[:60])
            return ComplexityResult(mode="agentic", intent="relational", confidence=confidence)

        # ── 4. Greeting (only pure social messages, short) ───────────────
        if word_count <= 8:
            q_clean = q
            for p in ".,!?;:":
                q_clean = q_clean.replace(p, " ")
            words = q_clean.split()
            has_greeting = any(
                (kw in q if " " in kw else kw in words)
                for kw in _GREETING_PATTERNS
            )
            has_question_signal = (
                any(kw in q for kw in _FACTUAL_PATTERNS)
                or any(kw in q for kw in _HISTORY_HINTS)
                or any(ch.isdigit() for ch in q)
            )
            has_action_signal = any(
                kw in q
                for kw in [
                    "search",
                    "tìm",
                    "tim",
                    "tra cứu",
                    "tra cuu",
                    "web",
                    "lại xem",
                    "lai xem",
                ]
            )
            if has_greeting and not has_question_signal and not has_action_signal:
                logger.info("complexity_classified", mode="direct_llm", intent="greeting", query=query[:60])
                return ComplexityResult(mode="direct_llm", intent="greeting", confidence=0.98)

        # ── 5. Factual / default ──────────────────────────────────────────
        factual_hits = sum(1 for kw in _FACTUAL_PATTERNS if kw in q)
        confidence = min(0.6 + factual_hits * 0.1, 0.90)
        logger.info("complexity_classified", mode="fast_rag", intent="factual", query=query[:60])
        return ComplexityResult(mode="fast_rag", intent="factual", confidence=confidence)


# Module-level singleton — import and call directly
_classifier = ComplexityClassifier()


def classify_complexity(query: str) -> ComplexityResult:
    """Convenience function. Zero LLM cost, ~0ms."""
    return _classifier.classify(query)


def classify_complexity_v2(query: str) -> ComplexityResult:
    """V2 Router mapping queries to:
    - fast (direct greeting / simple factual bypass)
    - adaptive (RAG with search, verifier, one repair loop)
    - deep (multi-turn sub-questions, web + internal sources)
    """
    res = _classifier.classify(query)
    # Map old modes to V2 modes
    if res.mode in ("direct_llm", "fast_rag"):
        v2_mode = "fast"
    elif res.mode == "agentic":
        v2_mode = "adaptive"
    elif res.mode == "deep_research":
        v2_mode = "deep"
    else:
        v2_mode = "fast"
        
    return ComplexityResult(
        mode=v2_mode,
        intent=res.intent,
        confidence=res.confidence
    )

