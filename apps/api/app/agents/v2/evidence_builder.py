"""Deterministic evidence ledger construction, provenance hashing, subgoal coverage."""

from __future__ import annotations

import hashlib
from typing import Any

from app.agents.v2.budgets import MAX_EVIDENCE_ITEMS, MAX_EVIDENCE_TOKENS, SUBGOAL_COVERAGE_THRESHOLD
from app.agents.v2.evidence_grade import (
    grade_evidence,
    partition_evidence_items,
    soft_recover_evidence_items,
)
from app.agents.v2.subgoals import compute_subgoal_coverage


def _content_tokens(content: str) -> int:
    return len(content.split())


def _identity(item: dict[str, Any]) -> tuple[str, str]:
    return str(item.get("document_id") or ""), str(item.get("chunk_id") or "")


def _next_citation_key(used_keys: set[str]) -> str:
    index = 1
    while f"S{index}" in used_keys:
        index += 1
    return f"S{index}"


def build_evidence_ledger(
    tool_results: list[dict[str, Any]],
    existing_ledger: list[dict[str, Any]],
    research_questions: list[str],
    *,
    query: str | None = None,
) -> dict[str, Any]:
    ledger = list(existing_ledger)
    rejected_items: list[dict[str, Any]] = []
    if query:
        ledger, rejected_items = partition_evidence_items(query, ledger)
    seen = {(*_identity(item), str(item.get("content_hash") or "")) for item in ledger}
    used_citation_keys = {
        str(item.get("citation_key")) for item in ledger if item.get("citation_key")
    }
    total_tokens = sum(_content_tokens(str(item.get("content", ""))) for item in ledger)

    for result in tool_results:
        if result.get("status") != "success":
            continue
        for raw in result.get("data") or []:
            content = str(raw.get("content") or raw.get("text") or "").strip()
            if not content:
                continue
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            document_id, chunk_id = _identity(raw)
            key = (document_id, chunk_id, content_hash)
            if key in seen:
                continue
            token_count = _content_tokens(content)
            if len(ledger) >= MAX_EVIDENCE_ITEMS:
                break
            if total_tokens + token_count > MAX_EVIDENCE_TOKENS:
                continue
            requested_citation_key = str(raw.get("citation_key") or "")
            citation_key = requested_citation_key
            if not citation_key or citation_key in used_citation_keys:
                citation_key = _next_citation_key(used_citation_keys)
            evidence_hash = hashlib.sha256(
                f"{document_id}\0{chunk_id}\0{content}".encode("utf-8")
            ).hexdigest()
            candidate = {
                "evidence_id": f"ev-{evidence_hash[:12]}",
                "citation_key": citation_key,
                "document_id": document_id,
                "chunk_id": chunk_id,
                "revision_id": raw.get("revision_id"),
                "source_version": raw.get("source_version"),
                "ingested_at": raw.get("ingested_at"),
                "content_hash": content_hash,
                "content": content,
                "source_url": raw.get("source_url"),
                "section_path": list(raw.get("section_path") or []),
                "span_start": raw.get("span_start"),
                "span_end": raw.get("span_end"),
                "retrieval_score": raw.get("score") or raw.get("retrieval_score"),
                "rerank_score": raw.get("rerank_score") or raw.get("cross_encoder_score"),
                "source_type": str(raw.get("source_type") or result.get("tool_name") or "internal"),
                "document_title": raw.get("document_title"),
            }
            if query:
                relevant, rejected = partition_evidence_items(query, [candidate])
                if not relevant:
                    from app.agents.common.subject_gate import query_requires_entity_evidence
                    req_ent = query_requires_entity_evidence(query)
                    if req_ent:
                        rejected_items.extend(rejected)
                        continue
                    # Soft admit single strong/year match instead of dropping all hits
                    soft = soft_recover_evidence_items(query, [candidate], limit=1)
                    if not soft:
                        rejected_items.extend(rejected)
                        continue
            ledger.append(candidate)
            seen.add(key)
            used_citation_keys.add(citation_key)
            total_tokens += token_count

    questions = list(research_questions) if research_questions else ([query] if query else [])
    coverage = compute_subgoal_coverage(
        questions, ledger, threshold=SUBGOAL_COVERAGE_THRESHOLD
    )
    grade_query = query or (questions[0] if questions else "")
    scoped = any(str(i.get("source_type") or "") == "sql_document_fallback" for i in ledger)
    # Single-document ledgers (attachment) should not be wiped by subject anchors.
    if not scoped and ledger:
        doc_ids = {str(i.get("document_id") or "") for i in ledger if i.get("document_id")}
        scoped = len(doc_ids) == 1 and all(
            str(i.get("document_id") or "") in doc_ids for i in ledger
        )
    grade_info = grade_evidence(grade_query, ledger, scoped_to_document=scoped)
    if grade_info.get("relevant_items") is not None and not scoped:
        # Keep ledger as built; adaptive uses grade detail for policy.
        pass

    return {
        "evidence_ledger": ledger,
        "evidence_conflicts": [],
        "covered_questions": coverage["covered_questions"],
        "information_gaps": coverage["information_gaps"],
        "evidence_sufficient": coverage["evidence_sufficient"]
        and grade_info["evidence_grade"] == "Correct",
        "subgoal_coverage": coverage["subgoal_coverage"],
        "evidence_grade": grade_info["evidence_grade"],
        "evidence_grade_detail": grade_info,
        "rejected_items": rejected_items,
    }
