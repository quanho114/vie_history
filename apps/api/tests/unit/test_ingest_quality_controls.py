"""Unit tests for ingestion data-quality controls."""

from types import SimpleNamespace

import pytest

from app.models.document import Document, DocumentChunk
from app.services.ingestion.quality_gate import IndexCounts, build_quality_report
from app.services.ingestion.service import IngestService
from app.services.ingestion.reconciliation import IndexReconciliationService


class LoggableNamespace(SimpleNamespace):
    """Small stand-in for IngestJob in pure unit tests."""

    def add_log(self, message: str, level: str = "info") -> None:
        self.logs.append({"message": message, "level": level})


class FakeDB:
    def __init__(self) -> None:
        self.added = []

    async def execute(self, statement):
        return None

    async def flush(self) -> None:
        return None

    def add(self, value) -> None:
        self.added.append(value)

    async def commit(self) -> None:
        return None

    async def refresh(self, value) -> None:
        return None


def test_content_hash_is_stable_under_whitespace_changes() -> None:
    text_a = "Chiến dịch   Điện Biên Phủ\n\nnăm 1954"
    text_b = "Chiến dịch Điện Biên Phủ năm 1954"

    assert IngestService.content_hash(text_a) == IngestService.content_hash(text_b)


def test_document_fingerprint_metadata_includes_hash_version() -> None:
    service = IngestService()

    metadata = service._document_fingerprint_metadata(
        result={"url": "https://vi.wikipedia.org/wiki/Chiến_dịch_Điện_Biên_Phủ"},
        markdown="# Chiến dịch Điện Biên Phủ\n\nNội dung lịch sử.",
        html="<html>Nội dung lịch sử.</html>",
    )

    assert metadata["content_hash"]
    assert metadata["raw_html_hash"]
    assert metadata["canonical_url_hash"]
    assert metadata["hash_algorithm"] == "sha256_normalized_whitespace"
    assert metadata["fingerprint_version"]
    assert metadata["crawl_at"]


def test_markdown_with_frontmatter_adds_required_provenance_fields() -> None:
    service = IngestService()
    markdown = "# Chiến dịch Điện Biên Phủ\n\nNội dung lịch sử."
    metadata = {
        "title": "Chiến dịch Điện Biên Phủ",
        "source_url": "https://vi.wikipedia.org/wiki/Chiến_dịch_Điện_Biên_Phủ",
        "canonical_url": "https://vi.wikipedia.org/wiki/Chiến_dịch_Điện_Biên_Phủ",
        "source_type": "wikipedia",
        "crawl_at": "2026-07-03T00:00:00+00:00",
        "content_hash": "abc123",
    }

    result = service._markdown_with_frontmatter(markdown, metadata, "doc-1")

    assert result.startswith("---\n")
    assert 'document_id: "doc-1"' in result
    assert 'title: "Chiến dịch Điện Biên Phủ"' in result
    assert 'source_url: "https://vi.wikipedia.org/wiki/Chiến_dịch_Điện_Biên_Phủ"' in result
    assert 'content_hash: "abc123"' in result
    assert result.endswith(markdown)


@pytest.mark.asyncio
async def test_persisted_chunks_include_stable_full_provenance() -> None:
    service = IngestService()
    document = SimpleNamespace(
        id="00000000-0000-0000-0000-000000000001",
        title="Tài liệu",
        source_type="wikipedia",
        source_url="https://vi.wikipedia.org/wiki/Test",
        canonical_url="https://vi.wikipedia.org/wiki/Test",
        revision_id="rev-10",
        metadata_json={"content_hash": "document-hash", "revision_id": "rev-10"},
        status="chunked",
    )
    markdown = "# Tài liệu\n\n## Bối cảnh\n\n" + " ".join(f"tok{i}" for i in range(90))

    first = await service._persist_chunks(FakeDB(), document, markdown)
    second = await service._persist_chunks(FakeDB(), document, markdown)

    assert [chunk.id for chunk in first] == [chunk.id for chunk in second]
    chunk = first[0]
    assert chunk.revision_id == "rev-10"
    assert chunk.content_hash
    assert chunk.section_path == ["Tài liệu", "Bối cảnh"]
    assert chunk.paragraph_ids == ["p0"]
    assert chunk.char_start < chunk.char_end
    assert chunk.token_start < chunk.token_end
    assert chunk.chunk_metadata["source_url"] == document.source_url
    assert document.status == "embedding_pending"


