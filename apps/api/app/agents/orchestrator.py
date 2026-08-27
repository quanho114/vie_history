"""AgentOrchestrator — thin facade over the V2 AdaptiveGraphRunner.

Pipeline logic lives in agents/v2. This class:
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


def _safe_progress_label(step: int) -> str:
    """Return a user-safe progress label without exposing model reasoning."""
    labels = {
        1: "Đang xác định phạm vi và loại câu hỏi.",
        2: "Đang tra cứu và đối chiếu tư liệu phù hợp.",
        3: "Đang kiểm tra độ nhất quán của bằng chứng.",
        4: "Đang hoàn thiện câu trả lời có dẫn nguồn.",
    }
    return labels.get(step, "Đang xử lý câu hỏi và kiểm tra nguồn.")


async def _assess_react_query(
    query: str,
    routing_context: dict[str, Any] | None = None,
) -> Any:
    """Run the unified semantic and freshness gate before ReAct retrieval."""
    from app.agents.conversation_gateway.preflight import assess_preflight

    return await assess_preflight(query, routing_context=routing_context)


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
    """Build the initial AgentState dict for the V2 adaptive graph.

    Frozen modes: Fast (gateway), Adaptive, Deep (experimental).
    Greeting/out-of-scope are Gateway Policy — not execution modes.
    """
    from app.agents.v2.budgets import normalize_execution_mode
    from app.agents.v2.deep_research import resolve_deep_mode
    from app.agents.v2.subgoals import decompose_subgoals

    raw = normalize_execution_mode(execution_mode)
    # Classifier may still emit agentic/fast_rag — normalize first
    if raw == "fast":
        # Fast path should not reach the adaptive graph; keep adaptive if forced
        requested = "adaptive"
        deep_meta = {"requested_mode": "adaptive", "executed_mode": "adaptive", "fallback_reason": None}
    elif raw == "deep":
        deep_meta = resolve_deep_mode("deep", enabled=settings.ENABLE_DEEP_RESEARCH)
        requested = deep_meta["executed_mode"]
    else:
        requested = "adaptive"
        deep_meta = {"requested_mode": "adaptive", "executed_mode": "adaptive", "fallback_reason": None}

    executed = deep_meta["executed_mode"]
    if executed == "deep":
        from app.agents.v2.deep_research import prepare_deep_state

        deep_state = prepare_deep_state(query)
        research_questions = deep_state["research_questions"]
        information_gaps = deep_state["information_gaps"]
    else:
        research_questions = decompose_subgoals(query)
        information_gaps = list(research_questions)

    return {
        "query": query,
        "original_query": query,
        "active_query": query,
        "session_id": session_id,
        "filters": filters,
        "execution_mode": executed,
        "requested_mode": deep_meta.get("requested_mode") or requested,
        "executed_mode": executed,
        "fallback_reason": deep_meta.get("fallback_reason"),
        "research_questions": research_questions,
        "covered_questions": [],
        "information_gaps": information_gaps,
        "research_round": 0,
        "tool_call_count": 0,
        "tool_call_history": [],
        "evidence_snapshots": [],
        "repair_history": [],
        "repair_attempts": 0,
        "corrective_hop_used": False,
        "evidence_ledger": [],
        "evidence_conflicts": [],
        "answer": None,
        "citations": [],
        "draft_answer": None,
        "claims": [],
        "verification_result": None,
        "unsupported_claims": [],
        "final_quality_gate": None,
        "agent_trace": [],
        "trace": [],
        "llm_compose_calls": 0,
        "llm_repair_calls": 0,
    }

async def _extract_recent_session_history(
    session_id: str,
    db: AsyncSession | None,
    limit: int = 4,
) -> list[dict[str, str]]:
    """Fetch the last `limit` messages for `session_id` from PostgreSQL Message table.

    Formats them as [{"role": m.role, "content": m.content}, ...] in chronological order.
    """
    if not session_id or db is None:
        return []

    try:
        from sqlalchemy import desc, select
        from app.models.session import Message

        stmt = (
            select(Message)
            .where(Message.session_id == session_id)
            .order_by(desc(Message.created_at))
            .limit(limit)
        )
        result = await db.execute(stmt)
        messages = list(result.scalars().all())
        messages.reverse()
        return [
            {"role": m.role, "content": m.content}
            for m in messages
            if getattr(m, "role", None) and getattr(m, "content", None)
        ]
    except Exception as exc:
        logger.warning(
            "extract_recent_session_history_failed",
            session_id=session_id,
            error=str(exc),
        )
        return []



# ─── Orchestrator ──────────────────────────────────────────────────────────────


class AgentOrchestrator:
    """
    Thin orchestrator: safety + caching + V2 AdaptiveGraphRunner.

    Pipeline logic is delegated to agents/v2.
    This class only handles cross-cutting concerns:
    - Safety (input validation, output filtering)
    - Caching (fast-path cache lookup)
    - Metrics (Prometheus)
    - Graceful degradation (simple fallback when the graph fails)
    """

    def __init__(self, enable_safety: bool = True, **kwargs) -> None:
        self.enable_safety = enable_safety
        # Optional injected retriever (tests / DI); V2 graph uses QueryService by default.
        self.retriever = kwargs.get("retriever")

    async def _stream_static_text(self, text: str, delay: float = 0.01) -> AsyncIterator[dict]:
        """Stream a static text string in small chunks to preserve newlines and spaces."""
        import asyncio
        chunk_size = 8
        for i in range(0, len(text), chunk_size):
            yield {"type": "token", "token": text[i : i + chunk_size]}
            await asyncio.sleep(delay)

    def _create_react_tool_registry(self, db: AsyncSession | None = None) -> Any:
        """Build ReAct tools with the services owned by the application container.

        ReAct used to fall back to the module-level registry. That registry creates a
        new QueryService on every history search, which can reload the embedding model
        and make a request look stuck. Keep the normal dependency-injected retriever
        on the hot path while preserving the standalone fallback used by tests.
        """
        from app.agents.react.tools import create_default_tool_registry

        return create_default_tool_registry(
            query_service=self.retriever,
            db=db,
        )

    async def _generate_direct_llm(self, query: str, intent: str) -> str:
        """Generate gateway replies through the selected provider; never use static text."""
        from app.core.context import active_provider_var
        from app.core.exceptions import LLMError, LLMInvocationError
        from app.services.llm.client import get_llm_client

        instructions = {
            "greeting": (
                "Chào lại tự nhiên trong 2-4 câu. Giới thiệu ngắn rằng bạn là HistoriAI, "
                "chuyên hỗ trợ tìm hiểu lịch sử Việt Nam 1945-1975 có nguồn, rồi hỏi người dùng muốn tìm hiểu gì."
            ),
            "capability": (
                "Giới thiệu ngắn khả năng của HistoriAI: tra cứu có nguồn, giải thích nhân quả, "
                "so sánh và niên biểu. Gợi ý 2-3 câu hỏi, giọng gần gũi, không viết như brochure."
            ),
            "out_of_scope": (
                "Từ chối khéo vì câu hỏi ngoài phạm vi lịch sử Việt Nam 1945-1975, "
                "sau đó gợi ý 2-3 hướng hỏi phù hợp. Ngắn gọn và tự nhiên."
            ),
            "general": (
                "Trả lời thẳng, hữu ích và tự nhiên theo đúng nhu cầu người dùng; không ép câu trả lời "
                "về lịch sử Việt Nam. Nếu câu hỏi thuộc sức khỏe, pháp lý hoặc tài chính, nói rõ đây là "
                "thông tin chung và khuyên gặp chuyên gia khi có dấu hiệu nghiêm trọng."
            ),
        }
        prompt = f'Người dùng viết: "{query}"\n\n{instructions[intent]}'
        system = "Bạn là HistoriAI. Trả lời tiếng Việt tự nhiên, ấm áp, súc tích và không sáo rỗng."
        minimum_chars = {"greeting": 80, "capability": 180, "out_of_scope": 80, "general": 80}[intent]
        try:
            client = get_llm_client()
            answer = ""
            for attempt in (1, 2):
                retry_note = (
                    "\n\nLần trả lời trước bị cụt. Hãy viết lại đầy đủ, kết thúc trọn câu."
                    if attempt > 1
                    else ""
                )
                text = await client.generate(
                    prompt + retry_note,
                    system=system,
                )
                answer = (text or "").strip()
                if len(answer) >= minimum_chars:
                    return answer
                logger.warning(
                    "direct_llm_completion_too_short",
                    intent=intent,
                    chars=len(answer),
                    attempt=attempt,
                )
            from app.core.exceptions import LLMOutputRejectedError

            raise LLMOutputRejectedError("incomplete_completion")
        except LLMError:
            raise
        except Exception as exc:
            provider = active_provider_var.get() or settings.LLM_PROVIDER
            raise LLMInvocationError(
                cause_type=type(exc).__name__,
                provider=str(provider),
            ) from exc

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
        "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy",
        "chưa tìm thấy đủ dữ liệu",
        "chưa lấy được đoạn tư liệu khớp",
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
        from app.core.context import benchmark_cache_policy_var

        if benchmark_cache_policy_var.get() == "cold":
            return
        answer = result.get("answer", "")
        if not str(answer or "").strip():
            logger.info("cache_skip_empty_answer", query=query[:60])
            return
        try:
            from app.agents.common.no_hard_block import is_hard_block_answer

            if is_hard_block_answer(str(answer)):
                logger.info("cache_skip_hard_block_answer", query=query[:60])
                return
        except Exception:
            pass
        normalized_answer = answer.lower()
        if any(marker.lower() in normalized_answer for marker in self._CACHE_POISON_MARKERS):
            logger.info("cache_skip_fallback_answer", query=query[:60])
            return
        if self._requires_fresh_web_fallback(query):
            logger.info("cache_skip_web_fallback_query", query=query[:60])
            return
        # Only cache answers that passed Final Gate (or gateway policy)
        gate = (result.get("trace") or {}).get("final_quality_gate") or result.get("final_quality_gate")
        if isinstance(gate, dict) and gate.get("pass") is False:
            logger.info("cache_skip_gate_fail", query=query[:60])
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
        from app.core.context import benchmark_cache_policy_var

        if (
            settings.APP_ENV == "testing"
            or os.environ.get("EVAL_BYPASS_CACHE") == "true"
            or benchmark_cache_policy_var.get() == "cold"
        ):
            return None
        if self._requires_fresh_web_fallback(query):
            logger.info("cache_bypass_web_fallback_query", query=query[:60])
            return None
        try:
            from app.services.cache import get_query_cache
            cached = await get_query_cache().get(query, filters)
            if cached is None:
                return None
            # Evict poisoned / empty cache entry and return None so the pipeline re-runs
            answer = cached.get("answer", "")
            if not str(answer or "").strip():
                logger.info("cache_evict_empty_entry", query=query[:60])
                try:
                    await get_query_cache().delete(query, filters)
                except Exception:
                    pass
                return None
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

    def _apply_execution_policy(self, raw_mode: str) -> str:
        """Apply bounded latency policy for normal requests."""
        if raw_mode == "agentic" and not settings.ENABLE_AUTONOMOUS_AGENT_LOOP:
            return "fast_rag"
        return raw_mode

    async def _retrieve_fast(
        self,
        query: str,
        filters: dict[str, Any] | None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """Fast path hybrid retrieval."""
        from app.services.retrieval.query_service import QueryService
        return await QueryService().hybrid_search(query=query, top_k=top_k, filters=filters)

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
        """Execute the V2 AdaptiveGraphRunner pipeline."""
        from app.agents.factory import get_agent_graph

        agent_graph = get_agent_graph()
        config = {"configurable": {"thread_id": thread_id, "checkpoint_ns": "historiai:v2"}}
        return await agent_graph.ainvoke(initial_state, config=config)

    async def _stream_agent_graph(
        self,
        initial_state: dict[str, Any],
        thread_id: str = "default-thread",
    ) -> AsyncIterator[dict]:
        """Stream the V2 AdaptiveGraphRunner pipeline."""
        from app.agents.factory import get_agent_graph

        agent_graph = get_agent_graph()
        config = {"configurable": {"thread_id": thread_id, "checkpoint_ns": "historiai:v2"}}
        async for chunk in agent_graph.astream(initial_state, config=config):
            yield chunk

    @staticmethod
    def _citations_from_chunks(chunks: list[dict[str, Any]], limit: int = 8) -> list[dict[str, Any]]:
        citations: list[dict[str, Any]] = []
        for chunk in chunks[:limit]:
            title = chunk.get("document_title") or "Wikipedia"
            if title == "Unknown":
                title = "Wikipedia"
            citations.append(
                {
                    "document_id": chunk.get("document_id", ""),
                    "document_title": title,
                    "source_url": chunk.get("source_url", ""),
                    "chunk_id": chunk.get("chunk_id", ""),
                    "section_title": chunk.get("section_title", ""),
                    "excerpt": str(chunk.get("content") or "")[:120] + "...",
                    "score": chunk.get("score", chunk.get("rerank_score", 0.9)),
                }
            )
        return citations

    async def _run_fast_rag(
        self,
        query: str,
        filters: dict | None,
    ) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        """Fast mode: 1× hybrid → grade → compose → light verify → gate/extractive/abstain."""
        from app.agents.v2.fast_path import run_fast_grounded

        state = await run_fast_grounded(query, filters=filters)
        answer = str(state.get("answer") or state.get("final_answer") or "")
        citations = list(state.get("citations") or [])
        focused = list(state.get("retrieved_chunks") or state.get("evidence_ledger") or [])
        # Map structured trace into legacy agent_trace shape for the UI
        agent_trace = []
        for event in state.get("trace") or []:
            name = event.get("event") or event.get("agent") or "System"
            agent_trace.append(
                {
                    "agent": {
                        "route": "Orchestrator Gateway",
                        "retrieve": "Retrieval Agent",
                        "grade": "Evidence Grade",
                        "compose": "Reasoning Agent",
                        "verify": "Citation Verifier",
                        "gate": "Final Answer Gate",
                    }.get(str(name), str(name)),
                    "action": str(event.get("details") or event.get("action") or name),
                    "status": "success",
                    "event": name,
                    "details": event.get("details"),
                }
            )
        meta = {
            "run_metrics": state.get("run_metrics") or {},
            "termination_reason": state.get("termination_reason"),
            "verification_result": state.get("verification_result"),
            "final_quality_gate": state.get("final_quality_gate"),
            "evidence_grade": state.get("evidence_grade"),
            "used_llm": bool(state.get("used_llm")),
            "llm_called": bool(state.get("llm_called"))
            or int((state.get("run_metrics") or {}).get("llm_compose_calls") or 0) > 0,
        }
        return answer, citations, focused, agent_trace, meta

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

    async def run_react_agent(
        self,
        query: str,
        filters: dict | None = None,
        session_id: str | None = None,
        db: AsyncSession | None = None,
    ) -> AgentResult:
        """Execute the ReAct execution engine and return a structured AgentResult."""
        started = perf_counter()

        passed, safety_info = await self._safety_input_check(query, session_id)
        if not passed:
            return AgentResult(
                answer=f"Câu hỏi không được chấp nhận: {safety_info.get('reason', 'Unknown')}",
                citations=[],
                mode="blocked",
                trace={"blocked": True, "intent": "blocked", "workflow": "blocked"},
                intent="blocked",
                safety_info=safety_info,
            )

        from app.agents.react.engine import ReActEngine

        engine = ReActEngine(
            tool_registry=self._create_react_tool_registry(db=db),
            enable_verification=getattr(settings, "ENABLE_VERIFICATION", True),
        )
        session_ctx: dict[str, Any] = {"session_id": session_id} if session_id else {}
        if session_id and db is not None:
            history = await _extract_recent_session_history(session_id=session_id, db=db, limit=4)
            if history:
                session_ctx["history"] = history

        scratchpad = await engine.execute(
            query=query,
            session_context=session_ctx,
            filters=filters,
        )

        answer_text = scratchpad.final_answer or scratchpad.draft_answer or "Không thể tổng hợp câu trả lời."
        answer_text, extra_safety = await self._safety_output_check(answer_text, session_id)
        safety_info.update(extra_safety)

        citations = scratchpad.get_citations()
        total_ms = int((perf_counter() - started) * 1000)

        agent_trace_steps = []
        tools_used: list[str] = []
        for step_number, _thought in enumerate(scratchpad.thoughts, start=1):
            agent_trace_steps.append({
                "agent": "ReActEngine",
                "action": _safe_progress_label(step_number),
                "status": "success",
            })
        for msg in scratchpad.messages:
            if msg.get("role") == "assistant" and msg.get("tool_calls"):
                for tc in msg["tool_calls"]:
                    func_name = (tc.get("function") or {}).get("name")
                    if func_name:
                        if func_name not in tools_used:
                            tools_used.append(func_name)
                        agent_trace_steps.append({
                            "agent": "ReActEngine",
                            "action": f"Tool call: {func_name}",
                            "status": "success",
                        })

        trace_data: dict[str, Any] = {
            "intent": "react",
            "workflow": "react_agent",
            "architecture_version": "react",
            "requested_mode": "react",
            "executed_mode": "react",
            "steps": scratchpad.step_count,
            "progress_steps": [
                {"step": step_number, "message": _safe_progress_label(step_number)}
                for step_number, _thought in enumerate(scratchpad.thoughts, start=1)
            ],
            "repair_count": scratchpad.repair_count,
            "agent_trace": agent_trace_steps,
            "tools_used": tools_used,
            "total_ms": total_ms,
            "retrieval_ms": 0,
            "generation_ms": total_ms,
            "cache_hit": False,
        }

        return AgentResult(
            answer=answer_text,
            citations=citations,
            mode="react",
            trace=trace_data,
            intent="react",
            chunks=list(scratchpad.evidence_pool.values()),
            safety_info=safety_info,
        )

    async def run_react_agent_stream(
        self,
        query: str,
        filters: dict | None = None,
        session_id: str | None = None,
        db: AsyncSession | None = None,
        required_tool_calls: list[dict[str, Any]] | None = None,
        preflight_trace: dict[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Run ReAct agent with SSE event streaming."""
        started = perf_counter()

        passed, safety_info = await self._safety_input_check(query, session_id)
        if not passed:
            yield {"type": "error", "error": "Câu hỏi không được chấp nhận."}
            yield {"type": "done"}
            return

        from app.agents.react.engine import ReActEngine

        engine = ReActEngine(
            tool_registry=self._create_react_tool_registry(db=db),
            enable_verification=getattr(settings, "ENABLE_VERIFICATION", True),
        )
        session_ctx: dict[str, Any] = {"session_id": session_id} if session_id else {}
        if session_id and db is not None:
            history = await _extract_recent_session_history(session_id=session_id, db=db, limit=4)
            if history:
                session_ctx["history"] = history

        final_answer = ""
        citations: list[dict[str, Any]] = []
        trace_data: dict[str, Any] = {
            "intent": "react",
            "workflow": "react_agent",
            "architecture_version": "react",
            "requested_mode": "react",
            "executed_mode": "react",
            "routing": preflight_trace or {},
            "tools_used": [],
            "progress_steps": [],
            "cache_hit": False,
            "retrieval_ms": 0,
            "generation_ms": 0,
        }
        async for ev in engine.stream_execute(
            query=query,
            session_context=session_ctx,
            filters=filters,
            required_tool_calls=required_tool_calls,
        ):
            if ev.type == "thought":
                trace_data["progress_steps"].append({
                    "step": ev.step,
                    "message": _safe_progress_label(ev.step),
                })
                yield {
                    "type": "progress",
                    "stage": "reasoning",
                    "message": _safe_progress_label(ev.step),
                    "step": ev.step,
                }
            elif ev.type == "action":
                if ev.tool and ev.tool not in trace_data["tools_used"]:
                    trace_data["tools_used"].append(ev.tool)
                yield {
                    "type": "action",
                    "tool": ev.tool,
                    "args": ev.args or {},
                    "step": ev.step,
                }
            elif ev.type == "observation":
                yield {
                    "type": "observation",
                    "tool": ev.tool,
                    "summary": ev.summary or "",
                    "step": ev.step,
                }
            elif ev.type == "repair":
                yield {
                    "type": "repair",
                    "content": ev.content or "",
                    "summary": ev.summary or "",
                    "step": ev.step,
                    "trace": ev.trace or {},
                }
            elif ev.type == "clarification":
                safe_trace = {
                    key: value
                    for key, value in (ev.trace or {}).items()
                    if key != "thoughts"
                }
                yield {
                    "type": "clarification",
                    "tool": ev.tool or "ask_clarification",
                    "args": ev.args or {},
                    "step": ev.step,
                    "trace": safe_trace,
                }
                return
            elif ev.type == "error":
                yield {"type": "error", "error": ev.content or ev.summary or "Required tool failed."}
                return
            elif ev.type == "final_answer":
                final_answer = ev.content or ""
                citations = ev.citations or []
                if ev.trace:
                    trace_data.update({
                        key: value
                        for key, value in ev.trace.items()
                        if key != "thoughts"
                    })

                final_answer, extra_safety = await self._safety_output_check(final_answer, session_id)
                safety_info.update(extra_safety)

                async for tok in self._stream_static_text(final_answer, delay=0.005):
                    yield tok

                yield {"type": "citations", "citations": citations}
                total_ms = int((perf_counter() - started) * 1000)
                trace_data["total_ms"] = total_ms
                trace_data["generation_ms"] = total_ms
                yield {"type": "trace", "trace": trace_data}

            elif ev.type == "done":
                if not final_answer and ev.content:
                    final_answer = ev.content
                    citations = ev.citations or []
                    async for tok in self._stream_static_text(final_answer, delay=0.005):
                        yield tok
                    yield {"type": "citations", "citations": citations}
                    total_ms = int((perf_counter() - started) * 1000)
                    trace_data["total_ms"] = total_ms
                    trace_data["generation_ms"] = total_ms
                    yield {"type": "trace", "trace": trace_data}

                yield {
                    "type": "done",
                    "content": final_answer,
                    "citations": citations,
                    "trace": trace_data,
                }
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
                trace={"blocked": True, "intent": "blocked", "workflow": "blocked"},
                intent="blocked",
                safety_info=safety_info,
            )

        # ── ReAct Agent Path ──────────────────────────────────────────────
        use_react = (mode == "react") or (
            getattr(settings, "ENABLE_REACT_AGENT", False)
            and getattr(settings, "DEFAULT_AGENT_MODE", "react") == "react"
            and mode in ("react", "agentic", None, "")
        )
        if use_react:
            return await self.run_react_agent(
                query=query,
                filters=filters,
                session_id=session_id,
                db=db,
            )

        from app.core.credentials import CredentialValidator
        from app.core.exceptions import ServiceUnavailableError

        validator = CredentialValidator()
        llm_checked = False

        # ── Conversation Intent Gateway (primary path) ─────────────────────
        if getattr(settings, "ENABLE_CONVERSATION_GATEWAY", False):
            from app.agents.conversation_gateway.classify import classify_chat
            from app.agents.conversation_gateway.context_resolver import load_session_context
            from app.agents.conversation_gateway.handlers.contextual import handle_contextual
            from app.agents.conversation_gateway.handlers.direct import handle_direct
            from app.agents.conversation_gateway.handlers.reverify import handle_reverify
            from app.agents.conversation_gateway.handlers.transform import handle_transform
            from app.agents.conversation_gateway.observability import (
                record_gateway,
                record_history_pipeline,
            )
            from app.agents.conversation_gateway.router import route_chat

            session_ctx = await load_session_context(session_id, db, filters=filters)
            classification = await classify_chat(query, session_ctx)
            workflow = route_chat(classification)
            record_gateway(classification, workflow)
            raw_query = query
            effective = classification.resolved_query or query

            # Ensure retrieval is scoped to the attached document when present.
            if session_ctx.has_attachment and session_ctx.attached_document_id:
                filters = dict(filters or {})
                filters.setdefault("document_id", session_ctx.attached_document_id)
                if session_ctx.attached_document_title:
                    filters.setdefault("document_title", session_ctx.attached_document_title)

            # Only literal standalone turns may share answer results. A rewritten
            # query was derived from conversation state even if classification is wrong.
            # Direct replies must not reuse a historical RAG cache entry with the
            # same text (for example a previously misclassified capability query).
            cacheable_gateway = (
                classification.context_relation == "standalone"
                and effective == raw_query
                and workflow == "history_pipeline"
            )
            if cacheable_gateway:
                cached = await self._cache_get(effective, filters)
                if cached:
                    logger.info("agent_answer_cached", query=effective[:50])
                    return AgentResult(
                        answer=cached["answer"],
                        citations=cached.get("citations", []),
                        mode=cached.get("mode", mode or "factual"),
                        trace={
                            "workflow": "answer_cache_hit",
                            "cache_hit": True,
                            "cache_scope": "shared",
                            "agent_trace": [
                                {
                                    "agent": "Cache",
                                    "action": "answer_cache_hit",
                                    "status": "success",
                                }
                            ],
                        },
                        intent=cached.get("intent", ""),
                        chunks=None,
                    )

            async def _llm_generate(prompt: str, system: str | None = None, **kwargs: Any) -> str:
                from app.services.llm.client import get_llm_client

                client = get_llm_client()
                return (await client.generate(prompt, system=system or "", **kwargs) or "").strip()

            if workflow in {
                "direct_response",
                "scope_response",
                "safe_refusal",
                "ask_clarification",
            }:
                if workflow in {"direct_response", "scope_response"}:
                    if not llm_checked and classification.task_type not in {
                        "acknowledgement",
                        "thanks",
                        "stop",
                    }:
                        await validator.ensure_llm_available()
                        llm_checked = True
                handler_res = await handle_direct(
                    query,
                    classification,
                    workflow,
                    generate_direct_llm=self._generate_direct_llm
                    if workflow in {"direct_response", "scope_response"}
                    else None,
                )
                result = AgentResult(
                    answer=handler_res.answer,
                    citations=handler_res.citations,
                    mode=handler_res.mode,
                    trace=handler_res.trace,
                    intent=handler_res.intent or classification.task_type,
                    chunks=[],
                    safety_info=safety_info,
                )
                if cacheable_gateway:
                    await self._cache_set(
                        effective,
                        filters,
                        {
                            "answer": result.answer,
                            "citations": result.citations,
                            "mode": result.mode,
                            "trace": result.trace,
                            "intent": result.intent,
                        },
                    )
                return result

            if workflow == "transform_previous_answer":
                if not llm_checked:
                    await validator.ensure_llm_available()
                    llm_checked = True
                handler_res = await handle_transform(
                    query, classification, session_ctx, llm_generate=_llm_generate
                )
                return AgentResult(
                    answer=handler_res.answer,
                    citations=handler_res.citations,
                    mode=handler_res.mode,
                    trace=handler_res.trace,
                    intent=handler_res.intent,
                    chunks=[],
                    safety_info=safety_info,
                )

            if workflow == "reverify_previous_answer":
                if not llm_checked:
                    await validator.ensure_llm_available()
                    llm_checked = True

                async def _bounded_retrieve(q: str) -> list[dict[str, Any]]:
                    from app.services.retrieval.query_service import QueryService

                    return await QueryService().hybrid_search(query=q, top_k=4, filters=filters)

                handler_res = await handle_reverify(
                    query,
                    classification,
                    session_ctx,
                    llm_generate=_llm_generate,
                    bounded_retrieve=_bounded_retrieve,
                )
                return AgentResult(
                    answer=handler_res.answer,
                    citations=handler_res.citations,
                    mode=handler_res.mode,
                    trace=handler_res.trace,
                    intent=handler_res.intent,
                    chunks=[],
                    safety_info=safety_info,
                )

            if workflow == "contextual_answer":
                if not llm_checked:
                    await validator.ensure_llm_available()
                    llm_checked = True
                handler_res = await handle_contextual(
                    query, classification, session_ctx, llm_generate=_llm_generate
                )
                if handler_res is not None:
                    return AgentResult(
                        answer=handler_res.answer,
                        citations=handler_res.citations,
                        mode=handler_res.mode,
                        trace=handler_res.trace,
                        intent=handler_res.intent,
                        chunks=[],
                        safety_info=safety_info,
                    )
                workflow = "history_pipeline"
                effective = classification.resolved_query or query

            # history_pipeline
            if not llm_checked:
                await validator.ensure_llm_available()
                llm_checked = True
            # Gateway has already classified the user's task and answer policy.
            # Do not let the legacy complexity classifier downgrade a causal or
            # synthesis request to the single-hop fast path.
            if classification.answer_policy == "fast_grounded":
                execution_mode, intent = "fast", classification.task_type
            elif classification.answer_policy == "adaptive_research":
                execution_mode, intent = "adaptive", classification.task_type
            else:
                execution_mode, intent = self._classify_complexity(effective)
            record_history_pipeline(execution_mode)
            gateway_trace = {
                "classification": classification.model_dump(),
                "workflow": "history_pipeline",
                "raw_query": query,
                "effective_query": effective,
            }
            # System policy: never search with a diluted rewrite of a complete history Q.
            try:
                from app.agents.common.no_hard_block import (
                    is_full_history_question,
                    should_keep_original_query,
                )

                raw_user = str(query or "")
                if is_full_history_question(raw_user) or should_keep_original_query(
                    raw_user, effective
                ):
                    effective = raw_user.strip()
            except Exception:
                pass
            logger.info(
                "complexity_routed",
                mode=execution_mode,
                intent=intent,
                query=effective[:60],
                gateway=True,
            )
            query = effective  # history branches use effective query

            if execution_mode in {"fast_rag", "fast"}:
                answer_text, citations, focused_chunks, agent_trace, fast_meta = await self._run_fast_rag(
                    query, filters
                )
                answer_text, extra_safety = await self._safety_output_check(answer_text, session_id)
                safety_info.update(extra_safety)
                total_ms = int((perf_counter() - started) * 1000)
                self._record_metrics(execution_mode, total_ms, len(citations))
                gate = dict(fast_meta.get("final_quality_gate") or {})
                metrics = dict(fast_meta.get("run_metrics") or {})
                metrics["total_ms"] = total_ms
                try:
                    from app.core.metrics import observe_agent_run

                    observe_agent_run(metrics)
                except Exception:
                    pass
                result = AgentResult(
                    answer=answer_text,
                    citations=citations,
                    mode="fast",
                    trace={
                        "intent": "fast",
                        "workflow": "fast_grounded",
                        "architecture_version": "v2",
                        "executed_mode": "fast",
                        "agent_trace": agent_trace,
                        "total_ms": total_ms,
                        "run_metrics": metrics,
                        "verification_result": fast_meta.get("verification_result"),
                        "final_quality_gate": gate,
                        "evidence_grade": fast_meta.get("evidence_grade"),
                        "synthesis": {
                            "used_llm": metrics.get("llm_compose_calls", 0) > 0,
                            "citation_validation_passed": bool(gate.get("pass")),
                        },
                        "tools_used": ["hybrid_search"],
                        "gateway": gateway_trace,
                    },
                    intent="fast",
                    chunks=focused_chunks if return_chunks else None,
                    safety_info=safety_info,
                )
                if cacheable_gateway:
                    await self._cache_set(
                        query,
                        filters,
                        {
                            "answer": result.answer,
                            "citations": result.citations,
                            "mode": result.mode,
                            "trace": result.trace,
                            "intent": result.intent,
                        },
                    )
                return result

            # Fall through to adaptive/deep graph below with updated query/execution_mode
        else:
            # Cache fast path (legacy)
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
            from app.agents.domain_classifier import DomainDecision, _classifier

            domain_res = _classifier.classify_rules(query)
            if domain_res is None:
                try:
                    await validator.ensure_llm_available()
                    llm_checked = True
                    domain_res = await _classifier.classify_llm(query)
                except Exception as exc:
                    logger.warning("domain_llm_fallback_to_in_scope", error=str(exc))
                    domain_res = DomainResult(
                        decision=DomainDecision.IN_SCOPE,
                        confidence=0.5,
                        source="fallback",
                        reason=f"LLM unavailable: {exc}"
                    )

            if domain_res.decision == DomainDecision.UNKNOWN:
                raise ServiceUnavailableError("LLM (Domain Classifier)")

            if domain_res.decision == DomainDecision.OUT_OF_SCOPE:
                if not llm_checked:
                    await validator.ensure_llm_available()
                    llm_checked = True
                answer_text = await self._generate_direct_llm(query, "out_of_scope")

                result = AgentResult(
                    answer=answer_text,
                    citations=[],
                    mode="direct_llm",
                    trace={
                        "workflow": "early_route_out_of_scope",
                        "cache_hit": False,
                        "synthesis": {"llm_called": True, "used_llm": True},
                        "reason": domain_res.reason,
                        "agent_trace": [
                            {
                                "agent": "Domain Guardrail",
                                "action": (
                                    f"Phát hiện truy vấn ngoài phạm vi (out_of_scope). "
                                    f"Lý do: {domain_res.reason}"
                                ),
                                "status": "success",
                            }
                        ],
                    },
                    intent="out_of_scope",
                    chunks=[],
                )
                await self._cache_set(
                    query,
                    filters,
                    {
                        "answer": result.answer,
                        "citations": result.citations,
                        "mode": result.mode,
                        "trace": result.trace,
                        "intent": result.intent,
                    },
                )
                return result

            execution_mode, intent = self._classify_complexity(query)
            logger.info(
                "complexity_routed",
                mode=execution_mode,
                intent=intent,
                query=query[:60],
            )

            if intent in ("greeting", "out_of_scope", "capability"):
                if not llm_checked:
                    await validator.ensure_llm_available()
                    llm_checked = True
                answer_text = await self._generate_direct_llm(query, intent)

                result = AgentResult(
                    answer=answer_text,
                    citations=[],
                    mode="direct_llm",
                    trace={
                        "workflow": f"early_route_{intent}",
                        "cache_hit": False,
                        "synthesis": {"llm_called": True, "used_llm": True},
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
                await self._cache_set(
                    query,
                    filters,
                    {
                        "answer": result.answer,
                        "citations": result.citations,
                        "mode": result.mode,
                        "trace": result.trace,
                        "intent": result.intent,
                    },
                )
                return result

            if not llm_checked:
                await validator.ensure_llm_available()
                llm_checked = True

            if execution_mode in {"fast_rag", "fast"}:
                answer_text, citations, focused_chunks, agent_trace, fast_meta = await self._run_fast_rag(
                    query, filters
                )
                answer_text, extra_safety = await self._safety_output_check(answer_text, session_id)
                safety_info.update(extra_safety)

                total_ms = int((perf_counter() - started) * 1000)
                self._record_metrics(execution_mode, total_ms, len(citations))
                gate = dict(fast_meta.get("final_quality_gate") or {})
                metrics = dict(fast_meta.get("run_metrics") or {})
                metrics["total_ms"] = total_ms
                try:
                    from app.core.metrics import observe_agent_run

                    observe_agent_run(metrics)
                except Exception:
                    pass

                result = AgentResult(
                    answer=answer_text,
                    citations=citations,
                    mode="fast",
                    trace={
                        "intent": "fast",
                        "workflow": "fast_grounded",
                        "architecture_version": "v2",
                        "executed_mode": "fast",
                        "agent_trace": agent_trace,
                        "total_ms": total_ms,
                        "run_metrics": metrics,
                        "verification_result": fast_meta.get("verification_result"),
                        "final_quality_gate": gate,
                        "evidence_grade": fast_meta.get("evidence_grade"),
                        "synthesis": {
                            "used_llm": metrics.get("llm_compose_calls", 0) > 0,
                            "citation_validation_passed": bool(gate.get("pass")),
                        },
                        "tools_used": ["hybrid_search"],
                    },
                    intent="fast",
                    chunks=focused_chunks if return_chunks else None,
                    safety_info=safety_info,
                )

                await self._cache_set(query, filters, {
                    "answer": result.answer,
                    "citations": result.citations,
                    "mode": result.mode,
                    "trace": result.trace,
                    "intent": result.intent,
                })

                return result

        # Agent graph pipeline (primary) — adaptive/deep (gateway or legacy)
        initial_state = _build_initial_state(
            query, session_id, filters, execution_mode
        )

        try:
            thread_id = session_id or "default-thread"
            result_state = await self._run_agent_graph(initial_state, thread_id)
        except Exception as exc:
            from app.core.exceptions import LLMError

            if isinstance(exc, LLMError):
                logger.error(
                    "agent_graph_llm_invocation_failed",
                    details=exc.details,
                    query=query[:50],
                )
                raise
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
        run_metrics = dict(result_state.get("run_metrics") or {})
        run_metrics["total_ms"] = total_ms
        try:
            from app.core.metrics import observe_agent_run

            observe_agent_run(run_metrics)
        except Exception:
            pass

        trace_data = {
            "intent": result_state.get("executed_mode") or execution_mode,
            "workflow": "adaptive_research",
            "architecture_version": "v2",
            "requested_mode": result_state.get("requested_mode"),
            "executed_mode": result_state.get("executed_mode"),
            "fallback_reason": result_state.get("fallback_reason"),
            "agent_trace": result_state.get("agent_trace", []),
            "total_ms": total_ms,
            "run_metrics": run_metrics,
            "evidence_grade": result_state.get("evidence_grade"),
            "subgoal_coverage": result_state.get("subgoal_coverage"),
            "synthesis": {
                "used_llm": int(run_metrics.get("llm_compose_calls") or 0) > 0,
                "citation_validation_passed": bool((result_state.get("final_quality_gate") or {}).get("pass"))
                or not result_state.get("verification_result"),
            },
            "verification_result": result_state.get("verification_result"),
            "final_quality_gate": result_state.get("final_quality_gate"),
            "tools_used": ["hybrid_search"],
        }
        # Preserve gateway classification when history_pipeline fell through to adaptive/deep.
        if getattr(settings, "ENABLE_CONVERSATION_GATEWAY", False):
            try:
                # classification may exist only on gateway path locals
                if "classification" in locals() and "gateway_trace" in locals():
                    trace_data["gateway"] = gateway_trace
                elif "classification" in locals():
                    trace_data["gateway"] = {
                        "classification": classification.model_dump(),
                        "workflow": "history_pipeline",
                        "raw_query": locals().get("query"),
                        "effective_query": locals().get("effective", locals().get("query")),
                    }
            except Exception:
                pass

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
        if not getattr(settings, "ENABLE_CONVERSATION_GATEWAY", False) or cacheable_gateway:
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
        routing_context: dict[str, Any] | None = None,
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
        # ── ReAct Agent Stream Path ───────────────────────────────────────
        use_react = (mode == "react") or (
            getattr(settings, "ENABLE_REACT_AGENT", False)
            and getattr(settings, "DEFAULT_AGENT_MODE", "react") == "react"
            and mode in ("react", "agentic", None, "")
        )
        if use_react:
            try:
                ambiguity = await _assess_react_query(query, routing_context)
            except Exception as exc:
                logger.warning("semantic_ambiguity_gate_failed", error=str(exc))
                ambiguity = None

            if ambiguity is not None and ambiguity.action == "clarify":
                yield {"type": "stage", "stage": "classifying"}
                yield {
                    "type": "clarification",
                    "data": {
                        "family_id": (ambiguity.trace or {}).get("family_id"),
                        "questions": [
                            {
                                "id": "semantic_ambiguity",
                                "question": ambiguity.question,
                                "options": ambiguity.options or [],
                                "recommended": 0,
                            }
                        ]
                    },
                }
                yield {
                    "type": "trace",
                    "trace": {
                        "intent": "clarification",
                        "workflow": "semantic_ambiguity_gate",
                        "reason": ambiguity.reason,
                        **(ambiguity.trace or {}),
                    },
                }
                yield {"type": "done"}
                return

            if ambiguity is not None and ambiguity.action == "refuse":
                yield {"type": "error", "error": "Yêu cầu làm rõ đã hết hiệu lực. Vui lòng gửi lại câu hỏi."}
                yield {"type": "done"}
                return
            preflight_trace = {
                **((ambiguity.trace or {}) if ambiguity is not None else {}),
                "action": ambiguity.action if ambiguity is not None else "proceed",
                "reason": ambiguity.reason if ambiguity is not None else "gate_unavailable",
            }

            required_tool_calls = None
            if ambiguity is not None and ambiguity.action == "web_required":
                yield {"type": "stage", "stage": "classifying"}
                required_tool_calls = [
                    {
                        "id": "required_web_search",
                        "name": "search_external_web",
                        "args": {"query": ambiguity.web_query or query},
                    }
                ]
                query = ambiguity.web_query or query

            if ambiguity is not None and ambiguity.action == "answer_all" and ambiguity.enriched_query:
                query = ambiguity.enriched_query

            async for event in self.run_react_agent_stream(
                query=query,
                filters=filters,
                session_id=session_id,
                db=db,
                required_tool_calls=required_tool_calls,
                preflight_trace=preflight_trace,
            ):
                yield event
            return


        from app.core.credentials import CredentialValidator

        validator = CredentialValidator()
        llm_checked = False
        execution_mode = "adaptive"
        intent = "factual"

        # Prefer non-stream answer() path for gateway non-history workflows so
        # stream/non-stream policy stays aligned; stream tokens from final text.
        if getattr(settings, "ENABLE_CONVERSATION_GATEWAY", False):
            result = await self.answer(
                query=query,
                db=db,
                mode=mode,
                filters=filters,
                return_chunks=False,
                session_id=session_id,
            )
            # History adaptive/deep still need graph streaming; if answer() already
            # finished (gateway handlers or fast), stream the completed result.
            if result.mode in {"gateway", "direct_llm", "fast", "blocked", "error"} or (
                result.trace or {}
            ).get("workflow", "").startswith("gateway_"):
                yield {"type": "stage", "stage": "classifying"}
                if result.mode == "fast":
                    yield {"type": "stage", "stage": "retrieving"}
                    yield {"type": "stage", "stage": "verifying"}
                yield {"type": "stage", "stage": "generating"}
                if (result.trace or {}).get("agent_trace"):
                    for step in result.trace.get("agent_trace") or []:
                        yield {"type": "trace_step", "step": step}
                async for token in self._stream_static_text(result.answer, delay=0.006):
                    yield token
                yield {"type": "citations", "citations": result.citations}
                yield {"type": "trace", "trace": result.trace}
                yield {"type": "done"}
                return
            # Adaptive/deep completed via answer() as well when gateway on —
            # still stream final text (graph streaming would duplicate work).
            yield {"type": "stage", "stage": "classifying"}
            yield {"type": "stage", "stage": "retrieving"}
            yield {"type": "stage", "stage": "verifying"}
            yield {"type": "stage", "stage": "generating"}
            async for token in self._stream_static_text(result.answer, delay=0.006):
                yield token
            yield {"type": "citations", "citations": result.citations}
            yield {"type": "trace", "trace": result.trace}
            yield {"type": "done"}
            return

        # ── Legacy stream path (gateway disabled) ───────────────────────────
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

        from app.agents.domain_classifier import DomainDecision, DomainResult, _classifier

        domain_res = _classifier.classify_rules(query)
        if domain_res is None:
            try:
                await validator.ensure_llm_available()
                llm_checked = True
                domain_res = await _classifier.classify_llm(query)
            except Exception as exc:
                logger.warning("domain_llm_unavailable_soft_fallback", error=str(exc))
                domain_res = DomainResult(
                    decision=DomainDecision.IN_SCOPE,
                    confidence=0.0,
                    source="fallback",
                    reason=f"domain_llm_unavailable:{exc}",
                )

        if domain_res.decision == DomainDecision.UNKNOWN:
            logger.warning("domain_unknown_soft_fallback", reason=domain_res.reason)
            domain_res = DomainResult(
                decision=DomainDecision.IN_SCOPE,
                confidence=0.0,
                source="fallback",
                reason=domain_res.reason or "domain_unknown",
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
            try:
                if not llm_checked:
                    await validator.ensure_llm_available()
                    llm_checked = True
                answer_text = await self._generate_direct_llm(query, "out_of_scope")
            except Exception as exc:
                public_message = getattr(exc, "public_message", str(exc))
                yield {"type": "error", "error": public_message}
                yield {"type": "done"}
                return
            async for token in self._stream_static_text(answer_text, delay=0.008):
                yield token
            trace_dict = {
                "intent": "out_of_scope",
                "workflow": "early_route_out_of_scope",
                "cache_hit": False,
                "synthesis": {"llm_called": True, "used_llm": True},
                "reason": domain_res.reason,
                "agent_trace": [
                    {
                        "agent": "Domain Guardrail",
                        "action": f"Phát hiện truy vấn ngoài phạm vi (out_of_scope). Lý do: {domain_res.reason}",
                        "status": "success",
                    }
                ],
            }
            await self._cache_set(
                query,
                filters,
                {
                    "answer": answer_text,
                    "citations": [],
                    "mode": "fast",
                    "trace": trace_dict,
                    "intent": "out_of_scope",
                },
            )
            yield {"type": "citations", "citations": []}
            yield {"type": "trace", "trace": trace_dict}
            yield {"type": "done"}
            return

        execution_mode, intent = self._classify_complexity(query)
        yield {"type": "stage", "stage": "classifying"}

        if intent in ("greeting", "out_of_scope", "capability"):
            yield {"type": "stage", "stage": "generating"}
            yield {
                "type": "trace_step",
                "step": {
                    "agent": "Orchestrator Gateway",
                    "action": f"Phát hiện truy vấn {intent}. Phân luồng trả lời trực tiếp.",
                    "status": "success",
                },
            }
            try:
                if not llm_checked:
                    await validator.ensure_llm_available()
                    llm_checked = True
                answer_text = await self._generate_direct_llm(query, intent)
            except Exception as exc:
                public_message = getattr(exc, "public_message", str(exc))
                yield {"type": "error", "error": public_message}
                yield {"type": "done"}
                return
            async for token in self._stream_static_text(answer_text, delay=0.006):
                yield token
            trace_dict = {
                "intent": intent,
                "workflow": f"early_route_{intent}",
                "cache_hit": False,
                "synthesis": {"llm_called": True, "used_llm": True},
                "agent_trace": [
                    {
                        "agent": "Orchestrator Gateway",
                        "action": f"Phát hiện truy vấn {intent}. Phân luồng trả lời trực tiếp.",
                        "status": "success",
                    }
                ],
            }
            await self._cache_set(
                query,
                filters,
                {
                    "answer": answer_text,
                    "citations": [],
                    "mode": "direct_llm",
                    "trace": trace_dict,
                    "intent": intent,
                },
            )
            yield {"type": "citations", "citations": []}
            yield {"type": "trace", "trace": trace_dict}
            yield {"type": "done"}
            return

        if not llm_checked:
            try:
                await validator.ensure_llm_available()
                llm_checked = True
            except Exception as exc:
                yield {"type": "error", "error": str(exc)}
                yield {"type": "done"}
                return

        # Fast mode streaming — stages only; answer after full light gate
        if execution_mode in {"fast_rag", "fast"}:
            yield {"type": "stage", "stage": "classifying"}
            yield {
                "type": "trace_step",
                "step": {
                    "agent": "Orchestrator Gateway",
                    "action": "Route Fast: hybrid ×1 → grade → compose → light verify → gate.",
                    "status": "success",
                },
            }
            yield {"type": "stage", "stage": "retrieving"}
            answer_text, citations, focused_chunks, agent_trace, fast_meta = await self._run_fast_rag(
                query, filters
            )
            for step in agent_trace:
                yield {"type": "trace_step", "step": step}
            yield {"type": "stage", "stage": "verifying"}
            yield {"type": "stage", "stage": "generating"}
            answer_text, _ = await self._safety_output_check(answer_text, session_id)
            async for token_event in self._stream_static_text(answer_text, delay=0.01):
                yield token_event
            total_ms = int((perf_counter() - started) * 1000)
            self._record_metrics(execution_mode, total_ms, len(citations))
            gate = dict(fast_meta.get("final_quality_gate") or {})
            metrics = dict(fast_meta.get("run_metrics") or {})
            metrics["total_ms"] = total_ms
            trace_dict = {
                "intent": "fast",
                "workflow": "fast_grounded",
                "architecture_version": "v2",
                "executed_mode": "fast",
                "agent_trace": agent_trace,
                "total_ms": total_ms,
                "run_metrics": metrics,
                "verification_result": fast_meta.get("verification_result"),
                "final_quality_gate": gate,
                "evidence_grade": fast_meta.get("evidence_grade"),
                "synthesis": {
                    "llm_called": bool(fast_meta.get("llm_called"))
                    or int(metrics.get("llm_compose_calls") or 0) > 0,
                    "used_llm": bool(fast_meta.get("used_llm"))
                    or bool(metrics.get("used_llm"))
                    or int(metrics.get("llm_compose_calls") or 0) > 0,
                    "citation_validation_passed": bool(gate.get("pass")),
                },
                "termination_reason": fast_meta.get("termination_reason"),
                "tools_used": ["hybrid_search"],
            }
            await self._cache_set(query, filters, {
                "answer": answer_text,
                "citations": citations,
                "mode": "fast",
                "trace": trace_dict,
                "intent": "fast",
            })
            yield {"type": "citations", "citations": citations}
            yield {"type": "trace", "trace": trace_dict}
            yield {"type": "done"}
            return

        initial_state = _build_initial_state(
            query, session_id, filters, execution_mode
        )
        initial_state["intent"] = intent

        # Resolve Supervisor immediately so UI is not stuck on pending forever
        yield {
            "type": "trace_step",
            "step": {
                "agent": "Supervisor",
                "action": f"Route Adaptive ({intent or execution_mode}): research → tools → compose → verify.",
                "status": "success",
            },
        }
        yield {"type": "stage", "stage": "classifying"}

        _V2_EVENT_LABELS = {
            "route": "Orchestrator Gateway",
            "research_decision": "Research Planner",
            "tools_executed": "Retrieval Agent",
            "evidence_built": "Evidence Builder",
            "answer_composed": "Reasoning Agent",
            "claims_verified": "Citation Verifier",
            "targeted_repair": "Repair Agent",
            "retrieve": "Retrieval Agent",
            "grade": "Evidence Grade",
            "compose": "Reasoning Agent",
            "verify": "Citation Verifier",
            "gate": "Final Answer Gate",
        }

        try:
            result_state = initial_state
            last_trace_idx = 0
            emitted_events: set[str] = set()

            thread_id = session_id or "default-thread"
            async for chunk in self._stream_agent_graph(initial_state, thread_id):
                # Merge state updates (V2 astream yields {route|final|node: payload})
                for node_name, val in chunk.items():
                    if isinstance(val, dict):
                        for k, v in val.items():
                            result_state[k] = v
                    elif node_name == "final" and isinstance(val, dict):
                        result_state.update(val)

                # Map nodes / V2 runner events to stages
                for node_name in chunk.keys():
                    if node_name in ("supervisor_node", "planner_node", "research", "classifying", "route"):
                        yield {"type": "stage", "stage": "classifying"}
                    elif node_name in (
                        "retrieval_node", "web_search_node", "timeline_node", "graph_node",
                        "evidence_builder_node", "query_rewrite_node", "tools", "evidence",
                    ):
                        yield {"type": "stage", "stage": "retrieving"}
                    elif node_name in ("verify", "repair", "claim_extractor_node", "citation_verifier_node", "critic_node", "final_answer_node"):
                        yield {"type": "stage", "stage": "verifying"}
                    elif node_name in ("compose", "reasoning_node", "memory_consolidation_node", "world_model_node", "final"):
                        yield {"type": "stage", "stage": "generating"}

                # Prefer structured V2 trace events for live steps
                current_trace = (
                    result_state.get("trace")
                    or result_state.get("agent_trace")
                    or []
                )
                while last_trace_idx < len(current_trace):
                    row = current_trace[last_trace_idx] or {}
                    event_name = str(row.get("event") or row.get("agent") or "System")
                    if event_name not in emitted_events:
                        emitted_events.add(event_name)
                        details = row.get("details")
                        action = row.get("action")
                        if not action and details is not None:
                            try:
                                action = (
                                    details
                                    if isinstance(details, str)
                                    else __import__("json").dumps(details, ensure_ascii=False)[:200]
                                )
                            except Exception:
                                action = event_name
                        yield {
                            "type": "trace_step",
                            "step": {
                                "agent": _V2_EVENT_LABELS.get(event_name, event_name),
                                "action": str(action or event_name),
                                "status": row.get("status") or "success",
                            },
                        }
                    last_trace_idx += 1

            # Normalize agent_trace for final UI
            raw_trace = result_state.get("trace") or result_state.get("agent_trace") or []
            agent_trace = []
            for row in raw_trace:
                event_name = str((row or {}).get("event") or (row or {}).get("agent") or "System")
                details = (row or {}).get("details")
                action = (row or {}).get("action") or ""
                if not action and details is not None:
                    try:
                        action = (
                            details
                            if isinstance(details, str)
                            else __import__("json").dumps(details, ensure_ascii=False)[:200]
                        )
                    except Exception:
                        action = event_name
                agent_trace.append(
                    {
                        "agent": _V2_EVENT_LABELS.get(event_name, event_name),
                        "action": str(action or event_name),
                        "status": (row or {}).get("status") or "success",
                        "event": event_name,
                        "details": details,
                    }
                )

            # Stream the final answer tokens (after gate — no draft-before-verify)
            answer_text = (
                result_state.get("answer")
                or result_state.get("final_answer")
                or "Không thể tổng hợp câu trả lời."
            )
            citations = result_state.get("citations") or []

            # Safety output check
            answer_text, _ = await self._safety_output_check(answer_text, session_id)

            import asyncio
            # Prefer chunk streaming to preserve newlines (word-split destroys structure)
            async for token_event in self._stream_static_text(str(answer_text), delay=0.006):
                yield token_event

            total_ms = int((perf_counter() - started) * 1000)
            run_metrics = dict(result_state.get("run_metrics") or {})
            run_metrics["total_ms"] = total_ms
            used_llm = bool(result_state.get("used_llm")) or int(
                run_metrics.get("llm_compose_calls") or 0
            ) > 0
            gate = result_state.get("final_quality_gate") or {
                "pass": result_state.get("termination_reason")
                in {
                    "quality_gate_passed",
                    "post_repair_quality_gate_passed",
                    "soft_publish_grounded_draft",
                },
                "termination_reason": result_state.get("termination_reason"),
            }
            trace_data = {
                "intent": result_state.get("executed_mode") or execution_mode,
                "workflow": "adaptive_research",
                "architecture_version": "v2",
                "requested_mode": result_state.get("requested_mode"),
                "executed_mode": result_state.get("executed_mode"),
                "fallback_reason": result_state.get("fallback_reason"),
                "termination_reason": result_state.get("termination_reason"),
                "agent_trace": agent_trace,
                "total_ms": total_ms,
                "run_metrics": run_metrics,
                "evidence_grade": result_state.get("evidence_grade"),
                "subgoal_coverage": result_state.get("subgoal_coverage"),
                "synthesis": {
                    "llm_called": int(run_metrics.get("llm_compose_calls") or 0) > 0,
                    "used_llm": used_llm,
                    "citation_validation_passed": bool((gate or {}).get("pass")),
                },
                "verification_result": result_state.get("verification_result"),
                "final_quality_gate": gate,
                "tools_used": ["hybrid_search"],
            }

            yield {"type": "citations", "citations": citations}
            yield {"type": "trace", "trace": trace_data}
            yield {"type": "done"}

            logger.info("answer_derived_memory_write_skipped", architecture="v2")

        except Exception as exc:
            from app.core.exceptions import LLMError

            if isinstance(exc, LLMError):
                logger.error(
                    "agent_graph_stream_llm_invocation_failed",
                    details=exc.details,
                    query=query[:50],
                )
                yield {
                    "type": "trace",
                    "trace": {
                        "intent": execution_mode,
                        "workflow": "adaptive_research",
                        "termination_reason": "llm_failed",
                        "synthesis": {
                            "used_llm": False,
                            "failure_reason": exc.details.get("reason", "llm_invocation_failed"),
                            "failure_details": exc.details,
                        },
                        "agent_trace": [],
                    },
                }
                yield {"type": "error", "error": exc.public_message}
                yield {"type": "done"}
                return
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
