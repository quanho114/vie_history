"""LangGraph V2 topology: bounded research, CRAG-lite grade, subgoals, verify, repair."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from langgraph.graph import END, StateGraph

from app.agents.common.trace import append_trace
from app.agents.v2.budgets import get_mode_budget, normalize_execution_mode
from app.agents.v2.evaluator import (
    SourceReader,
    apply_selective_nli,
    evaluate_claims,
    should_publish,
    verify_provenance,
)
from app.agents.v2.evidence_builder import build_evidence_ledger
from app.agents.v2.metrics import build_run_metrics
from app.agents.v2.repair import apply_local_repair, create_repair_plan
from app.agents.v2.research_agent import plan_research
from app.agents.v2.state import V2AgentState
from app.agents.v2.subgoals import decompose_subgoals
from app.agents.v2.tool_executor import ToolExecutor

Composer = Callable[[str, list[dict[str, Any]]], Awaitable[str]]


async def _default_hybrid_search(arguments: dict[str, Any]) -> list[dict[str, Any]]:
    from app.core.context import benchmark_cache_policy_var
    from app.services.cache.retrieval_cache import get_retrieval_cache
    from app.services.retrieval.query_service import QueryService

    query = str(arguments.get("query", ""))
    top_k = int(arguments.get("top_k") or 5)
    filters = arguments.get("filters")
    cache = await get_retrieval_cache()
    if cache is not None and benchmark_cache_policy_var.get() != "cold":
        cached = await cache.get(query, filters if isinstance(filters, dict) else None, top_k)
        if cached is not None:
            return cached
    results = await QueryService().hybrid_search(query=query, top_k=top_k, filters=filters)
    if cache is not None and results and benchmark_cache_policy_var.get() != "cold":
        await cache.set(query, filters if isinstance(filters, dict) else None, top_k, results)
    return results


async def _default_composer(query: str, evidence: list[dict[str, Any]]) -> str:
    from app.agents.synthesizer import AnswerSynthesizer

    chunks = [
        {
            **item,
            "score": item.get("retrieval_score"),
            "section_title": " / ".join(item.get("section_path") or []),
        }
        for item in evidence
    ]
    result = await AnswerSynthesizer().synthesize(query=query, intent="adaptive", chunks=chunks)
    return result.answer


async def _default_source_reader(evidence: dict[str, Any]) -> str | None:
    from sqlalchemy import select

    from app.core.database import get_db_context
    from app.models.document import DocumentChunk

    async with get_db_context() as db:
        result = await db.execute(
            select(DocumentChunk.content).where(
                DocumentChunk.document_id == evidence.get("document_id"),
                DocumentChunk.id == evidence.get("chunk_id"),
            )
        )
        content = result.scalar_one_or_none()
    if content is None:
        return None
    start = evidence.get("span_start")
    end = evidence.get("span_end")
    return content[start:end] if start is not None and end is not None else content


def _extract_claims(answer: str, query: str = "") -> list[dict[str, Any]]:
    claims = []
    section_id = 0
    for line in (part.strip() for part in answer.splitlines()):
        if not line:
            continue
        line = re.sub(r"^#{1,6}\s+", "", line).strip()
        structural = line.strip("*_ ").casefold()
        if structural.endswith(":") or structural in {
            "các điểm chính",
            "diễn biến chính",
            "kết quả",
            "nguyên nhân",
            "tóm tắt",
            "ý nghĩa",
        }:
            continue
        section_id += 1
        citations = re.findall(r"\[(S\d+)\]", line)
        text = re.sub(r"\s*\[S\d+\]", "", line).strip()
        text = re.sub(r"^(?:[-*]|\d+[.)])\s*", "", text).rstrip(".")
        if not text:
            continue
        fragments = re.split(r"(?<=\d)\s+(?:và|cũng như)\s+(?=[A-ZÀ-Ỹ])", text)
        for fragment in fragments:
            fragment = fragment.strip()
            if not fragment:
                continue
            importance = "critical" if len(claims) == 0 or any(token in fragment.lower() for token in query.lower().split() if len(token) > 3) else "supporting"
            claims.append(
                {
                "claim_id": f"claim-{len(claims) + 1}",
                "text": fragment,
                "claim_type": "factual",
                "importance": importance,
                "section_id": f"section-{section_id}",
                "citation_keys": citations,
                }
            )
    return claims


def _build_answer_sections(answer: str) -> list[dict[str, Any]]:
    """Expose stable, line-level sections for targeted repair telemetry."""
    sections: list[dict[str, Any]] = []
    section_number = 0
    for raw_line in answer.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        title_match = re.match(r"^(#{1,6})\s+(.+)$", line)
        if title_match:
            sections.append(
                {
                    "section_id": f"heading-{len(sections) + 1}",
                    "title": title_match.group(2),
                    "text": line,
                    "purpose": "explanation",
                    "citation_keys": [],
                }
            )
            continue
        section_number += 1
        sections.append(
            {
                "section_id": f"section-{section_number}",
                "title": None,
                "text": line,
                "purpose": "direct_answer" if section_number == 1 else "explanation",
                "citation_keys": re.findall(r"\[(S\d+)\]", line),
            }
        )
    return sections


def _remap_answer_citations(
    answer: str,
    ledger: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Map chunk-level [S#] markers to unique document-level [1]..[N] citations.

    LLM often cites many chunks (S1..S8) from a few documents. The UI dedupes
    by document and only shows 1–3 source cards — orphan markers like [S4]
    then look broken. We renumber answer markers to match the displayed list.
    """
    if not answer:
        return "", []

    # Build unique document list preserving first-seen order from ledger.
    unique: list[dict[str, Any]] = []
    doc_key_to_display: dict[str, int] = {}
    chunk_s_to_display: dict[int, int] = {}  # S-number (1-based) -> display number

    for idx, item in enumerate(ledger, start=1):
        doc_id = str(item.get("document_id") or "").strip()
        title = str(item.get("document_title") or "").strip()
        url = str(item.get("source_url") or "").strip()
        key = doc_id or url or title or f"chunk-{idx}"
        if key not in doc_key_to_display:
            display_num = len(unique) + 1
            doc_key_to_display[key] = display_num
            unique.append(
                {
                    "document_id": doc_id,
                    "chunk_id": item.get("chunk_id", ""),
                    "source_url": url,
                    "excerpt": str(item.get("content", ""))[:120],
                    "score": item.get("rerank_score") or item.get("retrieval_score") or 0,
                    "citation_key": f"S{display_num}",
                    "document_title": title or "Nguồn",
                    "section_title": " / ".join(item.get("section_path") or [])
                    if isinstance(item.get("section_path"), list)
                    else (item.get("section_title") or ""),
                }
            )
        chunk_s_to_display[idx] = doc_key_to_display[key]
        # Also honor explicit citation_key on ledger item (e.g. "S3")
        raw_key = str(item.get("citation_key") or "")
        m = re.match(r"S?(\d+)$", raw_key.strip(), flags=re.I)
        if m:
            chunk_s_to_display[int(m.group(1))] = doc_key_to_display[key]

    def _repl(match: re.Match[str]) -> str:
        n = int(match.group(1))
        display = chunk_s_to_display.get(n)
        if display is None:
            return ""  # drop orphan markers
        return f"[{display}]"

    remapped = re.sub(r"\[S?(\d+)\]", _repl, answer)
    # tidy spaces left by dropped markers
    remapped = re.sub(r" +([.,;:!?])", r"\1", remapped)
    remapped = re.sub(r" {2,}", " ", remapped)
    return remapped.strip(), unique


