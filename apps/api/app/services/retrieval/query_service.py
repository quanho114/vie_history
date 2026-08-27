"""Query service combining retrieval methods.

Pipeline:
    Query
      -> Vector Search (Qdrant)
      -> Elasticsearch BM25 (lexical)
      -> Reciprocal Rank Fusion (RRF)
      -> Cross-encoder Reranking (precision boost)
      -> Top-K Results
"""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING, Any

from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from app.core.logging import get_logger
from app.core.config import settings
from app.services.retrieval.embedder import Embedder
from app.services.retrieval.vector_search import VectorSearch
from app.services.retrieval.fusion import FusionSearch

if TYPE_CHECKING:
    from app.services.retrieval.cross_encoder_reranker import CrossEncoderReranker
    from app.services.retrieval.meilisearch_bm25 import MeilisearchBM25

logger = get_logger("query_service")


_GENERIC_HISTORY_TOKENS = {
    "ai", "bao", "bien", "cach", "chi", "chien", "dich", "duoc",
    "danh", "dau", "gi", "giai", "hai", "khi", "la", "lich", "nam", "ngay", "nguoi",
    "o", "su", "tai", "thang", "tran", "tranh", "tuyen", "va", "ve", "viet", "vo",
    "y", "co", "cua", "nhung", "nhu", "the", "nao",
}


def has_strong_keyword_anchor(query: str, candidate: dict[str, Any]) -> bool:
    """Require a concrete query token before trusting BM25-only retrieval."""
    from app.services.retrieval.historical_utils import (
        HISTORICAL_ALIASES,
        normalize_vietnamese_text,
    )

    normalized_query = re.sub(
        r"[^\w\s]",
        " ",
        normalize_vietnamese_text(query),
        flags=re.UNICODE,
    )
    normalized_query = " ".join(normalized_query.split())
    query_tokens = [
        token
        for token in re.findall(r"[\w]+", normalized_query)
        if token not in _GENERIC_HISTORY_TOKENS and (len(token) >= 3 or token.isdigit())
    ]
    if not query_tokens:
        return False

    payload = candidate.get("payload") or {}
    candidate_text = " ".join(
        str(candidate.get(field) or payload.get(field) or "")
        for field in ("document_title", "section_title", "content")
    )
    normalized_candidate = normalize_vietnamese_text(candidate_text)
    candidate_tokens = set(re.findall(r"[\w]+", normalized_candidate))

    # An exact multi-token title in the query is stronger evidence than a raw
    # RRF score.  This matters when dense and lexical backends return the same
    # event with different chunk IDs and fusion splits their score.  Keep the
    # phrase requirement so a generic token such as "chiến" cannot bypass the
    # gate by itself.
    candidate_title = str(candidate.get("document_title") or payload.get("document_title") or "")
    normalized_title = " ".join(normalize_vietnamese_text(candidate_title).split())
    title_tokens = re.findall(r"[\w]+", normalized_title)
    meaningful_title_tokens = [token for token in title_tokens if token not in _GENERIC_HISTORY_TOKENS]

    # A canonical title or alias from the same historical entity group is a
    # strong lexical anchor even when the user also supplied a year that is
    # absent from that document's title/content chunk.
    for alias_key, aliases in HISTORICAL_ALIASES.items():
        if alias_key not in normalized_query:
            continue
        normalized_aliases = {
            " ".join(normalize_vietnamese_text(alias).split())
            for alias in aliases
        }
        if normalized_title in normalized_aliases:
            return True

    if (
        len(title_tokens) >= 2
        and meaningful_title_tokens
        and normalized_title in normalized_query
    ):
        return True

    matched = [token for token in query_tokens if token in candidate_tokens]

    has_numeric_anchor = any(token.isdigit() for token in query_tokens)
    if has_numeric_anchor:
        query_numbers = {token for token in query_tokens if token.isdigit()}
        candidate_numbers = {token for token in candidate_tokens if token.isdigit()}
        if not query_numbers.intersection(candidate_numbers):
            return False
        named_tokens = [token for token in query_tokens if not token.isdigit()]
        if named_tokens and not any(token in candidate_tokens for token in named_tokens):
            return False

    has_named_anchor = any(len(token) >= 4 for token in query_tokens)
    if not (has_numeric_anchor or has_named_anchor or len(query_tokens) >= 2):
        return False

    required_matches = 2 if len(query_tokens) >= 3 and not has_numeric_anchor else 1
    return len(matched) >= required_matches


