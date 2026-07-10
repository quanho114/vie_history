"""Ingestion Pipeline Orchestrator."""

import asyncio
import re

from typing import Any

from app.core.logging import get_logger
from app.core.config import settings
from app.services.ingestion.url_validator import URLValidator
from app.services.ingestion.extractor import ContentExtractor
from app.services.ingestion.cleaner import ContentCleaner
from app.services.ingestion.metadata_extractor import MetadataExtractor

logger = get_logger("ingestion_pipeline")


class IngestionPipeline:
    """
    Orchestrates the full URL ingestion pipeline.

    Steps:
    1. URL validation + SSRF check
    2. Content fetching
    3. Content extraction
    4. Cleaning
    5. Markdown conversion
    6. Metadata extraction
    7. Quality validation
    """

    def __init__(self):
        self.url_validator = URLValidator()
        self.extractor = ContentExtractor()
        self.cleaner = ContentCleaner()
        self.metadata_extractor = MetadataExtractor()
        from app.services.ingestion.wikipedia_parser import WikipediaParser
        self.wikipedia_parser = WikipediaParser()

    async def process_url(self, url: str, tags: list[str] | None = None) -> dict[str, Any]:
        """
        Process a URL through the full ingestion pipeline.

        Args:
            url: URL to ingest
            tags: Optional tags for the document

        Returns:
            Dict with processing results
        """
        logger.info("pipeline_start", url=url[:100])
        stages = []

        # Stage 1: URL Validation
        try:
            validation = self.url_validator.validate(url)
            if not validation["valid"]:
                return {
                    "success": False,
                    "error": validation["error"],
                    "stage": "url_validation",
                    "url": url,
                }
            url = validation["normalized"]
            stages.append("url_validation")
        except Exception as e:
            logger.error("url_validation_error", error=str(e))
            return {
                "success": False,
                "error": str(e),
                "stage": "url_validation",
                "url": url,
            }

        # Stage 2: Content Fetching
        raw_html = None
        _MAX_HTML_BYTES = 5 * 1024 * 1024   # 5 MB — skip articles larger than this
        _MAX_MARKDOWN_CHARS = 400_000         # ~400K chars — skip after conversion
        try:
            fetched = await self.extractor.fetch(url)
            raw_html = fetched["html"]

            # Reject oversized HTML immediately — markdownify on >5MB hangs the server
            if len(raw_html.encode("utf-8", errors="replace")) > _MAX_HTML_BYTES:
                size_mb = len(raw_html) / 1024 / 1024
                logger.warning("document_too_large_skipped", url=url[:100], size_mb=round(size_mb, 1))
                return {
                    "success": False,
                    "error": f"Document too large ({size_mb:.1f} MB > 5 MB limit) — skipped",
                    "stage": "fetching",
                    "url": url,
                    "skipped": True,
                }

            stages.append("fetching")
        except ValueError as e:
            return {
                "success": False,
                "error": str(e),
                "stage": "fetching",
                "url": url,
            }

        # Stage 3: Content Extraction
        extracted_text = None
        source_title = fetched.get("title", "") or ""
        try:
            loop = asyncio.get_running_loop()

            # Run all heavy synchronous CPU work in thread pool to keep event loop free
            cleaned_html = await loop.run_in_executor(None, self.cleaner.clean_html, raw_html)
            markdown = await loop.run_in_executor(None, self.cleaner.convert_to_markdown, cleaned_html)
            markdown = await loop.run_in_executor(None, self.cleaner.clean_markdown, markdown)

            # Reject if markdown is still too large after cleaning
            if len(markdown) > _MAX_MARKDOWN_CHARS:
                markdown = markdown[:_MAX_MARKDOWN_CHARS]
                logger.warning("markdown_truncated", url=url[:100], chars=len(markdown))

            # Restructure using LLM or specialize for Wikipedia
            is_wiki = "wikipedia.org" in url or fetched.get("source") == "wikipedia_api"
            if is_wiki:
                markdown = await self.wikipedia_parser.normalize_to_schema(source_title, markdown, url)
            else:
                markdown = await self.restructure_markdown_with_llm(source_title, markdown)

            extracted_text = markdown
            stages.append("extraction")
        except Exception as e:
            logger.error("extraction_error", error=str(e))
            return {
                "success": False,
                "error": f"Extraction failed: {str(e)}",
                "stage": "extraction",
                "url": url,
            }

        # Stage 4: Metadata Extraction
        metadata = {}
        try:
            is_wiki = "wikipedia.org" in url or fetched.get("source") == "wikipedia_api"
            if is_wiki:
                from app.services.ingestion.wikipedia_parser import parse_frontmatter
                fm_data, body_text = parse_frontmatter(extracted_text)
                if fm_data:
                    metadata = self.wikipedia_parser.map_frontmatter_to_metadata(fm_data, url)
            
            if not metadata:
                metadata = self.metadata_extractor.extract(
                    markdown=extracted_text,
                    title=source_title,
                    source_url=url,
                )
            if fetched.get("source_type"):
                metadata["source_type"] = fetched.get("source_type")
            if fetched.get("mode"):
                metadata["mode"] = fetched.get("mode")
            if fetched.get("section_title"):
                metadata["section_title"] = fetched.get("section_title")
            if fetched.get("section_anchor"):
                metadata["section_anchor"] = fetched.get("section_anchor")
            if fetched.get("warnings"):
                metadata["warnings"] = fetched.get("warnings")
            if tags:
                metadata["tags"] = list(set(metadata.get("tags", []) + tags))
            stages.append("metadata_extraction")
        except Exception as e:
            logger.error("metadata_error", error=str(e))
            # Continue with empty metadata

        # Stage 5: Quality Validation
        is_valid, error_msg = self.cleaner.validate_content(extracted_text)
        stages.append("quality_validation")

        if not is_valid:
            logger.warning("quality_check_failed", error=error_msg)
            return {
                "success": False,
                "error": error_msg,
                "stage": "quality_validation",
                "url": url,
            }

        # Stage 6: Source Type Detection
        source_type = self.extractor.detect_source_type(url, raw_html)
        metadata["source_type"] = source_type

        logger.info("pipeline_success", stages=stages, title=source_title[:50])

        return {
            "success": True,
            "url": url,
            "title": source_title,
            "markdown": extracted_text,
            "html": raw_html,
            "metadata": metadata,
            "stages": stages,
        }

    def chunk_text(
        self,
        markdown: str,
        chunk_size: int | None = None,
        overlap: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        Split markdown into chunks for indexing.

        Args:
            markdown: Markdown text to chunk
            chunk_size: Target chunk size in tokens
            overlap: Overlap between chunks

        Returns:
            List of chunk dicts with content and metadata
        """
        chunk_size = chunk_size or settings.CHUNK_SIZE_TOKENS
        overlap = overlap or settings.CHUNK_OVERLAP_TOKENS

        chunks = []
        sections = self._split_by_heading(markdown)

        current_chunk = []
        current_size = 0
        chunk_index = 0

        for section in sections:
            section_size = len(section["content"].split())
            section_title = section.get("title")

            # If single section is too large, split by paragraph
            if section_size > chunk_size // 4:
                paragraphs = section["content"].split("\n\n")
                for para in paragraphs:
                    para_size = len(para.split())

                    if current_size + para_size > chunk_size and current_chunk:
                        # Save current chunk
                        chunks.append({
                            "index": chunk_index,
                            "title": current_chunk[0].get("title") if current_chunk else None,
                            "content": "\n\n".join(c["text"] for c in current_chunk),
                        })
                        chunk_index += 1

                        # Start new chunk with overlap
                        overlap_texts = [c["text"] for c in current_chunk[-2:]]
                        current_chunk = []
                        for ot in overlap_texts:
                            current_chunk.append({
                                "title": section_title,
                                "text": ot,
                            })
                            current_size = len(ot.split())

                    current_chunk.append({
                        "title": section_title,
                        "text": para,
                    })
                    current_size += para_size
            else:
                # Add section to current chunk
                if current_size + section_size > chunk_size and current_chunk:
                    chunks.append({
                        "index": chunk_index,
                        "title": current_chunk[0].get("title") if current_chunk else None,
                        "content": "\n\n".join(c["text"] for c in current_chunk),
                    })
                    chunk_index += 1

                    # Overlap
                    overlap_texts = [c["text"] for c in current_chunk[-2:]]
                    current_chunk = []
                    for ot in overlap_texts:
                        current_chunk.append({
                            "title": section_title,
                            "text": ot,
                        })
                    current_size = sum(len(t.split()) for t in overlap_texts)

                current_chunk.append({
                    "title": section_title,
                    "text": section["content"],
                })
                current_size += section_size

        # Save last chunk
        if current_chunk:
            chunks.append({
                "index": chunk_index,
                "title": current_chunk[0].get("title") if current_chunk else None,
                "content": "\n\n".join(c["text"] for c in current_chunk),
            })

        return self._enforce_chunk_bounds(chunks, chunk_size)

    def _enforce_chunk_bounds(
        self,
        chunks: list[dict[str, Any]],
        chunk_size: int,
    ) -> list[dict[str, Any]]:
        """Split oversized chunks and merge tiny fragments for retrieval quality."""
        max_tokens = max(settings.CHUNK_MAX_TOKENS, chunk_size)
        min_tokens = max(1, settings.CHUNK_MIN_TOKENS)
        overlap = max(0, settings.CHUNK_OVERLAP_TOKENS)

        normalized: list[dict[str, Any]] = []
        for chunk in chunks:
            words = chunk["content"].split()
            if not words:
                continue
            if len(words) <= max_tokens:
                normalized.append({**chunk, "content": " ".join(words)})
                continue

            step = max(1, chunk_size - overlap)
            start = 0
            while start < len(words):
                window = words[start : start + chunk_size]
                if not window:
                    break
                normalized.append({
                    **chunk,
                    "content": " ".join(window),
                })
                if start + chunk_size >= len(words):
                    break
                start += step

        merged: list[dict[str, Any]] = []
        i = 0
        while i < len(normalized):
            chunk = {**normalized[i]}
            tokens = len(chunk["content"].split())
            if tokens < min_tokens and i + 1 < len(normalized):
                next_chunk = normalized[i + 1]
                combined = f"{chunk['content']}\n\n{next_chunk['content']}".strip()
                if len(combined.split()) <= max_tokens:
                    merged.append({**chunk, "content": combined})
                    i += 2
                    continue
            if tokens < min_tokens and merged:
                previous = merged[-1]
                combined = f"{previous['content']}\n\n{chunk['content']}".strip()
                if len(combined.split()) <= max_tokens:
                    previous["content"] = combined
                    i += 1
                    continue
            merged.append(chunk)
            i += 1

        if len(merged) >= 2 and len(merged[-1]["content"].split()) < min_tokens:
            tail = merged.pop()
            combined = f"{merged[-1]['content']}\n\n{tail['content']}".strip()
            if len(combined.split()) <= max_tokens:
                merged[-1]["content"] = combined
            else:
                merged.append(tail)

        return [
            {**chunk, "index": index}
            for index, chunk in enumerate(merged)
            if chunk["content"].strip()
        ]

    def _split_by_heading(self, markdown: str) -> list[dict[str, str]]:
        """Split markdown by headings."""
        lines = markdown.split("\n")
        sections = []
        current_section = {"title": None, "content": ""}

        for line in lines:
            # Check for heading
            heading_match = re.match(r"^(#{1,6})\s+(.+)$", line)
            if heading_match:
                # Save previous section
                if current_section["content"].strip():
                    sections.append(current_section)

                current_section = {
                    "title": heading_match.group(2).strip(),
                    "content": "",
                }
            else:
                current_section["content"] += line + "\n"

        # Save last section
        if current_section["content"].strip():
            sections.append(current_section)

        return sections

    async def restructure_markdown_with_llm(self, title: str, markdown: str) -> str:
        """
        Restructure already-cleaned markdown into polished academic prose using LLM.

        The pre-filtering stage in ContentCleaner.clean_markdown() handles boilerplate
        removal. This step focuses purely on:
          - Academic tone and prose quality
          - Logical section ordering  
          - Converting raw data clusters into Markdown tables
          - Filling any remaining structural gaps
        """
        try:
            from app.services.llm.client import get_llm_client, MockLLMClient
            llm = get_llm_client()
            if isinstance(llm, MockLLMClient) or len(markdown) <= 100:
                return markdown

            logger.info("llm_restructuring_start", title=title[:50])

            system_prompt = (
                "Bạn là một học giả lịch sử chuyên biên soạn tài liệu học thuật chuẩn.\n\n"
                "NHIỆM VỤ: Tái cấu trúc văn bản lịch sử đã được tiền xử lý thành bài viết học thuật hoàn chỉnh.\n\n"
                "QUY TẮC BẮT BUỘC:\n"
                "1. GIỮ NGUYÊN mọi sự kiện, ngày tháng, tên người, địa danh — không thêm, không bịa.\n"
                "2. CẤU TRÚC TIÊU ĐỀ: Dùng # cho tiêu đề bài, ## cho chương, ### cho mục.\n"
                "3. VĂN PHONG: Học thuật, trang trọng, trôi chảy. Không dùng từ thông tục.\n"
                "4. BẢNG BIỂU: Chuyển mọi dữ liệu so sánh (lực lượng, thương vong, niên đại) thành bảng Markdown.\n"
                "   Ví dụ: | Bên | Quân số | Tổn thất |\n"
                "5. LOẠI BỎ tàn dư boilerplate nếu còn: dòng '- x - t - s', 'Bài chi tiết:', 'Xem thêm:', icon portal.\n"
                "6. GỘP đoạn văn rời rạc cùng chủ đề thành đoạn mạch lạc.\n"
                "7. KHÔNG thêm lời dẫn, tiêu đề phụ 'Kết luận', hay bất kỳ nội dung nào ngoài bài.\n"
                "8. ĐẦU RA: Chỉ trả về nội dung Markdown thuần túy, bắt đầu bằng # Tiêu đề.\n"
            )

            prompt = (
                f"Tái cấu trúc tài liệu lịch sử sau thành bài học thuật chuẩn:\n\n"
                f"**Tiêu đề:** {title}\n\n"
                f"---\n\n"
                f"{markdown}"
            )

            structured_markdown = await llm.generate(
                prompt=prompt,
                system=system_prompt,
                max_tokens=8000,
            )
            if structured_markdown and len(structured_markdown.strip()) > 100:
                logger.info("llm_restructuring_success", title=title[:50])
                return structured_markdown.strip()
        except Exception as e:
            logger.warning("llm_restructuring_failed", error=str(e))
        return markdown