class AdaptiveGraphRunner:
    """Runtime-compatible bounded runner exposing LangGraph's public methods."""

    def __init__(
        self,
        executor: ToolExecutor,
        composer: Composer,
        *,
        source_reader: SourceReader | None,
        langgraph: Any | None = None,
    ) -> None:
        self.executor = executor
        self.composer = composer
        self.source_reader = source_reader
        self.langgraph = langgraph

    @staticmethod
    def _public_state(state: dict[str, Any]) -> dict[str, Any]:
        answer = str(state.get("final_answer") or state.get("draft_answer") or "")
        ledger = list(state.get("evidence_ledger") or [])
        # Remap [S#] in answer to stable 1..N over unique documents so UI
        # never shows orphan markers like [S4] when only 3 source cards exist.
        answer, citations = _remap_answer_citations(answer, ledger)
        state["answer"] = answer
        state["final_answer"] = answer
        state["retrieved_chunks"] = ledger
        state["citations"] = citations
        state["agent_trace"] = list(state.get("trace") or [])
        state["final_quality_gate"] = {
            "pass": should_publish(dict(state.get("verification_result") or {})),
            "termination_reason": state.get("termination_reason"),
        }
        state["run_metrics"] = build_run_metrics(state)
        return state

    async def ainvoke(self, initial_state: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
        state = dict(initial_state)
        mode = normalize_execution_mode(
            str(state.get("execution_mode") or state.get("executed_mode") or "adaptive")
        )
        # Fast mode is handled by orchestrator; if invoked here, run single-hop adaptive-lite
        if mode == "fast":
            mode = "adaptive"
        budget = get_mode_budget(mode)
        max_tools = int(budget.get("max_tool_calls") or 3)
        max_repair = int(budget.get("max_repair_attempts") or 1)
        verify_mode = str(budget.get("verify") or "full")
        if verify_mode not in {"light", "full"}:
            verify_mode = "full"

        query = str(state.get("query") or state.get("original_query") or "")
        state.setdefault("original_query", query)
        state.setdefault("active_query", str(state.get("original_query") or ""))
        state["execution_mode"] = mode
        state.setdefault("executed_mode", mode)
        if not state.get("research_questions"):
            state["research_questions"] = decompose_subgoals(str(state["active_query"]))
        state.setdefault("covered_questions", [])
        state.setdefault("information_gaps", list(state["research_questions"]))
        state.setdefault("evidence_conflicts", [])
        state.setdefault("evidence_ledger", [])
        state.setdefault("repair_attempts", 0)
        state.setdefault("research_round", 0)
        state.setdefault("tool_call_count", 0)
        state.setdefault("tool_call_history", [])
        state.setdefault("evidence_snapshots", [])
        state.setdefault("repair_history", [])
        state.setdefault("corrective_hop_used", False)
        state.setdefault("llm_compose_calls", 0)
        state.setdefault("llm_repair_calls", 0)
        state.setdefault("trace", [])
        state["trace"] = append_trace(
            state["trace"], event="route", details={"mode": mode, "budget": budget}
        )

        while True:
            decision = plan_research(state)
            state.update(decision)
            # Optional LLM rewrite of corrective hybrid query
            if decision.get("pending_llm_rewrite") and decision.get("pending_tool_calls"):
                try:
                    from app.agents.v2.llm_policy import llm_rewrite_query

                    rewritten = await llm_rewrite_query(
                        str(state.get("original_query") or ""),
                        str(decision.get("rewrite_seed") or ""),
                    )
                    if rewritten:
                        calls = list(decision.get("pending_tool_calls") or [])
                        if calls and calls[0].get("tool_name") == "hybrid_search":
                            args = dict(calls[0].get("arguments") or {})
                            args["query"] = rewritten
                            calls[0] = {**calls[0], "arguments": args}
                            state["pending_tool_calls"] = calls
                            state["active_query"] = rewritten
                            state["trace"] = append_trace(
                                state["trace"], event="llm_rewrite", details={"query": rewritten}
                            )
                except Exception:
                    pass

            state["trace"] = append_trace(
                state["trace"],
                event="research_decision",
                details={
                    "next_action": decision.get("next_action"),
                    "grade": decision.get("evidence_grade") or state.get("evidence_grade"),
                    "gaps": decision.get("information_gaps"),
                },
            )
            if decision["next_action"] == "abstain":
                state["final_answer"] = (
                    "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để trả lời câu hỏi này."
                )
                state["termination_reason"] = state.get("termination_reason") or "abstained"
                return self._public_state(state)
            if decision["next_action"] == "compose":
                break

            remaining = max_tools - int(state["tool_call_count"])
            pending_calls = list(state.get("pending_tool_calls") or [])
            results = await self.executor.execute(pending_calls, remaining_budget=remaining)
            state["tool_results"] = results
            state["tool_call_history"] = [
                *list(state.get("tool_call_history") or []),
                *results,
            ]
            state["tool_call_count"] = int(state["tool_call_count"]) + len(results)
            state["research_round"] = int(state["research_round"]) + 1
            state["pending_tool_calls"] = []
            state["trace"] = append_trace(
                state["trace"], event="tools_executed", details={"count": len(results)}
            )
            ledger_update = build_evidence_ledger(
                results,
                list(state.get("evidence_ledger") or []),
                list(state.get("research_questions") or []),
                query=str(state.get("original_query") or ""),
            )
            state.update(ledger_update)
            coverage_values = list((state.get("subgoal_coverage") or {}).values())
            state["evidence_snapshots"] = [
                *list(state.get("evidence_snapshots") or []),
                {
                    "round": state["research_round"],
                    "evidence_count": len(state.get("evidence_ledger") or []),
                    "coverage": round(sum(coverage_values) / len(coverage_values), 4)
                    if coverage_values
                    else 0.0,
                },
            ]
            state["trace"] = append_trace(
                state["trace"],
                event="evidence_built",
                details={
                    "count": len(state["evidence_ledger"]),
                    "grade": state.get("evidence_grade"),
                    "covered": state.get("covered_questions"),
                    "gaps": state.get("information_gaps"),
                },
            )

        state["draft_answer"] = await self.composer(
            str(state.get("original_query", "")), list(state.get("evidence_ledger") or [])
        )
        state["answer_sections"] = _build_answer_sections(str(state["draft_answer"] or ""))
        state["llm_compose_calls"] = int(state.get("llm_compose_calls") or 0) + 1
        state["trace"] = append_trace(state["trace"], event="answer_composed")

        while True:
            claims, verification = evaluate_claims(
                _extract_claims(str(state.get("draft_answer") or ""), str(state.get("original_query") or "")),
                list(state.get("evidence_ledger") or []),
                mode=verify_mode,  # type: ignore[arg-type]
                query=str(state.get("original_query") or ""),
            )
            if verify_mode == "full":
                claims = await apply_selective_nli(claims, list(state.get("evidence_ledger") or []))
                # Recompute critical/support aggregates after NLI upgrades
                verification["unsupported_critical_count"] = sum(
                    1
                    for c in claims
                    if c.get("importance") == "critical" and c.get("status") != "supported"
                )
                supported_weight = sum(
                    (2 if c.get("importance") == "critical" else 1)
                    * (
                        1
                        if c["status"] == "supported"
                        else 0.5
                        if c["status"] == "partially_supported"
                        else 0
                    )
                    for c in claims
                )
                total_weight = sum(2 if c.get("importance") == "critical" else 1 for c in claims) or 1
                verification["weighted_claim_support"] = supported_weight / total_weight
            verification["provenance_validity"] = await verify_provenance(
                list(state.get("evidence_ledger") or []), self.source_reader
            )
            state["claims"] = claims
            state["unsupported_claims"] = [claim for claim in claims if claim["status"] != "supported"]
            if state.get("repair_history") and "unsupported_after" not in state["repair_history"][-1]:
                state["repair_history"][-1]["unsupported_after"] = int(
                    verification.get("unsupported_critical_count") or 0
                )
            state["verification_result"] = verification
            state["trace"] = append_trace(state["trace"], event="claims_verified", details=verification)

            if should_publish(verification):
                final_answer = str(state.get("draft_answer") or "")
                state["final_answer"] = final_answer
                state["termination_reason"] = (
                    "post_repair_quality_gate_passed"
                    if state["repair_attempts"]
                    else "quality_gate_passed"
                )
                return self._public_state(state)

            if int(state["repair_attempts"]) >= max_repair or not state["unsupported_claims"]:
                # Soft fallback: never hard-fail the UI when we still have draft/evidence.
                from app.agents.synthesizer import build_readable_extractive

                draft = str(state.get("draft_answer") or "").strip()
                ledger = list(state.get("evidence_ledger") or [])
                critical_unverified = int(verification.get("unsupported_critical_count") or 0) > 0
                if critical_unverified:
                    final_answer = "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để xác nhận câu trả lời này."
                    reason = "critical_claim_unverified"
                elif draft:
                    final_answer = draft
                    reason = "adaptive_soft_publish_after_gate"
                elif ledger:
                    sources = [
                        {
                            "content": item.get("content") or "",
                            "citation_key": item.get("citation_key") or f"S{i}",
                        }
                        for i, item in enumerate(ledger, start=1)
                    ]
                    final_answer = build_readable_extractive(
                        query=str(state.get("active_query") or state.get("original_query") or ""),
                        intent="adaptive",
                        sources=sources,
                        verification_message=(
                            "Câu trả lời chưa đạt đủ tiêu chí citation; "
                            "mình chuyển sang tóm tắt trích từ nguồn đã retrieve."
                        ),
                    )
                    reason = "adaptive_extractive_after_gate"
                else:
                    final_answer = (
                        "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để trả lời câu hỏi này."
                    )
                    reason = "adaptive_abstain_after_gate"
                state["final_answer"] = final_answer
                state["termination_reason"] = reason
                state["final_quality_gate"] = {
                    "pass": bool(draft or ledger),
                    "termination_reason": reason,
                    "soft": True,
                }
                return self._public_state(state)

            repair_plan = create_repair_plan(
                state["unsupported_claims"], list(state.get("evidence_ledger") or [])
            )
            state["repair_plan"] = repair_plan
            state["repair_history"] = [
                *list(state.get("repair_history") or []),
                {
                    "attempt": int(state["repair_attempts"]) + 1,
                    "action": repair_plan["action"],
                    "unsupported_before": int(verification.get("unsupported_critical_count") or 0),
                },
            ]
            if repair_plan["action"] == "rewrite_with_existing_evidence":
                state["draft_answer"] = apply_local_repair(
                    str(state.get("draft_answer") or ""),
                    list(state["unsupported_claims"]),
                    list(state.get("evidence_ledger") or []),
                )
                state["answer_sections"] = _build_answer_sections(str(state["draft_answer"] or ""))
            elif repair_plan["action"] == "retrieve_more":
                # No extra retrieve in repair phase (budget) — go extractive next loop
                pass
            state["repair_attempts"] = int(state["repair_attempts"]) + 1
            state["llm_repair_calls"] = int(state.get("llm_repair_calls") or 0)
            state["trace"] = append_trace(
                state["trace"],
                event="targeted_repair",
                details={"action": repair_plan["action"], "attempt": state["repair_attempts"]},
            )

    async def astream(self, initial_state: dict[str, Any], config: dict[str, Any] | None = None):
        # Stage events for UX (no draft-before-verify streaming)
        yield {"route": {"status": "started"}}
        result = await self.ainvoke(initial_state, config=config)
        yield {"final": result}


def build_agent_graph(
    *,
    executor: ToolExecutor | None = None,
    composer: Composer | None = None,
    source_reader: SourceReader | None = None,
    checkpointer: Any | None = None,
):
    from app.agents.v2.web_tool import web_search_tool

    tool_executor = executor or ToolExecutor(
        {
            "hybrid_search": _default_hybrid_search,
            "web_search": web_search_tool,
        }
    )
    answer_composer = composer or _default_composer

    async def research_node(state: V2AgentState) -> dict[str, Any]:
        update = plan_research(state)
        return {
            **update,
            "trace": append_trace(
                state.get("trace", []),
                event="research_decision",
                details={"next_action": update.get("next_action")},
            ),
        }

    async def tool_node(state: V2AgentState) -> dict[str, Any]:
        budget = get_mode_budget(str(state.get("execution_mode") or "adaptive"))
        remaining = int(budget.get("max_tool_calls") or 3) - int(state.get("tool_call_count", 0))
        calls = list(state.get("pending_tool_calls") or [])
        results = await tool_executor.execute(calls, remaining_budget=remaining)
        return {
            "tool_results": results,
            "tool_call_count": int(state.get("tool_call_count", 0)) + len(results),
            "research_round": int(state.get("research_round", 0)) + 1,
            "pending_tool_calls": [],
            "trace": append_trace(
                state.get("trace", []), event="tools_executed", details={"count": len(results)}
            ),
        }

    async def evidence_node(state: V2AgentState) -> dict[str, Any]:
        update = build_evidence_ledger(
            list(state.get("tool_results") or []),
            list(state.get("evidence_ledger") or []),
            list(state.get("research_questions") or []),
            query=str(state.get("original_query") or ""),
        )
        update["trace"] = append_trace(
            state.get("trace", []),
            event="evidence_built",
            details={
                "count": len(update["evidence_ledger"]),
                "grade": update.get("evidence_grade"),
            },
        )
        return update

    async def compose_node(state: V2AgentState) -> dict[str, Any]:
        answer = await answer_composer(
            str(state.get("original_query", "")), list(state.get("evidence_ledger") or [])
        )
        return {
            "draft_answer": answer,
            "answer_sections": _build_answer_sections(answer),
            "llm_compose_calls": int(state.get("llm_compose_calls") or 0) + 1,
            "trace": append_trace(state.get("trace", []), event="answer_composed"),
        }

    async def verify_node(state: V2AgentState) -> dict[str, Any]:
        budget = get_mode_budget(str(state.get("execution_mode") or "adaptive"))
        mode = str(budget.get("verify") or "full")
        if mode not in {"light", "full"}:
            mode = "full"
        claims, result = evaluate_claims(
            _extract_claims(
                str(state.get("draft_answer") or ""),
                str(state.get("original_query") or ""),
            ),
            list(state.get("evidence_ledger") or []),
            mode=mode,  # type: ignore[arg-type]
            query=str(state.get("original_query") or ""),
        )
        result["provenance_validity"] = await verify_provenance(
            list(state.get("evidence_ledger") or []), source_reader
        )
        unsupported = [claim for claim in claims if claim["status"] != "supported"]
        return {
            "claims": claims,
            "unsupported_claims": unsupported,
            "verification_result": result,
            "trace": append_trace(state.get("trace", []), event="claims_verified", details=result),
        }

    async def repair_node(state: V2AgentState) -> dict[str, Any]:
        unsupported = list(state.get("unsupported_claims") or [])
        plan = create_repair_plan(unsupported, list(state.get("evidence_ledger") or []))
        answer = str(state.get("draft_answer") or "")
        if plan["action"] == "rewrite_with_existing_evidence":
            answer = apply_local_repair(
                answer, unsupported, list(state.get("evidence_ledger") or [])
            )
        return {
            "repair_plan": plan,
            "draft_answer": answer,
            "answer_sections": _build_answer_sections(answer),
            "repair_attempts": int(state.get("repair_attempts", 0)) + 1,
            "trace": append_trace(
                state.get("trace", []),
                event="targeted_repair",
                details={"action": plan["action"]},
            ),
        }

    async def final_node(state: V2AgentState) -> dict[str, Any]:
        passed = should_publish(dict(state.get("verification_result") or {}))
        repaired = int(state.get("repair_attempts", 0)) > 0
        draft = str(state.get("draft_answer") or "").strip()
        if passed and draft:
            return {
                "final_answer": draft,
                "termination_reason": (
                    "post_repair_quality_gate_passed"
                    if repaired
                    else "quality_gate_passed"
                ),
                "final_quality_gate": {
                    "pass": True,
                    "termination_reason": "quality_gate_passed",
                },
            }

        # Soft fallback instead of LLMOutputRejectedError banner
        from app.agents.synthesizer import build_readable_extractive

        ledger = list(state.get("evidence_ledger") or [])
        critical_unverified = int(
            (state.get("verification_result") or {}).get("unsupported_critical_count") or 0
        ) > 0
        if critical_unverified:
            final_answer = "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để xác nhận câu trả lời này."
            reason = "critical_claim_unverified"
        elif draft:
            final_answer = draft
            reason = (
                "post_repair_soft_publish"
                if repaired
                else "adaptive_soft_publish"
            )
        elif ledger:
            sources = [
                {
                    "content": item.get("content") or "",
                    "citation_key": item.get("citation_key") or f"S{i}",
                }
                for i, item in enumerate(ledger, start=1)
            ]
            final_answer = build_readable_extractive(
                query=str(state.get("active_query") or state.get("original_query") or ""),
                intent="adaptive",
                sources=sources,
                verification_message=(
                    "Chưa đạt đủ tiêu chí kiểm chứng citation; "
                    "dưới đây là tóm tắt trích từ nguồn đã retrieve."
                ),
            )
            reason = "adaptive_extractive_fallback"
        else:
            final_answer = (
                "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để trả lời câu hỏi này."
            )
            reason = "adaptive_abstain"
        return {
            "final_answer": final_answer,
            "termination_reason": reason,
            "final_quality_gate": {
                "pass": bool(draft or ledger),
                "termination_reason": reason,
                "soft": True,
            },
        }

    async def abstain_node(state: V2AgentState) -> dict[str, Any]:
        return {
            "final_answer": "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để trả lời câu hỏi này.",
            "termination_reason": state.get("termination_reason") or "abstained",
        }

    async def after_research(state: V2AgentState) -> str:
        return str(state.get("next_action") or "abstain")

    async def after_verify(state: V2AgentState) -> str:
        budget = get_mode_budget(str(state.get("execution_mode") or "adaptive"))
        max_repair = int(budget.get("max_repair_attempts") or 1)
        if should_publish(dict(state.get("verification_result") or {})):
            return "final"
        if int(state.get("repair_attempts", 0)) < max_repair and state.get("unsupported_claims"):
            return "repair"
        return "final"

    workflow = StateGraph(V2AgentState)
    workflow.add_node("research", research_node)
    workflow.add_node("tools", tool_node)
    workflow.add_node("evidence", evidence_node)
    workflow.add_node("compose", compose_node)
    workflow.add_node("verify", verify_node)
    workflow.add_node("repair", repair_node)
    workflow.add_node("final", final_node)
    workflow.add_node("abstain", abstain_node)
    workflow.set_entry_point("research")
    workflow.add_conditional_edges(
        "research",
        after_research,
        {"call_tools": "tools", "compose": "compose", "abstain": "abstain"},
    )
    workflow.add_edge("tools", "evidence")
    workflow.add_edge("evidence", "research")
    workflow.add_edge("compose", "verify")
    workflow.add_conditional_edges("verify", after_verify, {"repair": "repair", "final": "final"})
    workflow.add_edge("repair", "verify")
    workflow.add_edge("final", END)
    workflow.add_edge("abstain", END)
    compiled = workflow.compile(checkpointer=checkpointer)
    return AdaptiveGraphRunner(
        tool_executor,
        answer_composer,
        source_reader=source_reader,
        langgraph=compiled,
    )


agent_graph = build_agent_graph(source_reader=_default_source_reader)
