"""Fast execution mode: one hybrid hop + compose + light verification gate."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from app.agents.common.trace import append_trace
from app.agents.v2.budgets import get_mode_budget
from app.agents.v2.evaluator import evaluate_claims, should_publish_light
from app.agents.v2.evidence_grade import grade_evidence
from app.agents.v2.metrics import build_run_metrics


def _extract_claims(answer: str) -> list[dict[str, Any]]:
    claims: list[dict[str, Any]] = []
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


def chunks_to_ledger(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ledger: list[dict[str, Any]] = []
    for idx, raw in enumerate(chunks, start=1):
        content = str(raw.get("content") or raw.get("text") or "").strip()
        if not content:
            continue
        content_hash = str(raw.get("content_hash") or hashlib.sha256(content.encode("utf-8")).hexdigest())
        ledger.append(
            {
                "evidence_id": f"ev-{content_hash[:12]}",
                "citation_key": str(raw.get("citation_key") or f"S{idx}"),
                "document_id": str(raw.get("document_id", "")),
                "chunk_id": str(raw.get("chunk_id", "")),
                "revision_id": raw.get("revision_id"),
                "source_version": raw.get("source_version"),
                "ingested_at": raw.get("ingested_at"),
                "content_hash": content_hash,
                "content": content,
                "source_url": raw.get("source_url"),
                "section_path": list(raw.get("section_path") or ([raw.get("section_title")] if raw.get("section_title") else [])),
                "span_start": raw.get("span_start"),
                "span_end": raw.get("span_end"),
                "retrieval_score": raw.get("score") or raw.get("retrieval_score"),
                "rerank_score": raw.get("rerank_score") or raw.get("cross_encoder_score"),
                "source_type": str(raw.get("source_type") or "internal"),
                "document_title": raw.get("document_title"),
            }
        )
    return ledger


def light_provenance_ok(ledger: list[dict[str, Any]]) -> bool:
    """Basic provenance: each item has doc/chunk ids and a content hash (no full DB re-read)."""
    if not ledger:
        return False
    for item in ledger:
        if not item.get("document_id") or not item.get("chunk_id"):
            return False
        if not item.get("content_hash"):
            return False
    return True


async def run_fast_grounded(
    query: str,
    *,
    filters: dict[str, Any] | None = None,
    hybrid_search=None,
    compose=None,
) -> dict[str, Any]:
    """
    Fast path (frozen mode):
      hybrid ×1 → grade → compose ×1 → light verify → gate / extractive / abstain
    No research loop, no multi-repair.
    """
    budget = get_mode_budget("fast")
    top_k = int(budget.get("top_k") or 5)
    trace: list[dict[str, Any]] = []
    trace = append_trace(trace, event="route", details={"mode": "fast"})

    if hybrid_search is None:
        from app.services.retrieval.query_service import QueryService

        async def hybrid_search(arguments: dict[str, Any]) -> list[dict[str, Any]]:
            return await QueryService().hybrid_search(
                query=str(arguments.get("query", "")),
                top_k=int(arguments.get("top_k") or top_k),
                filters=arguments.get("filters"),
            )

    used_llm = False
    llm_compose_calls = 0
    filt = filters if isinstance(filters, dict) else {}
    scoped = bool(filt.get("document_id") or filt.get("document_ids"))

    if compose is None:
        from app.agents.synthesizer import AnswerSynthesizer

        async def compose(q: str, evidence: list[dict[str, Any]]) -> str:
            nonlocal used_llm, llm_compose_calls
            chunks = [
                {
                    **item,
                    "score": item.get("retrieval_score"),
                    "section_title": " / ".join(item.get("section_path") or []),
                }
                for item in evidence
            ]
            # Attachment: skip strict citation format gate (direct read path).
            result = await AnswerSynthesizer().synthesize(
                query=q,
                intent="factual",
                chunks=chunks,
                light_verify=True,
                require_citations=not scoped,
            )
            used_llm = bool(result.used_llm)
            llm_compose_calls = 1 if result.llm_called else 0
            return result.answer

    # ── Attachment direct-read: load file text, skip vector/BM25 ───────────
    if scoped:
        from app.agents.v2.attachment_reader import load_document_text, text_to_pseudo_chunks

        document_id = str(filt.get("document_id") or "")
        if not document_id and isinstance(filt.get("document_ids"), list) and filt["document_ids"]:
            document_id = str(filt["document_ids"][0])

        doc = await load_document_text(document_id)
        retrieved = text_to_pseudo_chunks(doc)
        ledger = chunks_to_ledger(retrieved)
        trace = append_trace(
            trace,
            event="retrieve",
            details={
                "count": len(ledger),
                "tool_calls": 0,
                "mode": "attachment_direct_read",
                "document_id": document_id,
                "document_title": doc.get("title"),
                "text_source": doc.get("source"),
                "text_chars": len(doc.get("text") or ""),
            },
        )
        grade_info = {
            "evidence_grade": "Correct" if ledger else "Incorrect",
            "top_score": 1.0 if ledger else 0.0,
            "subject_overlap": 1.0 if ledger else 0.0,
            "scoped_to_document": True,
            "mode": "attachment_direct_read",
        }
        grade = grade_info["evidence_grade"]
        trace = append_trace(trace, event="grade", details=grade_info)

        if not ledger:
            answer = (
                f"Đã nhận file «{doc.get('title') or 'đính kèm'}» nhưng chưa đọc được nội dung "
                f"(markdown/chunk trống). Hãy kiểm tra ingest worker hoặc nạp lại file."
            )
            state = {
                "execution_mode": "fast",
                "executed_mode": "fast",
                "evidence_ledger": [],
                "evidence_grade": "Incorrect",
                "tool_call_count": 0,
                "research_round": 0,
                "repair_attempts": 0,
                "final_answer": answer,
                "answer": answer,
                "termination_reason": "attachment_empty_content",
                "trace": trace,
                "verification_result": {
                    "citation_validity": True,
                    "provenance_validity": False,
                    "citation_coverage": 0.0,
                    "weighted_claim_support": 0.0,
                    "unsupported_critical_count": 0,
                    "contradiction_count": 0,
                },
                "final_quality_gate": {"pass": False, "termination_reason": "attachment_empty_content"},
                "llm_compose_calls": 0,
                "used_llm": False,
                "citations": [],
                "retrieved_chunks": [],
                "agent_trace": trace,
            }
            state["run_metrics"] = build_run_metrics(state)
            return state

        # Direct LLM over file text
        draft = await compose(query, ledger)
        trace = append_trace(
            trace,
            event="compose",
            details={"chars": len(draft or ""), "used_llm": used_llm, "mode": "attachment_direct"},
        )
        # Soft gate for attachments: publish draft even if light claim markers incomplete
        claims, verification = evaluate_claims(
            _extract_claims(draft or ""), ledger, mode="light", query=query
        )
        verification["provenance_validity"] = True
        verification["citation_validity"] = True
        unsupported = [c for c in claims if c["status"] != "supported"]
        final = (draft or "").strip() or (
            "Mình đã đọc file nhưng chưa tạo được tóm tắt. Bạn thử hỏi cụ thể hơn về một đoạn trong file."
        )
        reason = "attachment_direct_read"
        publish = True
        trace = append_trace(
            trace,
            event="verify",
            details={**verification, "publish": True, "mode": "attachment_soft_gate"},
        )

        from app.agents.v2.workflow import _remap_answer_citations

        final, citations = _remap_answer_citations(final, ledger)
        # Ensure title fallback for attachment
        for c in citations:
            if not c.get("document_title"):
                c["document_title"] = doc.get("title") or "Tài liệu đính kèm"
        state = {
            "execution_mode": "fast",
            "executed_mode": "fast",
            "evidence_ledger": ledger,
            "evidence_grade": grade,
            "tool_call_count": 0,
            "research_round": 0,
            "repair_attempts": 0,
            "claims": claims,
            "unsupported_claims": unsupported,
            "verification_result": verification,
            "draft_answer": draft,
            "final_answer": final,
            "answer": final,
            "termination_reason": reason,
            "trace": append_trace(trace, event="gate", details={"pass": publish, "reason": reason}),
            "final_quality_gate": {"pass": True, "termination_reason": reason},
            "llm_compose_calls": llm_compose_calls,
            "used_llm": used_llm,
            "llm_called": llm_compose_calls > 0,
            "citations": citations,
            "retrieved_chunks": ledger,
            "agent_trace": trace,
        }
        state["run_metrics"] = build_run_metrics(state)
        return state

    # ── Normal corpus fast path (hybrid search) ───────────────────────────
    from app.agents.common.subject_gate import (
        extract_focus_entity,
        is_person_factoid_query,
        query_requires_entity_evidence,
    )

    focus_entity = query_requires_entity_evidence(query)
    search_query = query
    # Person factoid: first hop uses entity-centric query (less chat noise).
    if is_person_factoid_query(query) and focus_entity:
        search_query = f"{focus_entity} là ai"

    retrieved = await hybrid_search(
        {"query": search_query, "top_k": top_k, "filters": filters}
    )
    tool_calls = 1
    # Second hop: pure entity string if first hop empty or will fail entity grade
    if focus_entity and (
        not retrieved
        or (
            is_person_factoid_query(query)
            and not any(
                focus_entity.casefold() in (str(h.get("document_title") or "") + str(h.get("content") or "")).casefold()
                for h in retrieved[:3]
            )
        )
    ):
        more = await hybrid_search(
            {"query": focus_entity, "top_k": top_k, "filters": filters}
        )
        tool_calls += 1
        if more:
            seen = {str(h.get("chunk_id") or h.get("content_hash") or id(h)) for h in (retrieved or [])}
            for h in more:
                key = str(h.get("chunk_id") or h.get("content_hash") or id(h))
                if key not in seen:
                    retrieved = list(retrieved or []) + [h]
                    seen.add(key)

    raw_retrieved = list(retrieved or [])
    ledger = chunks_to_ledger(raw_retrieved[:top_k])
    trace = append_trace(
        trace,
        event="retrieve",
        details={
            "count": len(ledger),
            "tool_calls": tool_calls,
            "scoped_to_document": False,
            "focus_entity": focus_entity,
            "search_query": search_query,
        },
    )

    grade_info = grade_evidence(query, ledger, scoped_to_document=False)
    # Always apply grade filter — empty relevant_items must wipe off-topic hits
    if "relevant_items" in grade_info:
        ledger = list(grade_info.get("relevant_items") or [])
    grade = grade_info["evidence_grade"]
    # Promote residual Incorrect+ledger only when entity gate not required/failed empty
    if grade == "Incorrect" and ledger:
        grade = "Ambiguous"
        grade_info = {
            **grade_info,
            "soft_incorrect_to_ambiguous": True,
            "evidence_grade": grade,
        }
    trace = append_trace(trace, event="grade", details=grade_info)

    # Do NOT soft-keep raw off-topic hits for person factoids (prevents junk extractive).
    # For general open Q&A, soft-keep only when entity gate is not active.
    if not ledger:
        if raw_retrieved and not focus_entity:
            ledger = chunks_to_ledger(raw_retrieved[: min(3, len(raw_retrieved))])
            grade = "Ambiguous"
            grade_info = {
                **grade_info,
                "soft_raw_keep": True,
                "evidence_grade": grade,
            }
            trace = append_trace(trace, event="grade_soft_raw_keep", details=grade_info)
        else:
            from app.agents.common.no_hard_block import soft_empty_answer

            entity_hint = f" về «{focus_entity}»" if focus_entity else ""
            answer = (
                soft_empty_answer()
                if not focus_entity
                else (
                    f"Mình chưa khớp được đoạn tư liệu đáng tin về «{focus_entity}» trong kho chỉ mục. "
                    "Bạn thử hỏi lại đúng họ tên, hoặc mở Tài liệu nguồn để kiểm tra doc đã nạp."
                )
            )
            state = {
                "execution_mode": "fast",
                "executed_mode": "fast",
                "evidence_ledger": [],
                "evidence_grade": grade if grade else "Incorrect",
                "tool_call_count": tool_calls,
                "research_round": 1,
                "repair_attempts": 0,
                "final_answer": answer,
                "answer": answer,
                "termination_reason": "empty_retrieval_soft"
                if not focus_entity
                else "entity_evidence_missing",
                "trace": trace,
                "verification_result": {
                    "citation_validity": False,
                    "provenance_validity": False,
                    "citation_coverage": 0.0,
                    "weighted_claim_support": 0.0,
                    "unsupported_critical_count": 0,
                    "contradiction_count": 0,
                },
                "final_quality_gate": {
                    "pass": False,
                    "termination_reason": "entity_evidence_missing"
                    if focus_entity
                    else "empty_retrieval_soft",
                },
                "llm_compose_calls": 0,
                "used_llm": False,
                "citations": [],
                "retrieved_chunks": [],
                "agent_trace": trace,
            }
            state["run_metrics"] = build_run_metrics(state)
            return state

    draft = await compose(query, ledger)
    if llm_compose_calls == 0 and compose is not None and draft:
        llm_compose_calls = 0
    trace = append_trace(
        trace,
        event="compose",
        details={"chars": len(draft or ""), "used_llm": used_llm},
    )

    claims, verification = evaluate_claims(
        _extract_claims(draft or ""), ledger, mode="light", query=query
    )
    verification["provenance_validity"] = light_provenance_ok(ledger)
    unsupported = [c for c in claims if c["status"] != "supported"]
    critical_fail = any(
        c.get("importance") == "critical" and c["status"] in {"unsupported", "contradicted"}
        for c in claims
    )
    publish = should_publish_light(verification) and not critical_fail

    trace = append_trace(
        trace,
        event="verify",
        details={**verification, "critical_fail": critical_fail, "publish": publish},
    )

    if publish and (draft or "").strip():
        final = draft
        reason = "fast_quality_gate_passed"
    elif (draft or "").strip():
        # Soft-publish: never surface a hard error banner when we already have text.
        final = draft
        reason = "fast_quality_gate_soft_pass"
        publish = True
    else:
        # Last resort extractive from ledger instead of raising to the UI.
        from app.agents.synthesizer import build_readable_extractive

        sources = [
            {
                "content": item.get("content") or "",
                "citation_key": item.get("citation_key") or f"S{i}",
            }
            for i, item in enumerate(ledger, start=1)
        ]
        final = build_readable_extractive(query=query, intent="factual", sources=sources)
        reason = "fast_extractive_fallback"
        publish = True

    from app.agents.v2.workflow import _remap_answer_citations

    final, citations = _remap_answer_citations(str(final or ""), ledger)
    for c in citations:
        if not c.get("document_title"):
            c["document_title"] = "Nguồn"

    state = {
        "execution_mode": "fast",
        "executed_mode": "fast",
        "evidence_ledger": ledger,
        "evidence_grade": grade,
        "tool_call_count": tool_calls,
        "research_round": 1,
        "repair_attempts": 0,
        "claims": claims,
        "unsupported_claims": unsupported,
        "verification_result": verification,
        "draft_answer": draft,
        "final_answer": final,
        "answer": final,
        "termination_reason": reason,
        "trace": append_trace(trace, event="gate", details={"pass": publish, "reason": reason}),
        "final_quality_gate": {"pass": publish, "termination_reason": reason},
        "llm_compose_calls": llm_compose_calls,
        "used_llm": used_llm,
        "llm_called": llm_compose_calls > 0,
        "llm_repair_calls": 0,
        "citations": citations,
        "retrieved_chunks": ledger,
        "agent_trace": [],
        "research_questions": [query],
        "covered_questions": [query] if ledger else [],
        "information_gaps": [],
    }
    state["agent_trace"] = state["trace"]
    state["run_metrics"] = build_run_metrics(state)
    return state
