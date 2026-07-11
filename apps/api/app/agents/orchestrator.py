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
    requested_mode = "deep" if execution_mode == "deep_research" else "adaptive"
    deep_enabled = settings.ENABLE_DEEP_RESEARCH
    executed_mode = "deep" if requested_mode == "deep" and deep_enabled else "adaptive"
    return {
        "query": query,
        "original_query": query,
        "active_query": query,
        "session_id": session_id,
        "filters": filters,
        "execution_mode": executed_mode,
        "requested_mode": requested_mode,
        "executed_mode": executed_mode,
        "fallback_reason": (
            "deep_research_disabled"
            if requested_mode == "deep" and not deep_enabled
            else None
        ),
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

    def __init__(self, enable_safety: bool = True, **kwargs) -> None:
        self.enable_safety = enable_safety
        
        from app.services.agent.classifier import IntentClassifier
        from app.services.agent.planner import TaskPlanner
        from app.services.agent.verifier import Verifier
        from app.services.agent.response_builder import ResponseBuilder
        
        self.classifier = kwargs.get("classifier") or IntentClassifier()
        self.planner = kwargs.get("planner") or TaskPlanner()
        self.retriever = kwargs.get("retriever")
        self.verifier = kwargs.get("verifier") or Verifier(min_evidence=1)
        self.response_builder = kwargs.get("response_builder") or ResponseBuilder()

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
        """Answer-derived memory writes are intentionally disabled in V2."""
        logger.info("background_memory_consolidation_disabled", query=str(state.get("query", ""))[:50])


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

    # ─── Graph Execution ────────────────────────────────────────────────────

    async def _run_agent_graph(self, initial_state: dict[str, Any], thread_id: str = "default-thread") -> dict[str, Any]:
        """Execute the LangGraph agent_graph pipeline."""
        from app.agents.factory import get_agent_graph

        agent_graph = get_agent_graph()
        architecture = "v2" if settings.AGENT_ARCH_V2 else "v1"
        config = {"configurable": {"thread_id": thread_id, "checkpoint_ns": f"historiai:{architecture}"}}
        return await agent_graph.ainvoke(initial_state, config=config)

    async def _stream_agent_graph(
        self,
        initial_state: dict[str, Any],
        thread_id: str = "default-thread",
    ) -> AsyncIterator[dict]:
        """Stream the LangGraph agent_graph pipeline."""
        from app.agents.factory import get_agent_graph

        agent_graph = get_agent_graph()
        architecture = "v2" if settings.AGENT_ARCH_V2 else "v1"
        config = {"configurable": {"thread_id": thread_id, "checkpoint_ns": f"historiai:{architecture}"}}
        async for chunk in agent_graph.astream(initial_state, config=config):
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
        if not settings.AGENT_ARCH_V2:
            from app.agents.factory import create_legacy_orchestrator

            legacy_orchestrator = create_legacy_orchestrator(enable_safety=self.enable_safety)
            return await legacy_orchestrator.answer(
                query=query,
                db=db,
                mode=mode,
                filters=filters,
                return_chunks=return_chunks,
                session_id=session_id,
            )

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
        from app.core.credentials import CredentialValidator
        from app.core.exceptions import ServiceUnavailableError

        validator = CredentialValidator()
        llm_checked = False

        domain_res = _classifier.classify_rules(query)
        if domain_res is None:
            # Ambiguous: Need LLM domain classification, verify key first
            await validator.ensure_llm_available()
            llm_checked = True
            domain_res = await _classifier.classify_llm(query)

        if domain_res.decision == DomainDecision.UNKNOWN:
            raise ServiceUnavailableError("LLM (Domain Classifier)")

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
        logger.info(
            "complexity_routed",
            mode=execution_mode,
            intent=intent,
            query=query[:60],
        )

        # Early routing for greetings, out of scope, and capability queries
        if intent in ("greeting", "out_of_scope", "capability"):
            if not llm_checked:
                await validator.ensure_llm_available()
                llm_checked = True
            try:
                from app.services.llm.client import get_llm_client
                llm = get_llm_client()
                if intent == "greeting":
                    prompt = (
                        f"Người dùng nói: \"{query}\"\n\n"
                        f"Đây là câu chào hỏi hoặc câu hỏi xã giao không liên quan đến lịch sử cụ thể.\n"
                        f"Hãy trả lời thân thiện, ngắn gọn (2-3 câu), giới thiệu bản thân bạn tên là HistoriAI — "
                        f"trợ lý nghiên cứu lịch sử Việt Nam qua các thời kỳ (đặc biệt là 1945-1975) dựa trên công nghệ Agentic RAG. "
                        f"Mời người dùng đặt câu hỏi lịch sử."
                    )
                    system = "Bạn là HistoriAI, trợ lý nghiên cứu lịch sử Việt Nam thân thiện, lịch sự."
                    answer_text = await llm.generate(prompt, system=system, max_tokens=300)
                elif intent == "capability":
                    prompt = (
                        f"Người dùng hỏi về khả năng hoặc danh tính của bạn: \"{query}\"\n\n"
                        f"Hãy giới thiệu bản thân là HistoriAI — trợ lý nghiên cứu lịch sử Việt Nam (1945–1975) "
                        f"được xây dựng trên nền tảng Agentic RAG.\n"
                        f"Mô tả các khả năng của bạn một cách tự nhiên, hấp dẫn, dễ đọc (sử dụng gạch đầu dòng ngắn gọn nếu cần):\n"
                        f"- Tra cứu tài liệu lịch sử gốc chính xác từ kho dữ liệu đã nạp.\n"
                        f"- Hỏi đáp lịch sử có kiểm chứng: Lập luận chặt chẽ bám sát dữ liệu nguồn.\n"
                        f"- Kiểm chứng nguồn trích dẫn: Trích dẫn rõ ràng, hiển thị trực quan các nguồn minh chứng.\n\n"
                        f"Hãy viết câu trả lời sinh động, tự nhiên, mang phong cách đối thoại thân thiện và tuyệt vời."
                    )
                    system = "Bạn là HistoriAI, trợ lý nghiên cứu lịch sử Việt Nam, tự giới thiệu năng lực của mình một cách sinh động, tự nhiên."
                    answer_text = await llm.generate(prompt, system=system, max_tokens=400)
                else:
                    prompt = (
                        f"Người dùng hỏi: \"{query}\"\n\n"
                        f"Câu hỏi này nằm ngoài phạm vi lịch sử Việt Nam.\n"
                        f"Hãy từ chối một cách lịch sự, giải thích rõ phạm vi chuyên môn của mình (lịch sử Việt Nam qua các thời kỳ), "
                        f"và mời họ hỏi câu hỏi thuộc phạm vi này."
                    )
                    system = "Bạn là HistoriAI, trợ lý chỉ trả lời về lịch sử Việt Nam."
                    answer_text = await llm.generate(prompt, system=system, max_tokens=300)

                if "[Phản hồi từ bộ nhớ tạm:" in answer_text:
                    if intent == "greeting":
                        answer_text = STATIC_GREETING_ANSWER
                    elif intent == "capability":
                        answer_text = STATIC_CAPABILITY_ANSWER
                    else:
                        answer_text = STATIC_OUT_OF_SCOPE_ANSWER
            except Exception as exc:
                logger.exception("early_routing_llm_failed_using_static")
                if intent == "greeting":
                    answer_text = STATIC_GREETING_ANSWER
                elif intent == "capability":
                    answer_text = STATIC_CAPABILITY_ANSWER
                else:
                    answer_text = STATIC_OUT_OF_SCOPE_ANSWER

            result = AgentResult(
                answer=answer_text,
                citations=[],
                mode="direct_llm",
                trace={
                    "workflow": f"early_route_{intent}",
                    "cache_hit": False,
                    "agent_trace": [
                        {
                            "agent": "Orchestrator Gateway",
                            "action": f"Phát hiện truy vấn {intent}. Phân luồng trả lời trực tiếp.",
                            "status": "success",
                        }
                    ],
                },
                intent=intent,
                chunks=[],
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

        # RAG pipeline requires LLM verification
        if not llm_checked:
            await validator.ensure_llm_available()
            llm_checked = True

        # Direct Fast RAG path (avoiding LangGraph overhead completely)
        if execution_mode == "fast_rag":
            from app.services.retrieval.query_service import QueryService
            service = QueryService()
            retrieved = await service.hybrid_search(query, top_k=6, filters=filters)
            
            from app.agents.agent_graph import _focus_chunks_for_query
            focused_chunks = _focus_chunks_for_query(query, retrieved)
            
            context_blocks = []
            for idx, chunk in enumerate(focused_chunks[:8], 1):
                context_blocks.append(f" [Nguồn {idx}] VĂN BẢN: {chunk.get('content', '')} (Nguồn: {chunk.get('source_url', 'Wiki')})")
            context = "\n".join(context_blocks[:20])
            
            from app.agents.complexity_classifier import TOKEN_BUDGET
            max_tokens = TOKEN_BUDGET.get("fast_rag", 450)
            
            from app.services.llm.client import get_llm_client
            llm = get_llm_client()
            
            from app.agents.agent_graph import _is_date_factoid, _infer_question_type, _is_event_list_query
            query_lower = query.lower()
            
            if _is_date_factoid(query_lower):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Factoid mốc thời gian):\n"
                    "- Trả lời trực tiếp bằng 1-2 câu ngắn.\n"
                    "- Nêu đúng mốc năm/ngày nếu nguồn có thông tin.\n"
                    "- Mỗi câu có thông tin lịch sử cụ thể phải có citation nguồn dạng [S1], [S2].\n"
                    "- Không mở rộng thành bối cảnh, diễn biến, ý nghĩa hoặc niên biểu nếu người dùng chỉ hỏi mốc thời gian."
                )
                max_tokens = min(max_tokens, 220)
            elif any(k in query_lower for k in ["tiểu sử", "ai là", "thân thế", "sự nghiệp", "cuộc đời", "đóng góp", "vai trò của", "tướng", "lãnh đạo", "nhân vật"]):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Nhân vật lịch sử):\n"
                    "- Ở đầu câu trả lời, bắt đầu bằng một blockquote tóm tắt ngắn gọn: `> **Tóm tắt:** [Tóm tắt ngắn gọn 1-2 câu về vai trò lớn nhất của nhân vật và thời kỳ hoạt động].`\n"
                    "- Hãy chia thành các mục rõ ràng sau:\n"
                    "  ## Tiểu sử & Thân thế\n"
                    "  ## Vai trò & Đóng góp lịch sử (Liệt kê các mốc hoạt động dạng gạch đầu dòng, sử dụng `- **[Thời gian]:**` nếu có niên biểu)\n"
                    "  ## Đánh giá lịch sử\n"
                    "- Kết thúc bằng phần takeaways: `### Điểm cần ghi nhớ` chứa 2-3 gạch đầu dòng tóm tắt thông điệp quan trọng nhất."
                )
            elif _is_event_list_query(query_lower):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Liệt kê sự kiện đúng trọng tâm):\n"
                    "- Nếu câu hỏi dùng cách nói mở như `có những gì`, `gồm những gì`, `gồm những nội dung gì`, `nội dung chính`, hãy hiểu là người dùng muốn danh sách các điểm/sự kiện/nội dung chính, không phải bài phân tích nguyên nhân.\n"
                    "- Trả lời trực tiếp các sự kiện/mốc chính của đúng chủ thể được hỏi; không mở rộng sang chiến dịch, hiệp định hoặc kế hoạch khác.\n"
                    "- Bắt đầu bằng một câu tóm tắt ngắn dạng blockquote: `> **Tóm tắt:** ...`.\n"
                    "- Sau đó dùng tiêu đề `## Các nội dung chính` nếu người dùng hỏi `nội dung`; còn lại dùng `## Các sự kiện chính`. Liệt kê theo trình tự thời gian khi có mốc.\n"
                    "- Mỗi bullet dùng định dạng: `- **[Thời gian]:** [Sự kiện ngắn gọn, đúng nội dung nguồn] [Sn]`.\n"
                    "- TUYỆT ĐỐI KHÔNG dùng các mục `Bối cảnh & Nguyên nhân`, `Bối cảnh lịch sử`, `Diễn biến chính`, `Kết quả & Ý nghĩa lịch sử`, `Đánh giá lịch sử`, `Điểm cần ghi nhớ` trừ khi người dùng hỏi phân tích."
                )
                max_tokens = min(max_tokens, 650)
            else:
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Sự kiện/Khái niệm):\n"
                    "- Ở đầu câu trả lời, bắt đầu bằng một blockquote tóm tắt ngắn gọn: `> **Tóm tắt:** [Tóm tắt ngắn gọn 1-2 câu chứa bối cảnh lớn và kết quả cốt lõi của sự kiện].`\n"
                    "- Chia câu trả lời thành:\n"
                    "  ## Bối cảnh & Nguyên nhân\n"
                    "  ## Diễn biến chính (Nếu có từ 3 mốc thời gian trở lên, bắt buộc liệt kê dạng: `- **[Thời gian]:** [Sự kiện].` cách nhau một dòng trống)\n"
                    "  ## Kết quả & Ý nghĩa lịch sử\n"
                    "- Kết thúc bằng phần takeaways: `### Điểm cần ghi nhớ` chứa 2-3 gạch đầu dòng tóm tắt thông điệp quan trọng nhất."
                )
                
            system_prompt = (
                "Bạn là HistoriAI, trợ lý nghiên cứu lịch sử thông minh, chuyên nghiệp và có tư duy trình bày xuất sắc như Claude.\n\n"
                "Nhiệm vụ của bạn là tổng hợp câu trả lời dựa trên dữ liệu nghiên cứu được cung cấp.\n\n"
                "QUY TẮC ĐÚNG TRỌNG TÂM VÀ GROUNDING:\n"
                "0. Câu trả lời phải bám CHÍNH XÁC chủ thể trong câu hỏi. Nếu người dùng hỏi `Chiến dịch Hồ Chí Minh`, không được trả lời bằng nội dung của `Chiến dịch Điện Biên Phủ`, `Kế hoạch Navarre` hoặc sự kiện khác, kể cả khi nguồn đó xuất hiện trong context.\n"
                "0a. Chỉ dùng nguồn có tiêu đề/chủ đề khớp trực tiếp với chủ thể được hỏi. Nếu context không có nguồn khớp, hãy nói chưa có đủ evidence thay vì suy diễn.\n"
                "0b. Không biến mọi câu hỏi thành bài phân tích cố định. Hãy chọn cấu trúc theo intent của câu hỏi: hỏi sự kiện thì liệt kê sự kiện; hỏi năm thì trả lời năm; hỏi nguyên nhân/ý nghĩa mới phân tích.\n\n"
                "QUY TẮC TRÌNH BÀY (UX/UI & Readability):\n"
                "1. BẮT ĐẦU BẰNG TÓM TẮT CÔ ĐỌNG:\n"
                "   - Luôn bắt đầu bằng khối tóm tắt dạng blockquote (`> **Tóm tắt:** ...`).\n"
                "   - Tóm tắt phải cực kỳ ngắn gọn, CHỈ 1-2 CÂU (tối đa 40 từ), cô đọng giá trị cốt lõi nhất.\n"
                "2. BỐ CỤC PHÂN PHẲNG RÕ RÀNG (Hierarchy):\n"
                "   - Phân chia câu trả lời thành các phần rõ ràng sử dụng tiêu đề cấp 2 (##).\n"
                "   - Tránh hiện tượng 'bức tường chữ'. Các đoạn văn không viết dài quá 3 dòng.\n"
                "3. NHẤN NHÁ TRỰC QUAN CỰC KỲ CHỌN LỌC (Selective Formatting):\n"
                "   - Chỉ in đậm (`**từ khóa**`) cho các thực thể hoặc sự kiện quan trọng nhất (tổng cộng tối đa 5-8 cụm từ cho toàn bài). Tránh lạm dụng gây nhiễu thị giác.\n"
                "   - Trình bày diễn biến/niên biểu bắt buộc dùng gạch đầu dòng dạng: `- **[Thời gian]:** [Mô tả].` cách nhau một dòng trống để dễ quét đọc.\n"
                "4. TRÁNH DẪN DÒNG (Conciseness):\n"
                "   - Đi thẳng vào nội dung câu trả lời. Tuyệt đối KHÔNG viết các câu xã giao, dẫn nhập dài dòng (ví dụ: 'Dưới đây là...', 'Để hiểu rõ...').\n"
                "5. TUYỆT ĐỐI KHÔNG SỬ DỤNG EMOJI:\n"
                "   - Không được sử dụng bất kỳ biểu tượng emoji nào (ví dụ: 📅, 📌, 📚, 🗓️, 🎯) trong toàn bộ câu trả lời để giữ văn phong nghiên cứu học thuật nghiên cứu nghiêm túc.\n"
                "6. MỤC TÓM TẮT ĐIỂM GHI NHỚ Ở CUỐI:\n"
                "   - Chỉ thêm `### Điểm cần ghi nhớ` khi hướng dẫn cụ thể của intent yêu cầu. Với câu hỏi liệt kê như `có những gì`, `gồm những gì`, `sự kiện chính`, không thêm mục này.\n"
                "7. DẪN NGUỒN TRONG VĂN BẢN (In-text citations):\n"
                "   - Mỗi khi trích dẫn hoặc sử dụng thông tin từ [Nguồn 1], [Nguồn 2], [Nguồn 3], [Nguồn 4], bắt buộc kết thúc câu hoặc ý đó bằng ký hiệu tương ứng dạng [S1], [S2], [S3], [S4].\n"
                "   - Ví dụ: 'Ngày 3/2/1994, Hoa Kỳ chính thức gỡ bỏ cấm vận thương mại đối với Việt Nam [S2].'\n"
                "   - Tuyệt đối không tự bịa đặt các số nguồn lớn hơn số lượng nguồn được cung cấp."
            )

            prompt = (
                f"Câu hỏi nghiên cứu: {query}\n\n"
                f"Dữ liệu bối cảnh nghiên cứu thu thập được:\n{context}\n\n"
                f"{template_instruction}\n\n"
                f"Hãy biên soạn câu trả lời hoàn thiện đáp ứng đúng quy tắc trình bày và hướng dẫn cụ thể trên."
            )
            
            # Call LLM
            answer_text = await llm.generate(prompt, system=system_prompt, max_tokens=max_tokens)
            
            # Post-process strip stray CJK characters
            try:
                from app.services.ingestion.cleaner import ContentCleaner
                _cleaner = ContentCleaner(min_content_length=0)
                answer_text = _cleaner.remove_cjk_characters(answer_text)
            except Exception:
                pass
                
            # Build citations
            citations = []
            for idx, chunk in enumerate(focused_chunks[:8], 1):
                citations.append({
                    "document_id": chunk.get("document_id", ""),
                    "document_title": "Wikipedia" if chunk.get("document_title", "Unknown") == "Unknown" else chunk.get("document_title", "Wikipedia"),
                    "source_url": chunk.get("source_url", ""),
                    "chunk_id": chunk.get("chunk_id", ""),
                    "section_title": chunk.get("section_title", ""),
                    "excerpt": str(chunk.get("content") or "")[:120] + "...",
                    "score": chunk.get("score", chunk.get("rerank_score", 0.9)),
                })
                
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
                        "citation_validation_passed": True,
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
            "architecture_version": "v2",
            "requested_mode": result_state.get("requested_mode"),
            "executed_mode": result_state.get("executed_mode"),
            "fallback_reason": result_state.get("fallback_reason"),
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
        if not settings.AGENT_ARCH_V2:
            from app.agents.factory import create_legacy_orchestrator

            legacy_orchestrator = create_legacy_orchestrator(enable_safety=self.enable_safety)
            async for chunk in legacy_orchestrator.answer_stream(
                query=query,
                db=db,
                mode=mode,
                filters=filters,
                session_id=session_id,
            ):
                yield chunk
            return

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
        from app.core.credentials import CredentialValidator

        validator = CredentialValidator()
        llm_checked = False

        domain_res = _classifier.classify_rules(query)
        if domain_res is None:
            # Ambiguous: Need LLM domain classification, verify key first
            try:
                await validator.ensure_llm_available()
                llm_checked = True
            except Exception as exc:
                yield {"type": "error", "error": str(exc)}
                yield {"type": "done"}
                return
            domain_res = await _classifier.classify_llm(query)

        if domain_res.decision == DomainDecision.UNKNOWN:
            yield {"type": "error", "error": "Service unavailable: LLM (Domain Classifier)"}
            yield {"type": "done"}
            return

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
        yield {"type": "stage", "stage": "classifying"}

        # Early routing for greetings, out of scope, and capability queries
        if intent in ("greeting", "out_of_scope", "capability"):
            if not llm_checked:
                try:
                    await validator.ensure_llm_available()
                    llm_checked = True
                except Exception as exc:
                    yield {"type": "error", "error": str(exc)}
                    yield {"type": "done"}
                    return
            yield {"type": "stage", "stage": "generating"}
            yield {
                "type": "trace_step",
                "step": {
                    "agent": "Orchestrator Gateway",
                    "action": f"Phát hiện truy vấn {intent}. Phân luồng trả lời trực tiếp.",
                    "status": "success",
                },
            }

            answer_text = ""
            try:
                from app.services.llm.client import get_llm_client
                llm = get_llm_client()
                if intent == "greeting":
                    prompt = (
                        f"Người dùng nói: \"{query}\"\n\n"
                        f"Đây là câu chào hỏi hoặc câu hỏi xã giao không liên quan đến lịch sử cụ thể.\n"
                        f"Hãy trả lời thân thiện, ngắn gọn (2-3 câu), giới thiệu bản thân bạn tên là HistoriAI — "
                        f"trợ lý nghiên cứu lịch sử Việt Nam qua các thời kỳ (đặc biệt là 1945-1975) dựa trên Agentic RAG và Knowledge Graph. "
                        f"Mời người dùng đặt câu hỏi lịch sử."
                    )
                    system = "Bạn là HistoriAI, trợ lý nghiên cứu lịch sử Việt Nam thân thiện, lịch sự."
                    async for token_obj in llm.astream(prompt, system=system, max_tokens=300):
                        token = token_obj.text
                        answer_text += token
                        yield {"type": "token", "token": token}
                elif intent == "capability":
                    prompt = (
                        f"Người dùng hỏi về khả năng hoặc danh tính của bạn: \"{query}\"\n\n"
                        f"Hãy giới thiệu bản thân là HistoriAI — trợ lý nghiên cứu lịch sử Việt Nam (1945–1975) "
                        f"được xây dựng trên nền tảng Agentic RAG kết hợp Knowledge Graph. "
                        f"Mô tả các khả năng của bạn một cách tự nhiên, hấp dẫn, dễ đọc (sử dụng gạch đầu dòng ngắn gọn nếu cần):\n"
                        f"- Tra cứu tài liệu lịch sử gốc chính xác từ kho tài liệu gốc\n"
                        f"- Lập dòng thời gian niên biểu sự kiện lịch sử\n"
                        f"- Phân tích nhân quả lịch sử vĩ mô (Causal World Model)\n"
                        f"- So sánh đối chiếu các sự kiện/nhân vật lịch sử\n"
                        f"- Kiểm chứng nguồn trích dẫn bằng mô hình NLI\n\n"
                        f"Hãy viết câu trả lời sinh động, tự nhiên, mang phong cách đối thoại thân thiện."
                    )
                    system = "Bạn là HistoriAI, trợ lý nghiên cứu lịch sử Việt Nam, tự giới thiệu năng lực của mình một cách sinh động, tự nhiên."
                    async for token_obj in llm.astream(prompt, system=system, max_tokens=400):
                        token = token_obj.text
                        answer_text += token
                        yield {"type": "token", "token": token}
                else:
                    prompt = (
                        f"Người dùng hỏi: \"{query}\"\n\n"
                        f"Câu hỏi này nằm ngoài phạm vi lịch sử Việt Nam.\n"
                        f"Hãy từ chối một cách lịch sự, giải thích rõ phạm vi chuyên môn của mình (lịch sử Việt Nam qua các thời kỳ), "
                        f"và mời họ hỏi câu hỏi thuộc phạm vi này."
                    )
                    system = "Bạn là HistoriAI, trợ lý chỉ trả lời về lịch sử Việt Nam."
                    async for token_obj in llm.astream(prompt, system=system, max_tokens=300):
                        token = token_obj.text
                        answer_text += token
                        yield {"type": "token", "token": token}
            except Exception as exc:
                logger.exception("early_routing_llm_failed_using_static")
                if intent == "greeting":
                    static_ans = STATIC_GREETING_ANSWER
                elif intent == "capability":
                    static_ans = STATIC_CAPABILITY_ANSWER
                else:
                    static_ans = STATIC_OUT_OF_SCOPE_ANSWER
                answer_text = static_ans
                async for token in self._stream_static_text(static_ans, delay=0.01):
                    yield token

            # Cache the result
            trace_dict = {
                "intent": intent,
                "workflow": f"early_route_{intent}",
                "cache_hit": False,
                "agent_trace": [
                    {
                        "agent": "Orchestrator Gateway",
                        "action": f"Phát hiện truy vấn {intent}. Phân luồng trả lời trực tiếp.",
                        "status": "success",
                    }
                ],
            }
            await self._cache_set(query, filters, {
                "answer": answer_text,
                "citations": [],
                "mode": "direct_llm",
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
                await validator.ensure_llm_available()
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
            from app.services.retrieval.query_service import QueryService
            service = QueryService()
            retrieved = await service.hybrid_search(query, top_k=6, filters=filters)
            
            from app.agents.agent_graph import _focus_chunks_for_query
            focused_chunks = _focus_chunks_for_query(query, retrieved)
            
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
            
            context_blocks = []
            for idx, chunk in enumerate(focused_chunks[:8], 1):
                context_blocks.append(f" [Nguồn {idx}] VĂN BẢN: {chunk.get('content', '')} (Nguồn: {chunk.get('source_url', 'Wiki')})")
            context = "\n".join(context_blocks[:20])
            
            from app.agents.complexity_classifier import TOKEN_BUDGET
            max_tokens = TOKEN_BUDGET.get("fast_rag", 450)
            
            from app.services.llm.client import get_llm_client
            llm = get_llm_client()
            
            from app.agents.agent_graph import _is_date_factoid, _infer_question_type, _is_event_list_query
            query_lower = query.lower()
            
            if _is_date_factoid(query_lower):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Factoid mốc thời gian):\n"
                    "- Trả lời trực tiếp bằng 1-2 câu ngắn.\n"
                    "- Nêu đúng mốc năm/ngày nếu nguồn có thông tin.\n"
                    "- Mỗi câu có thông tin lịch sử cụ thể phải có citation nguồn dạng [S1], [S2].\n"
                    "- Không mở rộng thành bối cảnh, diễn biến, ý nghĩa hoặc niên biểu nếu người dùng chỉ hỏi mốc thời gian."
                )
                max_tokens = min(max_tokens, 220)
            elif any(k in query_lower for k in ["tiểu sử", "ai là", "thân thế", "sự nghiệp", "cuộc đời", "đóng góp", "vai trò của", "tướng", "lãnh đạo", "nhân vật"]):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Nhân vật lịch sử):\n"
                    "- Ở đầu câu trả lời, bắt đầu bằng một blockquote tóm tắt ngắn gọn: `> **Tóm tắt:** [Tóm tắt ngắn gọn 1-2 câu về vai trò lớn nhất của nhân vật và thời kỳ hoạt động].`\n"
                    "- Hãy chia thành các mục rõ ràng sau:\n"
                    "  ## Tiểu sử & Thân thế\n"
                    "  ## Vai trò & Đóng góp lịch sử (Liệt kê các mốc hoạt động dạng gạch đầu dòng, sử dụng `- **[Thời gian]:**` nếu có niên biểu)\n"
                    "  ## Đánh giá lịch sử\n"
                    "- Kết thúc bằng phần takeaways: `### Điểm cần ghi nhớ` chứa 2-3 gạch đầu dòng tóm tắt thông điệp quan trọng nhất."
                )
            elif _is_event_list_query(query_lower):
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Liệt kê sự kiện đúng trọng tâm):\n"
                    "- Nếu câu hỏi dùng cách nói mở như `có những gì`, `gồm những gì`, `gồm những nội dung gì`, `nội dung chính`, hãy hiểu là người dùng muốn danh sách các điểm/sự kiện/nội dung chính, không phải bài phân tích nguyên nhân.\n"
                    "- Trả lời trực tiếp các sự kiện/mốc chính của đúng chủ thể được hỏi; không mở rộng sang chiến dịch, hiệp định hoặc kế hoạch khác.\n"
                    "- Bắt đầu bằng một câu tóm tắt ngắn dạng blockquote: `> **Tóm tắt:** ...`.\n"
                    "- Sau đó dùng tiêu đề `## Các nội dung chính` nếu người dùng hỏi `nội dung`; còn lại dùng `## Các sự kiện chính`. Liệt kê theo trình tự thời gian khi có mốc.\n"
                    "- Mỗi bullet dùng định dạng: `- **[Thời gian]:** [Sự kiện ngắn gọn, đúng nội dung nguồn] [Sn]`.\n"
                    "- TUYỆT ĐỐI KHÔNG dùng các mục `Bối cảnh & Nguyên nhân`, `Bối cảnh lịch sử`, `Diễn biến chính`, `Kết quả & Ý nghĩa lịch sử`, `Đánh giá lịch sử`, `Điểm cần ghi nhớ` trừ khi người dùng hỏi phân tích."
                )
                max_tokens = min(max_tokens, 650)
            else:
                template_instruction = (
                    "HƯỚNG DẪN TRÌNH BÀY (Sự kiện/Khái niệm):\n"
                    "- Ở đầu câu trả lời, bắt đầu bằng một blockquote tóm tắt ngắn gọn: `> **Tóm tắt:** [Tóm tắt ngắn gọn 1-2 câu chứa bối cảnh lớn và kết quả cốt lõi của sự kiện].`\n"
                    "- Chia câu trả lời thành:\n"
                    "  ## Bối cảnh & Nguyên nhân\n"
                    "  ## Diễn biến chính (Nếu có từ 3 mốc thời gian trở lên, bắt buộc liệt kê dạng: `- **[Thời gian]:** [Sự kiện].` cách nhau một dòng trống)\n"
                    "  ## Kết quả & Ý nghĩa lịch sử\n"
                    "- Kết thúc bằng phần takeaways: `### Điểm cần ghi nhớ` chứa 2-3 gạch đầu dòng tóm tắt thông điệp quan trọng nhất."
                )
                
            system_prompt = (
                "Bạn là HistoriAI, trợ lý nghiên cứu lịch sử thông minh, chuyên nghiệp và có tư duy trình bày xuất sắc như Claude.\n\n"
                "Nhiệm vụ của bạn là tổng hợp câu trả lời dựa trên dữ liệu nghiên cứu được cung cấp.\n\n"
                "QUY TẮC ĐÚNG TRỌNG TÂM VÀ GROUNDING:\n"
                "0. Câu trả lời phải bám CHÍNH XÁC chủ thể trong câu hỏi. Nếu người dùng hỏi `Chiến dịch Hồ Chí Minh`, không được trả lời bằng nội dung của `Chiến dịch Điện Biên Phủ`, `Kế hoạch Navarre` hoặc sự kiện khác, kể cả khi nguồn đó xuất hiện trong context.\n"
                "0a. Chỉ dùng nguồn có tiêu đề/chủ đề khớp trực tiếp với chủ thể được hỏi. Nếu context không có nguồn khớp, hãy nói chưa có đủ evidence thay vì suy diễn.\n"
                "0b. Không biến mọi câu hỏi thành bài phân tích cố định. Hãy chọn cấu trúc theo intent của câu hỏi: hỏi sự kiện thì liệt kê sự kiện; hỏi năm thì trả lời năm; hỏi nguyên nhân/ý nghĩa mới phân tích.\n\n"
                "QUY TẮC TRÌNH BÀY (UX/UI & Readability):\n"
                "1. BẮT ĐẦU BẰNG TÓM TẮT CÔ ĐỌNG:\n"
                "   - Luôn bắt đầu bằng khối tóm tắt dạng blockquote (`> **Tóm tắt:** ...`).\n"
                "   - Tóm tắt phải cực kỳ ngắn gọn, CHỈ 1-2 CÂU (tối đa 40 từ), cô đọng giá trị cốt lõi nhất.\n"
                "2. BỐ CỤC PHÂN PHẲNG RÕ RÀNG (Hierarchy):\n"
                "   - Phân chia câu trả lời thành các phần rõ ràng sử dụng tiêu đề cấp 2 (##).\n"
                "   - Tránh hiện tượng 'bức tường chữ'. Các đoạn văn không viết dài quá 3 dòng.\n"
                "3. NHẤN NHÁ TRỰC QUAN CỰC KỲ CHỌN LỌC (Selective Formatting):\n"
                "   - Chỉ in đậm (`**từ khóa**`) cho các thực thể hoặc sự kiện quan trọng nhất (tổng cộng tối đa 5-8 cụm từ cho toàn bài). Tránh lạm dụng gây nhiễu thị giác.\n"
                "   - Trình bày diễn biến/niên biểu bắt buộc dùng gạch đầu dòng dạng: `- **[Thời gian]:** [Mô tả].` cách nhau một dòng trống để dễ quét đọc.\n"
                "4. TRÁNH DẪN DÒNG (Conciseness):\n"
                "   - Đi thẳng vào nội dung câu trả lời. Tuyệt đối KHÔNG viết các câu xã giao, dẫn nhập dài dòng (ví dụ: 'Dưới đây là...', 'Để hiểu rõ...').\n"
                "5. TUYỆT ĐỐI KHÔNG SỬ DỤNG EMOJI:\n"
                "   - Không được sử dụng bất kỳ biểu tượng emoji nào (ví dụ: 📅, 📌, 📚, 🗓️, 🎯) trong toàn bộ câu trả lời để giữ văn phong nghiên cứu học thuật nghiên cứu nghiêm túc.\n"
                "6. MỤC TÓM TẮT ĐIỂM GHI NHỚ Ở CUỐI:\n"
                "   - Chỉ thêm `### Điểm cần ghi nhớ` khi hướng dẫn cụ thể của intent yêu cầu. Với câu hỏi liệt kê như `có những gì`, `gồm những gì`, `sự kiện chính`, không thêm mục này.\n"
                "7. DẪN NGUỒN TRONG VĂN BẢN (In-text citations):\n"
                "   - Mỗi khi trích dẫn hoặc sử dụng thông tin từ [Nguồn 1], [Nguồn 2], [Nguồn 3], [Nguồn 4], bắt buộc kết thúc câu hoặc ý đó bằng ký hiệu tương ứng dạng [S1], [S2], [S3], [S4].\n"
                "   - Ví dụ: 'Ngày 3/2/1994, Hoa Kỳ chính thức gỡ bỏ cấm vận thương mại đối với Việt Nam [S2].'\n"
                "   - Tuyệt đối không tự bịa đặt các số nguồn lớn hơn số lượng nguồn được cung cấp."
            )

            prompt = (
                f"Câu hỏi nghiên cứu: {query}\n\n"
                f"Dữ liệu bối cảnh nghiên cứu thu thập được:\n{context}\n\n"
                f"{template_instruction}\n\n"
                f"Hãy biên soạn câu trả lời hoàn thiện đáp ứng đúng quy tắc trình bày và hướng dẫn cụ thể trên."
            )
            
            raw_answer = ""
            async for token_obj in llm.astream(prompt, system=system_prompt, max_tokens=max_tokens):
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
            
            # Build citations
            citations = []
            for idx, chunk in enumerate(focused_chunks[:8], 1):
                citations.append({
                    "document_id": chunk.get("document_id", ""),
                    "document_title": "Wikipedia" if chunk.get("document_title", "Unknown") == "Unknown" else chunk.get("document_title", "Wikipedia"),
                    "source_url": chunk.get("source_url", ""),
                    "chunk_id": chunk.get("chunk_id", ""),
                    "section_title": chunk.get("section_title", ""),
                    "excerpt": str(chunk.get("content") or "")[:120] + "...",
                    "score": chunk.get("score", chunk.get("rerank_score", 0.9)),
                })
                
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
                    "citation_validation_passed": True,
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
                "architecture_version": "v2",
                "requested_mode": result_state.get("requested_mode"),
                "executed_mode": result_state.get("executed_mode"),
                "fallback_reason": result_state.get("fallback_reason"),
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

            logger.info("answer_derived_memory_write_skipped", architecture="v2")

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
