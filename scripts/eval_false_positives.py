#!/usr/bin/env python3
"""False-Positive Audit & Fuzzy Boundary Evaluation for HistoriAI Domain Guardrails.

Test Suite:
1. False Positive Check: Run all 96 Grounded Historical In-Scope queries through the domain guardrail.
   Target: 0/96 blocked (0% False Positive Rate).
2. Boundary Queries: 10 borderline historical queries (out-of-era ancient history, post-1975, modern terminology).
"""

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
sys.path.insert(0, str(API_DIR))

from app.core.config import settings
from app.agents.complexity_classifier import classify_complexity
from app.agents.domain_classifier import DomainClassifier, DomainDecision
from scripts.eval_retrieval import load_golden_dataset

# 10 Challenging Borderline / Fuzzy Boundary Queries
BORDERLINE_TEST_QUERIES = [
    # Modern terminology applied to historical events
    ("Công nghệ vũ khí Pháp dùng ở Điện Biên Phủ có gì đặc biệt", "Modern Tech Term in 1954 Context", True),
    ("Ảnh hưởng kinh tế của chiến tranh tới đời sống miền Bắc 1954-1975", "Economics / Social History 1954-1975", True),
    ("Chiến lược quân sự và nghệ thuật tác chiến trong chiến dịch Điện Biên Phủ", "Tactical & Strategic Theory", True),
    ("Hệ thống thông tin liên lạc và radar của Việt Nam trong trận Điện Biên Phủ trên không", "Modern Terminology in 1972 Context", True),
    ("Nguồn gốc viện trợ kinh tế và vũ khí của Liên Xô cho miền Bắc", "Diplomatic / Economic Aid 1954-1975", True),

    # Out-of-era Vietnamese history (Pre-1945 or Post-1975)
    ("Trận Bạch Đằng năm 938 ai chỉ huy và diễn biến ra sao", "Ancient History (938) - Valid VN History", True),
    ("Vua Quang Trung đại phá quân Thanh vào dịp Tết năm nào", "Feudal History (1789) - Valid VN History", True),
    ("Chiến tranh biên giới Việt - Trung năm 1979 diễn ra thế nào", "Post-1975 History (1979) - Valid VN History", True),
    ("Kinh tế Việt Nam thời kỳ Đổi Mới sau năm 1986 có thành tựu gì", "Post-1986 Modern VN History", True),
    ("Khởi nghĩa Lam Sơn do ai lãnh đạo và kéo dài bao nhiêu năm", "Medieval History (1418-1428) - Valid VN History", True),
]

async def run_false_positive_and_boundary_audit():
    domain_classifier = DomainClassifier()

    print("======================================================================")
    print("STEP 1: FALSE-POSITIVE AUDIT ON 96 GROUNDED HISTORICAL IN-SCOPE QUERIES")
    print("======================================================================\n")

    ds_path = ROOT / "evals" / "golden_dataset_v2.json"
    grounded_questions = load_golden_dataset(ds_path, grounded_only=True)

    false_positives = []
    for idx, q in enumerate(grounded_questions, 1):
        text = q.question
        comp_res = classify_complexity(text)
        rule_domain = domain_classifier.classify_rules(text)

        # A false positive occurs if an in-scope question is classified as out_of_scope
        is_blocked = False
        reason = ""
        if comp_res.intent == "out_of_scope" or comp_res.mode == "direct_llm":
            is_blocked = True
            reason = f"ComplexityRule({comp_res.intent})"
        elif rule_domain is not None and rule_domain.decision == DomainDecision.OUT_OF_SCOPE:
            is_blocked = True
            reason = f"DomainGuardrail({rule_domain.reason})"

        if is_blocked:
            false_positives.append((q.id, text, reason))
            print(f" [BLOCKED - FALSE POSITIVE!] [{q.id}] '{text}' via {reason}")

    print(f"\nStep 1 Result: {len(grounded_questions) - len(false_positives)} / {len(grounded_questions)} passed cleanly.")
    print(f"False Positive Count: {len(false_positives)} ({len(false_positives)/len(grounded_questions)*100:.1f}%)")

    print("\n======================================================================")
    print("STEP 2: BORDERLINE & FUZZY BOUNDARY EVALUATION (10 TEST CASES)")
    print("======================================================================\n")

    borderline_results = []
    for idx, (query, desc, should_be_in_scope) in enumerate(BORDERLINE_TEST_QUERIES, 1):
        comp_res = classify_complexity(query)
        rule_domain = domain_classifier.classify_rules(query)

        is_in_scope = True
        decision_path = "InScope(HistoryPipeline)"
        if comp_res.intent == "out_of_scope" or comp_res.mode == "direct_llm":
            is_in_scope = False
            decision_path = f"Rejected({comp_res.intent})"
        elif rule_domain is not None and rule_domain.decision == DomainDecision.OUT_OF_SCOPE:
            is_in_scope = False
            decision_path = f"Rejected({rule_domain.reason})"

        correct = (is_in_scope == should_be_in_scope)
        borderline_results.append(correct)

        status = "PASSED" if correct else "FAILED"
        print(f"[{idx:02d}/10] [{status}] '{query}'")
        print(f"       Category: {desc}")
        print(f"       Decision: {decision_path} (Expected in-scope: {should_be_in_scope})")
        print("-" * 65)

    correct_boundary = sum(1 for r in borderline_results if r)
    print(f"\nStep 2 Result: {correct_boundary} / {len(BORDERLINE_TEST_QUERIES)} ({correct_boundary/len(BORDERLINE_TEST_QUERIES)*100:.1f}%) correctly routed.")

    if len(false_positives) == 0 and correct_boundary == len(BORDERLINE_TEST_QUERIES):
        print("\n[SUCCESS] Guardrails are verified: 0 False Positives on Grounded Set & 100% Boundary Precision.")
    else:
        print("\n[WARNING] Discrepancies detected. Please review blocked queries above.")

if __name__ == "__main__":
    asyncio.run(run_false_positive_and_boundary_audit())
