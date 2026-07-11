"""Deterministic evidence ledger construction and provenance hashing."""

from __future__ import annotations

import hashlib
from typing import Any

from app.agents.v2.budgets import MAX_EVIDENCE_ITEMS, MAX_EVIDENCE_TOKENS


def _content_tokens(content: str) -> int:
    return len(content.split())


def build_evidence_ledger(
    tool_results: list[dict[str, Any]],
    existing_ledger: list[dict[str, Any]],
    research_questions: list[str],
) -> dict[str, Any]:
    ledger = list(existing_ledger)
    seen = {(item.get("document_id"), item.get("chunk_id"), item.get("content_hash")) for item in ledger}
    total_tokens = sum(_content_tokens(str(item.get("content", ""))) for item in ledger)

    for result in tool_results:
        if result.get("status") != "success":
            continue
        for raw in result.get("data") or []:
            content = str(raw.get("content") or raw.get("text") or "").strip()
            if not content:
                continue
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            key = (str(raw.get("document_id", "")), str(raw.get("chunk_id", "")), content_hash)
            if key in seen:
                continue
            token_count = _content_tokens(content)
            if len(ledger) >= MAX_EVIDENCE_ITEMS or total_tokens + token_count > MAX_EVIDENCE_TOKENS:
                break
            index = len(ledger) + 1
            ledger.append(
                {
                    "evidence_id": f"ev-{content_hash[:12]}",
                    "citation_key": str(raw.get("citation_key") or f"S{index}"),
                    "document_id": str(raw.get("document_id", "")),
                    "chunk_id": str(raw.get("chunk_id", "")),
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
                    "rerank_score": raw.get("rerank_score"),
                    "source_type": str(raw.get("source_type") or result.get("tool_name") or "internal"),
                }
            )
            seen.add(key)
            total_tokens += token_count

    covered = list(research_questions) if ledger else []
    return {
        "evidence_ledger": ledger,
        "evidence_conflicts": [],
        "covered_questions": covered,
        "information_gaps": [q for q in research_questions if q not in covered],
        "evidence_sufficient": bool(ledger) and len(covered) == len(research_questions),
    }
