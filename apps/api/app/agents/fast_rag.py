"""Single-pass Fast RAG prompt, citation contract, and deterministic fallback.

This module is intentionally independent from LangGraph. It is the default
runtime policy shared by both blocking and streaming orchestrator endpoints.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.agents.complexity_classifier import TOKEN_BUDGET

_MAX_CONTEXT_CHARS = 9_000
_MAX_CHUNK_CHARS = 1_800
_MAX_SOURCES = 6


@dataclass(frozen=True)
class FastRAGPrompt:
    system: str
    user: str
    max_tokens: int


@dataclass(frozen=True)
class GroundedAnswer:
    answer: str
    citations: list[dict[str, Any]]
    citation_validation_passed: bool
    used_source_indices: tuple[int, ...]
    extractive_fallback: bool = False


def _answer_instruction(query: str) -> tuple[str, int]:
    q = query.casefold()
    max_tokens = TOKEN_BUDGET.get("fast_rag", 450)
    if re.search(r"\b(năm nào|khi nào|bao giờ|ngày nào)\b", q):
        return (
            "Trả lời trực tiếp trong 1-2 câu. Nêu đúng mốc thời gian và citation; "
            "không mở rộng sang nội dung người dùng không hỏi.",
            min(max_tokens, 220),
        )
    if any(term in q for term in ("so sánh", "khác nhau", "giống nhau")):
        return (
            "So sánh theo 2-4 tiêu chí thực sự có trong nguồn. Nêu điểm giống, khác "
            "và giới hạn bằng chứng; mỗi ý có citation.",
            min(max_tokens, 650),
        )
    if any(term in q for term in ("diễn biến", "niên biểu", "trình tự", "mốc chính", "sự kiện chính")):
        return (
            "Trình bày theo thứ tự thời gian bằng bullet ngắn; không thêm nguyên nhân "
            "hay đánh giá nếu câu hỏi không yêu cầu.",
            min(max_tokens, 650),
        )
    if any(term in q for term in ("tại sao", "vì sao", "nguyên nhân", "ý nghĩa", "hệ quả", "đánh giá")):
        return (
            "Nêu kết luận ngắn, sau đó phân tích các nguyên nhân/hệ quả được nguồn hỗ "
            "trợ. Phân biệt dữ kiện với diễn giải và cite từng ý.",
            min(max_tokens, 700),
        )
    if any(term in q for term in ("là ai", "tiểu sử", "thân thế", "sự nghiệp", "vai trò của")):
        return (
            "Tóm tắt nhân vật, vai trò và các mốc chính có trong nguồn. Không suy đoán "
            "động cơ hoặc đánh giá khi nguồn không nêu.",
            min(max_tokens, 600),
        )
    return (
        "Trả lời đúng trọng tâm bằng đoạn ngắn hoặc bullet phù hợp với câu hỏi.",
        max_tokens,
    )


def focus_chunks_for_query(
    query: str, chunks: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Prefer a document explicitly named by the user without graph imports."""
    from app.services.retrieval.historical_utils import normalize_vietnamese_text

    normalize = lambda value: " ".join(normalize_vietnamese_text(value).split())
    normalized_query = normalize(query)
    focus_titles = {
        normalize(str(chunk.get("document_title") or ""))
        for chunk in chunks
        if len(normalize(str(chunk.get("document_title") or ""))) >= 8
        and normalize(str(chunk.get("document_title") or "")) in normalized_query
    }
    if not focus_titles:
        return chunks
    focused = [
        chunk
        for chunk in chunks
        if normalize(str(chunk.get("document_title") or "")) in focus_titles
    ]
    return focused or chunks

