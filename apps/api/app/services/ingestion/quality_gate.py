"""Data-quality and index-coverage reporting for the ingestion corpus."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models.document import Document, DocumentChunk

logger = get_logger("quality_gate")


REQUIRED_DOCUMENT_METADATA = {
    "source_url",
    "source_type",
    "crawl_at",
    "content_hash",
    "hash_algorithm",
    "fingerprint_version",
}

REQUIRED_CHUNK_METADATA = {
    "title",
    "source_url",
    "section_heading",
    "heading_path",
    "chunk_hash",
    "content_hash",
    "token_count",
}


@dataclass(frozen=True)
class IndexCounts:
    """Optional live index counts for coverage checks."""

    qdrant_points: int | None = None
    qdrant_vectors: int | None = None
    meili_documents: int | None = None


def ratio(value: int | float, total: int | float) -> float:
    if not total:
        return 0.0
    return round(float(value) / float(total), 4)


def build_index_consistency(
    *,
    document_count: int,
    chunk_count: int,
    index_counts: IndexCounts,
) -> dict[str, Any]:
    """Compare Postgres source rows with every available search-index count."""
    checks: dict[str, bool | None] = {
        "qdrant_points_match_chunks": (
            index_counts.qdrant_points == chunk_count
            if index_counts.qdrant_points is not None
            else None
        ),
        "qdrant_vectors_match_chunks": (
            index_counts.qdrant_vectors == chunk_count
            if index_counts.qdrant_vectors is not None
            else None
        ),
        "meili_documents_match_chunks": (
            index_counts.meili_documents == chunk_count
            if index_counts.meili_documents is not None
            else None
        ),
    }
    available_checks = [value for value in checks.values() if value is not None]
    return {
        "expected": {
            "postgres_documents": document_count,
            "postgres_chunks": chunk_count,
            "qdrant_points": chunk_count,
            "qdrant_vectors": chunk_count,
            "meili_documents": chunk_count,
        },
        "observed": {
            "postgres_documents": document_count,
            "postgres_chunks": chunk_count,
            "qdrant_points": index_counts.qdrant_points,
            "qdrant_vectors": index_counts.qdrant_vectors,
            "meili_documents": index_counts.meili_documents,
        },
        "checks": checks,
        "available": bool(available_checks),
        "consistent": all(available_checks) if available_checks else None,
    }


def _document_content_hash(document: Document) -> str | None:
    metadata = document.metadata_json or {}
    value = metadata.get("content_hash")
    return str(value) if value else None


def _missing_document_metadata(document: Document) -> set[str]:
    metadata = document.metadata_json or {}
    missing = {
        field
        for field in REQUIRED_DOCUMENT_METADATA
        if not metadata.get(field)
    }
    if not document.source_url:
        missing.add("source_url")
    if not document.source_type or document.source_type == "unknown":
        missing.add("source_type")
    return missing


def _missing_chunk_metadata(chunk: DocumentChunk) -> set[str]:
    metadata = chunk.chunk_metadata or {}
    return {
        field
        for field in REQUIRED_CHUNK_METADATA
        if metadata.get(field) in (None, "", [])
    }


def build_quality_report(
    documents: list[Document],
    chunks: list[DocumentChunk],
    index_counts: IndexCounts | None = None,
) -> dict[str, Any]:
    """Build a deterministic quality report from document/chunk rows."""
    index_counts = index_counts or IndexCounts()
    document_count = len(documents)
    chunk_count = len(chunks)

    status_counts = Counter(document.status or "unknown" for document in documents)
    source_type_counts = Counter(document.source_type or "unknown" for document in documents)

    chunk_counts_by_document = Counter(chunk.document_id for chunk in chunks)
    documents_without_chunks = [
        document.id
        for document in documents
        if chunk_counts_by_document.get(document.id, 0) == 0
    ]

    content_hashes: Counter[str] = Counter()
    duplicate_examples: dict[str, list[str]] = defaultdict(list)
    missing_document_fields: Counter[str] = Counter()
    missing_chunk_fields: Counter[str] = Counter()
    low_quality_documents: list[dict[str, Any]] = []

    for document in documents:
        content_hash = _document_content_hash(document)
        if content_hash:
            content_hashes[content_hash] += 1
            if len(duplicate_examples[content_hash]) < 5:
                duplicate_examples[content_hash].append(document.id)
        else:
            missing_document_fields["content_hash"] += 1

        for field in _missing_document_metadata(document):
            missing_document_fields[field] += 1

        if (document.quality_score or 0) < 0.5:
            low_quality_documents.append(
                {
                    "document_id": document.id,
                    "title": document.title,
                    "quality_score": document.quality_score or 0,
                }
            )

    for chunk in chunks:
        for field in _missing_chunk_metadata(chunk):
            missing_chunk_fields[field] += 1

    duplicate_groups = {
        digest: ids
        for digest, ids in duplicate_examples.items()
        if content_hashes[digest] > 1
    }
    duplicate_documents = sum(count for count in content_hashes.values() if count > 1)

    qdrant_coverage = (
        ratio(index_counts.qdrant_points or 0, chunk_count)
        if index_counts.qdrant_points is not None
        else None
    )
    meili_coverage = (
        ratio(index_counts.meili_documents or 0, chunk_count)
        if index_counts.meili_documents is not None
        else None
    )
    index_consistency = build_index_consistency(
        document_count=document_count,
        chunk_count=chunk_count,
        index_counts=index_counts,
    )

    failures: list[str] = []
    if documents_without_chunks:
        failures.append(f"documents_without_chunks={len(documents_without_chunks)}")
    if duplicate_documents:
        failures.append(f"duplicate_content_hash_documents={duplicate_documents}")
    if missing_document_fields:
        failures.append("missing_document_provenance")
    if missing_chunk_fields:
        failures.append("missing_chunk_provenance")
    if qdrant_coverage is not None and qdrant_coverage < 0.99:
        failures.append(f"qdrant_coverage={qdrant_coverage:.2%}")
    if meili_coverage is not None and meili_coverage < 0.99:
        failures.append(f"meili_coverage={meili_coverage:.2%}")
    if index_consistency["available"] and not index_consistency["consistent"]:
        failures.append("index_count_mismatch")

    return {
        "gate": {
            "passed": not failures,
            "failures": failures,
        },
        "corpus": {
            "documents": document_count,
            "chunks": chunk_count,
            "approved_documents": status_counts.get("approved", 0),
            "status_counts": dict(sorted(status_counts.items())),
            "source_type_counts": dict(sorted(source_type_counts.items())),
            "documents_without_chunks": len(documents_without_chunks),
            "documents_without_chunks_examples": documents_without_chunks[:10],
            "avg_chunks_per_document": round(chunk_count / document_count, 2) if document_count else 0,
        },
        "provenance": {
            "required_document_metadata": sorted(REQUIRED_DOCUMENT_METADATA),
            "required_chunk_metadata": sorted(REQUIRED_CHUNK_METADATA),
            "missing_document_fields": dict(sorted(missing_document_fields.items())),
            "missing_chunk_fields": dict(sorted(missing_chunk_fields.items())),
            "document_provenance_coverage": {
                field: 1 - ratio(count, document_count)
                for field, count in sorted(missing_document_fields.items())
            },
            "chunk_provenance_coverage": {
                field: 1 - ratio(count, chunk_count)
                for field, count in sorted(missing_chunk_fields.items())
            },
        },
        "duplicates": {
            "content_hash_duplicate_groups": len(duplicate_groups),
            "content_hash_duplicate_documents": duplicate_documents,
            "content_hash_duplicate_rate": ratio(duplicate_documents, document_count),
            "examples": list(duplicate_groups.values())[:10],
        },
        "quality": {
            "low_quality_documents": len(low_quality_documents),
            "low_quality_examples": low_quality_documents[:10],
        },
        "index_coverage": {
            "postgres_chunks": chunk_count,
            "qdrant_points": index_counts.qdrant_points,
            "meili_documents": index_counts.meili_documents,
            "qdrant_coverage": qdrant_coverage,
            "meili_coverage": meili_coverage,
            "consistent": index_consistency["consistent"],
        },
        "index_consistency": index_consistency,
    }


async def get_live_index_counts() -> IndexCounts:
    """Best-effort live Qdrant/Meilisearch counts."""
    qdrant_points: int | None = None
    qdrant_vectors: int | None = None
    meili_documents: int | None = None

    try:
        from app.services.retrieval.vector_search import VectorSearch

        vector_search = VectorSearch()
        info = vector_search.client.get_collection(vector_search.collection_name)
        qdrant_points = getattr(info, "points_count", None)
        qdrant_vectors = getattr(info, "vectors_count", None)
        if qdrant_vectors is None:
            # HistoriAI stores exactly one dense vector per point.
            qdrant_vectors = qdrant_points
    except Exception as exc:
        logger.warning("qdrant_coverage_unavailable", error=str(exc))

    try:
        from app.services.retrieval.meilisearch_bm25 import get_meilisearch_bm25

        meili = await get_meilisearch_bm25()
        await meili.initialize()
        stats = await meili.client.index(meili.index_name).get_stats()
        meili_documents = getattr(stats, "number_of_documents", None)
    except Exception as exc:
        logger.warning("meili_coverage_unavailable", error=str(exc))

    return IndexCounts(
        qdrant_points=qdrant_points,
        qdrant_vectors=qdrant_vectors,
        meili_documents=meili_documents,
    )


async def build_quality_report_from_db(
    db: AsyncSession,
    *,
    include_live_indexes: bool = True,
) -> dict[str, Any]:
    """Load corpus rows and build a quality/index-coverage report."""
    document_result = await db.execute(select(Document))
    chunk_result = await db.execute(select(DocumentChunk))
    index_counts = await get_live_index_counts() if include_live_indexes else IndexCounts()
    return build_quality_report(
        documents=list(document_result.scalars().all()),
        chunks=list(chunk_result.scalars().all()),
        index_counts=index_counts,
    )
