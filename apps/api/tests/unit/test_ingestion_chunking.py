"""Section-safe token-budget chunking invariants."""

from app.services.ingestion.pipeline import IngestionPipeline
from app.services.ingestion.chunker import whitespace_token_offsets
from app.core.config import settings


def _tokens(count: int, prefix: str = "tok") -> str:
    return " ".join(f"{prefix}{index}" for index in range(count))


def _token_list(chunk: dict) -> list[str]:
    return chunk["content"].split()


def _pipeline() -> IngestionPipeline:
    return IngestionPipeline(tokenizer=whitespace_token_offsets)


def test_chunk_size_80_is_a_hard_limit_with_zero_overlap() -> None:
    pipeline = _pipeline()
    markdown = "# Chiến dịch\n\n" + _tokens(205)

    chunks = pipeline.chunk_text(markdown, chunk_size=80, overlap=0, max_tokens=80, min_tokens=1)

    assert len(chunks) == 3
    assert all(len(_token_list(chunk)) <= 80 for chunk in chunks)


def test_zero_overlap_does_not_repeat_content() -> None:
    pipeline = _pipeline()
    markdown = "# Nội dung\n\n" + _tokens(170, "unique")

    chunks = pipeline.chunk_text(markdown, chunk_size=60, overlap=0, max_tokens=60, min_tokens=1)
    all_tokens = [token for chunk in chunks for token in _token_list(chunk)]

    assert all_tokens == _tokens(170, "unique").split()


def test_overlap_uses_exact_token_tail_not_paragraph_count() -> None:
    pipeline = _pipeline()
    markdown = "# Nội dung\n\n" + _tokens(145, "ov")

    chunks = pipeline.chunk_text(markdown, chunk_size=60, overlap=20, max_tokens=60, min_tokens=1)

    assert len(chunks) >= 3
    for previous, current in zip(chunks, chunks[1:]):
        assert _token_list(previous)[-20:] == _token_list(current)[:20]
        assert current["overlap_token_count"] == 20


def test_chunks_never_mix_sections() -> None:
    pipeline = _pipeline()
    markdown = (
        "# Tài liệu\n\n"
        "## Bối cảnh\n\n"
        + _tokens(45, "context")
        + "\n\n## Diễn biến\n\n"
        + _tokens(45, "event")
    )

    chunks = pipeline.chunk_text(markdown, chunk_size=80, overlap=10, max_tokens=80, min_tokens=1)

    assert {tuple(chunk["section_path"]) for chunk in chunks} == {
        ("Tài liệu", "Bối cảnh"),
        ("Tài liệu", "Diễn biến"),
    }
    assert all(not ({"context0", "event0"} <= set(_token_list(chunk))) for chunk in chunks)


def test_long_paragraph_is_split_to_hard_max() -> None:
    pipeline = _pipeline()
    markdown = "# Đoạn dài\n\n" + _tokens(231, "long")

    chunks = pipeline.chunk_text(markdown, chunk_size=70, overlap=10, max_tokens=75, min_tokens=1)

    assert len(chunks) >= 4
    assert all(chunk["token_count"] <= 75 for chunk in chunks)
    assert all(chunk["paragraph_ids"] == ["p0"] for chunk in chunks)


def test_non_overlap_ranges_recover_original_section_text() -> None:
    pipeline = _pipeline()
    body = _tokens(90, "first") + "\n\n" + _tokens(75, "second")
    markdown = "# Phục hồi\n\n" + body

    chunks = pipeline.chunk_text(markdown, chunk_size=60, overlap=15, max_tokens=60, min_tokens=1)
    recovered = " ".join(
        markdown[chunk["unique_char_start"] : chunk["char_end"]]
        for chunk in chunks
    )

    assert recovered.split() == body.split()


def test_source_offsets_point_to_exact_chunk_substring() -> None:
    pipeline = _pipeline()
    markdown = "# Nguồn\n\nĐoạn mở đầu.\n\n" + _tokens(95, "source")

    chunks = pipeline.chunk_text(markdown, chunk_size=50, overlap=10, max_tokens=50, min_tokens=1)

    for chunk in chunks:
        assert markdown[chunk["char_start"] : chunk["char_end"]] == chunk["content"]
        assert chunk["token_end"] - chunk["token_start"] == chunk["token_count"]


def test_chunk_ids_and_hashes_are_stable_for_unchanged_input() -> None:
    pipeline = _pipeline()
    markdown = "# Ổn định\n\n" + _tokens(130, "stable")

    first = pipeline.chunk_text(markdown, chunk_size=55, overlap=5, max_tokens=55, min_tokens=1)
    second = pipeline.chunk_text(markdown, chunk_size=55, overlap=5, max_tokens=55, min_tokens=1)

    assert [chunk["chunk_id"] for chunk in first] == [chunk["chunk_id"] for chunk in second]
    assert [chunk["content_hash"] for chunk in first] == [chunk["content_hash"] for chunk in second]


def test_token_budget_uses_injected_model_offsets_not_whitespace_count() -> None:
    def character_offsets(text: str) -> list[tuple[int, int]]:
        return [(index, index + 1) for index, char in enumerate(text) if not char.isspace()]

    pipeline = IngestionPipeline(tokenizer=character_offsets)
    markdown = "# Model tokens\n\nabcdefghij"

    chunks = pipeline.chunk_text(markdown, chunk_size=4, overlap=1, max_tokens=4, min_tokens=1)

    assert len(chunks) == 3
    assert [chunk["token_count"] for chunk in chunks] == [4, 4, 4]


def test_model_token_boundaries_do_not_split_words() -> None:
    markdown = "# Test\n\nabcdefgh ijklmnop qrstuvwx"
    body_start = markdown.index("abcdefgh")

    def subword_offsets(text: str) -> list[tuple[int, int]]:
        return [
            (body_start, body_start + 4),
            (body_start + 4, body_start + 8),
            (body_start + 9, body_start + 13),
            (body_start + 13, body_start + 17),
            (body_start + 18, body_start + 22),
            (body_start + 22, body_start + 26),
        ]

    chunks = IngestionPipeline(tokenizer=subword_offsets).chunk_text(
        markdown,
        chunk_size=3,
        overlap=1,
        max_tokens=4,
        min_tokens=1,
    )

    assert all(not chunk["content"].startswith(("efgh", "mnop", "uvwx")) for chunk in chunks)
    assert all(not chunk["content"].endswith(("abcd", "ijkl", "qrst")) for chunk in chunks)
    assert all(chunk["token_count"] <= 4 for chunk in chunks)


def test_hashing_backend_uses_hermetic_whitespace_tokenizer(monkeypatch) -> None:
    monkeypatch.setattr(settings, "EMBEDDING_BACKEND", "hashing")
    monkeypatch.setattr(
        "app.services.ingestion.chunker._load_tokenizer",
        lambda model_id: (_ for _ in ()).throw(AssertionError("network tokenizer loaded")),
    )

    chunks = IngestionPipeline().chunk_text(
        "# Test\n\n" + _tokens(10),
        chunk_size=5,
        overlap=0,
        max_tokens=5,
        min_tokens=1,
    )

    assert len(chunks) == 2
