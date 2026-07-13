"""Set- and metadata-based index reconciliation tests."""

from app.services.ingestion.reconciliation import IndexRecord, reconcile_records


def _record(
    chunk_id: str,
    *,
    content_hash: str = "hash-1",
    revision_id: str = "rev-1",
    embedding_version: str = "v1",
) -> IndexRecord:
    return IndexRecord(
        chunk_id=chunk_id,
        content_hash=content_hash,
        revision_id=revision_id,
        embedding_version=embedding_version,
    )


def test_missing_qdrant_point_fails_reconciliation() -> None:
    expected = [_record("c1"), _record("c2")]

    report = reconcile_records("doc-1", expected, [_record("c1")], expected)

    assert report.status == "failed"
    assert report.missing_in_qdrant == ["c2"]


def test_missing_bm25_document_fails_reconciliation() -> None:
    expected = [_record("c1"), _record("c2")]

    report = reconcile_records("doc-1", expected, expected, [_record("c1")])

    assert report.status == "failed"
    assert report.missing_in_bm25 == ["c2"]


def test_equal_counts_with_different_ids_fail() -> None:
    expected = [_record("c1"), _record("c2")]
    qdrant = [_record("c1"), _record("wrong")]

    report = reconcile_records("doc-1", expected, qdrant, expected)

    assert report.status == "failed"
    assert report.missing_in_qdrant == ["c2"]
    assert report.unexpected_in_qdrant == ["wrong"]


def test_hash_revision_and_embedding_mismatches_fail() -> None:
    expected = [_record("c1")]
    qdrant = [_record("c1", content_hash="wrong")]
    bm25 = [_record("c1", revision_id="wrong", embedding_version="v2")]

    report = reconcile_records("doc-1", expected, qdrant, bm25)

    assert report.status == "failed"
    assert report.hash_mismatches == ["qdrant:c1"]
    assert report.revision_mismatches == ["bm25:c1"]
    assert report.embedding_version_mismatches == ["bm25:c1"]


def test_duplicate_index_ids_fail() -> None:
    expected = [_record("c1")]

    report = reconcile_records("doc-1", expected, [_record("c1"), _record("c1")], expected)

    assert report.status == "failed"
    assert report.duplicate_qdrant_ids == ["c1"]


def test_matching_ids_and_metadata_reconcile() -> None:
    expected = [_record("c1"), _record("c2", content_hash="hash-2")]

    report = reconcile_records("doc-1", expected, list(reversed(expected)), expected)

    assert report.status == "reconciled"
    assert report.postgres_chunks == 2
    assert report.qdrant_points == 2
    assert report.bm25_documents == 2
    assert report.to_dict()["missing_in_qdrant"] == []
