"""Read attached document content for direct LLM summarization (no vector search)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.logging import get_logger

logger = get_logger("attachment_reader")

# Keep prompt under typical context limits while staying useful.
_MAX_CHARS = 24_000


async def load_document_text(document_id: str) -> dict[str, Any]:
    """Load title + text for a document from markdown file and/or SQL chunks.

    Returns:
        {
          "document_id": str,
          "title": str,
          "text": str,
          "source": "markdown" | "chunks" | "mixed" | "empty",
          "chunk_count": int,
        }
    """
    from sqlalchemy import select

    from app.core.database import get_db_context
    from app.models.document import Document, DocumentChunk

    title = "Tài liệu đính kèm"
    markdown = ""
    chunks: list[str] = []
    source_url = None

    async with get_db_context() as db:
        doc_res = await db.execute(select(Document).where(Document.id == str(document_id)))
        document = doc_res.scalar_one_or_none()
        if document is None:
            return {
                "document_id": str(document_id),
                "title": title,
                "text": "",
                "source": "empty",
                "chunk_count": 0,
            }
        title = document.title or title
        source_url = document.source_url
        path = document.markdown_content_path
        if path and Path(path).is_file():
            try:
                markdown = Path(path).read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                logger.warning("attachment_markdown_read_failed", path=path, error=str(exc))

        chunk_res = await db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == str(document_id))
            .order_by(DocumentChunk.chunk_index)
            .limit(40)
        )
        for ch in chunk_res.scalars().all():
            content = (ch.content or "").strip()
            if content:
                chunks.append(content)

    if markdown.strip() and chunks:
        text = markdown.strip()
        src = "mixed"
    elif markdown.strip():
        text = markdown.strip()
        src = "markdown"
    elif chunks:
        text = "\n\n".join(chunks)
        src = "chunks"
    else:
        text = ""
        src = "empty"

    if len(text) > _MAX_CHARS:
        text = text[:_MAX_CHARS] + "\n\n[…đã cắt bớt vì file dài…]"

    return {
        "document_id": str(document_id),
        "title": title,
        "text": text,
        "source": src,
        "chunk_count": len(chunks),
        "source_url": source_url,
    }


def text_to_pseudo_chunks(doc: dict[str, Any], *, max_parts: int = 6) -> list[dict[str, Any]]:
    """Split document text into pseudo-chunks for synthesizer/citation markers."""
    text = (doc.get("text") or "").strip()
    if not text:
        return []
    # Prefer paragraph splits
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    if len(paras) <= 1:
        # hard split by size
        size = max(800, len(text) // max_parts)
        paras = [text[i : i + size].strip() for i in range(0, len(text), size) if text[i : i + size].strip()]
    paras = paras[:max_parts]
    out: list[dict[str, Any]] = []
    for i, p in enumerate(paras, start=1):
        out.append(
            {
                "chunk_id": f"att-{doc.get('document_id')}-{i}",
                "document_id": str(doc.get("document_id") or ""),
                "document_title": doc.get("title") or "Tài liệu đính kèm",
                "source_url": doc.get("source_url"),
                "section_title": f"Phần {i}",
                "content": p,
                "score": 1.0,
                "rerank_score": 1.0,
                "retrieval_score": 1.0,
                "source_type": "attachment_direct",
                "content_hash": f"att-{i}",
            }
        )
    return out
