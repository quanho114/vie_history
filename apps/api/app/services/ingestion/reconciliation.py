"""Deterministic reconciliation of PostgreSQL, Qdrant, and BM25 records."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class IndexRecord:
    """Identity and provenance fields shared by every retrieval store."""

    chunk_id: str
    content_hash: str | None
    revision_id: str | None
    embedding_version: str | None


@dataclass(frozen=True)
class ReconciliationReport:
    """Complete set and metadata comparison for one document."""

    document_id: str
    postgres_chunks: int
    qdrant_points: int
    bm25_documents: int
    missing_in_qdrant: list[str]
    unexpected_in_qdrant: list[str]
    missing_in_bm25: list[str]
    unexpected_in_bm25: list[str]
    duplicate_postgres_ids: list[str]
    duplicate_qdrant_ids: list[str]
    duplicate_bm25_ids: list[str]
    hash_mismatches: list[str]
    revision_mismatches: list[str]
    embedding_version_mismatches: list[str]
    status: str

    def to_dict(self) -> dict:
        return asdict(self)


def _duplicates(records: list[IndexRecord]) -> list[str]:
    counts = Counter(record.chunk_id for record in records)
    return sorted(chunk_id for chunk_id, count in counts.items() if count > 1)


def _by_id(records: list[IndexRecord]) -> dict[str, IndexRecord]:
    return {record.chunk_id: record for record in records}


def reconcile_records(
    document_id: str,
    expected: list[IndexRecord],
    qdrant: list[IndexRecord],
    bm25: list[IndexRecord],
) -> ReconciliationReport:
    """Compare index IDs and provenance without relying on count equality."""
    expected_by_id = _by_id(expected)
    qdrant_by_id = _by_id(qdrant)
    bm25_by_id = _by_id(bm25)
    expected_ids = set(expected_by_id)
    qdrant_ids = set(qdrant_by_id)
    bm25_ids = set(bm25_by_id)

    hash_mismatches: list[str] = []
    revision_mismatches: list[str] = []
    embedding_version_mismatches: list[str] = []
    for source, actual_by_id in (("qdrant", qdrant_by_id), ("bm25", bm25_by_id)):
        for chunk_id in sorted(expected_ids & set(actual_by_id)):
            wanted = expected_by_id[chunk_id]
            actual = actual_by_id[chunk_id]
            if wanted.content_hash != actual.content_hash:
                hash_mismatches.append(f"{source}:{chunk_id}")
            if wanted.revision_id != actual.revision_id:
                revision_mismatches.append(f"{source}:{chunk_id}")
            if wanted.embedding_version != actual.embedding_version:
                embedding_version_mismatches.append(f"{source}:{chunk_id}")

    duplicate_postgres_ids = _duplicates(expected)
    duplicate_qdrant_ids = _duplicates(qdrant)
    duplicate_bm25_ids = _duplicates(bm25)
    missing_in_qdrant = sorted(expected_ids - qdrant_ids)
    unexpected_in_qdrant = sorted(qdrant_ids - expected_ids)
    missing_in_bm25 = sorted(expected_ids - bm25_ids)
    unexpected_in_bm25 = sorted(bm25_ids - expected_ids)
    failures = any(
        (
            missing_in_qdrant,
            unexpected_in_qdrant,
            missing_in_bm25,
            unexpected_in_bm25,
            duplicate_postgres_ids,
            duplicate_qdrant_ids,
            duplicate_bm25_ids,
            hash_mismatches,
            revision_mismatches,
            embedding_version_mismatches,
        )
    )

    return ReconciliationReport(
        document_id=document_id,
        postgres_chunks=len(expected),
        qdrant_points=len(qdrant),
        bm25_documents=len(bm25),
        missing_in_qdrant=missing_in_qdrant,
        unexpected_in_qdrant=unexpected_in_qdrant,
        missing_in_bm25=missing_in_bm25,
        unexpected_in_bm25=unexpected_in_bm25,
        duplicate_postgres_ids=duplicate_postgres_ids,
        duplicate_qdrant_ids=duplicate_qdrant_ids,
        duplicate_bm25_ids=duplicate_bm25_ids,
        hash_mismatches=hash_mismatches,
        revision_mismatches=revision_mismatches,
        embedding_version_mismatches=embedding_version_mismatches,
        status="failed" if failures else "reconciled",
    )


class IndexReconciliationService:
    """Load live records from both indexes and compare them with PostgreSQL chunks."""

    def __init__(self, vector_search: Any, bm25: Any) -> None:
        self.vector_search = vector_search
        self.bm25 = bm25

    async def reconcile_document(
        self,
        document_id: str,
        chunks: list[Any],
    ) -> ReconciliationReport:
        expected = [
            IndexRecord(
                chunk_id=str(chunk.id),
                content_hash=chunk.content_hash,
                revision_id=chunk.revision_id,
                embedding_version=chunk.embedding_version,
            )
            for chunk in chunks
        ]
        qdrant_rows = await self.vector_search.records_for_document(document_id)
        bm25_rows = await self.bm25.records_for_document(document_id)
        qdrant = [IndexRecord(**row) for row in qdrant_rows]
        bm25 = [IndexRecord(**row) for row in bm25_rows]
        return reconcile_records(document_id, expected, qdrant, bm25)
