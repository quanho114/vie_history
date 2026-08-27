#!/usr/bin/env python3
"""Reset HistoriAI search indexes from cleaned Postgres chunks.

This script rebuilds both search indexes from the Postgres chunk table and then
checks that the index counts match the source of truth.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
# The API is usually launched from the repository root, while this script
# changes into apps/api for imports. Load the same runtime configuration first
# so rebuilds cannot silently use the model/dimension defaults.
load_dotenv(ROOT / ".env", override=False)
sys.path.insert(0, str(API_DIR))
os.chdir(API_DIR)

import psycopg2  # noqa: E402
from psycopg2.extras import RealDictCursor  # noqa: E402
from qdrant_client import QdrantClient  # noqa: E402
from qdrant_client.http import models  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services.retrieval.embedder import Embedder  # noqa: E402
from app.services.retrieval.meilisearch_bm25 import get_meilisearch_bm25  # noqa: E402
from app.services.retrieval.vector_search import VectorSearch  # noqa: E402


def db_connect():
    return psycopg2.connect(settings.SYNC_DATABASE_URL, cursor_factory=RealDictCursor)


def load_chunks() -> list[dict[str, Any]]:
    with db_connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                c.id,
                c.document_id,
                c.section_title,
                c.content,
                c.token_count,
                c.chunk_metadata,
                d.title AS document_title,
                d.source_url,
                d.quality_score,
                d.detected_years,
                d.project_id
            FROM document_chunks c
            JOIN documents d ON d.id = c.document_id
            ORDER BY d.created_at, c.chunk_index
            """
        )
        rows = list(cur.fetchall())

    chunks = []
    for row in rows:
        years = row.get("detected_years") or []
        chunks.append(
            {
                "id": row["id"],
                "document_id": row["document_id"],
                "document_title": row["document_title"],
                "section_title": row["section_title"],
                "content": row["content"],
                "year": years[0] if years else None,
                "source_url": row["source_url"],
                "quality_score": float(row["quality_score"] or 0),
                "project_id": str(row["project_id"]) if row.get("project_id") else None,
                "token_count": row["token_count"],
                "chunk_hash": (row.get("chunk_metadata") or {}).get("chunk_hash"),
                "content_hash": (row.get("chunk_metadata") or {}).get("content_hash"),
            }
        )
    return chunks


def reset_qdrant() -> dict[str, Any]:
    client = QdrantClient(url=settings.QDRANT_URL)
    collection_name = settings.QDRANT_COLLECTION
    names = [collection.name for collection in client.get_collections().collections]
    if collection_name in names:
        client.delete_collection(collection_name)
    client.create_collection(
        collection_name=collection_name,
        vectors_config=models.VectorParams(
            size=settings.QDRANT_VECTOR_SIZE,
            distance=models.Distance.COSINE,
        ),
    )
    info = client.get_collection(collection_name)
    return {
        "collection": collection_name,
        "vector_size": settings.QDRANT_VECTOR_SIZE,
        "points_count": info.points_count,
        "status": str(info.status),
    }


async def reset_meili(chunks: list[dict[str, Any]], batch_size: int) -> dict[str, Any]:
    meili = await get_meilisearch_bm25()
    try:
        task = await meili.client.delete_index_if_exists(meili.index_name)
        if hasattr(task, "task_uid"):
            await meili.client.wait_for_task(task.task_uid, timeout_in_ms=30_000)
    except Exception as exc:
        raise RuntimeError(f"Could not clear Meilisearch index {meili.index_name}: {exc}") from exc
    meili._initialized = False
    await meili.initialize()

    indexed = 0
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        documents = []
        for chunk in batch:
            chunk_id = str(chunk.get("id") or chunk.get("chunk_id", ""))
            documents.append({
                "chunk_id": chunk_id,
                "document_id": chunk.get("document_id", ""),
                "project_id": chunk.get("project_id") or "__shared__",
                "document_title": chunk.get("document_title", ""),
                "section_title": chunk.get("section_title"),
                "content": chunk.get("content", ""),
                "year": chunk.get("year"),
                "source_url": chunk.get("source_url"),
                "quality_score": chunk.get("quality_score", 0),
                "token_count": chunk.get("token_count"),
            })
        task = await meili.client.index(meili.index_name).add_documents(documents)
        await meili.client.wait_for_task(task.task_uid, timeout_in_ms=30_000)
        indexed += len(documents)
    stats = await meili.client.index(meili.index_name).get_stats()
    return {
        "index": meili.index_name,
        "expected_chunks": len(chunks),
        "indexed_chunks": indexed,
        "document_count": getattr(stats, "number_of_documents", None),
    }


