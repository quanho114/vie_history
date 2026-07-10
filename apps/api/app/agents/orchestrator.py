"""AgentOrchestrator — thin facade over LangGraph agent_graph.

All pipeline logic lives in agent_graph.py. This class:
1. Serializes external inputs (db, session) into graph state
2. Applies safety, caching, and metrics as orthogonal concerns
3. Provides the answer() and answer_stream() interfaces expected by routes
"""

from __future__ import annotations

import os

from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.config import settings

logger = get_logger("agent_orchestrator")


STATIC_GREETING_ANSWER = (
    "Xin chào! Mình là HistoriAI, trợ lý Agentic RAG hỗ trợ tra cứu lịch sử Việt Nam từ tư liệu nguồn. "
    "Mình có thể giúp bạn hỏi đáp lịch sử, đối chiếu nguồn và xem trace kiểm chứng citation. "
    "Bạn muốn tìm hiểu về sự kiện hay nhân vật nào hôm nay?"
)

STATIC_OUT_OF_SCOPE_ANSWER = (
    "Mình có thể hỗ trợ bạn tra cứu và phân tích lịch sử Việt Nam qua các thời kỳ. Ví dụ:\n"
    "• Tóm tắt các sự kiện lịch sử\n"
    "• Giải thích nguyên nhân và kết quả của các cuộc kháng chiến\n"
    "• Lập dòng thời gian sự kiện, niên biểu các triều đại\n"
    "• So sánh các nhân vật hoặc giai đoạn lịch sử\n"
    "• Trả lời câu hỏi dựa trên kho tài liệu lịch sử của hệ thống\n\n"
    "Ngoài lĩnh vực lịch sử Việt Nam, mình có thể không đưa ra được câu trả lời đáng tin cậy. Bạn muốn hỏi mình câu hỏi nào về lịch sử Việt Nam không?"
)

NO_EVIDENCE_ANSWER = (
    "Mình chưa tìm thấy đủ bằng chứng trực tiếp trong kho tài liệu để trả lời đáng tin cậy. "
    "Bạn có thể nạp thêm nguồn hoặc hỏi cụ thể hơn về sự kiện, nhân vật hay mốc thời gian."
)

STATIC_CAPABILITY_ANSWER = (
    "Mình là **HistoriAI** — trợ lý nghiên cứu Lịch sử Việt Nam giai đoạn 1945–1975, "
    "được xây dựng trên nền tảng Agentic RAG.\n\n"
    "Mình có thể hỗ trợ bạn trong việc nghiên cứu và tìm hiểu lịch sử Việt Nam, bao gồm:\n\n"
    "* **Tra cứu tư liệu nguồn**: Tìm đoạn tài liệu liên quan trong kho lịch sử.\n"
    "* **Hỏi đáp Agentic RAG**: Lập kế hoạch, truy xuất bằng chứng và tổng hợp câu trả lời.\n"
    "* **Kiểm chứng citation**: Tách claim, đối chiếu nguồn và hiển thị trace kiểm chứng.\n\n"
    "**Ví dụ bạn có thể hỏi mình:**\n"
    "* *\"Nguyên nhân và ý nghĩa của Chiến thắng Điện Biên Phủ là gì?\"*\n"
    "* *\"Tóm tắt diễn biến Chiến dịch Hồ Chí Minh 1975.\"*\n"
    "* *\"Chiến thắng Điện Biên Phủ diễn ra năm nào và nguồn nào xác nhận?\"*"
)


@dataclass
class AgentResult:
    """Structured output returned by the agent pipeline."""

    answer: str
    citations: list[dict[str, Any]]
    mode: str
    trace: dict[str, Any]
    intent: str = ""
    chunks: list[dict[str, Any]] | None = None
    safety_info: dict[str, Any] = field(default_factory=dict)


# ─── State Builder ──────────────────────────────────────────────────────────────


def _build_initial_state(
    query: str,
    session_id: str | None,
    filters: dict | None,
    execution_mode: str,
) -> dict[str, Any]:
    """Build the initial AgentState dict for agent_graph."""
    return {
        "query": query,
        "session_id": session_id,
        "filters": filters,
        "execution_mode": execution_mode,
        "plan": [],
        "current_step": 0,
        "retrieved_chunks": [],
        "timeline_events": [],
        "graph_entities": [],
        "reasoning_steps": [],
        "critic_feedback": None,
        "replanning_required": False,
        "replanning_count": 0,
        "answer": None,
        "citations": [],
        "draft_answer": None,
        "claims": [],
        "verification_result": None,
        "unsupported_claims": [],
        "claim_support_rate": 0.0,
        "critic_result": None,
        "retry_count": 0,
        "final_quality_gate": None,
        "planner_result": None,
        "selected_tools": [],
        "subquestions": [],
        "evidence": [],
        "draft_knowledge": [],
        "agent_trace": [],
        "retrieval_queries": [],
        "timeline_queries": [],
        "graph_slugs": [],
        "web_search_performed": False,
        "world_model_analysis": None,
    }


# ─── Orchestrator ──────────────────────────────────────────────────────────────


