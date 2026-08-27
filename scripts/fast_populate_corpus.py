#!/usr/bin/env python3
"""Direct, high-speed seed population from pre-extracted wiki JSON data into Postgres & Meilisearch/Qdrant."""
from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps" / "api"
sys.path.insert(0, str(API))

from sqlalchemy import select, text
from app.core.database import async_session_factory
from app.models.user import User
from app.models.document import Document, DocumentChunk
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.retrieval.embedder import Embedder
from app.services.retrieval.vector_search import VectorSearch
from app.services.retrieval.meilisearch_bm25 import get_meilisearch_bm25

SEED_FILES = [
    ROOT / "data/seed/wiki_1945_1975_verified.json",
    ROOT / "data/seed/wiki_1945_1975_batch2_verified.json",
    ROOT / "data/seed/wiki_1945_1975_batch3_50_verified.json",
    ROOT / "data/seed/wiki_persons_batch4_100_verified.json",
    ROOT / "data/seed/wiki_gaps_batch5_34_verified.json",
]

async def main():
    print("Loading seed files...")
    all_pages = {}
    for f in SEED_FILES:
        if f.exists():
            data = json.loads(f.read_text(encoding="utf-8"))
            for p in data.get("pages", []):
                all_pages[p["url"]] = p

    print(f"Total unique verified articles to seed: {len(all_pages)}")

    async with async_session_factory() as db:
        user = (await db.execute(select(User).order_by(User.created_at.asc()).limit(1))).scalar_one()
        user_id = str(user.id)

        # Clean existing documents to allow clean re-population without duplicate constraint violation
        print("Cleaning up old documents before fresh population...")
        await db.execute(text("DELETE FROM document_chunks;"))
        await db.execute(text("DELETE FROM documents;"))
        await db.commit()

    chunker = IngestionPipeline()
    meili = await get_meilisearch_bm25()

    print("Populating database...")
    doc_count = 0
    chunk_count = 0
    start_time = time.perf_counter()

    async with async_session_factory() as db:
        for idx, (url, page) in enumerate(all_pages.items(), 1):
            title = page.get("title", "Lịch sử Việt Nam")
            extract = page.get("extract", "") or page.get("summary", "")
            years = page.get("years", [])
            
            # Content synthesis for chunking
            content = f"# {title}\n\n{extract}\n\n"
            if "description" in page and page["description"]:
                content += f"**Mô tả**: {page['description']}\n\n"

            doc = Document(
                id=str(uuid4()),
                title=title,
                source_url=url,
                canonical_url=url,
                source_domain="vi.wikipedia.org",
                source_type="wikipedia",
                summary=extract[:400] if extract else None,
                detected_years=years,
                status="approved",
                quality_score=0.95,
                created_by=user_id,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc)
            )
            db.add(doc)
            await db.flush()

            # Split into chunks
            raw_chunks = chunker.chunk_text(content)
            if not raw_chunks:
                raw_chunks = [{"content": content, "section_title": title, "token_count": len(content.split())}]

            for c_idx, rc in enumerate(raw_chunks):
                chunk = DocumentChunk(
                    id=str(uuid4()),
                    document_id=doc.id,
                    chunk_index=c_idx,
                    section_title=rc.get("section_title") or title,
                    content=rc.get("content", ""),
                    token_count=rc.get("token_count") or len(rc.get("content", "").split()),
                    chunk_metadata={"chunk_hash": str(uuid4()), "url": url}
                )
                db.add(chunk)
                chunk_count += 1
            
            doc_count += 1
            if idx % 50 == 0 or idx == len(all_pages):
                await db.commit()
                print(f"  [{idx}/{len(all_pages)}] Committed {doc_count} docs, {chunk_count} chunks...", flush=True)

    print(f"\nDB commit complete: {doc_count} docs, {chunk_count} chunks in {time.perf_counter() - start_time:.2f}s")
    print("Database population done. Run reset_search_indexes.py to re-index search engines.")

if __name__ == "__main__":
    asyncio.run(main())
