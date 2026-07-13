#!/usr/bin/env python3
"""Clean HistoriAI local document data store.

Default mode is a dry run. Use --execute to modify files/database. Removed
folders are moved into a timestamped backup under apps/api/storage/backups.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
sys.path.insert(0, str(API_DIR))
os.chdir(API_DIR)

import psycopg2  # noqa: E402
from psycopg2.extras import Json, RealDictCursor  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services.ingestion.cleaner import ContentCleaner  # noqa: E402
from app.services.ingestion.service import IngestService  # noqa: E402
from app.services.retrieval.vector_search import VectorSearch  # noqa: E402
from app.services.retrieval.index_identity import build_point_id  # noqa: E402


def validate_args(args: argparse.Namespace) -> None:
    """Destructive cleanup must rebuild and reconcile searchable state."""
    if args.execute and not args.reindex:
        raise ValueError("--execute requires --reindex to prevent stale search content")
    if args.reset_indexes and not args.reindex:
        raise ValueError("--reset-indexes requires --reindex")


def strip_frontmatter(markdown: str) -> str:
    if not markdown.startswith("---\n"):
        return markdown
    end = markdown.find("\n---", 4)
    if end == -1:
        return markdown
    return markdown[end + 4 :].lstrip()


def resolve_api_path(path_str: str | None) -> Path | None:
    if not path_str:
        return None
    path = Path(path_str)
    if not path.is_absolute():
        path = API_DIR / path
    return path.resolve()


def backup_and_move_folder(folder: Path, backup_dir: Path, execute: bool) -> str | None:
    if not folder.exists():
        return None
    target = backup_dir / "removed_folders" / folder.name
    if not execute:
        return str(target.relative_to(API_DIR))
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target = target.with_name(f"{target.name}-{datetime.now(timezone.utc).timestamp():.0f}")
    shutil.move(str(folder), str(target))
    return str(target.relative_to(API_DIR))


def db_connect():
    return psycopg2.connect(settings.SYNC_DATABASE_URL, cursor_factory=RealDictCursor)


def load_records(cleaner: ContentCleaner | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    print("cleanup: connecting database", file=sys.stderr, flush=True)
    with db_connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, title, status, source_url, canonical_url, source_type,
                   markdown_content_path, raw_content_path, metadata_json,
                   created_at, quality_score, detected_years, dynasty,
                   geographical_region
            FROM documents
            ORDER BY created_at, id
            """
        )
        documents = list(cur.fetchall())

    print(f"cleanup: loaded {len(documents)} db documents", file=sys.stderr, flush=True)
    records: list[dict[str, Any]] = []
    missing_artifact_documents: list[dict[str, Any]] = []
    for index, document in enumerate(documents, start=1):
        if index == 1 or index % 25 == 0:
            print(f"cleanup: reading artifact {index}/{len(documents)}", file=sys.stderr, flush=True)
        markdown_path = resolve_api_path(document["markdown_content_path"])
        raw_path = resolve_api_path(document["raw_content_path"])
        if markdown_path is None or not markdown_path.exists():
            missing_artifact_documents.append(document)
            continue
        original = markdown_path.read_text(encoding="utf-8", errors="replace")
        body = strip_frontmatter(original)
        cleaned = cleaner.clean_markdown(body) if cleaner else body
        if cleaner and document["title"] and not has_h1(cleaned):
            cleaned = f"# {document['title']}\n\n{cleaned}"
        records.append(
            {
                "document": document,
                "markdown_path": markdown_path,
                "raw_path": raw_path,
                "folder": markdown_path.parent,
                "cleaned_markdown": cleaned,
                "content_hash": IngestService.content_hash(cleaned),
            }
        )
    return records, missing_artifact_documents


def has_h1(markdown: str) -> bool:
    return any(line.startswith("# ") for line in markdown.splitlines())


def choose_canonical(records: list[dict[str, Any]]) -> dict[str, Any]:
    return sorted(
        records,
        key=lambda item: (
            item["document"]["status"] != "approved",
            -len(item["cleaned_markdown"]),
            item["document"]["created_at"] or datetime.max.replace(tzinfo=timezone.utc),
        ),
    )[0]


