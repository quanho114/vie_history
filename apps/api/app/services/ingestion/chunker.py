"""Deterministic section-safe chunking with hard token budgets."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable
from uuid import UUID, uuid5


_CHUNK_NAMESPACE = UUID("222f1fc4-baf7-5e2f-8932-bd7b92846f7c")
_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*$", re.MULTILINE)
_TOKEN_RE = re.compile(r"\S+")
_BLANK_LINE_RE = re.compile(r"\n[ \t]*\n+")
_WHITESPACE_RE = re.compile(r"\s+")
CHUNKER_VERSION = "section-token-word-boundary-v2"


@dataclass(frozen=True)
class TextSpan:
    """One source-backed paragraph."""

    paragraph_id: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class SectionSpan:
    """A heading-bounded source range."""

    path: tuple[str, ...]
    char_start: int
    char_end: int
    paragraphs: tuple[TextSpan, ...]


@dataclass(frozen=True)
class TokenSpan:
    """A token and its exact source range."""

    index: int
    char_start: int
    char_end: int


TokenOffsetProvider = Callable[[str], list[tuple[int, int]]]


def whitespace_token_offsets(text: str) -> list[tuple[int, int]]:
    """Fast deterministic tokenizer used by isolated unit tests."""
    return [(match.start(), match.end()) for match in _TOKEN_RE.finditer(text)]


@lru_cache(maxsize=4)
def _load_tokenizer(model_id: str):
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(model_id, use_fast=True)
    if not tokenizer.is_fast:
        raise RuntimeError(f"Embedding tokenizer must support offset mappings: {model_id}")
    return tokenizer


def embedding_token_offsets(text: str, *, model_id: str) -> list[tuple[int, int]]:
    """Tokenize with the configured embedding model and retain source offsets."""
    encoded = _load_tokenizer(model_id)(
        text,
        add_special_tokens=False,
        return_attention_mask=False,
        return_offsets_mapping=True,
        verbose=False,
    )
    return [
        (int(start), int(end))
        for start, end in encoded["offset_mapping"]
        if int(end) > int(start)
    ]


def _trimmed_range(text: str, start: int, end: int) -> tuple[int, int] | None:
    value = text[start:end]
    left = len(value) - len(value.lstrip())
    right = len(value.rstrip())
    trimmed_start = start + left
    trimmed_end = start + right
    if trimmed_start >= trimmed_end:
        return None
    return trimmed_start, trimmed_end


def _paragraphs(text: str, start: int, end: int, first_id: int) -> tuple[tuple[TextSpan, ...], int]:
    spans: list[TextSpan] = []
    cursor = start
    paragraph_index = first_id
    for separator in _BLANK_LINE_RE.finditer(text, start, end):
        trimmed = _trimmed_range(text, cursor, separator.start())
        if trimmed:
            spans.append(TextSpan(f"p{paragraph_index}", *trimmed))
            paragraph_index += 1
        cursor = separator.end()
    trimmed = _trimmed_range(text, cursor, end)
    if trimmed:
        spans.append(TextSpan(f"p{paragraph_index}", *trimmed))
        paragraph_index += 1
    return tuple(spans), paragraph_index


def parse_sections(markdown: str) -> list[SectionSpan]:
    """Parse Markdown into non-overlapping heading sections with paragraph spans."""
    headings = list(_HEADING_RE.finditer(markdown))
    raw_sections: list[tuple[tuple[str, ...], int, int]] = []

    if not headings:
        raw_sections.append(((), 0, len(markdown)))
    else:
        if headings[0].start() > 0:
            raw_sections.append(((), 0, headings[0].start()))
        path: list[str] = []
        for index, heading in enumerate(headings):
            level = len(heading.group(1))
            title = heading.group(2).strip()
            path = path[: level - 1]
            path.append(title)
            content_end = headings[index + 1].start() if index + 1 < len(headings) else len(markdown)
            raw_sections.append((tuple(path), heading.end(), content_end))

    sections: list[SectionSpan] = []
    paragraph_index = 0
    for path, start, end in raw_sections:
        paragraphs, paragraph_index = _paragraphs(markdown, start, end, paragraph_index)
        if not paragraphs:
            continue
        sections.append(
            SectionSpan(
                path=path,
                char_start=paragraphs[0].char_start,
                char_end=paragraphs[-1].char_end,
                paragraphs=paragraphs,
            )
        )
    return sections


def _content_hash(text: str) -> str:
    normalized = _WHITESPACE_RE.sub(" ", text).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _is_word_char(value: str) -> bool:
    return value.isalnum() or value == "_"


def _is_word_boundary(text: str, offset: int) -> bool:
    if offset <= 0 or offset >= len(text):
        return True
    return not (_is_word_char(text[offset - 1]) and _is_word_char(text[offset]))


def _aligned_window_end(
    text: str,
    tokens: list[TokenSpan],
    *,
    start: int,
    target_end: int,
    max_end: int,
) -> int:
    """Choose the nearest word-ending token without exceeding the hard max."""
    for end in range(target_end, start, -1):
        if _is_word_boundary(text, tokens[end - 1].char_end):
            return end
    for end in range(target_end + 1, max_end + 1):
        if _is_word_boundary(text, tokens[end - 1].char_end):
            return end
    return max_end


def _aligned_overlap_start(
    text: str,
    tokens: list[TokenSpan],
    *,
    current_start: int,
    previous_end: int,
    desired_start: int,
) -> int:
    """Use the nearest valid word boundary while guaranteeing forward progress."""
    candidates = [
        index
        for index in range(current_start + 1, previous_end + 1)
        if index == len(tokens) or _is_word_boundary(text, tokens[index].char_start)
    ]
    if not candidates:
        return max(current_start + 1, desired_start)
    return min(candidates, key=lambda index: (abs(index - desired_start), index < desired_start))


def chunk_markdown(
    markdown: str,
    *,
    target_tokens: int,
    max_tokens: int,
    overlap_tokens: int,
    min_tokens: int,
    token_offsets: TokenOffsetProvider = whitespace_token_offsets,
) -> list[dict]:
    """Chunk each section independently while preserving exact source spans."""
    if target_tokens <= 0 or max_tokens <= 0:
        raise ValueError("Chunk token budgets must be positive")
    if overlap_tokens < 0:
        raise ValueError("Chunk overlap cannot be negative")
    target_tokens = min(target_tokens, max_tokens)
    if overlap_tokens >= target_tokens:
        raise ValueError("Chunk overlap must be smaller than the target token budget")
    min_tokens = max(1, min(min_tokens, max_tokens))

    all_tokens = [
        TokenSpan(index, start, end)
        for index, (start, end) in enumerate(token_offsets(markdown))
    ]
    document_hash = _content_hash(markdown)
    chunks: list[dict] = []

    for section in parse_sections(markdown):
        section_tokens = [
            token
            for token in all_tokens
            if token.char_start >= section.char_start and token.char_end <= section.char_end
        ]
        if not section_tokens:
            continue

        start = 0
        previous_end = 0
        while start < len(section_tokens):
            target_end = min(start + target_tokens, len(section_tokens))
            max_end = min(start + max_tokens, len(section_tokens))
            end = _aligned_window_end(
                markdown,
                section_tokens,
                start=start,
                target_end=target_end,
                max_end=max_end,
            )
            remaining = len(section_tokens) - end
            if 0 < remaining < min_tokens and len(section_tokens) - start <= max_tokens:
                end = len(section_tokens)

            token_window = section_tokens[start:end]
            first_token = token_window[0]
            last_token = token_window[-1]
            char_start = first_token.char_start
            char_end = last_token.char_end
            content = markdown[char_start:char_end]
            content_hash = _content_hash(content)
            overlap_count = max(0, previous_end - start)
            unique_start = start + overlap_count
            unique_char_start = section_tokens[unique_start].char_start
            paragraph_ids = [
                paragraph.paragraph_id
                for paragraph in section.paragraphs
                if paragraph.char_start < char_end and paragraph.char_end > char_start
            ]
            identity = (
                f"{document_hash}:{'/'.join(section.path)}:"
                f"{first_token.index}:{last_token.index + 1}:{content_hash}"
            )
            chunks.append(
                {
                    "index": len(chunks),
                    "chunk_id": str(uuid5(_CHUNK_NAMESPACE, identity)),
                    "title": section.path[-1] if section.path else None,
                    "section_path": list(section.path),
                    "paragraph_ids": paragraph_ids,
                    "content": content,
                    "content_hash": content_hash,
                    "char_start": char_start,
                    "char_end": char_end,
                    "unique_char_start": unique_char_start,
                    "token_start": first_token.index,
                    "token_end": last_token.index + 1,
                    "unique_token_start": section_tokens[unique_start].index,
                    "token_count": len(token_window),
                    "overlap_token_count": overlap_count,
                }
            )

            if end >= len(section_tokens):
                break
            previous_end = end
            start = _aligned_overlap_start(
                markdown,
                section_tokens,
                current_start=start,
                previous_end=end,
                desired_start=max(start + 1, end - overlap_tokens),
            )

    return chunks
