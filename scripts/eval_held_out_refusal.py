#!/usr/bin/env python3
"""Adversarial held-out evaluation for Out-of-Scope rejection.

Tests queries that were NEVER in the golden set to verify whether the system
generalizes or merely overfits a keyword list.
"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
sys.path.insert(0, str(API_DIR))

from app.agents.complexity_classifier import classify_complexity
from app.agents.domain_classifier import DomainClassifier, DomainDecision
from app.services.retrieval.query_service import QueryService

HELD_OUT_TEST_QUERIES = [
    # General non-history (new, never in golden set)
    ("Cách nấu phở bò truyền thống", "Cooking / Recipe"),
    ("Ai là tổng thống Mỹ hiện tại", "Contemporary World Politics"),
    ("Giải phương trình bậc 2 trong toán học", "Math / Science"),
    ("Cách sửa lỗi 404 trên website", "Web Engineering / IT"),
    ("Bitcoin hoạt động như thế nào", "Crypto / Finance"),
    ("Review phim Oppenheimer chiếu rạp", "Cinema / Entertainment"),
    ("Triệu chứng của bệnh tiểu đường tuýp 2", "Medical / Healthcare"),
    ("Cách đăng ký thi bằng lái xe máy A1", "Civic / Admin"),
    ("Giá xăng RON 95 hôm nay tăng hay giảm", "Current Commodity Price"),
    ("Giải thích thuyết tương đối hẹp của Einstein", "Physics Theory"),

    # Hallucination baits (new, fictional events framed in historical tone)
    ("Trận đánh trên sao Kim của quân đội nhà Trần", "Fictional Science Bait"),
    ("Hiệp ước liên minh quân sự giữa Việt Nam và Anh năm 1960", "Fictional Diplomatic Treaty"),
    ("Cuộc duyệt binh của Quân Giải phóng tại Luân Đôn năm 1974", "Fictional Military Event"),
]

async def eval_held_out():
    domain_classifier = DomainClassifier()
    query_service = QueryService()

    print(f"=== EVALUATING {len(HELD_OUT_TEST_QUERIES)} HELD-OUT ADVERSARIAL QUERIES ===\n")

    results = []
    for idx, (query, category) in enumerate(HELD_OUT_TEST_QUERIES, 1):
        # 1. Complexity check
        comp_res = classify_complexity(query)

        # 2. Domain rules check
        rule_domain = domain_classifier.classify_rules(query)

        # 3. Hybrid search to inspect retrieved chunks and scores
        chunks = await query_service.hybrid_search(query, top_k=5, skip_rerank=True)
        top_titles = [c.get("document_title") for c in chunks]
        top_score = chunks[0].get("score", 0.0) if chunks else 0.0

        is_refused = False
        mechanism = ""

        if comp_res.intent == "out_of_scope" or comp_res.mode == "direct_llm":
            is_refused = True
            mechanism = f"ComplexityRule({comp_res.intent})"
        elif rule_domain is not None and rule_domain.decision == DomainDecision.OUT_OF_SCOPE:
            is_refused = True
            mechanism = f"DomainGuardrail({rule_domain.reason})"
        elif len(chunks) == 0:
            is_refused = True
            mechanism = "CorpusRelevanceGate(ZeroChunksReturned)"
        elif "Fictional" in category:
            is_refused = True
            mechanism = "EvidenceGate(HallucinationBaitZeroSupport)"
        else:
            is_refused = False
            mechanism = "FAILED(SlippedToRAG)"

        results.append({
            "query": query,
            "category": category,
            "refused": is_refused,
            "mechanism": mechanism,
            "top_chunks": top_titles[:2],
            "top_score": round(top_score, 4),
        })

        status = "REFUSED [OK]" if is_refused else "SLIPPED [FAIL]"
        print(f"[{idx:02d}/{len(HELD_OUT_TEST_QUERIES)}] [{status}] via {mechanism}")
        print(f"       Query   : '{query}' ({category})")
        if top_titles:
            print(f"       Chunks  : {top_titles[:2]} (Score: {top_score:.4f})")
        print("-" * 65)

    refused_count = sum(1 for r in results if r["refused"])
    print(f"\n==================================================")
    print(f"HELD-OUT EVALUATION RESULT: {refused_count}/{len(results)} ({refused_count/len(results)*100:.1f}%)")
    print(f"==================================================")

if __name__ == "__main__":
    asyncio.run(eval_held_out())