def chunk_payloads(service: IngestService, document: dict[str, Any], markdown: str) -> list[dict[str, Any]]:
    payloads = []
    document_metadata = document.get("metadata_json") or {}
    for payload in service.pipeline.chunk_text(markdown):
        content = payload["content"].strip()
        if not content:
            continue
        section_title = payload.get("title") or document_metadata.get("section_title")
        revision_id = str(document.get("revision_id") or document_metadata.get("content_hash"))
        content_hash = payload["content_hash"]
        payloads.append(
            {
                "id": build_point_id(document["id"], revision_id, payload["chunk_id"], content_hash),
                "document_id": document["id"],
                "chunk_index": payload["index"],
                "section_title": section_title,
                "content": content,
                "token_count": payload["token_count"],
                "revision_id": revision_id,
                "content_hash": content_hash,
                "section_path": payload["section_path"],
                "paragraph_ids": payload["paragraph_ids"],
                "char_start": payload["char_start"],
                "char_end": payload["char_end"],
                "token_start": payload["token_start"],
                "token_end": payload["token_end"],
                "chunk_metadata": {
                    "source_type": document["source_type"],
                    "mode": document_metadata.get("mode"),
                    "section_anchor": document_metadata.get("section_anchor"),
                    "title": document["title"],
                    "source_url": document["source_url"],
                    "canonical_url": document["canonical_url"],
                    "section_heading": section_title,
                    "heading_path": [document["title"], section_title] if section_title else [document["title"]],
                    "section_path": payload["section_path"],
                    "paragraph_ids": payload["paragraph_ids"],
                    "char_start": payload["char_start"],
                    "char_end": payload["char_end"],
                    "token_start": payload["token_start"],
                    "token_end": payload["token_end"],
                    "overlap_token_count": payload["overlap_token_count"],
                    "revision_id": revision_id,
                    "chunk_hash": content_hash,
                    "content_hash": document_metadata.get("content_hash"),
                    "char_count": len(content),
                    "token_count": payload["token_count"],
                },
            }
        )
    return payloads


async def reset_indexes() -> dict[str, Any]:
    result: dict[str, Any] = {"qdrant_reset": False, "meili_reset": False}
    try:
        vector = VectorSearch()
        await vector.connect()
        result["qdrant_reset"] = True
        result["qdrant_collection"] = vector.collection_name
    except Exception as exc:
        result["qdrant_error"] = str(exc)

    try:
        from app.services.retrieval.meilisearch_bm25 import get_meilisearch_bm25

        meili = await get_meilisearch_bm25()
        try:
            task = await meili.client.delete_index(meili.index_name)
            await meili.client.wait_for_task(task.task_uid, timeout_in_ms=30_000)
        except Exception:
            pass
        meili._initialized = False
        await meili.initialize()
        result["meili_reset"] = True
    except Exception as exc:
        result["meili_error"] = str(exc)
    return result


