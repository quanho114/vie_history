"""Unit tests for ingestion chunk quality bounds."""

from app.services.ingestion.pipeline import IngestionPipeline


def _tokens(count: int, prefix: str = "tok") -> str:
    return " ".join(f"{prefix}{index}" for index in range(count))


def test_chunk_text_merges_tiny_leading_fragment(monkeypatch) -> None:
    monkeypatch.setattr("app.services.ingestion.pipeline.settings.CHUNK_MIN_TOKENS", 20)
    monkeypatch.setattr("app.services.ingestion.pipeline.settings.CHUNK_MAX_TOKENS", 80)
    monkeypatch.setattr("app.services.ingestion.pipeline.settings.CHUNK_OVERLAP_TOKENS", 0)
    pipeline = IngestionPipeline()
    markdown = "# Mở đầu\n" + _tokens(5, "intro") + "\n\n## Nội dung\n" + _tokens(35, "body")

    chunks = pipeline.chunk_text(markdown, chunk_size=80, overlap=0)

    assert chunks
    assert all(len(chunk["content"].split()) >= 20 for chunk in chunks)
    assert "intro0" in chunks[0]["content"]
    assert "body0" in chunks[0]["content"]


def test_chunk_text_splits_oversized_fragments(monkeypatch) -> None:
    monkeypatch.setattr("app.services.ingestion.pipeline.settings.CHUNK_MIN_TOKENS", 20)
    monkeypatch.setattr("app.services.ingestion.pipeline.settings.CHUNK_MAX_TOKENS", 120)
    monkeypatch.setattr("app.services.ingestion.pipeline.settings.CHUNK_OVERLAP_TOKENS", 10)
    pipeline = IngestionPipeline()
    markdown = "# Chiến dịch\n" + _tokens(260, "long")

    chunks = pipeline.chunk_text(markdown, chunk_size=120, overlap=10)

    assert len(chunks) >= 3
    assert all(len(chunk["content"].split()) <= 120 for chunk in chunks)
    assert all(len(chunk["content"].split()) >= 20 for chunk in chunks[:-1])


def test_chunk_text_keeps_single_unavoidable_short_chunk(monkeypatch) -> None:
    monkeypatch.setattr("app.services.ingestion.pipeline.settings.CHUNK_MIN_TOKENS", 80)
    monkeypatch.setattr("app.services.ingestion.pipeline.settings.CHUNK_MAX_TOKENS", 120)
    pipeline = IngestionPipeline()
    markdown = "# Ghi chú\n" + _tokens(12, "short")

    chunks = pipeline.chunk_text(markdown, chunk_size=120, overlap=0)

    assert len(chunks) == 1
    assert len(chunks[0]["content"].split()) == 12