async def embed_qdrant(chunks: list[dict[str, Any]], batch_size: int) -> dict[str, Any]:
    embedder = Embedder()
    vector_search = VectorSearch(vector_size=embedder.get_dimension())
    await vector_search.connect()

    indexed = 0
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        embeddings = await embedder.embed_async([chunk["content"] for chunk in batch])
        vectors = [
            (chunk["id"], embeddings[index].tolist())
            for index, chunk in enumerate(batch)
        ]
        payloads = [
            {
                "document_id": chunk["document_id"],
                "project_id": chunk.get("project_id") or "__shared__",
                "document_title": chunk["document_title"],
                "source_url": chunk["source_url"],
                "section_title": chunk["section_title"],
                "content": chunk["content"],
                "year": chunk["year"],
                "quality_score": chunk["quality_score"],
                "token_count": chunk["token_count"],
                "chunk_hash": chunk.get("chunk_hash"),
                "content_hash": chunk.get("content_hash"),
                "embedding_backend": settings.EMBEDDING_BACKEND,
                "embedding_model": settings.EMBEDDING_MODEL,
                "embedding_dim": embedder.get_dimension(),
            }
            for chunk in batch
        ]
        if await vector_search.upsert(vectors=vectors, payloads=payloads):
            indexed += len(batch)

    info = vector_search.client.get_collection(vector_search.collection_name)
    return {
        "collection": vector_search.collection_name,
        "embedding_backend": settings.EMBEDDING_BACKEND,
        "expected_chunks": len(chunks),
        "indexed_vectors": indexed,
        "points_count": info.points_count,
    }


async def read_live_index_counts() -> dict[str, int | None]:
    """Read both index counts without changing either index."""
    client = QdrantClient(url=settings.QDRANT_URL)
    info = client.get_collection(settings.QDRANT_COLLECTION)
    qdrant_points = getattr(info, "points_count", None)
    qdrant_vectors = getattr(info, "vectors_count", None) or qdrant_points

    meili = await get_meilisearch_bm25()
    await meili.initialize()
    stats = await meili.client.index(meili.index_name).get_stats()
    return {
        "qdrant_points": qdrant_points,
        "qdrant_vectors": qdrant_vectors,
        "meili_documents": getattr(stats, "number_of_documents", None),
    }


def update_document_status(status: str) -> None:
    with db_connect() as conn, conn.cursor() as cur:
        cur.execute("UPDATE documents SET status = %s", (status,))
        conn.commit()


def load_document_count() -> int:
    with db_connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS count FROM documents")
        return int(cur.fetchone()["count"])


async def main_async(args: argparse.Namespace) -> int:
    if args.all:
        args.qdrant = True
        args.qdrant_embed = True
        args.meili = True

    chunks = load_chunks()
    result: dict[str, Any] = {
        "postgres_documents": load_document_count(),
        "postgres_chunks": len(chunks),
        "qdrant": None,
        "qdrant_embed": None,
        "meili": None,
    }

    if args.qdrant:
        result["qdrant"] = reset_qdrant()
    if args.meili:
        result["meili"] = await reset_meili(chunks, args.batch_size)
    if args.qdrant_embed:
        result["qdrant_embed"] = await embed_qdrant(chunks, args.batch_size)

    live_counts = None
    if args.check or args.qdrant or args.qdrant_embed or args.meili:
        live_counts = await read_live_index_counts()
        result["consistency"] = live_counts

    meili_ok = live_counts is None or live_counts["meili_documents"] == len(chunks)
    qdrant_ok = live_counts is None or (
        live_counts["qdrant_points"] == len(chunks)
        and (
            live_counts["qdrant_vectors"] is None
            or live_counts["qdrant_vectors"] == len(chunks)
        )
    )
    if (args.qdrant_embed or args.meili or args.all) and meili_ok and qdrant_ok:
        update_document_status("approved")

    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    if args.check or args.qdrant or args.qdrant_embed or args.meili:
        if not meili_ok or not qdrant_ok:
            return 1
    if not args.qdrant and not args.qdrant_embed and not args.meili:
        return 0
    if not meili_ok or not qdrant_ok:
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset HistoriAI Qdrant/Meili indexes.")
    parser.add_argument("--qdrant", action="store_true", help="Reset Qdrant collection to empty.")
    parser.add_argument("--qdrant-embed", action="store_true", help="Embed and upsert Postgres chunks into Qdrant.")
    parser.add_argument("--meili", action="store_true", help="Reset and rebuild Meilisearch from Postgres chunks.")
    parser.add_argument("--all", action="store_true", help="Rebuild both indexes and verify exact counts.")
    parser.add_argument("--check", action="store_true", help="Only compare live indexes with Postgres chunks.")
    parser.add_argument("--batch-size", type=int, default=500)
    args = parser.parse_args()
    if not args.qdrant and not args.qdrant_embed and not args.meili and not args.all and not args.check:
        parser.error("Pass --all, --check, or one of the index operation flags")
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
