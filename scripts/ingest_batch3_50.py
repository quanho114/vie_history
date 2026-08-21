#!/usr/bin/env python3
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))
from sqlalchemy import select, text
from app.core.config import settings
from app.core.database import async_session_factory
from app.models.user import User
from app.services.ingestion.service import IngestService

async def main():
    pages = json.loads((ROOT/"data/seed/wiki_1945_1975_batch3_50_verified.json").read_text())["pages"]
    # exclude any already in DB
    async with async_session_factory() as db:
        existing = {(r[0] or "").strip().casefold() for r in (await db.execute(text("SELECT title FROM documents"))).fetchall()}
        user = (await db.execute(select(User).order_by(User.created_at.asc()).limit(1))).scalar_one()
        user_id = str(user.id)
    pages = [p for p in pages if p["title"].strip().casefold() not in existing]
    print("STORAGE", Path(settings.STORAGE_PATH).resolve(), flush=True)
    print("to_ingest", len(pages), "excluded_already_in_db", flush=True)
    service = IngestService()
    results = []
    for i, page in enumerate(pages, 1):
        title, url = page["title"], page["url"]
        print(f"[{i}/{len(pages)}] {title[:70]}", flush=True)
        t0 = time.perf_counter()
        try:
            async with async_session_factory() as db:
                job = await service.ingest_url(db=db, url=url, user_id=user_id, tags=["wiki","seed","1945-1975","batch3"])
            md = Path(settings.STORAGE_PATH).resolve()/"documents"/str(job.document_id or "")/"content.md"
            md_ok = md.exists() and md.stat().st_size > 100
            results.append({"title": title, "status": job.status, "doc": str(job.document_id), "md_ok": md_ok, "bytes": md.stat().st_size if md.exists() else 0, "sec": round(time.perf_counter()-t0,2), "err": job.error_message})
            print(f"  → {job.status} md_ok={md_ok} bytes={results[-1]['bytes']} {results[-1]['sec']}s", flush=True)
        except Exception as e:
            results.append({"title": title, "status": "exception", "err": str(e)})
            print("  EXC", e, flush=True)
        await asyncio.sleep(0.35)
    ok = sum(1 for r in results if r.get("md_ok"))
    report = ROOT/"storage/reports"/f"wiki-batch3-ingest-{int(time.time())}.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({"ok_md": ok, "total": len(results), "results": results}, ensure_ascii=False, indent=2))
    async with async_session_factory() as db:
        total = (await db.execute(text("SELECT count(*) FROM documents"))).scalar()
    print(f"DONE ok_md={ok}/{len(results)} total_docs={total} report={report}", flush=True)

if __name__ == "__main__":
    asyncio.run(main())