@pytest.mark.asyncio
async def test_reconciliation_service_compares_live_index_records() -> None:
    expected_chunk = SimpleNamespace(
        id="chunk-1",
        content_hash="hash-1",
        revision_id="rev-1",
        embedding_version="v1",
    )

    class Adapter:
        async def records_for_document(self, document_id: str):
            return [
                {
                    "chunk_id": "chunk-1",
                    "content_hash": "hash-1",
                    "revision_id": "rev-1",
                    "embedding_version": "v1",
                }
            ]

    reconciler = IndexReconciliationService(Adapter(), Adapter())
    report = await reconciler.reconcile_document("doc-1", [expected_chunk])

    assert report.status == "reconciled"


def test_index_gate_approves_only_when_vector_and_bm25_succeed() -> None:
    service = IngestService()
    document = SimpleNamespace(status="pending")
    job = LoggableNamespace(logs=[])

    passed = service._apply_index_gate(
        document=document,
        job=job,
        indexed={"vector": True, "bm25": True, "reconciled": True},
        chunks_count=3,
        source_label="Ingestion",
    )

    assert passed is True
    assert document.status == "approved"
    assert job.logs[-1]["level"] == "info"


def test_index_gate_blocks_approval_without_reconciliation() -> None:
    service = IngestService()
    document = SimpleNamespace(status="pending")
    job = LoggableNamespace(logs=[])

    passed = service._apply_index_gate(
        document=document,
        job=job,
        indexed={"vector": True, "bm25": True, "reconciled": False},
        chunks_count=3,
        source_label="Ingestion",
    )

    assert passed is False
    assert document.status == "index_failed"
    assert job.logs[-1]["level"] == "warning"


def test_quality_report_passes_clean_corpus_with_full_index_coverage() -> None:
    document = Document(
        id="doc-1",
        title="Chiến dịch Điện Biên Phủ",
        source_url="https://example.test/doc",
        canonical_url="https://example.test/doc",
        source_type="article",
        status="approved",
        reconciliation_status="reconciled",
        quality_score=0.85,
        metadata_json={
            "source_url": "https://example.test/doc",
            "source_type": "article",
            "crawl_at": "2026-07-07T00:00:00+00:00",
            "content_hash": "doc-hash-1",
            "hash_algorithm": "sha256_normalized_whitespace",
            "fingerprint_version": "2026-07-03",
        },
    )
    chunk = DocumentChunk(
        id="chunk-1",
        document_id="doc-1",
        chunk_index=0,
        section_title="Bối cảnh",
        content="Nội dung lịch sử có nguồn rõ ràng.",
        token_count=8,
        chunk_metadata={
            "title": "Chiến dịch Điện Biên Phủ",
            "source_url": "https://example.test/doc",
            "section_heading": "Bối cảnh",
            "heading_path": ["Chiến dịch Điện Biên Phủ", "Bối cảnh"],
            "chunk_hash": "chunk-hash-1",
            "content_hash": "doc-hash-1",
            "token_count": 8,
            "section_path": ["Chiến dịch Điện Biên Phủ", "Bối cảnh"],
            "paragraph_ids": ["p0"],
            "char_start": 0,
            "char_end": 36,
            "token_start": 0,
            "token_end": 8,
            "revision_id": "rev-1",
        },
    )

    report = build_quality_report(
        documents=[document],
        chunks=[chunk],
        index_counts=IndexCounts(qdrant_points=1, meili_documents=1),
    )

    assert report["gate"]["passed"] is True
    assert report["corpus"]["documents"] == 1
    assert report["corpus"]["chunks"] == 1
    assert report["index_coverage"]["qdrant_coverage"] == 1.0
    assert report["index_coverage"]["meili_coverage"] == 1.0


def test_quality_report_fails_on_missing_provenance_duplicates_and_index_mismatch() -> None:
    documents = [
        Document(
            id="doc-1",
            title="Doc 1",
            source_url=None,
            source_type="unknown",
            status="pending",
            quality_score=0.1,
            metadata_json={"content_hash": "same-hash"},
        ),
        Document(
            id="doc-2",
            title="Doc 2",
            source_url=None,
            source_type="unknown",
            status="pending",
            quality_score=0.1,
            metadata_json={"content_hash": "same-hash"},
        ),
    ]
    chunks = [
        DocumentChunk(
            id="chunk-1",
            document_id="doc-1",
            chunk_index=0,
            content="Thiếu metadata chunk.",
            token_count=3,
            chunk_metadata={},
        )
    ]

    report = build_quality_report(
        documents=documents,
        chunks=chunks,
        index_counts=IndexCounts(qdrant_points=0, meili_documents=1),
    )

    assert report["gate"]["passed"] is False
    assert "documents_without_chunks=1" in report["gate"]["failures"]
    assert "duplicate_content_hash_documents=2" in report["gate"]["failures"]
    assert "missing_document_provenance" in report["gate"]["failures"]
    assert "missing_chunk_provenance" in report["gate"]["failures"]
    assert "qdrant_coverage=0.00%" in report["gate"]["failures"]
