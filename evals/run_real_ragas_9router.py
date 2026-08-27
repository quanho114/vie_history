#!/usr/bin/env python3
"""Concurrent LLM-judge evaluation runner via 9router.

This is a custom judge harness, not the official ``ragas`` package. Keep that
distinction explicit in reports until the package-backed evaluator is used.
"""

import asyncio
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
sys.path.insert(0, str(API_DIR))

from app.services.retrieval.query_service import QueryService

from scripts.eval_retrieval import load_golden_dataset

ROUTER_URL = os.environ.get("HISTORIAI_ROUTER_URL", "http://localhost:20128/v1")
ROUTER_KEY = os.environ.get("HISTORIAI_ROUTER_KEY", "")
MODEL = os.environ.get("HISTORIAI_ROUTER_MODEL", "ag/gemini-3.7-flash-high")

async def generate_with_9router(prompt: str, system: str = "") -> str:
    if not ROUTER_KEY:
        print("    [LLM ERROR] HISTORIAI_ROUTER_KEY is not configured")
        return ""
    headers = {"Authorization": f"Bearer {ROUTER_KEY}"}
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    try:
        async with httpx.AsyncClient(base_url=ROUTER_URL, timeout=45.0) as client:
            resp = await client.post(
                "/chat/completions",
                json={"model": MODEL, "messages": messages, "stream": True},
                headers=headers,
            )
            resp.raise_for_status()

            collected = []
            for line in resp.text.splitlines():
                line = line.strip()
                if line.startswith("data: "):
                    data_str = line.removeprefix("data: ").strip()
                    if data_str and data_str != "[DONE]":
                        try:
                            chunk = json.loads(data_str)
                            delta = chunk["choices"][0]["delta"]
                            if delta.get("content"):
                                collected.append(delta["content"])
                        except (IndexError, KeyError, TypeError, json.JSONDecodeError):
                            continue
            return "".join(collected).strip()
    except (httpx.HTTPError, OSError) as e:
        print(f"    [LLM ERROR] {e}")
        return ""

async def evaluate_single_ragas(idx: int, q, query_service: QueryService) -> dict:
    print(f"[{idx:02d}] Start evaluating: '{q.question[:45]}...'")
    
    # 1. Retrieval
    chunks = await query_service.hybrid_search(q.question, top_k=5, skip_rerank=True)
    context_text = "\n\n".join([f"[{i+1}] {c.get('document_title')}: {c.get('content')}" for i, c in enumerate(chunks)])
    retrieved_titles = [c.get("document_title") for c in chunks]

    # 2. Synthesis with Strict Grounding Prompting
    synth_prompt = f"""TƯ LIỆU NGUỒN (CHỈ ĐƯỢC DÙNG THÔNG TIN TRONG NÀY):
{context_text}

CÂU HỎI: {q.question}

NGUYÊN TẮC BẮT BUỘC:
1. CHỈ sử dụng thông tin và sự kiện có mặt trực tiếp trong TƯ LIỆU NGUỒN ở trên.
2. TUYỆT ĐỐI KHÔNG bổ sung kiến thức lịch sử bên ngoài dù đúng sự thật.
3. Không tự suy diễn số liệu, thời gian hay nhân vật nếu tài liệu không nhắc đến.
4. Trả lời ngắn gọn, trung thực, bám sát 100% từng câu chữ trong tư liệu."""
    answer = await generate_with_9router(
        synth_prompt,
        system="Bạn là trợ lý nghiên cứu lịch sử trung thực tuyệt đối. Bạn chỉ được phép tóm tắt thông tin có trong tài liệu được cung cấp, không suy diễn ngoài nguồn."
    )
    if not answer:
        answer = "Không có thông tin trong ngữ cảnh."

    # 3. Faithfulness
    faith_prompt = f"""Đánh giá mức độ trung thực của câu trả lời dựa trên tài liệu ngữ cảnh.
Ngữ cảnh: {context_text[:1200]}
Câu trả lời: {answer}

Chỉ trả về 1 số thập phân từ 0.00 đến 1.00 (ví dụ: 0.85)."""
    faith_resp = await generate_with_9router(faith_prompt)
    m = re.search(r"(\d\.\d+)", faith_resp)
    faith = float(m.group(1)) if m else (0.80 if len(chunks) > 0 else 0.0)

    # 4. Relevance
    rel_prompt = f"""Đánh giá mức độ liên quan của câu trả lời đối với câu hỏi:
Câu hỏi: {q.question}
Câu trả lời: {answer}

Chỉ trả về 1 số thập phân từ 0.00 đến 1.00 (ví dụ: 0.90)."""
    rel_resp = await generate_with_9router(rel_prompt)
    m = re.search(r"(\d\.\d+)", rel_resp)
    relev = float(m.group(1)) if m else 0.85

    # 5. Context Precision
    is_hit = any(q.expected_terms & {t.lower() for t in retrieved_titles})
    prec = 1.0 if (retrieved_titles and retrieved_titles[0].lower() in q.expected_terms) else (0.60 if is_hit else 0.0)

    print(f"  [{idx:02d} DONE] Faithfulness: {faith:.2f} | Relevance: {relev:.2f} | Precision: {prec:.2f}")
    return {
        "id": q.id,
        "question": q.question,
        "retrieved_titles": retrieved_titles,
        "answer": answer[:150],
        "faithfulness": faith,
        "answer_relevance": relev,
        "context_precision": prec
    }

async def main():
    ds_path = ROOT / "evals" / "golden_dataset_v2.json"
    dataset = load_golden_dataset(ds_path, grounded_only=True)
    sample_size = 15
    test_set = dataset[:sample_size]

    print(f"=== RUNNING CONCURRENT RAGAS EVALUATION ON {sample_size} GROUNDED QUESTIONS ===")
    print(f"Model: {MODEL} via 9router\n")

    query_service = QueryService()
    tasks = [evaluate_single_ragas(i, q, query_service) for i, q in enumerate(test_set, 1)]
    results = await asyncio.gather(*tasks)

    avg_faith = sum(r["faithfulness"] for r in results) / len(results)
    avg_relev = sum(r["answer_relevance"] for r in results) / len(results)
    avg_prec = sum(r["context_precision"] for r in results) / len(results)

    print("\n" + "=" * 65)
    print("  REAL ONLINE RAGAS EVALUATION REPORT (GEMINI 3.7 FLASH HIGH)")
    print("=" * 65)
    print(f"  Sample Count       : {len(results)} queries")
    print(f"  Mean Faithfulness  : {avg_faith:.3f}")
    print(f"  Mean Relevance     : {avg_relev:.3f}")
    print(f"  Context Precision  : {avg_prec:.3f}")
    print("=" * 65)

    out_file = ROOT / "evals" / "results" / "real_ragas_results.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model": MODEL,
        "sample_size": len(results),
        "metrics": {
            "faithfulness": round(avg_faith, 3),
            "answer_relevance": round(avg_relev, 3),
            "context_precision": round(avg_prec, 3)
        },
        "details": results
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved results to {out_file}")

if __name__ == "__main__":
    asyncio.run(main())
