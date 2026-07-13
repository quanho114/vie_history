#!/usr/bin/env python3
"""Re-ingest the current corpus and reconcile both retrieval indexes."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
sys.path.insert(0, str(API_DIR))

from sqlalchemy import func, select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import async_session_factory  # noqa: E402
from app.models.document import Document, DocumentChunk  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.ingestion.service import IngestService  # noqa: E402


EXPECTED_CURRENT_CORPUS_DOCUMENTS = 5


def _id_digest(ids: list[str]) -> str:
    """Produce a stable digest for an ID set used to bind audit reports."""
    canonical = "\n".join(sorted(str(value) for value in ids))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_full_corpus_report(
    *,
    embedding: dict,
    document_ids: list[str],
    chunk_ids: list[str],
    qdrant: dict,
    bm25: dict,
    results: list[dict],
    max_chunk_tokens: int,
    ready: bool,
    failed_jobs: list[dict],
) -> dict:
    """Build the immutable report schema consumed by smoke and activation gates."""
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": {
            "type": "full_corpus",
            "expected_documents": EXPECTED_CURRENT_CORPUS_DOCUMENTS,
        },
        "embedding": embedding,
        "corpus": {
            "documents": len(document_ids),
            "chunks": len(chunk_ids),
            "document_ids_sha256": _id_digest(document_ids),
            "chunk_ids_sha256": _id_digest(chunk_ids),
        },
        "qdrant": qdrant,
        "bm25": bm25,
        "max_chunk_tokens": max_chunk_tokens,
        "failed_jobs": failed_jobs,
        "ready": ready,
        "results": results,
    }


def readiness_from_run(
    *,
    requested_document_ids: list[str] | None,
    document_ids: list[str],
    results: list[dict],
    max_chunk_tokens: int,
    chunk_limit: int,
) -> tuple[bool, list[dict]]:
    """Only a successful exact full-corpus run can publish a ready report."""
    failed_jobs = [
        result
        for result in results
        if result.get("job_status") not in {"done", "completed"}
        or result.get("error")
        or result.get("document_status") != "approved"
        or result.get("reconciliation_status") != "reconciled"
    ]
    full_scope = requested_document_ids is None
    exact_corpus = (
        len(document_ids) == EXPECTED_CURRENT_CORPUS_DOCUMENTS
        and len(set(document_ids)) == EXPECTED_CURRENT_CORPUS_DOCUMENTS
        and len(results) == EXPECTED_CURRENT_CORPUS_DOCUMENTS
    )
    ready = (
        full_scope
        and exact_corpus
        and not failed_jobs
        and max_chunk_tokens <= chunk_limit
    )
    return ready, failed_jobs


async def rebuild(document_ids: list[str] | None = None) -> dict:
    if settings.EMBEDDING_BACKEND == "hashing":
        raise RuntimeError("Hashing embeddings cannot rebuild a runtime corpus")

    service = IngestService()
    results: list[dict] = []
    async with async_session_factory() as db:
        statement = select(Document).order_by(Document.created_at, Document.id)
        if document_ids:
            statement = statement.where(Document.id.in_(document_ids))
        documents = list((await db.execute(statement)).scalars().all())
        fallback_user_id = (await db.execute(select(User.id).limit(1))).scalar_one_or_none()

        sources = [
            {
                "document_id": document.id,
                "url": document.canonical_url or document.source_url,
                "user_id": document.created_by or fallback_user_id,
                "tags": document.tags,
            }
            for document in documents
        ]
        for source in sources:
            if not source["url"] or not source["user_id"]:
                results.append({**source, "status": "failed", "error": "missing source URL or owner"})
                continue
            job = await service.ingest_url(
                db,
                url=source["url"],
                user_id=str(source["user_id"]),
                tags=source["tags"],
            )
            document = None
            if job.document_id:
                document = await db.get(Document, job.document_id)
            results.append(
                {
                    "document_id": job.document_id or source["document_id"],
                    "url": source["url"],
                    "job_status": job.status,
                    "job_stage": job.stage,
                    "error": job.error_message,
                    "document_status": document.status if document else None,
                    "reconciliation_status": document.reconciliation_status if document else None,
                    "reconciliation_report": document.reconciliation_report if document else None,
                }
            )

        selected_ids = [item["document_id"] for item in results if item.get("document_id")]
        document_rows = list(
            (
                await db.execute(select(Document).where(Document.id.in_(selected_ids)))
            ).scalars().all()
        ) if selected_ids else []
        chunk_rows = list(
            (
                await db.execute(
                    select(DocumentChunk.id, DocumentChunk.token_count).where(
                        DocumentChunk.document_id.in_(selected_ids)
                    )
                )
            ).all()
        ) if selected_ids else []
        chunk_count = len(chunk_rows)
        max_tokens = max((row.token_count or 0 for row in chunk_rows), default=0)
        approved_unreconciled = [
            document.id
            for document in document_rows
            if document.status == "approved" and document.reconciliation_status != "reconciled"
        ]
        approved_truncated = [
            document.id
            for document in document_rows
            if document.status == "approved" and document.is_truncated
        ]
        ready, failed_jobs = readiness_from_run(
            requested_document_ids=document_ids,
            document_ids=[str(document.id) for document in document_rows],
            results=results,
            max_chunk_tokens=int(max_tokens or 0),
            chunk_limit=settings.CHUNK_MAX_TOKENS,
        )
        ready = ready and not approved_unreconciled and not approved_truncated

    embedding = {
        "backend": settings.EMBEDDING_BACKEND,
        "model_id": settings.EMBEDDING_MODEL_ID,
        "dimension": settings.EMBEDDING_DIMENSION,
        "normalize": settings.EMBEDDING_NORMALIZE,
        "version": settings.EMBEDDING_VERSION,
        "collection": service.vector_search.collection_name,
    }
    try:
        qdrant_facts = {
            "collection": service.vector_search.collection_name,
            **await service.vector_search.describe_collection(),
        }
        if (
            qdrant_facts["points_count"] != chunk_count
            or qdrant_facts["dimension"] != settings.EMBEDDING_DIMENSION
        ):
            raise RuntimeError("Qdrant facts do not match the rebuilt corpus")
    except Exception as exc:
        qdrant_facts = {"collection": service.vector_search.collection_name, "error": str(exc)}
        failed_jobs.append({"stage": "qdrant_validation", "error": str(exc)})

    try:
        from app.services.retrieval.meilisearch_bm25 import get_meilisearch_bm25

        bm25_stats = await (await get_meilisearch_bm25()).get_index_stats()
        bm25_facts = {"documents_count": int(bm25_stats.get("doc_count", -1))}
        if bm25_facts["documents_count"] != chunk_count:
            raise RuntimeError("BM25 facts do not match the rebuilt corpus")
    except Exception as exc:
        bm25_facts = {"error": str(exc)}
        failed_jobs.append({"stage": "bm25_validation", "error": str(exc)})

    report = build_full_corpus_report(
        embedding=embedding,
        document_ids=[str(document.id) for document in document_rows],
        chunk_ids=[str(row.id) for row in chunk_rows],
        qdrant=qdrant_facts,
        bm25=bm25_facts,
        results=results,
        max_chunk_tokens=int(max_tokens or 0),
        ready=ready and not failed_jobs,
        failed_jobs=failed_jobs,
    )
    report["approved_unreconciled"] = approved_unreconciled
    report["approved_truncated"] = approved_truncated
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document-id", action="append", dest="document_ids")
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = asyncio.run(rebuild(args.document_ids))
    output = args.output or Path(
        f"storage/reports/reconciliation-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    )
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"Report: {output}")
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
