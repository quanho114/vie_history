#!/usr/bin/env python3
"""Discover real vi.wikipedia pages (1945–1975 focus), verify, and ingest.

Does NOT invent fake links: every URL must pass MediaWiki + REST existence checks.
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

from sqlalchemy import select  # noqa: E402

from app.core.database import async_session_factory  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.ingestion.service import IngestService  # noqa: E402

MW_API = "https://vi.wikipedia.org/w/api.php"
REST_SUMMARY = "https://vi.wikipedia.org/api/rest_v1/page/summary/{title}"
USER_AGENT = "HistoriAI-CorpusSeeder/1.0 (seminar research; contact@historiai.com)"

# Curated categories that expand into real pages (not inventing titles).
SEED_CATEGORIES = [
    "Thể loại:Chiến tranh Việt Nam",
    "Thể loại:Chiến tranh Đông Dương",
    "Thể loại:Chiến tranh Đông Dương lần thứ nhất",
    "Thể loại:Chiến tranh Đông Dương lần thứ hai",
    "Thể loại:Lịch sử Việt Nam Cộng hòa",
    "Thể loại:Việt Nam Dân chủ Cộng hòa",
    "Thể loại:Chiến dịch quân sự Việt Nam",
    "Thể loại:Trận đánh trong Chiến tranh Việt Nam",
    "Thể loại:Hiệp định liên quan đến Việt Nam",
    "Thể loại:Nhân vật Chiến tranh Việt Nam",
    "Thể loại:Chính trị gia Việt Nam Cộng hòa",
    "Thể loại:Chính trị gia Việt Nam Dân chủ Cộng hòa",
    "Thể loại:Tướng lĩnh Quân đội nhân dân Việt Nam",
    "Thể loại:Sư đoàn Quân đội nhân dân Việt Nam",
    "Thể loại:Lịch sử Việt Nam thế kỷ 20",
]

# Search queries to fill gaps with real search hits.
SEED_SEARCHES = [
    "Cách mạng tháng Tám 1945",
    "Toàn quốc kháng chiến",
    "Chiến dịch Biên giới 1950",
    "Chiến dịch Hòa Bình",
    "Chiến dịch Tây Bắc",
    "Chiến dịch Điện Biên Phủ",
    "Hiệp định Genève 1954",
    "Việt Nam Cộng hòa",
    "Việt Nam Dân chủ Cộng hòa",
    "Ngô Đình Diệm",
    "Phong trào Đồng khởi",
    "Đường mòn Hồ Chí Minh",
    "Sự kiện Vịnh Bắc Bộ",
    "Tết Mậu Thân",
    "Việt hóa chiến tranh",
    "Hiệp định Paris 1973",
    "Chiến dịch Hồ Chí Minh",
    "30 tháng 4 năm 1975",
    "Võ Nguyên Giáp",
    "Hồ Chí Minh",
]

# Hand-picked titles known to be core 1945–1975 (verified via API before ingest).
CORE_TITLES = [
    "Cách mạng Tháng Tám",
    "Tuyên ngôn Độc lập (Việt Nam Dân chủ Cộng hòa)",
    "Toàn quốc kháng chiến",
    "Chiến dịch Việt Bắc",
    "Chiến dịch Biên giới thu đông 1950",
    "Chiến dịch Hòa Bình",
    "Chiến dịch Tây Bắc",
    "Chiến dịch Điện Biên Phủ",
    "Hiệp định Genève, 1954",
    "Hiệp định Genève 1954",
    "Việt Nam Dân chủ Cộng hòa",
    "Việt Nam Cộng hòa",
    "Quốc gia Việt Nam",
    "Ngô Đình Diệm",
    "Phong trào Đồng khởi",
    "Mặt trận Dân tộc Giải phóng miền Nam Việt Nam",
    "Đường Trường Sơn",
    "Đường mòn Hồ Chí Minh",
    "Sự kiện Vịnh Bắc Bộ",
    "Chiến tranh Việt Nam",
    "Kháng chiến chống Mỹ",
    "Sự kiện Tết Mậu Thân",
    "Việt Nam hóa chiến tranh",
    "Hiệp định Paris 1973",
    "Chiến dịch Hồ Chí Minh",
    "Sự kiện 30 tháng 4 năm 1975",
    "Hồ Chí Minh",
    "Võ Nguyên Giáp",
    "Phạm Văn Đồng",
    "Lê Duẩn",
    "Trường Chinh",
    "Nguyễn Văn Thiệu",
    "Nguyễn Cao Kỳ",
    "Dương Văn Minh",
    "Bảo Đại",
    "Henri Navarre",
    "Christian de Castries",
    "Quân đội nhân dân Việt Nam",
    "Quân lực Việt Nam Cộng hòa",
    "Việt Minh",
    "Đảng Lao động Việt Nam",
    "Hà Nội",
    "Sài Gòn",
    "Huế",
    "Điện Biên Phủ",
    "Khe Sanh",
    "Quảng Trị",
    "Tây Nguyên",
]

YEAR_RE = re.compile(r"\b(19[4-7]\d)\b")


def wiki_url(title: str) -> str:
    return f"https://vi.wikipedia.org/wiki/{quote(title.replace(' ', '_'), safe='()%')}"


async def mw_get(client: httpx.AsyncClient, params: dict[str, Any]) -> dict[str, Any]:
    base = {"format": "json", "formatversion": "2"}
    r = await client.get(MW_API, params={**base, **params})
    r.raise_for_status()
    return r.json()


async def category_members(client: httpx.AsyncClient, category: str, limit: int = 200) -> list[str]:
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
            if t and not t.startswith("Thể loại:"):
                titles.append(t)
        cont = (data.get("continue") or {}).get("cmcontinue")
        if not cont:
            break
        await asyncio.sleep(0.15)
    return titles[:limit]


async def search_titles(client: httpx.AsyncClient, query: str, limit: int = 20) -> list[str]:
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
    return [hit["title"] for hit in data.get("query", {}).get("search", []) or [] if hit.get("title")]


async def verify_title(client: httpx.AsyncClient, title: str) -> dict[str, Any] | None:
    """Return summary info if page exists; None if missing/disambig-empty."""
    url = REST_SUMMARY.format(title=quote(title.replace(" ", "_"), safe="()%"))
    try:
        r = await client.get(url)
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            return None
        data = r.json()
        # disambiguation / special
        ptype = data.get("type")
        if ptype in {"disambiguation"}:
            return None
        pageid = data.get("pageid")
        if not pageid:
            return None
        display = data.get("title") or title
        extract = data.get("extract") or ""
        # Soft scope filter: prefer pages mentioning mid-century years or known keywords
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
            )
        )
        return {
            "title": display,
            "pageid": pageid,
            "url": wiki_url(display),
            "extract": extract[:240],
            "years": years,
            "in_scope_hint": in_scope,
            "type": ptype,
        }
    except Exception:
        return None


async def discover_titles(target: int, prefer_scope: bool) -> list[dict[str, Any]]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    verified: dict[str, dict[str, Any]] = {}
    async with httpx.AsyncClient(timeout=30.0, headers=headers, follow_redirects=True) as client:
        # 1) Core titles first
        candidates: list[str] = list(CORE_TITLES)
        print(f"[discover] core titles: {len(CORE_TITLES)}")

        # 2) Categories
        for cat in SEED_CATEGORIES:
            try:
                members = await category_members(client, cat, limit=80)
                print(f"[discover] category {cat}: {len(members)} pages")
                candidates.extend(members)
            except Exception as exc:
                print(f"[discover] category fail {cat}: {exc}")
            await asyncio.sleep(0.2)

        # 3) Search fill
        for q in SEED_SEARCHES:
            try:
                hits = await search_titles(client, q, limit=15)
                print(f"[discover] search '{q}': {len(hits)}")
                candidates.extend(hits)
            except Exception as exc:
                print(f"[discover] search fail {q}: {exc}")
            await asyncio.sleep(0.15)

        # Dedup preserving order
        seen: set[str] = set()
        ordered: list[str] = []
        for t in candidates:
            key = t.strip().casefold()
            if not key or key in seen:
                continue
            seen.add(key)
            ordered.append(t.strip())

        print(f"[discover] unique candidates: {len(ordered)}")

        for i, title in enumerate(ordered, 1):
            if len(verified) >= target * 2:  # oversample then filter
                break
            info = await verify_title(client, title)
            if not info:
                print(f"  skip missing: {title}")
                continue
            if prefer_scope and not info.get("in_scope_hint") and title not in CORE_TITLES:
                # keep some overflow later only if short of target
                info["_soft"] = True
            verified[info["title"]] = info
            if i % 20 == 0:
                print(f"  verified {len(verified)} / checked {i}")
            await asyncio.sleep(0.08)

    # Prefer in-scope, then soft, cap to target
    hard = [v for v in verified.values() if not v.get("_soft")]
    soft = [v for v in verified.values() if v.get("_soft")]
    selected = hard[:target]
    if len(selected) < target:
        selected.extend(soft[: target - len(selected)])
    print(f"[discover] selected verified pages: {len(selected)} (hard={len(hard)} soft={len(soft)})")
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
            raise SystemExit("No users in DB — login/register once first.")
        return str(user.id)


async def ingest_pages(
    pages: list[dict[str, Any]],
    *,
    user_id: str,
    tags: list[str],
    limit: int | None,
    delay: float,
) -> list[dict[str, Any]]:
    service = IngestService()
    results: list[dict[str, Any]] = []
    pages = pages[: limit or len(pages)]
    for i, page in enumerate(pages, 1):
        url = page["url"]
        title = page["title"]
        print(f"\n[{i}/{len(pages)}] ingest {title}\n  {url}")
        t0 = time.perf_counter()
        try:
            async with async_session_factory() as db:
                job = await service.ingest_url(
                    db=db,
                    url=url,
                    user_id=user_id,
                    tags=tags,
                )
                results.append(
                    {
                        "title": title,
                        "url": url,
                        "status": job.status,
                        "stage": job.stage,
                        "document_id": job.document_id,
                        "error": job.error_message,
                        "seconds": round(time.perf_counter() - t0, 2),
                    }
                )
                print(
                    f"  → job={job.status} stage={job.stage} doc={job.document_id} "
                    f"({results[-1]['seconds']}s)"
                )
                if job.error_message:
                    print(f"  error: {job.error_message[:200]}")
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
    parser = argparse.ArgumentParser(description="Discover + verify + ingest real vi.wikipedia pages")
    parser.add_argument("--target", type=int, default=100, help="Number of verified pages to keep")
    parser.add_argument("--discover-only", action="store_true", help="Only write URL list, do not ingest")
    parser.add_argument("--ingest-only", type=Path, help="Ingest from existing verified JSON/txt")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "seed" / "wiki_1945_1975_verified.json")
    parser.add_argument("--url-list", type=Path, default=ROOT / "data" / "seed" / "wiki_1945_1975_urls.txt")
    parser.add_argument("--user-email", default=None, help="Owner user email (default: first user)")
    parser.add_argument("--limit", type=int, default=None, help="Max pages to ingest this run")
    parser.add_argument("--delay", type=float, default=1.0, help="Seconds between ingests (be kind to Wiki/API)")
    parser.add_argument("--no-scope-filter", action="store_true", help="Keep pages even without year/topic hints")
    args = parser.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)

    if args.ingest_only:
        path = args.ingest_only
        if path.suffix == ".json":
            pages = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(pages, dict) and "pages" in pages:
                pages = pages["pages"]
        else:
            pages = [
                {"title": line.strip(), "url": line.strip()}
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith("#")
            ]
            # normalize title from url
            for p in pages:
                if "wiki/" in p["url"]:
                    p["title"] = p["url"].rsplit("/wiki/", 1)[-1].replace("_", " ")
    else:
        pages = asyncio.run(
            discover_titles(target=args.target, prefer_scope=not args.no_scope_filter)
        )
        payload = {
            "generated_by": "seed_wiki_corpus_1945_1975.py",
            "source": "vi.wikipedia.org MediaWiki + REST summary (verified)",
            "count": len(pages),
            "pages": pages,
        }
        args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        args.url_list.write_text(
            "\n".join(p["url"] for p in pages) + "\n",
            encoding="utf-8",
        )
        print(f"\nWrote {len(pages)} verified URLs → {args.out}")
        print(f"Wrote URL list → {args.url_list}")

    if args.discover_only:
        return

    async def _run_ingest() -> list[dict[str, Any]]:
        # Single event loop for SQLAlchemy async engine + ingest jobs
        user_id = await resolve_user_id(args.user_email)
        print(f"Ingesting as user_id={user_id}")
        return await ingest_pages(
            pages,
            user_id=user_id,
            tags=["wiki", "seed", "1945-1975"],
            limit=args.limit,
            delay=args.delay,
        )

    results = asyncio.run(_run_ingest())
    report_path = ROOT / "storage" / "reports" / f"wiki-seed-ingest-{int(time.time())}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    ok = sum(1 for r in results if r.get("status") == "done")
    fail = len(results) - ok
    report = {"ok": ok, "fail": fail, "results": results}
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDone: ok={ok} fail={fail}")
    print(f"Report: {report_path}")


if __name__ == "__main__":
    main()
