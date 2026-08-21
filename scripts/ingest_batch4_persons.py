#!/usr/bin/env python3
"""Ingest batch4 historical persons — run from apps/api so STORAGE_PATH is correct."""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from sqlalchemy import select, text  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import async_session_factory  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.ingestion.service import IngestService  # noqa: E402


async def main() -> None:
    pages = json.loads(
        (ROOT / "data/seed/wiki_persons_batch4_100_verified.json").read_text(encoding="utf-8")
    )["pages"]
    async with async_session_factory() as db:
        existing = {
            (r[0] or "").strip().casefold()
            for r in (await db.execute(text("SELECT title FROM documents"))).fetchall()
        }
        user = (
            await db.execute(select(User).order_by(User.created_at.asc()).limit(1))
        ).scalar_one()
        user_id = str(user.id)
    pages = [p for p in pages if p["title"].strip().casefold() not in existing]
    print("STORAGE", Path(settings.STORAGE_PATH).resolve(), flush=True)
    print("to_ingest", len(pages), flush=True)

    service = IngestService()
    results: list[dict] = []
    for i, page in enumerate(pages, 1):
        title, url = page["title"], page["url"]
        print(f"[{i}/{len(pages)}] {title[:70]}", flush=True)
        t0 = time.perf_counter()
        try:
            async with async_session_factory() as db:
                job = await service.ingest_url(
                    db=db,
                    url=url,
                    user_id=user_id,
                    tags=["wiki", "seed", "1945-1975", "person", "batch4"],
                )
            md = (
                Path(settings.STORAGE_PATH).resolve()
                / "documents"
                / str(job.document_id or "")
                / "content.md"
            )
            md_ok = md.exists() and md.stat().st_size > 100
            results.append(
                {
                    "title": title,
                    "status": job.status,
                    "doc": str(job.document_id),
                    "md_ok": md_ok,
                    "bytes": md.stat().st_size if md.exists() else 0,
                    "sec": round(time.perf_counter() - t0, 2),
                    "err": job.error_message,
                }
            )
            print(
                f"  → {job.status} md_ok={md_ok} bytes={results[-1]['bytes']} {results[-1]['sec']}s",
                flush=True,
            )
        except Exception as exc:
            results.append({"title": title, "status": "exception", "err": str(exc)})
            print(f"  EXC {exc}", flush=True)
        await asyncio.sleep(0.3)

    ok = sum(1 for r in results if r.get("md_ok"))
    report = ROOT / "storage" / "reports" / f"wiki-batch4-persons-{int(time.time())}.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        json.dumps({"ok_md": ok, "total": len(results), "results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    async with async_session_factory() as db:
        total = (await db.execute(text("SELECT count(*) FROM documents"))).scalar()
    print(f"DONE ok_md={ok}/{len(results)} total_docs={total} report={report}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