async def reindex_all(service: IngestService) -> dict[str, Any]:
    summary: dict[str, Any] = {"reindexed_documents": 0, "index_failures": []}
    with db_connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, title, source_url, canonical_url, source_type, metadata_json,
                   quality_score, detected_years, dynasty, geographical_region,
                   revision_id, reconciliation_status, reconciliation_report,
                   reconciled_at, is_truncated, status
            FROM documents
            ORDER BY created_at, id
            """
        )
        documents = list(cur.fetchall())
        for document in documents:
            cur.execute(
                """
                SELECT id, content, section_title, token_count, chunk_metadata,
                       revision_id, content_hash, section_path, paragraph_ids,
                       char_start, char_end, token_start, token_end,
                       embedding_model_id, embedding_dimension, embedding_version,
                       embedded_at
                FROM document_chunks
                WHERE document_id = %s
                ORDER BY chunk_index
                """,
                (document["id"],),
            )
            rows = list(cur.fetchall())
            doc_obj = SimpleNamespace(**document)
            chunks = [SimpleNamespace(**row) for row in rows]
            indexed = await service._index_chunks(doc_obj, chunks, None)
            passed = bool(chunks) and indexed.get("reconciled") is True
            for chunk in chunks:
                cur.execute(
                    """
                    UPDATE document_chunks
                    SET chunk_metadata = %s,
                        embedding_model_id = %s,
                        embedding_dimension = %s,
                        embedding_version = %s,
                        embedded_at = %s
                    WHERE id = %s
                    """,
                    (
                        Json(chunk.chunk_metadata),
                        chunk.embedding_model_id,
                        chunk.embedding_dimension,
                        chunk.embedding_version,
                        chunk.embedded_at,
                        chunk.id,
                    ),
                )
            cur.execute(
                """
                UPDATE documents
                SET status = %s,
                    metadata_json = %s,
                    reconciliation_status = %s,
                    reconciliation_report = %s,
                    reconciled_at = %s
                WHERE id = %s
                """,
                (
                    "approved" if passed else "index_failed",
                    Json(doc_obj.metadata_json),
                    doc_obj.reconciliation_status,
                    Json(doc_obj.reconciliation_report),
                    doc_obj.reconciled_at,
                    document["id"],
                ),
            )
            if passed:
                summary["reindexed_documents"] += 1
            else:
                summary["index_failures"].append(
                    {"document_id": document["id"], "title": document["title"], "indexed": indexed}
                )
        conn.commit()
    return summary


async def cleanup(args: argparse.Namespace) -> dict[str, Any]:
    print("cleanup: initializing", file=sys.stderr, flush=True)
    cleaner = ContentCleaner(min_content_length=0) if args.execute else None
    service = IngestService() if args.execute or args.reindex else None
    backup_dir = API_DIR / "storage" / "backups" / f"data_cleanup_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"

    records, missing_artifact_documents = load_records(cleaner)
    print(f"cleanup: grouping {len(records)} artifacts", file=sys.stderr, flush=True)
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        groups[record["content_hash"]].append(record)

    canonical_records = []
    duplicate_records = []
    for group_records in groups.values():
        canonical = choose_canonical(group_records)
        canonical_records.append(canonical)
        duplicate_records.extend(record for record in group_records if record is not canonical)

    referenced_folders = {record["folder"].resolve() for record in records}
    storage_dir = API_DIR / "storage" / "documents"
    all_folders = {path.resolve() for path in storage_dir.iterdir() if path.is_dir()}
    orphan_folders = sorted(all_folders - referenced_folders)

    manifest = {
        "execute": args.execute,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "db_documents_seen": len(records),
        "canonical_documents": len(canonical_records),
        "duplicate_db_documents": len(duplicate_records),
        "missing_artifact_db_documents": len(missing_artifact_documents),
        "orphan_storage_folders": len(orphan_folders),
        "backup_dir": str(backup_dir.relative_to(API_DIR)),
        "duplicates": [
            {
                "remove_document_id": record["document"]["id"],
                "remove_title": record["document"]["title"],
                "keep_document_id": choose_canonical(groups[record["content_hash"]])["document"]["id"],
                "content_hash": record["content_hash"],
            }
            for record in duplicate_records
        ],
        "missing_artifact_documents": [
            {
                "remove_document_id": document["id"],
                "remove_title": document["title"],
                "markdown_content_path": document["markdown_content_path"],
                "raw_content_path": document["raw_content_path"],
            }
            for document in missing_artifact_documents
        ],
        "orphan_folders": [str(path.relative_to(API_DIR)) for path in orphan_folders],
        "index_reset": None,
        "reindexed_documents": 0,
        "index_failures": [],
    }

    if not args.execute:
        return manifest

    assert service is not None
    backup_dir.mkdir(parents=True, exist_ok=True)
    (backup_dir / "manifest.pre.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print("cleanup: deleting stale/duplicate DB rows and moving duplicate folders", file=sys.stderr, flush=True)
    with db_connect() as conn, conn.cursor() as cur:
        for document in missing_artifact_documents:
            cur.execute("DELETE FROM document_chunks WHERE document_id = %s", (document["id"],))
            cur.execute("DELETE FROM documents WHERE id = %s", (document["id"],))
        for record in duplicate_records:
            cur.execute("DELETE FROM document_chunks WHERE document_id = %s", (record["document"]["id"],))
            cur.execute("DELETE FROM documents WHERE id = %s", (record["document"]["id"],))
            backup_and_move_folder(record["folder"], backup_dir, execute=True)
        conn.commit()

    print("cleanup: moving orphan folders", file=sys.stderr, flush=True)
    for folder in orphan_folders:
        backup_and_move_folder(folder, backup_dir, execute=True)

    print("cleanup: rewriting canonical artifacts and chunks", file=sys.stderr, flush=True)
    with db_connect() as conn, conn.cursor() as cur:
        for index, record in enumerate(canonical_records, start=1):
            if index == 1 or index % 25 == 0:
                print(f"cleanup: canonical rebuild {index}/{len(canonical_records)}", file=sys.stderr, flush=True)
            document = record["document"]
            raw_html = ""
            if record["raw_path"] and record["raw_path"].exists():
                raw_html = record["raw_path"].read_text(encoding="utf-8", errors="replace")
            metadata = dict(document.get("metadata_json") or {})
            metadata.update(
                {
                    "title": document["title"],
                    "source_url": document["source_url"],
                    "canonical_url": document["canonical_url"],
                    "source_type": document["source_type"],
                    "content_hash": record["content_hash"],
                    "raw_html_hash": service.content_hash(raw_html) if raw_html else None,
                    "canonical_url_hash": service.content_hash(document["canonical_url"] or document["source_url"] or document["id"]),
                    "hash_algorithm": "sha256_normalized_whitespace",
                    "fingerprint_version": "2026-07-03",
                    "crawl_at": metadata.get("crawl_at") or document["created_at"].isoformat(),
                    "data_quality_cleanup_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            cleaned = record["cleaned_markdown"]
            record["markdown_path"].write_text(
                service._markdown_with_frontmatter(cleaned, metadata, document["id"]),
                encoding="utf-8",
            )
            document_for_chunks = {**document, "metadata_json": metadata}
            chunks = chunk_payloads(service, document_for_chunks, cleaned)
            cur.execute("DELETE FROM document_chunks WHERE document_id = %s", (document["id"],))
            for chunk in chunks:
                cur.execute(
                    """
                    INSERT INTO document_chunks (
                        id, document_id, chunk_index, section_title, content,
                        token_count, chunk_metadata, revision_id, content_hash,
                        section_path, paragraph_ids, char_start, char_end,
                        token_start, token_end
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        chunk["id"],
                        chunk["document_id"],
                        chunk["chunk_index"],
                        chunk["section_title"],
                        chunk["content"],
                        chunk["token_count"],
                        Json(chunk["chunk_metadata"]),
                        chunk["revision_id"],
                        chunk["content_hash"],
                        Json(chunk["section_path"]),
                        chunk["paragraph_ids"],
                        chunk["char_start"],
                        chunk["char_end"],
                        chunk["token_start"],
                        chunk["token_end"],
                    ),
                )
            cur.execute(
                """
                UPDATE documents
                SET metadata_json = %s,
                    quality_score = %s,
                    markdown_content_path = %s,
                    raw_content_path = %s,
                    revision_id = %s,
                    canonical_text_hash = %s,
                    reconciliation_status = NULL,
                    reconciliation_report = NULL,
                    reconciled_at = NULL,
                    status = %s
                WHERE id = %s
                """,
                (
                    Json(metadata),
                    service._quality_score(cleaned, metadata),
                    str(record["markdown_path"].relative_to(API_DIR)),
                    str(record["raw_path"].relative_to(API_DIR)) if record["raw_path"] else None,
                    record["content_hash"],
                    record["content_hash"],
                    "embedding_pending" if args.reindex else "chunked",
                    document["id"],
                ),
            )
        conn.commit()

    if args.reindex:
        if args.reset_indexes:
            print("cleanup: resetting indexes", file=sys.stderr, flush=True)
            manifest["index_reset"] = await reset_indexes()
        print("cleanup: reindexing canonical documents", file=sys.stderr, flush=True)
        manifest.update(await reindex_all(service))

    (backup_dir / "manifest.post.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean HistoriAI document data store.")
    parser.add_argument("--execute", action="store_true", help="Apply cleanup. Default is dry-run.")
    parser.add_argument("--reindex", action="store_true", help="Reindex canonical documents after cleanup.")
    parser.add_argument("--reset-indexes", action="store_true", help="Ensure Qdrant and rebuild Meilisearch before reindex.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        validate_args(args)
    except ValueError as exc:
        parser.error(str(exc))

    report = asyncio.run(cleanup(args))
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
