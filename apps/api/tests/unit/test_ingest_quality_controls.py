"""Unit tests for ingestion data-quality controls."""

from types import SimpleNamespace

from app.models.document import Document, DocumentChunk
from app.services.ingestion.quality_gate import IndexCounts, build_quality_report
from app.services.ingestion.service import IngestService


class LoggableNamespace(SimpleNamespace):
    """Small stand-in for IngestJob in pure unit tests."""

    def add_log(self, message: str, level: str = "info") -> None:
        self.logs.append({"message": message, "level": level})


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


def test_index_gate_approves_only_when_vector_and_bm25_succeed() -> None:
    service = IngestService()
    document = SimpleNamespace(status="pending")
    job = LoggableNamespace(logs=[])

    passed = service._apply_index_gate(
        document=document,
        job=job,
        indexed={"vector": True, "bm25": True},
        chunks_count=3,
        source_label="Ingestion",
    )

    assert passed is True
    assert document.status == "approved"
    assert job.logs[-1]["level"] == "info"


def test_index_gate_blocks_approval_when_any_index_fails() -> None:
    service = IngestService()
    document = SimpleNamespace(status="pending")
    job = LoggableNamespace(logs=[])

    passed = service._apply_index_gate(
        document=document,
        job=job,
        indexed={"vector": True, "bm25": False},
        chunks_count=3,
        source_label="Ingestion",
    )

    assert passed is False
    assert document.status == "indexing_failed"
    assert job.logs[-1]["level"] == "warning"


def test_quality_report_passes_clean_corpus_with_full_index_coverage() -> None:
    document = Document(
        id="doc-1",
        title="Chiến dịch Điện Biên Phủ",
        source_url="https://example.test/doc",
        canonical_url="https://example.test/doc",
        source_type="article",
        status="approved",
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
    assert report["index_consistency"]["consistent"] is True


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
    assert report["index_consistency"]["consistent"] is False