def build_fast_rag_prompt(query: str, chunks: list[dict[str, Any]]) -> FastRAGPrompt:
    """Build a compact evidence-only prompt with stable [Sn] source IDs and structural context."""
    from app.services.retrieval.contextual_retrieval import enrich_chunks_with_structural_context

    enriched = enrich_chunks_with_structural_context(chunks[:_MAX_SOURCES])
    blocks: list[str] = []
    used_chars = 0
    for index, chunk in enumerate(enriched, 1):
        content = re.sub(r"\s+", " ", str(chunk.get("content") or "")).strip()
        if not content:
            continue
        remaining = _MAX_CONTEXT_CHARS - used_chars
        if remaining <= 0:
            break
        content = content[: min(_MAX_CHUNK_CHARS, remaining)]
        used_chars += len(content)
        title = str(chunk.get("document_title") or "Tài liệu không tiêu đề")
        section = str(chunk.get("section_title") or "")
        url = str(chunk.get("source_url") or "")
        blocks.append(
            f"[S{index}]\nTiêu đề: {title}\nMục: {section}\nURL: {url}\nVăn bản: {content}"
        )

    instruction, max_tokens = _answer_instruction(query)
    context = "\n\n".join(blocks)
    system = (
        "Bạn là HistoriAI, trợ lý tra cứu lịch sử dựa trên bằng chứng. "
        "Chỉ được dùng dữ kiện có trong các nguồn [S1..Sn] được cung cấp. "
        "Mọi câu hoặc bullet chứa dữ kiện lịch sử cụ thể phải kết thúc bằng citation [Sn]. "
        "Không tạo citation ngoài phạm vi, không dùng kiến thức ngầm để lấp phần thiếu. "
        "Nếu nguồn thiếu hoặc mâu thuẫn, nói rõ giới hạn. Trả lời bằng tiếng Việt, "
        "ngắn gọn, học thuật, không emoji và không tiết lộ chain-of-thought."
    )
    user = (
        f"Câu hỏi: {query}\n\n"
        f"Nguồn bằng chứng:\n{context}\n\n"
        f"Yêu cầu trình bày: {instruction}"
    )
    return FastRAGPrompt(system=system, user=user, max_tokens=max_tokens)


def build_citations(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    citations: list[dict[str, Any]] = []
    for index, chunk in enumerate(chunks[:_MAX_SOURCES], 1):
        citations.append(
            {
                "source_index": index,
                "document_id": chunk.get("document_id", ""),
                "document_title": chunk.get("document_title") or "Tài liệu không tiêu đề",
                "source_url": chunk.get("source_url", ""),
                "chunk_id": chunk.get("chunk_id", ""),
                "section_title": chunk.get("section_title", ""),
                "excerpt": str(chunk.get("content") or "")[:180].strip(),
                "score": chunk.get("rerank_score", chunk.get("score", 0.0)),
            }
        )
    return citations


def citation_indices(answer: str) -> tuple[int, ...]:
    return tuple(sorted({int(value) for value in re.findall(r"\[S(\d+)\]", answer)}))


def _best_evidence_sentence(content: str) -> str:
    clean = re.sub(r"\s+", " ", content).strip()
    if not clean:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    for sentence in sentences:
        if 40 <= len(sentence) <= 360:
            return sentence
    return clean[:360].rstrip(" ,;:") + ("." if clean else "")


def _extractive_fallback(query: str, chunks: list[dict[str, Any]]) -> str:
    rows: list[str] = []
    for index, chunk in enumerate(chunks[:3], 1):
        sentence = _best_evidence_sentence(str(chunk.get("content") or ""))
        if sentence:
            rows.append(f"- {sentence} [S{index}]")
    if not rows:
        return "Mình chưa tìm thấy đủ bằng chứng trực tiếp để trả lời đáng tin cậy."
    return (
        "> **Tóm tắt:** Bản tổng hợp tự động chưa vượt qua kiểm tra citation; "
        "dưới đây là trích yếu trực tiếp từ nguồn.\n\n"
        "## Bằng chứng liên quan\n\n" + "\n\n".join(rows)
    )


def ground_answer(
    answer: str,
    query: str,
    chunks: list[dict[str, Any]],
    *,
    repair_invalid: bool,
) -> GroundedAnswer:
    """Validate markers, select only cited cards, optionally use extractive fallback."""
    citations = build_citations(chunks)
    used = citation_indices(answer)
    valid = bool(used) and all(1 <= index <= len(citations) for index in used)
    extractive_fallback = False

    if not valid and repair_invalid:
        answer = _extractive_fallback(query, chunks)
        used = citation_indices(answer)
        valid = bool(used) and all(1 <= index <= len(citations) for index in used)
        extractive_fallback = True

    selected = [citation for citation in citations if citation["source_index"] in used] if valid else []
    return GroundedAnswer(
        answer=answer,
        citations=selected,
        citation_validation_passed=valid,
        used_source_indices=used if valid else (),
        extractive_fallback=extractive_fallback,
    )