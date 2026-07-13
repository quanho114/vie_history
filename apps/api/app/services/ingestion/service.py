"""Application service for durable document ingestion."""

import hashlib
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models.document import Document, DocumentChunk
from app.models.ingest_job import IngestJob
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.ingestion.file_extractor import FileExtractor
from app.services.retrieval.embedder import Embedder
from app.services.retrieval.vector_search import VectorSearch
from app.services.retrieval.index_identity import build_point_id
from app.services.ingestion.reconciliation import IndexReconciliationService
from app.services.ingestion.indexing import (
    IndexProgress,
    normalize_checkpoint,
    run_resumable_batches,
)
from app.services.ingestion.chunker import CHUNKER_VERSION

logger = get_logger("ingest_service")


_HASH_WHITESPACE_RE = re.compile(r"\s+")


class IngestService:
    """Coordinates URL ingestion, persistence, chunking, and best-effort indexing."""

    def __init__(
        self,
        pipeline: IngestionPipeline | None = None,
        embedder: Embedder | None = None,
        vector_search: VectorSearch | None = None,
        file_extractor: FileExtractor | None = None,
    ) -> None:
        self.pipeline = pipeline or IngestionPipeline()
        self.embedder = embedder or Embedder()
        self.vector_search = vector_search or VectorSearch(vector_size=self.embedder.get_dimension())
        self.file_extractor = file_extractor or FileExtractor()

    async def ingest_url(
        self,
        db: AsyncSession,
        url: str,
        user_id: str,
        tags: list[str] | None = None,
        job_id: str | None = None,
    ) -> IngestJob:
        """Ingest a URL immediately and return the completed/failed job."""
        job = None
        if job_id:
            result = await db.execute(
                select(IngestJob).where(IngestJob.id == job_id)
            )
            job = result.scalar_one_or_none()
            if job:
                job.status = "running"
                job.stage = "url_validation"
                job.started_at = datetime.now(timezone.utc)
                job.add_log("Ingestion started")
                await db.commit()
                await db.refresh(job)

        if not job:
            job = IngestJob(
                source_input=url,
                source_type="url",
                status="running",
                stage="url_validation",
                started_at=datetime.now(timezone.utc),
            )
            job.add_log("Ingestion started")
            db.add(job)
            await db.commit()
            await db.refresh(job)

        try:
            result = await self.pipeline.process_url(url=url, tags=tags)
            if not result["success"]:
                await self._mark_failed(db, job, result["stage"], result["error"])
                return job

            job.stage = "persistence"
            job.add_log("Content extracted and cleaned")
            document = await self._persist_document(db, result, user_id)
            chunks = await self._persist_chunks(db, document, result["markdown"])

            job.stage = "indexing"
            indexed = await self._index_chunks(document, chunks, db)
            job.add_log(
                f"Indexed {len(chunks)} chunks (vector={indexed['vector']}, es_bm25={indexed['bm25']})",
                "info",
            )

            job.status = "done"
            job.stage = "done"
            job.document_id = document.id
            job.finished_at = datetime.now(timezone.utc)
            self._apply_index_gate(
                document=document,
                job=job,
                indexed=indexed,
                chunks_count=len(chunks),
                source_label="Ingestion",
            )
            job.add_log("Ingestion completed")
            
            await db.commit()
            await db.refresh(job)
            return job
        except Exception as exc:
            logger.exception("ingest_url_failed", error=str(exc), url=url)
            await self._mark_failed(db, job, "unexpected_error", str(exc))
            return job

    async def retry_job(self, db: AsyncSession, job: IngestJob, user_id: str) -> IngestJob:
        """Retry an existing job."""
        retried = IngestJob(
            source_input=job.source_input,
            source_type=job.source_type,
            status="queued",
            stage="queued",
        )
        retried.add_log("Retry queued")
        db.add(retried)
        await db.commit()
        await db.refresh(retried)

        # Retrieve tags if available
        tags = None
        if job.document_id:
            try:
                from app.models.document import Document
                doc_result = await db.execute(
                    select(Document).where(Document.id == job.document_id)
                )
                document = doc_result.scalar_one_or_none()
                if document:
                    tags = document.tags
            except Exception:
                pass

        # Queue the job for background worker with active LLM config
        from app.core.context import (
            active_provider_var, gemini_key_var, gemini_model_var, groq_key_var, groq_model_var,
            openai_key_var, openai_model_var, openai_base_url_var, ollama_url_var, ollama_model_var,
            router_key_var, router_model_var, router_url_var, llm_temperature_var
        )
        llm_config = {
            "active_provider": active_provider_var.get(),
            "gemini_key": gemini_key_var.get(),
            "gemini_model": gemini_model_var.get(),
            "groq_key": groq_key_var.get(),
            "groq_model": groq_model_var.get(),
            "openai_key": openai_key_var.get(),
            "openai_model": openai_model_var.get(),
            "openai_base_url": openai_base_url_var.get(),
            "ollama_url": ollama_url_var.get(),
            "ollama_model": ollama_model_var.get(),
            "router_key": router_key_var.get(),
            "router_model": router_model_var.get(),
            "router_url": router_url_var.get(),
            "llm_temperature": llm_temperature_var.get(),
        }
        from app.services.ingestion.queue import ingestion_queue_manager
        await ingestion_queue_manager.add_job(
            job_id=retried.id,
            user_id=user_id,
            tags=tags,
            llm_config=llm_config,
        )
        return retried


    async def ingest_file(
        self,
        db: AsyncSession,
        file_path: Path,
        filename: str,
        user_id: str,
        content_type: str | None = None,
        tags: list[str] | None = None,
        job_id: str | None = None,
    ) -> IngestJob:
        """Ingest a local file immediately."""
        job = None
        if job_id:
            result = await db.execute(
                select(IngestJob).where(IngestJob.id == job_id)
            )
            job = result.scalar_one_or_none()
            if job:
                job.status = "running"
                job.stage = "extraction"
                job.started_at = datetime.now(timezone.utc)
                job.add_log("File ingestion started")
                await db.commit()
                await db.refresh(job)

        if not job:
            job = IngestJob(
                source_input=filename,
                source_type="file",
                status="running",
                stage="extraction",
                started_at=datetime.now(timezone.utc),
            )
            job.add_log("File ingestion started")
            db.add(job)
            await db.commit()
            await db.refresh(job)

        try:
            # Reject oversized files (5MB limit) to protect memory/CPU usage
            MAX_FILE_BYTES = 5 * 1024 * 1024
            if file_path.exists():
                file_size = file_path.stat().st_size
                if file_size > MAX_FILE_BYTES:
                    size_mb = file_size / 1024 / 1024
                    error_msg = f"File too large ({size_mb:.1f} MB > 5 MB limit) — skipped"
                    logger.warning("file_too_large_skipped", filename=filename, size_mb=round(size_mb, 1))
                    await self._mark_failed(db, job, "file_extraction", error_msg)
                    try:
                        file_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    return job

            text = await self.file_extractor.extract(file_path=file_path, content_type=content_type)
            markdown = self.pipeline.cleaner.clean_markdown(text)
            markdown = await self.pipeline.restructure_markdown_with_llm(filename, markdown)
            is_valid, error = self.pipeline.cleaner.validate_content(markdown)
            if not is_valid:
                await self._mark_failed(db, job, "quality_validation", error)
                return job

            metadata = self.pipeline.metadata_extractor.extract(
                markdown=markdown,
                title=filename,
                source_url=None,
            )
            if tags:
                metadata["tags"] = list(set(metadata.get("tags", []) + tags))

            result = {
                "url": f"file://{filename}",
                "title": filename,
                "markdown": markdown,
                "html": "",
                "metadata": {**metadata, "source_type": file_path.suffix.lower().lstrip(".") or "file"},
            }
            document = await self._persist_document(db, result, user_id)
            chunks = await self._persist_chunks(db, document, markdown)
            indexed = await self._index_chunks(document, chunks, db)

            job.status = "done"
            job.stage = "done"
            job.document_id = document.id
            job.finished_at = datetime.now(timezone.utc)
            self._apply_index_gate(
                document=document,
                job=job,
                indexed=indexed,
                chunks_count=len(chunks),
                source_label="File ingestion",
            )
            job.add_log(
                f"File ingestion done: {len(chunks)} chunks "
                f"(vector={indexed['vector']}, es_bm25={indexed['bm25']})"
            )
            await db.commit()
            await db.refresh(job)
            return job
        except Exception as exc:
            logger.exception("ingest_file_failed", error=str(exc), filename=filename)
            await self._mark_failed(db, job, "file_extraction", str(exc))
            return job

    async def reindex_document(self, db: AsyncSession, document: Document) -> bool:
        """Reindex existing chunks for a document (both vector + ES BM25)."""
        result = await db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document.id)
            .order_by(DocumentChunk.chunk_index)
        )
        chunks = list(result.scalars().all())
        indexed = await self._index_chunks(document, chunks, db)
        return indexed["vector"] and indexed["bm25"] and indexed["reconciled"]

    async def _persist_document(
        self,
        db: AsyncSession,
        result: dict[str, Any],
        user_id: str,
    ) -> Document:
        """Create or update the document row and content files."""
        metadata = dict(result.get("metadata", {}) or {})
        markdown = result["markdown"]
        html = result.get("raw_snapshot_html", result.get("html", ""))
        fingerprints = self._document_fingerprint_metadata(result=result, markdown=markdown, html=html)
        fingerprints["raw_html_hash"] = metadata.get("raw_html_hash") or fingerprints["raw_html_hash"]
        metadata.update(fingerprints)
        metadata.setdefault("revision_id", metadata["content_hash"])

        canonical_url = result["url"] if not result["url"].startswith("file://") else None
        existing = None
        if canonical_url:
            existing_result = await db.execute(
                select(Document).where(Document.canonical_url == canonical_url)
            )
            existing = existing_result.scalar_one_or_none()
        if existing is None and metadata.get("content_hash"):
            try:
                existing_result = await db.execute(
                    select(Document).where(
                        Document.metadata_json["content_hash"].as_string() == metadata["content_hash"]
                    ).limit(1)
                )
                existing = existing_result.scalar_one_or_none()
            except Exception as exc:
                logger.debug("content_hash_duplicate_lookup_skipped", error=str(exc))

        if existing:
            document = existing
            metadata.setdefault("title", result.get("title") or document.title)
            metadata.setdefault("source_url", document.source_url)
            metadata.setdefault("canonical_url", document.canonical_url)
            metadata.setdefault("source_type", document.source_type)
            content_paths = self._write_content_files(
                document_slug=document.id,
                html=html,
                markdown=markdown,
                metadata=metadata,
                document_id=document.id,
            )
            document.title = result.get("title") or metadata.get("title") or document.title
            document.summary = metadata.get("summary")
            document.tags = metadata.get("tags")
            document.detected_years = metadata.get("detected_years")
            document.entity_persons = metadata.get("entity_persons")
            document.entity_places = metadata.get("entity_places")
            document.entity_organizations = metadata.get("entity_organizations")
            document.entity_events = metadata.get("entity_events")
            document.raw_content_path = str(content_paths["html"])
            document.markdown_content_path = str(content_paths["markdown"])
            document.metadata_json = metadata
            document.period = metadata.get("period")
            document.year = metadata.get("year")
            document.dynasty = metadata.get("dynasty")
            document.geographical_region = metadata.get("geographical_region")
            document.event_type = metadata.get("event_type")
            document.confidence = metadata.get("confidence", 0.0)
            document.historical_metadata = metadata.get("historical_metadata")
            self._apply_document_provenance(document, metadata)
            document.status = "parsed"
        else:
            document_id = str(uuid4())
            metadata.setdefault("title", result.get("title") or result["url"])
            metadata.setdefault("source_url", result["url"])
            metadata.setdefault("canonical_url", canonical_url)
            metadata.setdefault("source_type", metadata.get("source_type", "unknown"))
            content_paths = self._write_content_files(
                document_slug=document_id,
                html=html,
                markdown=markdown,
                metadata=metadata,
                document_id=document_id,
            )
            document = Document(
                id=document_id,
                title=result.get("title") or metadata.get("title") or result["url"],
                source_url=result["url"],
                canonical_url=canonical_url,
                source_domain=metadata.get("source_domain"),
                source_type=metadata.get("source_type", "unknown"),
                author=metadata.get("author"),
                language="vi",
                summary=metadata.get("summary"),
                tags=metadata.get("tags"),
                detected_years=metadata.get("detected_years"),
                entity_persons=metadata.get("entity_persons"),
                entity_places=metadata.get("entity_places"),
                entity_organizations=metadata.get("entity_organizations"),
                entity_events=metadata.get("entity_events"),
                status="parsed",
                quality_score=self._quality_score(result["markdown"], metadata),
                raw_content_path=str(content_paths["html"]),
                markdown_content_path=str(content_paths["markdown"]),
                metadata_json=metadata,
                period=metadata.get("period"),
                year=metadata.get("year"),
                dynasty=metadata.get("dynasty"),
                geographical_region=metadata.get("geographical_region"),
                event_type=metadata.get("event_type"),
                confidence=metadata.get("confidence", 0.0),
                historical_metadata=metadata.get("historical_metadata"),
                created_by=user_id,
            )
            self._apply_document_provenance(document, metadata)
            db.add(document)

        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            if canonical_url is None:
                raise
            existing_result = await db.execute(
                select(Document).where(Document.canonical_url == canonical_url)
            )
            document = existing_result.scalar_one()

        await db.refresh(document)
        return document

    async def _persist_chunks(
        self,
        db: AsyncSession,
        document: Document,
        markdown: str,
    ) -> list[DocumentChunk]:
        """Replace chunks for a document."""
        await db.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document.id)
        )
        await db.flush()

        chunk_payloads = self.pipeline.chunk_text(markdown)
        chunks: list[DocumentChunk] = []
        revision_id = document.revision_id or (document.metadata_json or {}).get("content_hash")
        for payload in chunk_payloads:
            content = payload["content"].strip()
            if not content:
                continue
            chunk_hash = payload["content_hash"]
            document_metadata = document.metadata_json or {}
            heading_path = self._chunk_heading_path(
                document_title=document.title,
                section_title=payload.get("title") or document_metadata.get("section_title"),
            )
            chunk = DocumentChunk(
                id=build_point_id(
                    document.id,
                    str(revision_id),
                    payload["chunk_id"],
                    chunk_hash,
                ),
                document_id=document.id,
                chunk_index=payload["index"],
                section_title=payload.get("title") or document_metadata.get("section_title"),
                content=content,
                token_count=payload["token_count"],
                revision_id=str(revision_id),
                content_hash=chunk_hash,
                section_path=payload["section_path"],
                paragraph_ids=payload["paragraph_ids"],
                char_start=payload["char_start"],
                char_end=payload["char_end"],
                token_start=payload["token_start"],
                token_end=payload["token_end"],
                chunk_metadata={
                    "source_type": document.source_type,
                    "mode": document_metadata.get("mode"),
                    "section_anchor": document_metadata.get("section_anchor"),
                    "title": document.title,
                    "source_url": document.source_url,
                    "canonical_url": document.canonical_url,
                    "section_heading": payload.get("title") or document_metadata.get("section_title"),
                    "heading_path": heading_path,
                    "section_path": payload["section_path"],
                    "paragraph_ids": payload["paragraph_ids"],
                    "char_start": payload["char_start"],
                    "char_end": payload["char_end"],
                    "token_start": payload["token_start"],
                    "token_end": payload["token_end"],
                    "overlap_token_count": payload["overlap_token_count"],
                    "revision_id": str(revision_id),
                    "chunk_hash": chunk_hash,
                    "content_hash": document_metadata.get("content_hash"),
                    "char_count": len(content),
                    "token_count": payload["token_count"],
                },
            )
            db.add(chunk)
            chunks.append(chunk)

        document.status = "embedding_pending"
        await db.commit()
        for chunk in chunks:
            await db.refresh(chunk)
        return chunks

    async def _index_chunks(
        self,
        document: Document,
        chunks: list[DocumentChunk],
        db: AsyncSession | None = None,
    ) -> dict[str, bool]:
        """
        Best-effort dual-indexing: vector (Qdrant) + lexical (Elasticsearch).

        Failures are non-fatal — the chunks are already in PostgreSQL and will
        be indexed on next startup or manual reindex.
        """
        indexed = {"vector": False, "bm25": False, "reconciled": False}

        if not chunks:
            return indexed

        document.status = "indexing"
        checkpoint_state = dict((document.metadata_json or {}).get("index_checkpoint") or {})
        chunk_set_hash = hashlib.sha256(
            "\n".join(
                f"{chunk.id}:{chunk.content_hash or ''}"
                for chunk in chunks
            ).encode("utf-8")
        ).hexdigest()
        checkpoint_identity = {
            "revision_id": document.revision_id,
            "chunk_set_hash": chunk_set_hash,
            "chunker_version": CHUNKER_VERSION,
            "tokenizer_identity": self.pipeline.tokenizer_identity,
            "target_tokens": settings.CHUNK_SIZE_TOKENS,
            "max_tokens": settings.CHUNK_MAX_TOKENS,
            "overlap_tokens": settings.CHUNK_OVERLAP_TOKENS,
            "embedding_version": self.embedder.version,
            "collection_name": self.vector_search.collection_name,
        }
        if any(checkpoint_state.get(key) != value for key, value in checkpoint_identity.items()):
            checkpoint_state = dict(checkpoint_identity)

        async def save_checkpoint(name: str, progress: IndexProgress) -> None:
            checkpoint_state[name] = progress.to_dict()
            metadata = dict(document.metadata_json or {})
            metadata["index_checkpoint"] = checkpoint_state
            document.metadata_json = metadata
            if db is not None:
                await db.commit()

        try:
            vector_checkpoint, vector_reset = normalize_checkpoint(
                chunks,
                IndexProgress.from_dict(checkpoint_state.get("vector")),
            )
            if vector_reset:
                checkpoint_state["vector"] = vector_checkpoint.to_dict()
            if vector_reset or not vector_checkpoint.last_processed_chunk_id:
                await self.vector_search.delete_by_document_id(document.id)

            async def index_vector_batch(batch: list[DocumentChunk]) -> int:
                embeddings = await self.embedder.embed_async([chunk.content for chunk in batch])
                if len(embeddings) != len(batch):
                    return 0
                embedded_at = datetime.now(timezone.utc)
                vectors = [
                    (chunk.id, embeddings[index].tolist())
                    for index, chunk in enumerate(batch)
                ]
                for chunk in batch:
                    chunk.embedding_model_id = self.embedder.model_name
                    chunk.embedding_dimension = self.embedder.get_dimension()
                    chunk.embedding_version = self.embedder.version
                    chunk.embedded_at = embedded_at
                    metadata = dict(chunk.chunk_metadata or {})
                    metadata.update(self.embedder.metadata())
                    metadata["embedded_at"] = embedded_at.isoformat()
                    chunk.chunk_metadata = metadata
                payloads = [self._index_payload(document, chunk) for chunk in batch]
                success = await self.vector_search.upsert(vectors=vectors, payloads=payloads)
                return len(batch) if success else 0

            vector_progress = await run_resumable_batches(
                chunks,
                index_vector_batch,
                batch_size=settings.EMBEDDING_BATCH_SIZE,
                checkpoint=vector_checkpoint,
                on_checkpoint=lambda progress: save_checkpoint("vector", progress),
            )
            indexed["vector"] = (
                vector_progress.failed == 0
                and vector_progress.succeeded + vector_progress.skipped == len(chunks)
            )
        except Exception as exc:
            logger.warning("vector_indexing_failed", error=str(exc), document_id=document.id)

        try:
            from app.services.retrieval.meilisearch_bm25 import get_meilisearch_bm25
            meili_bm25 = await get_meilisearch_bm25()
            bm25_checkpoint, bm25_reset = normalize_checkpoint(
                chunks,
                IndexProgress.from_dict(checkpoint_state.get("bm25")),
            )
            if bm25_reset:
                checkpoint_state["bm25"] = bm25_checkpoint.to_dict()
            if bm25_reset or not bm25_checkpoint.last_processed_chunk_id:
                await meili_bm25.remove_by_document_id(document.id)

            async def index_bm25_batch(batch: list[DocumentChunk]) -> int:
                return await meili_bm25.index_chunks(
                    [self._index_payload(document, chunk) for chunk in batch]
                )

            bm25_progress = await run_resumable_batches(
                chunks,
                index_bm25_batch,
                batch_size=settings.EMBEDDING_BATCH_SIZE,
                checkpoint=bm25_checkpoint,
                on_checkpoint=lambda progress: save_checkpoint("bm25", progress),
            )
            indexed["bm25"] = (
                bm25_progress.failed == 0
                and bm25_progress.succeeded + bm25_progress.skipped == len(chunks)
            )
            logger.info(
                "meili_chunk_indexed",
                document_id=document.id,
                chunks=bm25_progress.succeeded,
            )
        except Exception as exc:
            logger.warning("meili_bm25_indexing_failed", error=str(exc), document_id=document.id)

        if indexed["vector"] and indexed["bm25"]:
            document.status = "indexed"
            try:
                reconciler = IndexReconciliationService(self.vector_search, meili_bm25)
                report = await reconciler.reconcile_document(document.id, chunks)
                document.reconciliation_report = report.to_dict()
                document.reconciliation_status = report.status
                if report.status == "reconciled":
                    document.status = "reconciled"
                    document.reconciled_at = datetime.now(timezone.utc)
                    indexed["reconciled"] = True
                else:
                    document.status = "index_failed"
            except Exception as exc:
                logger.warning("index_reconciliation_failed", error=str(exc), document_id=document.id)
                document.status = "index_failed"
        else:
            document.status = "index_failed"

        if db is not None:
            await db.commit()

        return indexed

    def _index_payload(self, document: Document, chunk: DocumentChunk) -> dict[str, Any]:
        """Build the identical provenance payload used by both retrieval indexes."""
        return {
            "id": chunk.id,
            "chunk_id": chunk.id,
            "document_id": document.id,
            "document_title": document.title,
            "source_url": document.source_url,
            "canonical_url": document.canonical_url,
            "section_title": chunk.section_title,
            "section_path": chunk.section_path,
            "paragraph_ids": chunk.paragraph_ids,
            "content": chunk.content,
            "year": (document.detected_years or [None])[0],
            "dynasty": document.dynasty,
            "geographical_region": document.geographical_region,
            "quality_score": document.quality_score,
            "content_hash": chunk.content_hash,
            "document_content_hash": (document.metadata_json or {}).get("content_hash"),
            "revision_id": chunk.revision_id,
            "char_start": chunk.char_start,
            "char_end": chunk.char_end,
            "token_start": chunk.token_start,
            "token_end": chunk.token_end,
            "token_count": chunk.token_count,
            "embedding_backend": self.embedder.backend,
            "embedding_model_id": chunk.embedding_model_id or self.embedder.model_name,
            "embedding_dimension": chunk.embedding_dimension or self.embedder.get_dimension(),
            "embedding_version": chunk.embedding_version or self.embedder.version,
            "embedding_normalize": self.embedder.normalize,
            "embedded_at": chunk.embedded_at.isoformat() if chunk.embedded_at else None,
        }

    def _write_content_files(
        self,
        document_slug: str,
        html: str,
        markdown: str,
        metadata: dict[str, Any] | None = None,
        document_id: str | None = None,
    ) -> dict[str, Path]:
        base_path = settings.STORAGE_PATH / "documents" / document_slug
        base_path.mkdir(parents=True, exist_ok=True)

        html_path = base_path / "raw.html"
        markdown_path = base_path / "content.md"
        html_path.write_text(html, encoding="utf-8")
        markdown_path.write_text(
            self._markdown_with_frontmatter(markdown, metadata or {}, document_id or document_slug),
            encoding="utf-8",
        )
        return {"html": html_path, "markdown": markdown_path}

    def _markdown_with_frontmatter(
        self,
        markdown: str,
        metadata: dict[str, Any],
        document_id: str,
    ) -> str:
        """Add provenance frontmatter for stored Markdown artifacts."""
        if markdown.startswith("---\n"):
            return markdown
        frontmatter = {
            "document_id": document_id,
            "title": metadata.get("title"),
            "source_url": metadata.get("source_url"),
            "canonical_url": metadata.get("canonical_url"),
            "source_type": metadata.get("source_type"),
            "crawl_at": metadata.get("crawl_at"),
            "content_hash": metadata.get("content_hash"),
            "language": metadata.get("language", "vi"),
        }
        lines = ["---"]
        for key, value in frontmatter.items():
            if value is None:
                continue
            escaped = str(value).replace('"', '\\"')
            lines.append(f'{key}: "{escaped}"')
        lines.append("---")
        return "\n".join(lines) + "\n\n" + markdown

    @classmethod
    def normalize_for_hash(cls, text: str) -> str:
        """Normalize text for stable content fingerprints."""
        return _HASH_WHITESPACE_RE.sub(" ", text).strip()

    @classmethod
    def content_hash(cls, text: str) -> str:
        """Return a stable SHA-256 hash for normalized text."""
        normalized = cls.normalize_for_hash(text)
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    def _document_fingerprint_metadata(
        self,
        result: dict[str, Any],
        markdown: str,
        html: str,
    ) -> dict[str, Any]:
        """Build document-level provenance fingerprints."""
        url = result.get("url") or ""
        canonical_url = url if not url.startswith("file://") else None
        return {
            "content_hash": self.content_hash(markdown),
            "canonical_text_hash": self.content_hash(markdown),
            "raw_html_hash": self.content_hash(html) if html else None,
            "canonical_url_hash": self.content_hash(canonical_url or url),
            "hash_algorithm": "sha256_normalized_whitespace",
            "fingerprint_version": "2026-07-03",
            "crawl_at": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def _parse_timestamp(value: Any) -> datetime | None:
        if not value:
            return None
        if isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            try:
                return parsedate_to_datetime(str(value))
            except (TypeError, ValueError):
                return None

    def _apply_document_provenance(self, document: Document, metadata: dict[str, Any]) -> None:
        document.page_id = str(metadata["page_id"]) if metadata.get("page_id") else None
        document.revision_id = str(metadata.get("revision_id") or metadata.get("content_hash"))
        document.revision_timestamp = self._parse_timestamp(metadata.get("revision_timestamp"))
        document.retrieved_at = self._parse_timestamp(metadata.get("retrieved_at") or metadata.get("crawl_at"))
        document.is_truncated = bool(metadata.get("is_truncated", False))
        document.truncation_reason = metadata.get("truncation_reason")
        document.original_size_bytes = metadata.get("original_size_bytes")
        document.raw_html_hash = metadata.get("raw_html_hash")
        document.canonical_text_hash = metadata.get("canonical_text_hash") or metadata.get("content_hash")

    def _chunk_heading_path(self, document_title: str, section_title: str | None) -> list[str]:
        """Build a minimal heading path for citation and retrieval metadata."""
        path = [document_title]
        if section_title and section_title != document_title:
            path.append(section_title)
        return path

    def _apply_index_gate(
        self,
        document: Document,
        job: IngestJob,
        indexed: dict[str, bool],
        chunks_count: int,
        source_label: str,
    ) -> bool:
        """Approve only documents whose chunks reached both retrieval indexes."""
        passed = (
            chunks_count > 0
            and indexed.get("vector") is True
            and indexed.get("bm25") is True
            and indexed.get("reconciled") is True
        )
        document.status = "approved" if passed else "index_failed"
        if passed:
            job.add_log(f"{source_label} index coverage gate passed", "info")
        else:
            job.add_log(
                f"{source_label} index coverage gate failed "
                f"(chunks={chunks_count}, vector={indexed.get('vector')}, bm25={indexed.get('bm25')})",
                "warning",
            )
        return passed

    def _quality_score(self, markdown: str, metadata: dict[str, Any]) -> float:
        score = 0.45
        if len(markdown) >= 2_000:
            score += 0.2
        if metadata.get("detected_years"):
            score += 0.15
        if metadata.get("entity_persons") or metadata.get("entity_events"):
            score += 0.1
        if metadata.get("source_domain"):
            score += 0.1
        return min(score, 1.0)

    async def _mark_failed(
        self,
        db: AsyncSession,
        job: IngestJob,
        stage: str,
        error: str,
    ) -> None:
        job.status = "failed"
        job.stage = stage
        job.error_message = error
        job.finished_at = datetime.now(timezone.utc)
        job.add_log(error, "error")
        await db.commit()
        await db.refresh(job)
