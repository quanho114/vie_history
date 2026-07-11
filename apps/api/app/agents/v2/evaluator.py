"""Validation-tuned deterministic claim verification and final gate."""

from __future__ import annotations

import re
import hashlib
import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from app.agents.v2.budgets import MIN_CITATION_COVERAGE, MIN_WEIGHTED_SUPPORT

SourceReader = Callable[[dict[str, Any]], Awaitable[str | None]]


def _normalize(text: str) -> set[str]:
    return {token for token in re.findall(r"\w+", text.lower(), flags=re.UNICODE) if len(token) > 2}


def evaluate_claims(
    claims: list[dict[str, Any]], evidence_ledger: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    verified: list[dict[str, Any]] = []
    evidence_by_citation = {item.get("citation_key"): item for item in evidence_ledger}

    for index, raw in enumerate(claims, start=1):
        text = str(raw.get("text", ""))
        claim_numbers = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", text))
        citation_keys = list(raw.get("citation_keys") or [])
        candidates = [evidence_by_citation[key] for key in citation_keys if key in evidence_by_citation]
        if not candidates and evidence_ledger:
            candidates = list(evidence_ledger)
        claim_tokens = _normalize(text)
        best_score = 0.0
        matches: list[str] = []
        for evidence in candidates:
            evidence_text = str(evidence.get("content", ""))
            evidence_tokens = _normalize(evidence_text)
            score = len(claim_tokens & evidence_tokens) / max(len(claim_tokens), 1)
            if score > best_score:
                best_score = score
                matches = [str(evidence.get("evidence_id", ""))]
        candidate_numbers = {
            number
            for evidence in candidates
            for number in re.findall(r"\b\d+(?:[.,]\d+)?\b", str(evidence.get("content", "")))
        }
        numeric_contradiction = bool(claim_numbers and candidates and not claim_numbers.issubset(candidate_numbers))
        status = (
            "contradicted"
            if numeric_contradiction
            else "supported"
            if best_score >= 0.5
            else "partially_supported"
            if best_score >= 0.25
            else "unsupported"
        )
        verified.append(
            {
                **raw,
                "claim_id": str(raw.get("claim_id") or f"claim-{index}"),
                "claim_type": str(raw.get("claim_type") or "factual"),
                "importance": raw.get("importance") or "supporting",
                "citation_keys": citation_keys,
                "status": status,
                "verification_score": round(best_score, 4),
                "matched_evidence_ids": matches,
                "error_reason": (
                    None
                    if status == "supported"
                    else "numeric_mismatch"
                    if status == "contradicted"
                    else "insufficient_evidence_overlap"
                ),
            }
        )

    cited = sum(1 for claim in verified if claim.get("citation_keys"))
    supported_weight = sum(
        (2 if claim.get("importance") == "critical" else 1)
        * (1 if claim["status"] == "supported" else 0.5 if claim["status"] == "partially_supported" else 0)
        for claim in verified
    )
    total_weight = sum(2 if claim.get("importance") == "critical" else 1 for claim in verified)
    result = {
        "citation_validity": all(key in evidence_by_citation for claim in verified for key in claim.get("citation_keys", [])),
        "provenance_validity": all(bool(item.get("content_hash")) for item in evidence_ledger),
        "citation_coverage": cited / max(len(verified), 1),
        "weighted_claim_support": supported_weight / max(total_weight, 1),
        "unsupported_critical_count": sum(1 for c in verified if c.get("importance") == "critical" and c["status"] != "supported"),
        "contradiction_count": sum(1 for c in verified if c["status"] == "contradicted"),
    }
    return verified, result


def should_publish(result: dict[str, Any]) -> bool:
    return bool(
        result.get("citation_validity")
        and result.get("provenance_validity")
        and result.get("citation_coverage", 0) >= MIN_CITATION_COVERAGE
        and result.get("weighted_claim_support", 0) >= MIN_WEIGHTED_SUPPORT
        and result.get("unsupported_critical_count", 0) == 0
        and result.get("contradiction_count", 0) == 0
    )


async def verify_provenance(
    evidence_ledger: list[dict[str, Any]], source_reader: SourceReader | None
) -> bool:
    """Re-read original source spans and compare hashes independently."""
    if not evidence_ledger or source_reader is None:
        return False
    originals = await asyncio.gather(*(source_reader(item) for item in evidence_ledger))
    for item, original in zip(evidence_ledger, originals, strict=True):
        if original is None:
            return False
        if hashlib.sha256(original.encode("utf-8")).hexdigest() != item.get("content_hash"):
            return False
    return True
