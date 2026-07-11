"""Targeted repair planning helpers."""

from __future__ import annotations

from typing import Any


def create_repair_plan(
    unsupported_claims: list[dict[str, Any]], evidence_ledger: list[dict[str, Any]]
) -> dict[str, Any]:
    claim_ids = [str(claim.get("claim_id", "")) for claim in unsupported_claims]
    if not unsupported_claims:
        return {"claim_ids": [], "action": "abstain", "search_queries": [], "affected_sections": []}
    if not evidence_ledger:
        return {
            "claim_ids": claim_ids,
            "action": "retrieve_more",
            "search_queries": [str(claim.get("text", "")) for claim in unsupported_claims],
            "affected_sections": [],
        }
    return {
        "claim_ids": claim_ids,
        "action": "rewrite_with_existing_evidence",
        "search_queries": [],
        "affected_sections": [str(claim.get("section", "answer")) for claim in unsupported_claims],
    }
