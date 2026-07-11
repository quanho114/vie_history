"""LangGraph V2 topology with bounded research and post-repair verification."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from langgraph.graph import END, StateGraph

from app.agents.common.trace import append_trace
from app.agents.v2.budgets import MAX_REPAIR_ATTEMPTS, MAX_TOTAL_TOOL_CALLS
from app.agents.v2.evaluator import SourceReader, evaluate_claims, should_publish, verify_provenance
from app.agents.v2.evidence_builder import build_evidence_ledger
from app.agents.v2.repair import create_repair_plan
from app.agents.v2.research_agent import plan_research
from app.agents.v2.state import V2AgentState
from app.agents.v2.tool_executor import ToolExecutor

Composer = Callable[[str, list[dict[str, Any]]], Awaitable[str]]


async def _default_hybrid_search(arguments: dict[str, Any]) -> list[dict[str, Any]]:
    from app.services.retrieval.query_service import QueryService

    return await QueryService().hybrid_search(
        query=str(arguments.get("query", "")),
        top_k=5,
        filters=arguments.get("filters"),
    )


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


def _extract_claims(answer: str) -> list[dict[str, Any]]:
    claims = []
    for line in (part.strip() for part in answer.splitlines()):
        if not line or line.startswith("#"):
            continue
        citations = re.findall(r"\[(S\d+)\]", line)
        text = re.sub(r"\s*\[S\d+\]", "", line).strip()
        text = re.sub(r"^(?:[-*]|\d+[.)])\s*", "", text).rstrip(".")
        if not text:
            continue
        claims.append(
            {
                "claim_id": f"claim-{len(claims) + 1}",
                "text": text,
                "claim_type": "factual",
                "importance": "critical" if any(char.isdigit() for char in text) else "supporting",
                "citation_keys": citations,
            }
        )
    return claims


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
        state["answer"] = state.get("final_answer") or state.get("draft_answer") or ""
        state["retrieved_chunks"] = list(state.get("evidence_ledger") or [])
        state["citations"] = [
            {
                "document_id": item.get("document_id", ""),
                "chunk_id": item.get("chunk_id", ""),
                "source_url": item.get("source_url", ""),
                "excerpt": str(item.get("content", ""))[:120],
                "score": item.get("rerank_score") or item.get("retrieval_score") or 0,
                "citation_key": item.get("citation_key", ""),
            }
            for item in state.get("evidence_ledger") or []
        ]
        state["agent_trace"] = list(state.get("trace") or [])
        state["final_quality_gate"] = {
            "pass": should_publish(dict(state.get("verification_result") or {})),
            "termination_reason": state.get("termination_reason"),
        }
        return state

    async def ainvoke(self, initial_state: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
        state = dict(initial_state)
        state.setdefault("original_query", str(state.get("query") or ""))
        state.setdefault("active_query", str(state.get("original_query") or ""))
        state.setdefault("research_questions", [str(state.get("active_query") or state.get("original_query") or "")])
        state.setdefault("covered_questions", [])
        state.setdefault("information_gaps", list(state["research_questions"]))
        state.setdefault("evidence_conflicts", [])
        state.setdefault("repair_attempts", 0)
        state.setdefault("research_round", 0)
        state.setdefault("tool_call_count", 0)
        state.setdefault("trace", [])

        while True:
            decision = plan_research(state)
            state.update(decision)
            state["trace"] = append_trace(state["trace"], event="research_decision", details={"next_action": decision["next_action"]})
            if decision["next_action"] == "abstain":
                state["final_answer"] = "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để trả lời câu hỏi này."
                state["termination_reason"] = state.get("termination_reason") or "abstained"
                return self._public_state(state)
            if decision["next_action"] == "compose":
                break
            remaining = MAX_TOTAL_TOOL_CALLS - int(state["tool_call_count"])
            results = await self.executor.execute(list(state.get("pending_tool_calls") or []), remaining_budget=remaining)
            state["tool_results"] = results
            state["tool_call_count"] += len(results)
            state["research_round"] += 1
            state["pending_tool_calls"] = []
            state["trace"] = append_trace(state["trace"], event="tools_executed", details={"count": len(results)})
            state.update(build_evidence_ledger(results, list(state.get("evidence_ledger") or []), list(state["research_questions"])))
            state["trace"] = append_trace(state["trace"], event="evidence_built", details={"count": len(state["evidence_ledger"])})

        state["draft_answer"] = await self.composer(str(state.get("original_query", "")), list(state.get("evidence_ledger") or []))
        state["trace"] = append_trace(state["trace"], event="answer_composed")

        while True:
            claims, verification = evaluate_claims(_extract_claims(str(state.get("draft_answer") or "")), list(state.get("evidence_ledger") or []))
            verification["provenance_validity"] = await verify_provenance(
                list(state.get("evidence_ledger") or []), self.source_reader
            )
            state["claims"] = claims
            state["unsupported_claims"] = [claim for claim in claims if claim["status"] != "supported"]
            state["verification_result"] = verification
            state["trace"] = append_trace(state["trace"], event="claims_verified", details=verification)
            if should_publish(verification):
                state["final_answer"] = state["draft_answer"]
                state["termination_reason"] = "post_repair_quality_gate_passed" if state["repair_attempts"] else "quality_gate_passed"
                return self._public_state(state)
            if state["repair_attempts"] >= MAX_REPAIR_ATTEMPTS or not state["unsupported_claims"]:
                evidence = list(state.get("evidence_ledger") or [])
                fallback = "\n".join(f"- {item['content']} [{item['citation_key']}]" for item in evidence[:3])
                state["final_answer"] = fallback or "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để trả lời câu hỏi này."
                state["termination_reason"] = "extractive_fallback" if fallback else "abstained"
                return self._public_state(state)
            repair_plan = create_repair_plan(state["unsupported_claims"], list(state.get("evidence_ledger") or []))
            state["repair_plan"] = repair_plan
            if repair_plan["action"] == "rewrite_with_existing_evidence":
                bad_text = {str(claim.get("text", "")) for claim in state["unsupported_claims"]}
                state["draft_answer"] = "\n".join(
                    line for line in str(state["draft_answer"]).splitlines()
                    if not any(text and text in line for text in bad_text)
                )
            state["repair_attempts"] += 1
            state["trace"] = append_trace(state["trace"], event="targeted_repair", details={"action": repair_plan["action"]})

    async def astream(self, initial_state: dict[str, Any], config: dict[str, Any] | None = None):
        result = await self.ainvoke(initial_state, config=config)
        yield {"final": result}


def build_agent_graph(
    *,
    executor: ToolExecutor | None = None,
    composer: Composer | None = None,
    source_reader: SourceReader | None = None,
    checkpointer: Any | None = None,
):
    tool_executor = executor or ToolExecutor({"hybrid_search": _default_hybrid_search})
    answer_composer = composer or _default_composer

    async def research_node(state: V2AgentState) -> dict[str, Any]:
        update = plan_research(state)
        return {**update, "trace": append_trace(state.get("trace", []), event="research_decision", details={"next_action": update.get("next_action")})}

    async def tool_node(state: V2AgentState) -> dict[str, Any]:
        remaining = MAX_TOTAL_TOOL_CALLS - int(state.get("tool_call_count", 0))
        calls = list(state.get("pending_tool_calls") or [])
        results = await tool_executor.execute(calls, remaining_budget=remaining)
        return {
            "tool_results": results,
            "tool_call_count": int(state.get("tool_call_count", 0)) + len(results),
            "research_round": int(state.get("research_round", 0)) + 1,
            "pending_tool_calls": [],
            "trace": append_trace(state.get("trace", []), event="tools_executed", details={"count": len(results)}),
        }

    async def evidence_node(state: V2AgentState) -> dict[str, Any]:
        update = build_evidence_ledger(
            list(state.get("tool_results") or []),
            list(state.get("evidence_ledger") or []),
            list(state.get("research_questions") or []),
        )
        update["trace"] = append_trace(state.get("trace", []), event="evidence_built", details={"count": len(update["evidence_ledger"])})
        return update

    async def compose_node(state: V2AgentState) -> dict[str, Any]:
        answer = await answer_composer(str(state.get("original_query", "")), list(state.get("evidence_ledger") or []))
        return {"draft_answer": answer, "trace": append_trace(state.get("trace", []), event="answer_composed")}

    async def verify_node(state: V2AgentState) -> dict[str, Any]:
        claims, result = evaluate_claims(_extract_claims(str(state.get("draft_answer") or "")), list(state.get("evidence_ledger") or []))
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
            bad_text = {str(claim.get("text", "")) for claim in unsupported}
            answer = "\n".join(line for line in answer.splitlines() if not any(text and text in line for text in bad_text))
        return {
            "repair_plan": plan,
            "draft_answer": answer,
            "repair_attempts": int(state.get("repair_attempts", 0)) + 1,
            "trace": append_trace(state.get("trace", []), event="targeted_repair", details={"action": plan["action"]}),
        }

    async def final_node(state: V2AgentState) -> dict[str, Any]:
        passed = should_publish(dict(state.get("verification_result") or {}))
        repaired = int(state.get("repair_attempts", 0)) > 0
        if passed:
            return {
                "final_answer": state.get("draft_answer"),
                "termination_reason": "post_repair_quality_gate_passed" if repaired else "quality_gate_passed",
            }
        evidence = list(state.get("evidence_ledger") or [])
        fallback = "\n".join(f"- {item['content']} [{item['citation_key']}]" for item in evidence[:3])
        return {
            "final_answer": fallback or "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để trả lời câu hỏi này.",
            "termination_reason": "extractive_fallback" if fallback else "abstained",
        }

    async def abstain_node(state: V2AgentState) -> dict[str, Any]:
        return {
            "final_answer": "Mình chưa tìm thấy đủ dữ liệu đáng tin cậy để trả lời câu hỏi này.",
            "termination_reason": state.get("termination_reason") or "abstained",
        }

    async def after_research(state: V2AgentState) -> str:
        return str(state.get("next_action") or "abstain")

    async def after_verify(state: V2AgentState) -> str:
        if should_publish(dict(state.get("verification_result") or {})):
            return "final"
        if int(state.get("repair_attempts", 0)) < MAX_REPAIR_ATTEMPTS and state.get("unsupported_claims"):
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
    workflow.add_conditional_edges("research", after_research, {"call_tools": "tools", "compose": "compose", "abstain": "abstain"})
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