class AgentOrchestrator:
    """
    Thin orchestrator: safety + caching + agent_graph.

    All actual pipeline logic is delegated to agent_graph.py.
    This class only handles cross-cutting concerns:
    - Safety (input validation, output filtering)
    - Caching (fast-path cache lookup)
    - Metrics (Prometheus)
    - Graceful degradation (simple fallback when agent_graph fails)
    """

    def __init__(self, enable_safety: bool = True, retriever=None) -> None:
        self.enable_safety = enable_safety
        self.retriever = retriever

    async def _stream_static_text(self, text: str, delay: float = 0.01) -> AsyncIterator[dict]:
        """Stream a static text string in small chunks to preserve newlines and spaces."""
        import asyncio
        chunk_size = 8
        for i in range(0, len(text), chunk_size):
            yield {"type": "token", "token": text[i : i + chunk_size]}
            await asyncio.sleep(delay)

    # ─── Safety helpers ───────────────────────────────────────────────────────

    async def _safety_input_check(
        self,
        query: str,
        session_id: str | None,
    ) -> tuple[bool, dict[str, Any]]:
        """Run input safety checks. Returns (passed, safety_info)."""
        if not self.enable_safety or not session_id:
            return True, {}

        try:
            from app.services.agent.safety_integration import get_safety_integration
            safety = get_safety_integration()
            safety_info = await safety.init_session(session_id)

            is_valid, reason, _ = await safety.validate_input(query)
            if not is_valid:
                logger.warning("unsafe_input_detected", session_id=session_id, reason=reason)
                return False, safety_info

            pii_info = await safety.detect_pii(query)
            if pii_info.get("has_pii"):
                safety_info["pii_detected"] = True
                logger.info("pii_in_input", session_id=session_id)

            return True, safety_info
        except Exception as exc:
            logger.warning("safety_init_failed", error=str(exc))
            return True, {}

    async def _safety_output_check(
        self,
        answer: str,
        session_id: str | None,
    ) -> tuple[str, dict[str, Any]]:
        """Run output safety checks. Returns (filtered_answer, extra_safety_info)."""
        if not self.enable_safety or not session_id:
            return answer, {}

        try:
            from app.services.agent.safety_integration import get_safety_integration
            safety = get_safety_integration()
            filtered, is_safe, removed = await safety.filter_output(answer)
            if not is_safe:
                logger.warning("unsafe_output_filtered", session_id=session_id)
                filtered = "[Nội dung đã được lọc để đảm bảo an toàn]"
            return filtered, {"output_filtered": not is_safe, "removed_items": removed}
        except Exception as exc:
            logger.warning("safety_output_filter_failed", error=str(exc))
            return answer, {}


    # ─── Cache helpers ──────────────────────────────────────────────────────

    # Sentinel strings that identify non-cacheable fallback/error answers
    _CACHE_POISON_MARKERS = (
        "[Phản hồi từ bộ nhớ tạm:",
        "[Nội dung đã được lọc",
        "Mình chưa tìm thấy đủ bằng chứng đã kiểm chứng",
        "không có nguồn trực tiếp",
        "không đủ cơ sở evidence",
        "chưa đủ cơ sở evidence",
        "không đủ cơ sở",
        "chưa đủ cơ sở",
        "chưa thể so sánh có căn cứ",
        "Dịch vụ LLM tạm thời không khả dụng",
        "API_KEY_MISSING",
    )

    _FRESH_WEB_FALLBACK_QUERY_MARKERS = (
        "chiến tranh thế giới",
        "thế chiến",
        "world war",
        "ww1",
        "ww2",
        "war1",
        "war 1",
        "war2",
        "war 2",
        "đệ nhất thế chiến",
        "đệ nhị thế chiến",
        "cách mạng pháp",
        "cách mạng nga",
        "chiến tranh lạnh",
        "lịch sử thế giới",
    )

    @classmethod
    def _requires_fresh_web_fallback(cls, query: str) -> bool:
        normalized = query.lower()
        return any(marker in normalized for marker in cls._FRESH_WEB_FALLBACK_QUERY_MARKERS)

    async def _cache_set(
        self,
        query: str,
        filters: dict | None,
        result: dict[str, Any],
    ) -> None:
        """Cache a result (fire-and-forget).

        Skips caching if the answer is a fallback/error sentinel so that
        subsequent requests can retry the real pipeline instead of receiving
        a stale error from Redis.
        """
        synthesis = (result.get("trace") or {}).get("synthesis") or {}
        if synthesis.get("citation_validation_passed") is False:
            logger.info("cache_skip_failed_citation_validation", query=query[:60])
            return
        answer = result.get("answer", "")
        normalized_answer = answer.lower()
        if any(marker.lower() in normalized_answer for marker in self._CACHE_POISON_MARKERS):
            logger.info("cache_skip_fallback_answer", query=query[:60])
            return
        if self._requires_fresh_web_fallback(query):
            logger.info("cache_skip_web_fallback_query", query=query[:60])
            return
        try:
            from app.services.cache import get_query_cache
            await get_query_cache().set(query, filters, result)
        except Exception as exc:
            logger.warning("cache_store_failed", error=str(exc))

    async def _run_memory_consolidation_background(self, state: dict[str, Any]) -> None:
        """Run memory consolidation as a fire-and-forget background task.

        Called after the answer is streamed to the user so it doesn't block
        user-facing latency. Extracts knowledge drafts from the final answer
        and persists them into the knowledge_drafts table for HITL review.
        """
        try:
            from app.agents.agent_graph import memory_consolidation_node
            await memory_consolidation_node(state)  # type: ignore[arg-type]
            logger.info("background_memory_consolidation_complete", query=str(state.get("query", ""))[:50])
        except Exception as exc:
            logger.warning("background_memory_consolidation_failed", error=str(exc))


    async def _cache_get(
        self,
        query: str,
        filters: dict | None,
    ) -> dict | None:
        """Look up a cached result, evicting stale poisoned entries."""
        if settings.APP_ENV == "testing" or os.environ.get("EVAL_BYPASS_CACHE") == "true":
            return None
        if self._requires_fresh_web_fallback(query):
            logger.info("cache_bypass_web_fallback_query", query=query[:60])
            return None
        try:
            from app.services.cache import get_query_cache
            cached = await get_query_cache().get(query, filters)
            if cached is None:
                return None
            # Evict poisoned cache entry and return None so the pipeline re-runs
            answer = cached.get("answer", "")
            normalized_answer = answer.lower()
            if any(marker.lower() in normalized_answer for marker in self._CACHE_POISON_MARKERS):
                logger.info("cache_evict_poisoned_entry", query=query[:60])
                try:
                    await get_query_cache().delete(query, filters)
                except Exception:
                    pass
                return None
            return cached
        except Exception as exc:
            logger.warning("cache_lookup_failed", error=str(exc))
            return None

    # ─── Complexity Classification ───────────────────────────────────────────

    def _classify_complexity(self, query: str) -> tuple[str, str]:
        """Run keyword-only complexity classification. Returns (mode, intent)."""
        try:
            from app.agents.complexity_classifier import classify_complexity
            result = classify_complexity(query)
            return result.mode, result.intent
        except Exception as exc:
            logger.warning("complexity_classification_failed", error=str(exc))
            return "agentic", "factual"

    @staticmethod
    def _static_direct_answer(intent: str) -> str:
        if intent == "greeting":
            return STATIC_GREETING_ANSWER
        if intent == "capability":
            return STATIC_CAPABILITY_ANSWER
        return STATIC_OUT_OF_SCOPE_ANSWER
    def _apply_execution_policy(self, execution_mode: str) -> str:
        """Map semantic complexity to the enabled deployment path."""
        if execution_mode == "agentic" and not settings.ENABLE_AUTONOMOUS_AGENT_LOOP:
            return "fast_rag"
        return execution_mode

    async def _retrieve_fast(
        self, query: str, filters: dict | None
    ) -> list[dict[str, Any]]:
        """Run retrieval within its share of the end-to-end latency budget."""
        import asyncio
        from app.services.retrieval.query_service import QueryService

        try:
            return await asyncio.wait_for(
                (self.retriever or QueryService()).hybrid_search(
                    query, top_k=6, filters=filters
                ),
                timeout=settings.FAST_RAG_RETRIEVAL_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "fast_rag_retrieval_timeout",
                timeout_seconds=settings.FAST_RAG_RETRIEVAL_TIMEOUT_SECONDS,
                query=query[:60],
            )
            return []

    # ─── Graph Execution ────────────────────────────────────────────────────

    async def _run_agent_graph(self, initial_state: dict[str, Any], thread_id: str = "default-thread") -> dict[str, Any]:
        """Execute the LangGraph agent_graph pipeline."""
        from app.agents.agent_graph import agent_graph
        config = {"configurable": {"thread_id": thread_id}}
        import asyncio
        return await asyncio.wait_for(
            agent_graph.ainvoke(initial_state, config=config),
            timeout=settings.AGENT_TOTAL_TIMEOUT_SECONDS,
        )

    async def _stream_agent_graph(
        self,
        initial_state: dict[str, Any],
        thread_id: str = "default-thread",
    ) -> AsyncIterator[dict]:
        """Stream the LangGraph agent_graph pipeline."""
        import asyncio
        from app.agents.agent_graph import agent_graph

        config = {"configurable": {"thread_id": thread_id}}
        stream = agent_graph.astream(initial_state, config=config)
        deadline = asyncio.get_running_loop().time() + settings.AGENT_TOTAL_TIMEOUT_SECONDS
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise asyncio.TimeoutError("agent graph exceeded total latency budget")
            try:
                chunk = await asyncio.wait_for(anext(stream), timeout=remaining)
            except StopAsyncIteration:
                return
            yield chunk

    # ─── Simple Fallback (minimal — only when agent_graph fails) ───────────────

    async def _fallback_answer(
        self,
        query: str,
        db: AsyncSession,
    ) -> AgentResult:
        """
        Minimal fallback when agent_graph is unavailable or fails.

        Uses direct retrieval + synthesizer WITHOUT the full workflow pipeline.
        This is intentionally simple — the full pipeline lives in agent_graph.
        """
        logger.warning("using_fallback_pipeline", query=query[:50])

        try:
            from app.services.retrieval.query_service import QueryService
            from app.agents.synthesizer import AnswerSynthesizer

            qs = QueryService()
            chunks = await qs.hybrid_search(query=query, top_k=5)

            synthesizer = AnswerSynthesizer()
            result = await synthesizer.synthesize(
                query=query,
                intent="factual",
                chunks=chunks,
            )

            answer_text = result.answer or "Không thể tổng hợp câu trả lời."

            return AgentResult(
                answer=answer_text,
                citations=[
                    {
                        "document_id": c.get("document_id", ""),
                        "document_title": c.get("document_title", "Wikipedia"),
                        "source_url": c.get("source_url", ""),
                        "chunk_id": c.get("chunk_id", ""),
                        "section_title": c.get("section_title", ""),
                        "excerpt": str(c.get("content", ""))[:120] + "...",
                        "score": c.get("score", 0),
                    }
                    for c in chunks[:4]
                ],
                mode="factual",
                trace={"intent": "factual", "workflow": "fallback", "cache_hit": False},
                intent="factual",
                chunks=chunks,
            )
        except Exception as exc:
            logger.error("fallback_pipeline_failed", error=str(exc))
            return AgentResult(
                answer="Không thể tổng hợp câu trả lời do lỗi hệ thống.",
                citations=[],
                mode="error",
                trace={"intent": "factual", "workflow": "fallback_error", "cache_hit": False},
                intent="factual",
            )

    # ─── Public API ──────────────────────────────────────────────────────────

    async def answer(
        self,
        query: str,
        db: AsyncSession,
        mode: str | None = None,
        filters: dict | None = None,
        return_chunks: bool = False,
        session_id: str | None = None,
    ) -> AgentResult:
        """Execute the agent pipeline and return a structured result."""

        started = perf_counter()

        # Safety: Input
        passed, safety_info = await self._safety_input_check(query, session_id)
        if not passed:
            return AgentResult(
                answer=f"Câu hỏi không được chấp nhận: {safety_info.get('reason', 'Unknown')}",
                citations=[],
                mode="blocked",
                trace={"blocked": True},
                intent="blocked",
                safety_info=safety_info,
            )

        # Cache fast path
        cached = await self._cache_get(query, filters)
        if cached:
            logger.info("agent_answer_cached", query=query[:50])
            return AgentResult(
                answer=cached["answer"],
                citations=cached.get("citations", []),
                mode=cached.get("mode", mode or "factual"),
                trace={**cached.get("trace", {}), "cache_hit": True},
                intent=cached.get("intent", ""),
                chunks=None,
            )

        # Domain Guardrail check (Fast-path reject)
        from app.agents.domain_classifier import _classifier, DomainDecision

        llm_checked = False

        domain_res = _classifier.classify_rules(query)
        if domain_res is None:
            # Ambiguous input is allowed into retrieval. This removes a serial
            # LLM classifier call; an empty corpus result is handled by the
            # grounded no-evidence gate instead of guessing the domain.
            from app.agents.domain_classifier import DomainResult
            domain_res = DomainResult(
                decision=DomainDecision.IN_SCOPE,
                confidence=0.5,
                source="fallback",
                reason="Ambiguous query accepted for evidence lookup.",
            )

        if domain_res.decision == DomainDecision.OUT_OF_SCOPE:
            if domain_res.reason.startswith("Mình chưa hiểu rõ"):
                answer_text = domain_res.reason
            else:
                from app.services.agent.workflows.out_of_scope import OutOfScopeWorkflow
                workflow = OutOfScopeWorkflow()
                wf_res = await workflow.execute(query)
                answer_text = wf_res["answer"]
            
            result = AgentResult(
                answer=answer_text,
                citations=[],
                mode="direct_llm",
                trace={
                    "workflow": "early_route_out_of_scope",
                    "cache_hit": False,
                    "reason": domain_res.reason,
                    "agent_trace": [
                        {
                            "agent": "Domain Guardrail",
                            "action": f"Phát hiện truy vấn ngoài phạm vi (out_of_scope). Lý do: {domain_res.reason}",
                            "status": "success",
                        }
                    ],
                },
                intent="out_of_scope",
                chunks=[],
            )
            await self._cache_set(query, filters, {
                "answer": result.answer,
                "citations": result.citations,
                "mode": result.mode,
                "trace": result.trace,
                "intent": result.intent,
            })
            return result


        # Complexity classification (0 LLM cost)
        execution_mode, intent = self._classify_complexity(query)
        execution_mode = self._apply_execution_policy(execution_mode)

        logger.info(
            "complexity_routed",
            mode=execution_mode,
            intent=intent,
            query=query[:60],
        )

        # Direct intents are deterministic and require no provider call.
        if intent in ("greeting", "out_of_scope", "capability"):
            answer_text = self._static_direct_answer(intent)
            result = AgentResult(
                answer=answer_text,
                citations=[],
                mode="direct",
                trace={
                    "workflow": f"early_route_{intent}",
                    "cache_hit": False,
                    "agent_trace": [{
                        "agent": "Orchestrator Gateway",
                        "action": f"Phân luồng trực tiếp truy vấn {intent}.",
                        "status": "success",
                    }],
                },
                intent=intent,
                chunks=[],
            )
            await self._cache_set(query, filters, {
                "answer": result.answer,
                "citations": [],
                "mode": result.mode,
                "trace": result.trace,
                "intent": intent,
            })
            return result

        # RAG pipeline requires LLM verification
        if not llm_checked:
            from app.core.credentials import CredentialValidator
            await CredentialValidator().ensure_llm_available()
            llm_checked = True

        # Direct Fast RAG path (avoiding LangGraph overhead completely)
        if execution_mode == "fast_rag":
            retrieved = await self._retrieve_fast(query, filters)
            
            from app.agents.fast_rag import focus_chunks_for_query
            focused_chunks = focus_chunks_for_query(query, retrieved)
            if not focused_chunks:
                return AgentResult(
                    answer=NO_EVIDENCE_ANSWER,
                    citations=[],
                    mode="degraded",
                    trace={
                        "intent": intent,
                        "workflow": "fast_rag_no_evidence",
                        "cache_hit": False,
                        "total_ms": int((perf_counter() - started) * 1000),
                    },
                    intent=intent,
                    chunks=[] if return_chunks else None,
                    safety_info=safety_info,
                )
            
            from app.agents.fast_rag import build_fast_rag_prompt
            from app.services.llm.client import get_llm_client

            prompt_spec = build_fast_rag_prompt(query, focused_chunks)
            answer_text = await get_llm_client().generate(
                prompt_spec.user,
                system=prompt_spec.system,
                max_tokens=prompt_spec.max_tokens,
            )
            
            # Post-process strip stray CJK characters
            try:
                from app.services.ingestion.cleaner import ContentCleaner
                _cleaner = ContentCleaner(min_content_length=0)
                answer_text = _cleaner.remove_cjk_characters(answer_text)
            except Exception:
                pass
                
            from app.agents.fast_rag import ground_answer
            grounded = ground_answer(
                answer_text,
                query,
                focused_chunks,
                repair_invalid=True,
            )
            answer_text = grounded.answer
            citations = grounded.citations
            citation_validation_passed = grounded.citation_validation_passed

            # Output check
            answer_text, extra_safety = await self._safety_output_check(answer_text, session_id)
            safety_info.update(extra_safety)
            
            # Build agent_trace showing only what was executed
            agent_trace = [
                {
                    "agent": "Orchestrator Gateway",
                    "action": f"Phát hiện truy vấn factual. Phân luồng nhanh Fast RAG (hybrid_search -> rerank -> reasoning).",
                    "status": "success",
                },
                {
                    "agent": "Retrieval Agent",
                    "action": f"Tìm kiếm hybrid và phân hạng chéo (rerank) thành công {len(retrieved)} văn bản gốc.",
                    "status": "success",
                },
                {
                    "agent": "Reasoning Agent",
                    "action": f"Tổng hợp câu trả lời dựa trên {len(focused_chunks[:8])} nguồn tài liệu gốc.",
                    "status": "success",
                }
            ]
            
            total_ms = int((perf_counter() - started) * 1000)
            self._record_metrics(execution_mode, total_ms, len(citations))
            
            result = AgentResult(
                answer=answer_text,
                citations=citations,
                mode=execution_mode,
                trace={
                    "intent": execution_mode,
                    "workflow": "fast_rag_pipeline",
                    "agent_trace": agent_trace,
                    "total_ms": total_ms,
                    "synthesis": {
                        "used_llm": True,
                        "citation_validation_passed": citation_validation_passed,
                        "extractive_fallback": grounded.extractive_fallback,
                    },
                    "tools_used": ["hybrid_search", "rerank", "reasoning"],
                },
                intent=execution_mode,
                chunks=focused_chunks if return_chunks else None,
                safety_info=safety_info,
            )
            
            # Cache the result
            await self._cache_set(query, filters, {
                "answer": result.answer,
                "citations": result.citations,
                "mode": result.mode,
                "trace": result.trace,
                "intent": result.intent,
            })
            
            return result

        # Agent graph pipeline (primary)
        initial_state = _build_initial_state(
            query, session_id, filters, execution_mode
        )

        try:
            thread_id = session_id or "default-thread"
            result_state = await self._run_agent_graph(initial_state, thread_id)
        except TimeoutError as exc:
            logger.error("agent_graph_latency_budget_exceeded", error=str(exc), query=query[:50])
            return AgentResult(
                answer=NO_EVIDENCE_ANSWER,
                citations=[],
                mode="degraded",
                trace={"workflow": "agent_graph_timeout", "cache_hit": False},
                intent=intent,
                chunks=[] if return_chunks else None,
                safety_info=safety_info,
            )
        except Exception as exc:
            logger.error(
                "agent_graph_failed_using_fallback",
                error=str(exc),
                query=query[:50],
            )
            return await self._fallback_answer(query, db)

        # Extract results
        answer_text = result_state.get("answer") or "Không thể tổng hợp câu trả lời."
        citations = result_state.get("citations") or []
        chunks = result_state.get("retrieved_chunks") or []

        # Safety: Output
        answer_text, extra_safety = await self._safety_output_check(answer_text, session_id)
        safety_info.update(extra_safety)

        # Metrics
        total_ms = int((perf_counter() - started) * 1000)
        self._record_metrics(execution_mode, total_ms, len(citations))

        trace_data = {
            "intent": execution_mode,
            "workflow": "langgraph_multi_agent",
            "agent_trace": result_state.get("agent_trace", []),
            "total_ms": total_ms,
            "synthesis": {
                "used_llm": True,
                "citation_validation_passed": bool((result_state.get("final_quality_gate") or {}).get("pass"))
                or not result_state.get("verification_result"),
            },
            "planner_result": result_state.get("planner_result"),
            "verification_result": result_state.get("verification_result"),
            "critic_result": result_state.get("critic_result"),
            "final_quality_gate": result_state.get("final_quality_gate"),
            "tools_used": result_state.get("selected_tools") or [
                "hybrid_search",
                "citation_verifier",
                "critic",
            ],
        }

        result = AgentResult(
            answer=answer_text,
            citations=citations,
            mode=execution_mode,
            trace=trace_data,
            intent=execution_mode,
            chunks=chunks if return_chunks else None,
            safety_info=safety_info,
        )

        # Cache result
        await self._cache_set(query, filters, {
            "answer": result.answer,
            "citations": result.citations,
            "mode": result.mode,
            "trace": result.trace,
            "intent": result.intent,
        })

        return result

    async def answer_stream(
        self,
        query: str,
        db: AsyncSession,
        mode: str | None = None,
        filters: dict | None = None,
        session_id: str | None = None,
    ) -> AsyncIterator[dict]:
        """
        Execute the agent pipeline with SSE streaming.

        Uses agent_graph.astream() for node-level streaming.
        Falls back to minimal streaming if agent_graph fails.
        """

        started = perf_counter()

        # Safety input check
        passed, safety_info = await self._safety_input_check(query, session_id)
        if not passed:
            yield {"type": "error", "error": f"Câu hỏi không được chấp nhận."}
            yield {"type": "done"}
            return

        # Cache fast path
        cached = await self._cache_get(query, filters)
        if cached:
            yield {"type": "stage", "stage": "classifying"}
            yield {"type": "stage", "stage": "retrieving"}
            yield {"type": "stage", "stage": "verifying"}
            yield {"type": "stage", "stage": "generating"}
            async for token in self._stream_static_text(cached["answer"], delay=0.01):
                yield token
            yield {"type": "citations", "citations": cached.get("citations", [])}
            yield {"type": "trace", "trace": {**cached.get("trace", {}), "cache_hit": True}}
            yield {"type": "done"}
            return

        # Domain Guardrail check (Fast-path reject)
        from app.agents.domain_classifier import _classifier, DomainDecision

        llm_checked = False

        domain_res = _classifier.classify_rules(query)
        if domain_res is None:
            from app.agents.domain_classifier import DomainResult
            domain_res = DomainResult(
                decision=DomainDecision.IN_SCOPE,
                confidence=0.5,
                source="fallback",
                reason="Ambiguous query accepted for evidence lookup.",
            )

        if domain_res.decision == DomainDecision.OUT_OF_SCOPE:
            yield {"type": "stage", "stage": "classifying"}
            yield {"type": "stage", "stage": "generating"}
            yield {
                "type": "trace_step",
                "step": {
                    "agent": "Domain Guardrail",
                    "action": f"Phát hiện truy vấn ngoài phạm vi (out_of_scope). Lý do: {domain_res.reason}",
                    "status": "success",
                },
            }
            
            if domain_res.reason.startswith("Mình chưa hiểu rõ"):
                answer_text = domain_res.reason
            else:
                from app.services.agent.workflows.out_of_scope import OutOfScopeWorkflow
                workflow = OutOfScopeWorkflow()
                wf_res = await workflow.execute(query)
                answer_text = wf_res["answer"]
            
            async for token in self._stream_static_text(answer_text, delay=0.01):
                yield token
                
            trace_dict = {
                "intent": "out_of_scope",
                "workflow": "early_route_out_of_scope",
                "cache_hit": False,
                "reason": domain_res.reason,
                "agent_trace": [
                    {
                        "agent": "Domain Guardrail",
                        "action": f"Phát hiện truy vấn ngoài phạm vi (out_of_scope). Lý do: {domain_res.reason}",
                        "status": "success",
                    }
                ],
            }
            await self._cache_set(query, filters, {
                "answer": answer_text,
                "citations": [],
                "mode": "fast",
                "trace": trace_dict,
                "intent": "out_of_scope",
            })
            
            yield {"type": "citations", "citations": []}
            yield {"type": "trace", "trace": trace_dict}
            yield {"type": "done"}
            return


        # Complexity classification
        execution_mode, intent = self._classify_complexity(query)
        execution_mode = self._apply_execution_policy(execution_mode)

        yield {"type": "stage", "stage": "classifying"}

        # Direct intents are deterministic and stream immediately.
        if intent in ("greeting", "out_of_scope", "capability"):
            yield {"type": "stage", "stage": "generating"}
            answer_text = self._static_direct_answer(intent)
            async for token in self._stream_static_text(answer_text, delay=0):
                yield token
            trace_dict = {
                "intent": intent,
                "workflow": f"early_route_{intent}",
                "cache_hit": False,
                "agent_trace": [{
                    "agent": "Orchestrator Gateway",
                    "action": f"Phân luồng trực tiếp truy vấn {intent}.",
                    "status": "success",
                }],
            }
            await self._cache_set(query, filters, {
                "answer": answer_text,
                "citations": [],
                "mode": "direct",
                "trace": trace_dict,
                "intent": intent,
            })
            yield {"type": "citations", "citations": []}
            yield {"type": "trace", "trace": trace_dict}
            yield {"type": "done"}
            return

        # RAG pipeline requires LLM verification
        if not llm_checked:
            try:
                from app.core.credentials import CredentialValidator
                await CredentialValidator().ensure_llm_available()
                llm_checked = True
            except Exception as exc:
                yield {"type": "error", "error": str(exc)}
                yield {"type": "done"}
                return

        # Direct Fast RAG streaming path
        if execution_mode == "fast_rag":
            yield {"type": "stage", "stage": "classifying"}
            yield {
                "type": "trace_step",
                "step": {
                    "agent": "Orchestrator Gateway",
                    "action": "Phát hiện truy vấn factual. Phân luồng nhanh Fast RAG (hybrid_search -> rerank -> reasoning).",
                    "status": "success",
                },
            }
            
            yield {"type": "stage", "stage": "retrieving"}
            retrieved = await self._retrieve_fast(query, filters)
            
            from app.agents.fast_rag import focus_chunks_for_query
            focused_chunks = focus_chunks_for_query(query, retrieved)
            if not focused_chunks:
                async for token in self._stream_static_text(NO_EVIDENCE_ANSWER, delay=0):
                    yield token
                yield {"type": "citations", "citations": []}
                yield {
                    "type": "trace",
                    "trace": {
                        "intent": intent,
                        "workflow": "fast_rag_no_evidence",
                        "cache_hit": False,
                        "total_ms": int((perf_counter() - started) * 1000),
                    },
                }
                yield {"type": "done"}
                return
            
            yield {
                "type": "trace_step",
                "step": {
                    "agent": "Retrieval Agent",
                    "action": f"Tìm kiếm hybrid và phân hạng chéo (rerank) thành công {len(retrieved)} văn bản gốc.",
                    "status": "success",
                },
            }
            
            yield {"type": "stage", "stage": "generating"}
            yield {
                "type": "trace_step",
                "step": {
                    "agent": "Reasoning Agent",
                    "action": "Đang tổng hợp và đối chiếu trích dẫn câu trả lời...",
                    "status": "pending",
                },
            }
            
            from app.agents.fast_rag import build_fast_rag_prompt
            from app.services.llm.client import get_llm_client

            prompt_spec = build_fast_rag_prompt(query, focused_chunks)
            llm = get_llm_client()
            raw_answer = ""
            async for token_obj in llm.astream(
                prompt_spec.user,
                system=prompt_spec.system,
                max_tokens=prompt_spec.max_tokens,
            ):
                token = token_obj.text
                raw_answer += token
                yield {"type": "token", "token": token}
                
            # Post-process strip CJK
            try:
                from app.services.ingestion.cleaner import ContentCleaner
                _cleaner = ContentCleaner(min_content_length=0)
                raw_answer = _cleaner.remove_cjk_characters(raw_answer)
            except Exception:
                pass
                
            # Safety output check
            raw_answer, extra_safety = await self._safety_output_check(raw_answer, session_id)
            
            yield {
                "type": "trace_step",
                "step": {
                    "agent": "Reasoning Agent",
                    "action": f"Tổng hợp câu trả lời dựa trên {len(focused_chunks[:8])} nguồn tài liệu gốc.",
                    "status": "success",
                },
            }
            
            from app.agents.fast_rag import ground_answer
            grounded = ground_answer(
                raw_answer,
                query,
                focused_chunks,
                repair_invalid=False,
            )
            citations = grounded.citations
            citation_validation_passed = grounded.citation_validation_passed

            agent_trace = [
                {
                    "agent": "Orchestrator Gateway",
                    "action": f"Phát hiện truy vấn factual. Phân luồng nhanh Fast RAG (hybrid_search -> rerank -> reasoning).",
                    "status": "success",
                },
                {
                    "agent": "Retrieval Agent",
                    "action": f"Tìm kiếm hybrid và phân hạng chéo (rerank) thành công {len(retrieved)} văn bản gốc.",
                    "status": "success",
                },
                {
                    "agent": "Reasoning Agent",
                    "action": f"Tổng hợp câu trả lời dựa trên {len(focused_chunks[:8])} nguồn tài liệu gốc.",
                    "status": "success",
                }
            ]
            
            total_ms = int((perf_counter() - started) * 1000)
            self._record_metrics(execution_mode, total_ms, len(citations))
            
            trace_dict = {
                "intent": execution_mode,
                "workflow": "fast_rag_pipeline",
                "agent_trace": agent_trace,
                "total_ms": total_ms,
                "synthesis": {
                    "used_llm": True,
                    "citation_validation_passed": citation_validation_passed,
                },
                "tools_used": ["hybrid_search", "rerank", "reasoning"],
            }
            
            await self._cache_set(query, filters, {
                "answer": raw_answer,
                "citations": citations,
                "mode": execution_mode,
                "trace": trace_dict,
                "intent": execution_mode,
            })
            
            yield {"type": "citations", "citations": citations}
            yield {"type": "trace", "trace": trace_dict}
            yield {"type": "done"}
            return

        initial_state = _build_initial_state(
            query, session_id, filters, execution_mode
        )
        initial_state["intent"] = intent

        # Yield initial supervisor pending step
        yield {
            "type": "trace_step",
            "step": {
                "agent": "Supervisor",
                "action": "Đang phân loại và lập kế hoạch...",
                "status": "pending",
            },
        }

        try:
            result_state = initial_state
            last_trace_idx = 0

            thread_id = session_id or "default-thread"
            async for chunk in self._stream_agent_graph(initial_state, thread_id):
                # Merge state updates
                for node_name, val in chunk.items():
                    if val:
                        for k, v in val.items():
                            result_state[k] = v

                # Map nodes to stages
                for node_name in chunk.keys():
                    if node_name == "supervisor_node":
                        yield {"type": "stage", "stage": "classifying"}
                    elif node_name == "planner_node":
                        yield {"type": "stage", "stage": "classifying"}
                    elif node_name in ("retrieval_node", "web_search_node", "timeline_node", "graph_node", "evidence_builder_node", "query_rewrite_node"):
                        yield {"type": "stage", "stage": "retrieving"}
                    elif node_name == "world_model_node":
                        yield {"type": "stage", "stage": "generating"}
                    elif node_name in ("claim_extractor_node", "citation_verifier_node", "critic_node", "final_answer_node"):
                        yield {"type": "stage", "stage": "verifying"}
                    elif node_name in ("reasoning_node", "memory_consolidation_node"):
                        yield {"type": "stage", "stage": "generating"}

                # Stream completed trace steps
                current_trace = result_state.get("agent_trace", [])
                while last_trace_idx < len(current_trace):
                    yield {
                        "type": "trace_step",
                        "step": {
                            "agent": current_trace[last_trace_idx].get("agent", ""),
                            "action": current_trace[last_trace_idx].get("action", ""),
                            "status": current_trace[last_trace_idx].get("status", "success"),
                        },
                    }
                    last_trace_idx += 1

                # Yield pending next step
                for node_name in chunk.keys():
                    next_node = self._predict_next_node(node_name, result_state)
                    if next_node and next_node != "supervisor_node":
                        agent_name = {
                            "retrieval_node": "Retrieval Agent",
                            "web_search_node": "Web Search Agent",
                            "timeline_node": "Timeline Agent",
                            "graph_node": "Knowledge Graph Agent",
                            "evidence_builder_node": "Evidence Builder",
                            "world_model_node": "World Model Agent",
                            "reasoning_node": "Reasoning Agent",
                            "claim_extractor_node": "Claim Extractor",
                            "citation_verifier_node": "Citation Verifier",
                            "critic_node": "Critic Agent",
                            "query_rewrite_node": "Query Rewrite Agent",
                            "final_answer_node": "Final Answer Gate",
                            "memory_consolidation_node": "Memory Consolidation Agent",
                        }.get(next_node, "System")
                        yield {
                            "type": "trace_step",
                            "step": {
                                "agent": agent_name,
                                "action": "Đang xử lý...",
                                "status": "pending",
                            },
                        }

                    yield {
                        "type": "trace",
                        "trace": {
                            "intent": result_state.get("intent") or execution_mode,
                            "workflow": "langgraph_multi_agent",
                            "agent_trace": current_trace,
                            "total_ms": int((perf_counter() - started) * 1000),
                            "synthesis": {
                                "used_llm": True,
                                "citation_validation_passed": bool((result_state.get("final_quality_gate") or {}).get("pass"))
                                or not result_state.get("verification_result"),
                            },
                            "planner_result": result_state.get("planner_result"),
                            "verification_result": result_state.get("verification_result"),
                            "critic_result": result_state.get("critic_result"),
                            "final_quality_gate": result_state.get("final_quality_gate"),
                        },
                    }

            # Stream the final answer tokens
            answer_text = result_state.get("answer") or "Không thể tổng hợp câu trả lời."
            citations = result_state.get("citations") or []

            # Safety output check
            answer_text, _ = await self._safety_output_check(answer_text, session_id)

            import asyncio
            words = answer_text.split(" ")
            for i, word in enumerate(words):
                token = word + (" " if i < len(words) - 1 else "")
                yield {"type": "token", "token": token}
                await asyncio.sleep(0.01)

            trace_data = {
                "intent": execution_mode,
                "workflow": "langgraph_multi_agent",
                "agent_trace": result_state.get("agent_trace", []),
                "total_ms": int((perf_counter() - started) * 1000),
                "synthesis": {
                    "used_llm": True,
                    "citation_validation_passed": bool((result_state.get("final_quality_gate") or {}).get("pass"))
                    or not result_state.get("verification_result"),
                },
                "planner_result": result_state.get("planner_result"),
                "verification_result": result_state.get("verification_result"),
                "critic_result": result_state.get("critic_result"),
                "final_quality_gate": result_state.get("final_quality_gate"),
                "tools_used": result_state.get("selected_tools") or [
                    "hybrid_search",
                    "citation_verifier",
                    "critic",
                ],
            }

            yield {"type": "citations", "citations": citations}
            yield {"type": "trace", "trace": trace_data}
            yield {"type": "done"}

            # Fire memory consolidation as a non-blocking background task.
            # This saves 4–6s of user-facing latency — LLM call for knowledge extraction
            # runs after the answer is already delivered to the client.
            import asyncio as _asyncio
            final_state_for_memory = dict(result_state)
            _asyncio.create_task(self._run_memory_consolidation_background(final_state_for_memory))

        except TimeoutError as exc:
            logger.error("agent_graph_stream_latency_budget_exceeded", error=str(exc), query=query[:50])
            async for token in self._stream_static_text(NO_EVIDENCE_ANSWER, delay=0):
                yield token
            yield {"type": "citations", "citations": []}
            yield {"type": "trace", "trace": {"workflow": "agent_graph_timeout", "cache_hit": False}}
            yield {"type": "done"}
            return
        except Exception as exc:
            logger.error("agent_graph_stream_failed", error=str(exc), query=query[:50])
            # Minimal fallback streaming
            fallback_result = await self._fallback_answer(query, db)
            import asyncio
            words = fallback_result.answer.split(" ")
            for i, word in enumerate(words):
                yield {"type": "token", "token": word + (" " if i < len(words) - 1 else "")}
                await asyncio.sleep(0.01)
            yield {"type": "citations", "citations": fallback_result.citations}
            yield {"type": "trace", "trace": fallback_result.trace}
            yield {"type": "done"}

        # Cache result (fire-and-forget — do NOT await to avoid blocking after generator ends)
        import asyncio as _asyncio2
        final_answer = result_state.get("answer", "") if "result_state" in dir() else ""
        final_citations = result_state.get("citations", []) if "result_state" in dir() else []
        if final_answer:
            _asyncio2.create_task(self._cache_set(query, filters, {
                "answer": final_answer,
                "citations": final_citations,
                "mode": execution_mode,
                "trace": {},
                "intent": execution_mode,
            }))


    def _predict_next_node(self, current_node: str, state: dict[str, Any]) -> str | None:
        """Predict the next node name for pending-step display."""
        m = state.get("execution_mode", "agentic")
        plan = state.get("plan", [])
        current_step = state.get("current_step", 0)

        node_map = {
            "supervisor_node": (
                "planner_node" if not state.get("planner_result")
                else plan[current_step] if current_step < len(plan)
                else "evidence_builder_node" if not state.get("evidence") and (
                    state.get("retrieved_chunks") or state.get("timeline_events") or state.get("graph_entities")
                )
                else ("world_model_node" if m == "agentic" else "reasoning_node")
            ),
            "planner_node": "supervisor_node",
            "evidence_builder_node": "supervisor_node",
            "world_model_node": "reasoning_node",
            "reasoning_node": "claim_extractor_node",
            "claim_extractor_node": "citation_verifier_node",
            "citation_verifier_node": "critic_node",
            "critic_node": (
                "query_rewrite_node" if (state.get("critic_result") or {}).get("next_action") == "retrieve_more" and state.get("retry_count", 0) < 2
                else "final_answer_node"
            ),
            "query_rewrite_node": "supervisor_node",
            # final_answer_node → END in the graph; memory consolidation is background task
            "final_answer_node": None,
        }
        return node_map.get(current_node)

    def _record_metrics(
        self,
        intent: str,
        total_ms: int,
        citation_count: int,
    ) -> None:
        """Record Prometheus metrics (best-effort)."""
        try:
            from app.core.metrics import QUERY_TOTAL, QUERY_LATENCY
            QUERY_TOTAL.labels(intent=intent, status="success").inc()
            QUERY_LATENCY.labels(stage="total").observe(total_ms / 1000)
        except Exception:
            pass
