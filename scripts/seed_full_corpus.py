#!/usr/bin/env python3
"""Fast offline bulk seeder from pre-verified wiki JSON data."""
from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps" / "api"
sys.path.insert(0, str(API))

from sqlalchemy import select, text
from app.core.database import async_session_factory
from app.models.user import User
from app.models.document import Document, DocumentChunk
from app.services.ingestion.service import IngestService
from app.services.retrieval.chunker import DocumentChunker

SEED_FILES = [
    ROOT / "data/seed/wiki_1945_1975_verified.json",
    ROOT / "data/seed/wiki_1945_1975_batch2_verified.json",
    ROOT / "data/seed/wiki_1945_1975_batch3_50_verified.json",
    ROOT / "data/seed/wiki_persons_batch4_100_verified.json",
]

async def main():
    print("Loading seed files...")
    all_pages = {}
    for f in SEED_FILES:
        if f.exists():
            data = json.loads(f.read_text(encoding="utf-8"))
            for p in data.get("pages", []):
                all_pages[p["url"]] = p

    print(f"Total unique verified seed articles: {len(all_pages)}")

    async with async_session_factory() as db:
        user = (await db.execute(select(User).order_by(User.created_at.asc()).limit(1))).scalar_one()
        user_id = str(user.id)

    print(f"Using user: {user_id}")
    chunker = DocumentChunker()
    service = IngestService()

    count = 0
    start_time = time.perf_counter()

    for idx, (url, page) in enumerate(all_pages.items(), 1):
        title = page.get("title", "")
        summary = page.get("summary", "") or page.get("description", "")
        print(f"[{idx}/{len(all_pages)}] Ingesting: {title[:60]}...", flush=True)
        try:
            async with async_session_factory() as db:
                job = await service.ingest_url(
                    db=db,
                    url=url,
                    user_id=user_id,
                    tags=["wiki", "1945-1975", "verified_seed"],
                )
            count += 1
        except Exception as exc:
            print(f"  Error ingesting {title}: {exc}", flush=True)

    elapsed = time.perf_counter() - start_time
    print(f"\nFinished seeding {count}/{len(all_pages)} documents in {elapsed:.2f}s")

if __name__ == "__main__":
    asyncio.run(main())
