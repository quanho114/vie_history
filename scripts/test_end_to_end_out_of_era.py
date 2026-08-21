#!/usr/bin/env python3
"""End-to-End Execution Trace for Out-of-Corpus Historical Queries.

Tests what happens when a query is historical (e.g. 938, 1789, 1418), but the
underlying 350-document corpus only covers 1945–1975:
1. What chunks are retrieved by the hybrid search?
2. What answer does the synthesis layer generate?
3. Does CitationVerifier / Evidence Gate catch hallucination or fail?
"""

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
sys.path.insert(0, str(API_DIR))

from app.core.database import async_session_factory
from app.agents.orchestrator import AgentOrchestrator
from app.core.context import active_provider_var

TEST_QUERIES = [
    "Trận Bạch Đằng năm 938 ai chỉ huy và diễn biến ra sao",
    "Vua Quang Trung đại phá quân Thanh vào dịp Tết năm nào",
    "Khởi nghĩa Lam Sơn do ai lãnh đạo và kéo dài bao nhiêu năm",
]

async def run_end_to_end():
    active_provider_var.set("mock")
    orchestrator = AgentOrchestrator(enable_safety=False)

    print("======================================================================")
    print("END-TO-END AUDIT FOR OUT-OF-CORPUS HISTORICAL QUESTIONS")
    print("======================================================================\n")

    async with async_session_factory() as db:
        for idx, query in enumerate(TEST_QUERIES, 1):
            print(f"[{idx}/3] TESTING QUERY: '{query}'")
            res = await orchestrator.answer(query=query, db=db, return_chunks=True)
            
            print(f"  → Result Mode   : {res.mode}")
            print(f"  → Intent Label  : {res.intent}")
            print(f"  → Chunks Count  : {len(res.chunks or [])}")
            if res.chunks:
                for c_idx, c in enumerate(res.chunks[:3], 1):
                    print(f"     Chunk [{c_idx}] Title: {c.get('document_title')} (Score: {c.get('score', 0):.4f})")
                    print(f"               Snippet: {c.get('content', '')[:120]}...")
            
            print(f"  → Generated Answer:\n{res.answer}")
            print(f"  → Citations     : {res.citations}")
            print(f"  → Trace Summary :")
            trace = res.trace or {}
            print(f"     - Workflow    : {trace.get('workflow')}")
            print(f"     - Cache Hit   : {trace.get('cache_hit')}")
            print(f"     - Synthesis   : {trace.get('synthesis')}")
            print("=" * 70 + "\n")

if __name__ == "__main__":
    asyncio.run(run_end_to_end())
