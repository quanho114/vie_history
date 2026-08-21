#!/usr/bin/env python3
"""Discover + ingest ~100 NEW vi.wikipedia pages (1945–1975), excluding batch-1 titles.

Uses MediaWiki categories/search (real pages only). Skips templates, disambigs,
and any title already in seed JSON / approved DB documents.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
sys.path.insert(0, str(API_DIR))

from sqlalchemy import select, text  # noqa: E402

from app.core.database import async_session_factory  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.ingestion.service import IngestService  # noqa: E402

MW_API = "https://vi.wikipedia.org/w/api.php"
REST_SUMMARY = "https://vi.wikipedia.org/api/rest_v1/page/summary/{title}"
USER_AGENT = "HistoriAI-CorpusSeeder/1.1 (seminar research; contact@historiai.com)"

# Categories NOT fully mined in batch 1 / deeper expansion
SEED_CATEGORIES = [
    "Thể loại:Trận đánh trong Chiến tranh Việt Nam",
    "Thể loại:Chiến dịch quân sự Việt Nam",
    "Thể loại:Nhân vật Chiến tranh Việt Nam",
    "Thể loại:Tướng lĩnh Quân đội nhân dân Việt Nam",
    "Thể loại:Sư đoàn Quân đội nhân dân Việt Nam",
    "Thể loại:Lữ đoàn Quân đội nhân dân Việt Nam",
    "Thể loại:Chính trị gia Việt Nam Cộng hòa",
    "Thể loại:Chính trị gia Việt Nam Dân chủ Cộng hòa",
    "Thể loại:Tổng thống Việt Nam Cộng hòa",
    "Thể loại:Thủ tướng Việt Nam Cộng hòa",
    "Thể loại:Bộ trưởng Việt Nam Cộng hòa",
    "Thể loại:Đại sứ Việt Nam Cộng hòa",
    "Thể loại:Quân khu Việt Nam",
    "Thể loại:Vùng chiến thuật Việt Nam Cộng hòa",
    "Thể loại:Căn cứ quân sự tại Việt Nam",
    "Thể loại:Không quân Việt Nam Cộng hòa",
    "Thể loại:Hải quân Việt Nam Cộng hòa",
    "Thể loại:Không quân Nhân dân Việt Nam",
    "Thể loại:Hải quân Nhân dân Việt Nam",
    "Thể loại:Phong trào chống chiến tranh Việt Nam",
    "Thể loại:Vũ khí trong Chiến tranh Việt Nam",
    "Thể loại:Máy bay trong Chiến tranh Việt Nam",
    "Thể loại:Tàu chiến trong Chiến tranh Việt Nam",
    "Thể loại:Làng chiến lược",
    "Thể loại:Ấp chiến lược",
    "Thể loại:Thảm sát trong Chiến tranh Việt Nam",
    "Thể loại:Hội nghị quốc tế liên quan đến Việt Nam",
    "Thể loại:Hiệp định liên quan đến Việt Nam",
    "Thể loại:Lịch sử Sài Gòn",
    "Thể loại:Lịch sử Hà Nội",
    "Thể loại:Lịch sử Huế",
    "Thể loại:Tỉnh thành Việt Nam Cộng hòa",
    "Thể loại:Quân sự Hoa Kỳ trong Chiến tranh Việt Nam",
    "Thể loại:Đơn vị quân đội Hoa Kỳ trong Chiến tranh Việt Nam",
    "Thể loại:Tướng lĩnh Hoa Kỳ trong Chiến tranh Việt Nam",
    "Thể loại:Nhà báo Chiến tranh Việt Nam",
    "Thể loại:Phim về Chiến tranh Việt Nam",
    "Thể loại:Sách về Chiến tranh Việt Nam",
    "Thể loại:Chiến tranh Đông Dương lần thứ nhất",
    "Thể loại:Trận đánh trong Chiến tranh Đông Dương",
]

SEED_SEARCHES = [
    "chiến dịch 1951 1952 1953 Đông Dương",
    "trận đánh 1965 1966 1967 Việt Nam",
    "trận đánh 1968 1969 1970 1971 1972",
    "sư đoàn 304 308 312 316 320 325",
    "sư đoàn thủy quân lục chiến Việt Nam",
    "MACV CORDS Phoenix",
    "thảm sát Mỹ Lai Sơn Mỹ",
    "chiến dịch Linebacker Rolling Thunder",
    "chiến dịch Lam Sơn",
    "chiến dịch Tây Nguyên 1975",
    "chiến dịch Huế 1968",
    "chiến dịch Sài Gòn 1968",
    "tổng thống Việt Nam Cộng hòa",
    "tướng lĩnh QLVNCH",
    "tướng lĩnh QĐNDVN",
    "căn cứ Đà Nẵng Cam Ranh",
    "hiệp định sơ bộ 1946",
    "hội nghị Fontainebleau",
    "hội nghị Genève Đông Dương",
    "hội nghị Paris Việt Nam",
    "Mặt trận Tổ quốc",
    "đảng Dân chủ Việt Nam",
    "Việt Nam Quốc dân Đảng 1945",
    "Chính phủ liên hiệp 1946",
    "Cải cách ruộng đất miền Bắc",
    "Nhân Văn Giai Phẩm",
    "phong trào Phật giáo 1963",
    "đảo chính 1963 Diệm",
    "chiến dịch Mậu Thân 1968",
    "chiến dịch Xuân 1975",
    "không quân Mỹ B-52 Việt Nam",
    "hải chiến Hoàng Sa 1974",
    "hiệp định Paris 1973 ký kết",
    "ủy ban quốc tế kiểm soát",
    "vĩ tuyến 17",
    "Khu phi quân sự Việt Nam",
    "chiến dịch Điện Biên Phủ trên không",
    "Hà Nội 12 ngày đêm",
    "chiến dịch Quảng Trị 1972",
    "An Lộc 1972",
]

YEAR_RE = re.compile(r"\b(19[4-7]\d)\b")
SKIP_PREFIXES = ("Bản mẫu:", "Thể loại:", "Wikipedia:", "Tập tin:", "Portal:", "Chủ đề:")


def wiki_url(title: str) -> str:
    return f"https://vi.wikipedia.org/wiki/{quote(title.replace(' ', '_'), safe='()%')}"


def norm_title(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").strip()).casefold()


async def mw_get(client: httpx.AsyncClient, params: dict[str, Any]) -> dict[str, Any]:
    base = {"format": "json", "formatversion": "2"}
    r = await client.get(MW_API, params={**base, **params})
    r.raise_for_status()
    return r.json()


async def category_members(client: httpx.AsyncClient, category: str, limit: int = 250) -> list[str]:
    titles: list[str] = []
    cont: str | None = None
    while len(titles) < limit:
        params: dict[str, Any] = {
            "action": "query",
            "list": "categorymembers",
            "cmtitle": category,
            "cmtype": "page",
            "cmlimit": "50",
        }
        if cont:
            params["cmcontinue"] = cont
        data = await mw_get(client, params)
        for item in data.get("query", {}).get("categorymembers", []) or []:
            t = item.get("title")
            if t and not t.startswith(SKIP_PREFIXES):
                titles.append(t)
        cont = (data.get("continue") or {}).get("cmcontinue")
        if not cont:
            break
        await asyncio.sleep(0.12)
    return titles[:limit]


async def search_titles(client: httpx.AsyncClient, query: str, limit: int = 25) -> list[str]:
    data = await mw_get(
        client,
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srnamespace": "0",
            "srlimit": str(limit),
        },
    )
    out = []
    for hit in data.get("query", {}).get("search", []) or []:
        t = hit.get("title")
        if t and not t.startswith(SKIP_PREFIXES):
            out.append(t)
    return out


async def verify_title(client: httpx.AsyncClient, title: str) -> dict[str, Any] | None:
    if title.startswith(SKIP_PREFIXES):
        return None
    url = REST_SUMMARY.format(title=quote(title.replace(" ", "_"), safe="()%"))
    try:
        r = await client.get(url)
        if r.status_code >= 400:
            return None
        data = r.json()
        if data.get("type") in {"disambiguation"}:
            return None
        pageid = data.get("pageid")
        if not pageid:
            return None
        display = data.get("title") or title
        extract = data.get("extract") or ""
        years = [int(y) for y in YEAR_RE.findall(extract + " " + display)]
        in_scope = any(1945 <= y <= 1975 for y in years) or any(
            kw in (display + extract).lower()
            for kw in (
                "việt nam",
                "đông dương",
                "kháng chiến",
                "chiến tranh",
                "hiệp định",
                "cộng hòa",
                "việt minh",
                "mỹ",
                "pháp",
                "sài gòn",
                "hà nội",
                "giải phóng",
            )
        )
        return {
            "title": display,
            "pageid": pageid,
            "url": wiki_url(display),
            "extract": extract[:280],
            "years": years,
            "in_scope_hint": in_scope,
            "type": data.get("type"),
        }
    except Exception:
        return None


async def load_excluded_titles(seed_json: Path) -> set[str]:
    excluded: set[str] = set()
    if seed_json.exists():
        payload = json.loads(seed_json.read_text(encoding="utf-8"))
        pages = payload.get("pages") if isinstance(payload, dict) else payload
        for p in pages or []:
            if isinstance(p, dict) and p.get("title"):
                excluded.add(norm_title(str(p["title"])))
    # Also load any batch2 already written
    for path in (ROOT / "data" / "seed").glob("wiki_*verified*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            pages = payload.get("pages") if isinstance(payload, dict) else payload
            for p in pages or []:
                if isinstance(p, dict) and p.get("title"):
                    excluded.add(norm_title(str(p["title"])))
        except Exception:
            pass
    # DB titles
    try:
        async with async_session_factory() as db:
            r = await db.execute(text("SELECT title FROM documents WHERE title IS NOT NULL"))
            for (title,) in r.fetchall():
                if title:
                    excluded.add(norm_title(str(title)))
    except Exception as exc:
        print(f"[warn] could not load DB titles: {exc}")
    return excluded


async def discover_new(
    target: int,
    excluded: set[str],
) -> list[dict[str, Any]]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    verified: dict[str, dict[str, Any]] = {}
    async with httpx.AsyncClient(timeout=30.0, headers=headers, follow_redirects=True) as client:
        candidates: list[str] = []
        for cat in SEED_CATEGORIES:
            try:
                members = await category_members(client, cat, limit=200)
                print(f"[discover] {cat}: {len(members)}")
                candidates.extend(members)
            except Exception as exc:
                print(f"[discover] cat fail {cat}: {exc}")
            await asyncio.sleep(0.15)
        for q in SEED_SEARCHES:
            try:
                hits = await search_titles(client, q, limit=20)
                print(f"[discover] search '{q[:40]}': {len(hits)}")
                candidates.extend(hits)
            except Exception as exc:
                print(f"[discover] search fail {q}: {exc}")
            await asyncio.sleep(0.12)

        seen: set[str] = set()
        ordered: list[str] = []
        for t in candidates:
            key = norm_title(t)
            if not key or key in seen or key in excluded:
                continue
            if t.startswith(SKIP_PREFIXES):
                continue
            seen.add(key)
            ordered.append(t.strip())
        print(f"[discover] unique NEW candidates: {len(ordered)} (excluded={len(excluded)})")

        for i, title in enumerate(ordered, 1):
            if len(verified) >= target * 3:
                break
            info = await verify_title(client, title)
            if not info:
                continue
            key = norm_title(info["title"])
            if key in excluded or key in {norm_title(x) for x in verified}:
                continue
            if not info.get("in_scope_hint"):
                info["_soft"] = True
            verified[info["title"]] = info
            if len(verified) % 25 == 0:
                print(f"  verified pool={len(verified)} checked={i}")
            await asyncio.sleep(0.07)

    hard = [v for v in verified.values() if not v.get("_soft")]
    soft = [v for v in verified.values() if v.get("_soft")]
    # Prefer pages with years in 1945-1975
    hard.sort(key=lambda p: (0 if any(1945 <= y <= 1975 for y in (p.get("years") or [])) else 1, p["title"]))
    selected = hard[:target]
    if len(selected) < target:
        selected.extend(soft[: target - len(selected)])
    print(f"[discover] selected={len(selected)} hard={len(hard)} soft={len(soft)}")
    return selected


async def resolve_user_id(email: str | None) -> str:
    async with async_session_factory() as db:
        if email:
            result = await db.execute(select(User).where(User.email == email))
            user = result.scalar_one_or_none()
            if not user:
                raise SystemExit(f"User not found: {email}")
            return str(user.id)
        result = await db.execute(select(User).order_by(User.created_at.asc()).limit(1))
        user = result.scalar_one_or_none()
        if not user:
            raise SystemExit("No users in DB")
        return str(user.id)


async def ingest_pages(
    pages: list[dict[str, Any]],
    *,
    user_id: str,
    delay: float,
    limit: int | None,
) -> list[dict[str, Any]]:
    service = IngestService()
    results: list[dict[str, Any]] = []
    pages = pages[: limit or len(pages)]
    for i, page in enumerate(pages, 1):
        url = page["url"]
        title = page["title"]
        print(f"\n[{i}/{len(pages)}] {title}\n  {url}")
        t0 = time.perf_counter()
        try:
            async with async_session_factory() as db:
                job = await service.ingest_url(
                    db=db,
                    url=url,
                    user_id=user_id,
                    tags=["wiki", "seed", "1945-1975", "batch2"],
                )
                row = {
                    "title": title,
                    "url": url,
                    "status": job.status,
                    "stage": job.stage,
                    "document_id": job.document_id,
                    "error": job.error_message,
                    "seconds": round(time.perf_counter() - t0, 2),
                }
                results.append(row)
                print(f"  → {job.status}/{job.stage} doc={job.document_id} ({row['seconds']}s)")
                if job.error_message:
                    print(f"  err: {job.error_message[:180]}")
        except Exception as exc:
            results.append(
                {
                    "title": title,
                    "url": url,
                    "status": "exception",
                    "error": str(exc),
                    "seconds": round(time.perf_counter() - t0, 2),
                }
            )
            print(f"  → EXCEPTION {exc}")
        await asyncio.sleep(delay)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed 100 NEW wiki pages (batch 2)")
    parser.add_argument("--target", type=int, default=100)
    parser.add_argument("--discover-only", action="store_true")
    parser.add_argument("--ingest-only", type=Path, default=None)
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "data" / "seed" / "wiki_1945_1975_batch2_verified.json",
    )
    parser.add_argument(
        "--url-list",
        type=Path,
        default=ROOT / "data" / "seed" / "wiki_1945_1975_batch2_urls.txt",
    )
    parser.add_argument("--exclude-seed", type=Path, default=ROOT / "data" / "seed" / "wiki_1945_1975_verified.json")
    parser.add_argument("--user-email", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--delay", type=float, default=0.8)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)

    if args.ingest_only:
        payload = json.loads(args.ingest_only.read_text(encoding="utf-8"))
        pages = payload.get("pages") if isinstance(payload, dict) else payload
    else:
        excluded = asyncio.run(load_excluded_titles(args.exclude_seed))
        print(f"Excluded titles: {len(excluded)}")
        pages = asyncio.run(discover_new(args.target, excluded))
        payload = {
            "generated_by": "seed_wiki_batch2_100.py",
            "source": "vi.wikipedia.org MediaWiki + REST (verified, batch2)",
            "count": len(pages),
            "excluded_prior": len(excluded),
            "pages": pages,
        }
        args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        args.url_list.write_text("\n".join(p["url"] for p in pages) + "\n", encoding="utf-8")
        print(f"Wrote {len(pages)} pages → {args.out}")

    if args.discover_only:
        return

    async def _run() -> list[dict[str, Any]]:
        user_id = await resolve_user_id(args.user_email)
        print(f"Ingest as user={user_id}")
        return await ingest_pages(pages, user_id=user_id, delay=args.delay, limit=args.limit)

    results = asyncio.run(_run())
    ok = sum(1 for r in results if r.get("status") in {"done", "completed", "success"})
    # ingest job may use different status strings
    ok2 = sum(1 for r in results if r.get("document_id") and not r.get("error"))
    report_path = ROOT / "storage" / "reports" / f"wiki-seed-batch2-{int(time.time())}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps({"ok": ok, "ok_with_doc": ok2, "total": len(results), "results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nDone total={len(results)} ok_status={ok} with_doc={ok2}")
    print(f"Report: {report_path}")


if __name__ == "__main__":
    main()