class QueryService:
    """
    Combined query service using two-stage hybrid retrieval + reranking.

    Stage 1 — First-stage retrieval (high recall):
        - Vector search (Qdrant) for semantic similarity
        - Elasticsearch BM25 for exact keyword matching
        - Reciprocal Rank Fusion combines both ranked lists

    Stage 2 — Second-stage reranking (high precision):
        - Cross-encoder scores every candidate (query, document) pair
        - Blends cross-encoder score with first-stage RRF score
        - Returns the top-K most precise results

    Args:
        embedder: Embedding service (default: Embedder singleton)
        vector_search: Qdrant vector search service
        es_bm25: Elasticsearch BM25 service (optional — in-memory fallback if unavailable)
        reranker: Cross-encoder reranker (optional — falls back to lexical if unavailable)
        fusion: RRF fusion service
        candidate_size: How many candidates to fetch from first-stage
            (larger = more candidates for reranker, better precision, more latency)
        final_top_k: How many results to return after reranking
    """

    def __init__(
        self,
        embedder: Embedder | None = None,
        vector_search: VectorSearch | None = None,
        meili_bm25: MeilisearchBM25 | None = None,
        reranker: CrossEncoderReranker | None = None,
        fusion: FusionSearch | None = None,
        candidate_size: int = 20,
        final_top_k: int = 5,
        use_hyde: bool = True,
    ):
        self.embedder = embedder or Embedder()
        self.vector_search = vector_search or VectorSearch()
        self.meili_bm25 = meili_bm25
        self.reranker = reranker
        self.fusion = fusion or FusionSearch(rrf_k=60)
        self.candidate_size = candidate_size
        self.final_top_k = final_top_k
        self.use_hyde = use_hyde
        self._hyde: Any | None = None

    async def _ensure_meili_bm25(self):
        """Lazy-init Meilisearch BM25 if configured and not yet initialized."""
        if self.meili_bm25 is None:
            await self._ensure_meili_bm25_with_retry()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((Exception,)),
    )
    async def _ensure_meili_bm25_with_retry(self):
        """Retry-wrapped Meilisearch BM25 initialization."""
        try:
            from app.services.retrieval.meilisearch_bm25 import get_meilisearch_bm25
            self.meili_bm25 = await get_meilisearch_bm25()
            logger.info("meili_bm25_attached")
        except Exception as exc:
            logger.warning("meili_bm25_unavailable", error=str(exc))
            self.meili_bm25 = None
            raise  # re-raise so tenacity can retry

    async def _ensure_reranker(self):
        """Lazy-init cross-encoder reranker if not yet initialized."""
        if self.reranker is None:
            await self._ensure_reranker_with_retry()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((Exception,)),
    )
    async def _ensure_reranker_with_retry(self):
        """Retry-wrapped cross-encoder reranker initialization."""
        try:
            from app.services.retrieval.cross_encoder_reranker import get_reranker
            self.reranker = get_reranker()
            if self.reranker.is_available:
                logger.info("cross_encoder_reranker_attached")
            else:
                logger.warning("cross_encoder_reranker_unavailable")
                self.reranker = None
        except Exception as exc:
            logger.warning("reranker_init_failed", error=str(exc))
            self.reranker = None
            raise  # re-raise so tenacity can retry

    async def _ensure_hyde(self):
        """Lazy-init HyDE expansion if enabled and not yet initialized."""
        if self._hyde is None and self.use_hyde:
            try:
                from app.services.retrieval.hyde import HyDEModule
                self._hyde = HyDEModule(embedder=self.embedder)
                logger.info("hyde_attached")
            except Exception as exc:
                logger.warning("hyde_init_failed", error=str(exc))
                self._hyde = None

    # ──────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────

    def calculate_dynamic_weights(self, query: str) -> dict[str, float]:
        q = query.lower()

        # Factual, lexical-heavy indicators (names, locations, dates, specific historical events)
        lexical_words = [
            "ai là", "tên gì", "ngày tháng", "năm nào", "khi nào", "bao nhiêu",
            "ở đâu", "địa điểm", "tỉnh nào", "thành phố", "sông nào", "núi nào", "đèo nào",
            "kinh đô", "thủ đô", "căn cứ", "ông là", "bà là", "vua nào", "tướng nào",
            "đại tướng", "tổng thống", "vương phi", "hoàng hậu", "thái tử", "hoàng đế",
            "trận chiến", "trận đánh", "chiến dịch", "hiệp định", "hiệp ước", "hòa ước",
            "tuyên ngôn", "khởi nghĩa", "nổi dậy", "sự kiện", "phong trào", "chiến thắng",
            "hội nghị", "đại hội", "phòng tuyến", "tổng tiến công"
        ]

        # Check if the query has concrete historical entities or numbers
        has_lexical_indicator = any(char.isdigit() for char in q) or any(w in q for w in lexical_words)

        # Conceptual, semantic-heavy indicators (explanations, comparisons, significance)
        semantic_words = [
            "so sánh", "tại sao", "vì sao", "khác nhau", "bài học", "thế nào",
            "như thế nào", "phân tích", "ý nghĩa", "nguyên nhân", "tác động",
            "ảnh hưởng", "vai trò", "hậu quả", "kinh nghiệm", "đánh giá", "mối quan hệ", "mối liên hệ"
        ]

        has_semantic_indicator = any(w in q for w in semantic_words)

        if has_lexical_indicator and not has_semantic_indicator:
            # Pure factual lookup: Heavy focus on BM25
            return {"vector": 0.35, "bm25": 0.65}

        if has_lexical_indicator and has_semantic_indicator:
            # Complex reasoning on concrete historical events: Balanced hybrid
            return {"vector": 0.50, "bm25": 0.50}

        if has_semantic_indicator:
            # Pure conceptual/abstract question: Leaning vector
            return {"vector": 0.65, "bm25": 0.35}

        # Default balanced configuration
        return {"vector": 0.5, "bm25": 0.5}

    async def hybrid_search(
        self,
        query: str,
        top_k: int = 5,
        filters: dict | None = None,
        vector_weight: float = 1.0,
        bm25_weight: float = 1.0,
        skip_rerank: bool = False,
    ) -> list[dict[str, Any]]:
        """
        Perform two-stage hybrid search + cross-encoder reranking.

        Args:
            query: Search query string.
            top_k: Final number of results to return (after reranking).
            filters: Metadata filters (year_from, year_to, document_id).
            vector_weight: RRF weight multiplier for vector search.
            bm25_weight: RRF weight multiplier for BM25 search.
            skip_rerank: If True, skip cross-encoder reranking (for speed).

        Returns:
            List of result dicts sorted by rerank_score, each containing:
                chunk_id, document_id, document_title, source_url,
                section_title, content, score, vector_score, bm25_score,
                cross_encoder_score, rerank_score.
        """
        if top_k <= 0:
            return []

        from app.core.context import chunk_limit_var
        custom_chunk_limit = chunk_limit_var.get()
        if custom_chunk_limit is not None:
            effective_top_k = custom_chunk_limit
        else:
            effective_top_k = min(top_k, self.final_top_k)

        # ── Historical Query Expansion ──────────────────────────────
        from app.services.retrieval.historical_utils import (
            expand_historical_query,
            historical_focus_queries,
        )
        expanded_query = expand_historical_query(query)
        focus_queries = historical_focus_queries(query)
        if expanded_query != query:
            logger.info("query_expanded_historically", original=query, expanded=expanded_query)

        # ── HyDE Expansion (optional) ──────────────────────────────
        hyde_info: dict | None = None
        if self.use_hyde:
            await self._ensure_hyde()
            if self._hyde is not None:
                try:
                    hyde_info = await self._hyde.expand_query(query, top_k=effective_top_k)
                    logger.info("hyde_generated", hyde_chars=len(hyde_info.get("hypothetical_document", "")))
                except Exception as exc:
                    logger.warning("hyde_expansion_failed", error=str(exc))

        logger.info(
            "hybrid_search_start",
            query=query[:50],
            top_k=effective_top_k,
            skip_rerank=skip_rerank,
            hyde_enabled=hyde_info is not None,
        )

        # ── Stage 1: First-stage retrieval ─────────────────────────
        from app.services.retrieval.historical_utils import normalize_vietnamese_text
        anchor_query = expanded_query

        # 1.1 Clean preambles for BM25 search
        clean_q = query
        for prefix in [
            "diễn biến và ý nghĩa chính của", "diễn biến và ý nghĩa của", "diễn biến chính của", "diễn biến của",
            "ý nghĩa và kết quả của", "ý nghĩa lịch sử của", "ý nghĩa của", "kết quả của",
            "những điều khoản chính của", "nội dung chính của", "nội dung và ngày ký kết", "mục tiêu và diễn biến của",
            "mục tiêu của", "nguyên nhân của", "ai là người lãnh đạo", "ai là người chỉ huy",
            "ai là tổng tư lệnh", "ai là tổng thống", "ai là bộ trưởng", "ai là",
            "diễn ra vào ngày tháng năm nào", "diễn ra vào năm nào", "diễn ra vào thời gian nào", "bắt đầu từ trận đánh nào",
            "diễn ra ở đâu", "diễn ra tại tỉnh nào", "được ký kết giữa ai với ai",
            "thành lập vào ngày tháng năm nào", "thành lập năm nào", "bắt đầu từ ngày nào",
            "toàn thắng ngày nào", "kết thúc vào năm nào", "là gì", "như thế nào", "ở đâu", "khi nào", "bao nhiêu",
            "tại sao", "vì sao", "so sánh", "khác gì với", "khác nhau như thế nào", "mối quan hệ giữa",
            "mối liên hệ giữa", "tác động của", "ảnh hưởng của", "vai trò của", "ý nghĩa của việc",
            "bao gồm những tỉnh nào", "gồm những bên nào tham gia", "đổi tên đảng thành gì"
        ]:
            if prefix in clean_q.lower():
                pattern = re.compile(re.escape(prefix), re.IGNORECASE)
                clean_q = pattern.sub(" ", clean_q)
        clean_q = " ".join(clean_q.split()).strip(" ?.,!:;—–-")

        bm25_query = clean_q if len(clean_q) >= 4 else query

        # Merge key expanded alias terms into BM25 query to guarantee keyword match
        if expanded_query != query and len(expanded_query) > len(query):
            bm25_query = f"{bm25_query} {expanded_query}"

        vector_results, bm25_results = await self._first_stage(
            query=bm25_query,
            candidate_size=self.candidate_size,
            filters=filters,
            hyde_info=hyde_info,
        )

        if bm25_results and focus_queries:
            bm25_results = await self._augment_bm25_results(
                focus_queries=focus_queries,
                broad_results=bm25_results,
                candidate_size=self.candidate_size,
                filters=filters,
            )

        # Calculate dynamic weights based on the original query
        dynamic_weights = self.calculate_dynamic_weights(query)
        effective_vector_weight = vector_weight * dynamic_weights["vector"]
        effective_bm25_weight = bm25_weight * dynamic_weights["bm25"]

        # ── Stage 2: RRF Fusion ───────────────────────────────────
        fused = self.fusion.fuse(
            vector_results=vector_results,
            bm25_results=bm25_results,
            boost_vector=effective_vector_weight,
            boost_bm25=effective_bm25_weight,
        )

        # A lexical backend can return fuzzy matches even when no dense result
        # exists. Keep those results only when the candidate contains a strong
        # named/date anchor from the user's query.
        if not vector_results and bm25_results:
            fused = [
                item
                for item in fused
                if has_strong_keyword_anchor(anchor_query, item)
            ]
            if not fused:
                logger.info("bm25_only_query_failed_anchor_gate", query=query[:40])
                return []

        # Dense retrieval can still return a full list of semantically nearest
        # neighbours for an event/entity that is absent from the corpus. For
        # explicit factual queries, require at least one concrete lexical
        # anchor before allowing those neighbours into synthesis. This keeps
        # the BM25-only rule effective when the vector backend is merely
        # returning low-confidence fallback neighbours.
        normalized_query = normalize_vietnamese_text(query)
        query_tokens = [
            token
            for token in re.findall(r"[\w]+", normalized_query)
            if token not in _GENERIC_HISTORY_TOKENS and (len(token) >= 3 or token.isdigit())
        ]
        has_explicit_anchor = any(char.isdigit() for char in query) or (
            len(query_tokens) >= 1
            and any(
                token in normalized_query
                for token in ("ai la", "chien dich", "hiep dinh", "khoi nghia", "tong tien cong")
            )
        ) or ("tran" in normalized_query and len(query_tokens) >= 2)
        if has_explicit_anchor and fused:
            fused = [item for item in fused if has_strong_keyword_anchor(anchor_query, item)]
            if not fused:
                logger.info("explicit_query_failed_anchor_gate", query=query[:40])
                return []

        if not fused:
            logger.warning("hybrid_search_no_results", query=query[:30])
            return []

        # ── Stage 2.5: Corpus Relevance Gate (Threshold check) ────
        # If the top fusion candidate has near-zero relevance score and no keyword match,
        # reject out-of-domain queries to prevent spurious chunk hallucination.
        top_fused_score = fused[0].get("rrf_score", fused[0].get("score", 0.0)) if fused else 0.0
        has_anchored_candidate = any(has_strong_keyword_anchor(anchor_query, item) for item in fused)
        if top_fused_score < 0.008 and not has_anchored_candidate:
            logger.info("query_below_corpus_relevance_gate", query=query[:40], score=top_fused_score)
            return []
        if top_fused_score < 0.008 and has_anchored_candidate:
            logger.info("corpus_relevance_gate_overridden_by_named_anchor", query=query[:40])

        # ── Stage 3: Cross-encoder Reranking ──────────────────────
        if not skip_rerank:
            await self._ensure_reranker()
            if self.reranker is not None:
                candidates = fused  # give reranker full fused list to pick from
                import asyncio
                try:
                    results = await asyncio.wait_for(
                        asyncio.to_thread(
                            self.reranker.rerank,
                            query=expanded_query,
                            candidates=candidates,
                            top_k=effective_top_k,
                        ),
                        timeout=settings.RERANKER_TIMEOUT_SECONDS,
                    )
                except asyncio.TimeoutError:
                    logger.warning(
                        "reranker_timeout_using_rrf",
                        timeout_seconds=settings.RERANKER_TIMEOUT_SECONDS,
                    )
                    for item in fused[:effective_top_k]:
                        item["cross_encoder_score"] = 0.0
                        item["rerank_score"] = item.get("rrf_score", item.get("score", 0))
                    results = fused[:effective_top_k]
            else:
                for item in fused[:effective_top_k]:
                    item["cross_encoder_score"] = 0.0
                    item["rerank_score"] = item.get("rrf_score", item.get("score", 0))
                results = fused[:effective_top_k]
        else:
            candidates = fused[:effective_top_k]
            for item in candidates:
                item["cross_encoder_score"] = 0.0
                item["rerank_score"] = item.get("rrf_score", item.get("score", 0))
            results = candidates

        # ── Stage 4: Metadata-Aware Boosting ────────────────────────
        from app.services.retrieval.query_metadata_extractor import extract_query_metadata
        query_meta = await extract_query_metadata(query)
        boost_dynasty = query_meta.get("dynasty")
        
        if boost_dynasty:
            logger.info("applying_metadata_boost", dynasty=boost_dynasty)
            for item in results:
                payload = item.get("payload") or {}
                chunk_dynasty = item.get("dynasty") or payload.get("dynasty")
                if chunk_dynasty == boost_dynasty:
                    boost_factor = 1.20
                    item["rerank_score"] = item.get("rerank_score", 0) * boost_factor
                    if "score" in item:
                        item["score"] = item["score"] * boost_factor
                    if "rrf_score" in item:
                        item["rrf_score"] = item["rrf_score"] * boost_factor

            results = sorted(results, key=lambda x: x.get("rerank_score", 0), reverse=True)

        # ── Stage 4.5: Entity-Aware Boosting ────────────────────────
        results = self._apply_entity_boosting(query, results)
        results = self._filter_to_explicit_document_title(anchor_query, results)

        # Keep the same lexical contract after reranking. A cross-encoder can
        # reorder a mixed candidate pool, so the final response must not
        # re-introduce an unanchored neighbour that was filtered upstream.
        if has_explicit_anchor:
            results = [item for item in results if has_strong_keyword_anchor(anchor_query, item)]
            if not results:
                logger.info("reranked_results_failed_anchor_gate", query=query[:40])
                return []

        # ── Stage 5: Normalize to standard output format ───────────
        return self._normalize(results)

    async def search_by_year_range(
        self,
        query: str,
        year_from: int,
        year_to: int,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """Search with year range filter."""
        return await self.hybrid_search(
            query=query,
            top_k=top_k,
            filters={"year_from": year_from, "year_to": year_to},
        )

    async def search_by_document(
        self,
        query: str,
        document_id: str,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """Search within a specific document."""
        return await self.hybrid_search(
            query=query,
            top_k=top_k,
            filters={"document_id": document_id},
        )

    # ──────────────────────────────────────────────────────────────
    # Internal helpers
    # ──────────────────────────────────────────────────────────────

    async def _first_stage(
        self,
        query: str,
        candidate_size: int,
        filters: dict | None,
        hyde_info: dict | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Run vector and BM25 searches depending on rag_mode."""
        from app.core.context import rag_mode_var
        mode = rag_mode_var.get()
        if not settings.ENABLE_HYBRID:
            mode = "vector"

        vector_results, bm25_results = [], []

        if mode == "keyword":
            bm25_results = await self._bm25_search(query, candidate_size, filters)
        elif mode == "vector":
            # Decide which vector to use: HyDE > original
            if hyde_info and hyde_info.get("hyde_vector"):
                query_vector = hyde_info["hyde_vector"]
                logger.info("using_hyde_vector", hyde_doc=hyde_info["hypothetical_document"][:80])
            else:
                query_embedding = await self.embedder.embed_async([query])
                query_vector = query_embedding[0].tolist() if len(query_embedding) > 0 else []
            vector_results = await self._vector_search(query_vector, candidate_size, filters)
        else:  # hybrid or default/None
            # Decide which vector to use: HyDE > original
            if hyde_info and hyde_info.get("hyde_vector"):
                query_vector = hyde_info["hyde_vector"]
                logger.info("using_hyde_vector", hyde_doc=hyde_info["hypothetical_document"][:80])
            else:
                query_embedding = await self.embedder.embed_async([query])
                query_vector = query_embedding[0].tolist() if len(query_embedding) > 0 else []

            # Run vector + BM25 in parallel
            vec_task = self._vector_search(query_vector, candidate_size, filters)
            bm25_task = self._bm25_search(query, candidate_size, filters)
            vector_results, bm25_results = await asyncio.gather(vec_task, bm25_task)

        logger.info(
            "first_stage_done",
            rag_mode=mode,
            vector_hits=len(vector_results),
            bm25_hits=len(bm25_results),
            hyde_used=hyde_info is not None,
        )
        return vector_results, bm25_results

    async def _vector_search(
        self,
        query_vector: list[float],
        top_k: int,
        filters: dict | None,
    ) -> list[dict[str, Any]]:
        """Query Qdrant vector search."""
        try:
            return await self.vector_search.search(
                query_vector=query_vector,
                top_k=top_k,
                filters=filters,
            )
        except Exception as exc:
            logger.error("vector_search_failed", error=str(exc))
            return []

    async def _bm25_search(
        self,
        query: str,
        top_k: int,
        filters: dict | None,
    ) -> list[dict[str, Any]]:
        """Query Meilisearch with in-memory fallback."""
        await self._ensure_meili_bm25()

        # Try Meilisearch first
        if self.meili_bm25 is not None:
            try:
                return await self.meili_bm25.search(
                    query=query,
                    top_k=top_k,
                    filters=filters,
                )
            except Exception as exc:
                logger.warning("meili_bm25_search_failed", error=str(exc))

        # Fall back to in-memory BM25 index
        try:
            from app.services.retrieval.bm25_index import get_bm25_index
            index = get_bm25_index()
            if index is not None:
                return index.search(query, top_k=top_k)
        except Exception as exc:
            logger.warning("inmemory_bm25_fallback_failed", error=str(exc))

        return []

    async def _augment_bm25_results(
        self,
        focus_queries: list[str],
        broad_results: list[dict[str, Any]],
        candidate_size: int,
        filters: dict | None,
    ) -> list[dict[str, Any]]:
        """Merge focused alias searches ahead of the broad lexical result set."""
        focused_tasks = [
            self._bm25_search(
                query=focus_query,
                top_k=min(candidate_size, 10),
                filters=filters,
            )
            for focus_query in focus_queries
        ]
        focused_lists = await asyncio.gather(*focused_tasks, return_exceptions=True)

        merged: list[dict[str, Any]] = []
        seen: set[str] = set()
        # Interleave ranks so a strong exact hit from the second or third
        # alias is not buried behind ten weaker hits from the first alias.
        valid_focused_lists = [
            result_list
            for result_list in focused_lists
            if not isinstance(result_list, Exception)
        ]
        for rank in range(max((len(result_list) for result_list in valid_focused_lists), default=0)):
            for result_list in valid_focused_lists:
                if rank >= len(result_list):
                    continue
                item = result_list[rank]
                identity = str(
                    item.get("id")
                    or item.get("chunk_id")
                    or item.get("document_id")
                    or item.get("document_title")
                    or item.get("content", "")[:120]
                )
                if identity in seen:
                    continue
                seen.add(identity)
                merged.append(item)

        for item in broad_results:
            identity = str(
                item.get("id")
                or item.get("chunk_id")
                or item.get("document_id")
                or item.get("document_title")
                or item.get("content", "")[:120]
            )
            if identity in seen:
                continue
            seen.add(identity)
            merged.append(item)

        for result_list in focused_lists:
            if isinstance(result_list, Exception):
                logger.warning("focused_bm25_search_failed", error=str(result_list))

        logger.info(
            "focused_bm25_augmented",
            focus_queries=len(focus_queries),
            broad_hits=len(broad_results),
            merged_hits=len(merged),
        )
        return merged

    def _apply_entity_boosting(self, query: str, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Boost chunks mentioning query entities or canonical aliases."""
        from app.services.retrieval.historical_utils import (
            HISTORICAL_ALIASES,
            PROTECTED_ENTITY_PHRASES,
            normalize_vietnamese_text,
        )
        
        normalized_query = normalize_vietnamese_text(query)
        target_aliases = set()
        blocked_aliases: set[str] = set()
        for phrase, aliases in PROTECTED_ENTITY_PHRASES.items():
            if phrase in normalized_query:
                blocked_aliases.update(aliases)
        
        # Identify active alias groups from query
        for alias_key, group in HISTORICAL_ALIASES.items():
            if alias_key in blocked_aliases:
                continue
            if alias_key in normalized_query:
                for name in group:
                    target_aliases.add(normalize_vietnamese_text(name))
                    
        # Apply entity boosting to chunks
        boosted_results = []
        for item in results:
            item = dict(item)  # Copy
            content = normalize_vietnamese_text(item.get("content", ""))
            boosted = False
            
            for alias in target_aliases:
                if alias in content:
                    # Apply a 1.25x boost factor for matching key entities or aliases
                    item["rerank_score"] = item.get("rerank_score", 0) * 1.25
                    boosted = True
                    break
                    
            boosted_results.append(item)
            
        return sorted(boosted_results, key=lambda x: x.get("rerank_score", 0), reverse=True)

    def _filter_to_explicit_document_title(self, query: str, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """If the query explicitly names a document/event title, drop off-topic results."""
        from app.services.retrieval.historical_utils import normalize_vietnamese_text

        normalized_query = re.sub(
            r"[^\w\s]",
            " ",
            normalize_vietnamese_text(query),
            flags=re.UNICODE,
        )
        normalized_query = " ".join(normalized_query.split())
        matching_titles: set[str] = set()
        for item in results:
            payload = item.get("payload") or {}
            title = str(item.get("document_title") or payload.get("document_title") or "")
            normalized_title = re.sub(
                r"[^\w\s]",
                " ",
                normalize_vietnamese_text(title),
                flags=re.UNICODE,
            )
            normalized_title = " ".join(normalized_title.split())
            if len(normalized_title) >= 8 and normalized_title in normalized_query:
                matching_titles.add(normalized_title)

        if not matching_titles:
            return results

        focused = []
        for item in results:
            payload = item.get("payload") or {}
            title = str(item.get("document_title") or payload.get("document_title") or "")
            normalized_title = re.sub(
                r"[^\w\s]",
                " ",
                normalize_vietnamese_text(title),
                flags=re.UNICODE,
            )
            if " ".join(normalized_title.split()) in matching_titles:
                focused.append(item)
        return focused or results

    def _normalize(self, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Convert internal result format to the standard API format."""
        normalized = []
        for item in results:
            payload = item.get("payload") or {}
            normalized.append({
                "chunk_id":           item.get("id") or payload.get("chunk_id") or "",
                "document_id":        item.get("document_id") or payload.get("document_id") or "",
                "document_title":     item.get("document_title") or payload.get("document_title") or "Unknown",
                "source_url":         item.get("source_url") or payload.get("source_url"),
                "section_title":      item.get("section_title") or payload.get("section_title"),
                "content":            item.get("content") or payload.get("content") or "",
                "score":             item.get("rerank_score", item.get("rrf_score", item.get("score", 0))),
                "vector_score":      item.get("vector_score", 0),
                "bm25_score":        item.get("bm25_score", 0),
                "cross_encoder_score": item.get("cross_encoder_score", 0),
                "rerank_score":       item.get("rerank_score", 0),
                "dynasty":            item.get("dynasty") or payload.get("dynasty"),
                "geographical_region": item.get("geographical_region") or payload.get("geographical_region"),
                "highlight":          item.get("highlight"),
            })
        return normalized
