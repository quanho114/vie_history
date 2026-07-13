"""Targeted repair planning and local draft rewrite helpers."""

from __future__ import annotations

import re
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
    critical = [claim for claim in unsupported_claims if claim.get("importance") == "critical"]
    if critical and not evidence_ledger:
        action = "retrieve_more"
    elif critical:
        action = "rewrite_with_existing_evidence"
    else:
        action = "rewrite_with_existing_evidence"
    return {
        "claim_ids": claim_ids,
        "action": action,
        "search_queries": [],
        "affected_sections": list(
            dict.fromkeys(str(claim.get("section_id") or claim.get("section") or "answer") for claim in unsupported_claims)
        ),
    }


def apply_local_repair(
    draft_answer: str,
    unsupported_claims: list[dict[str, Any]],
    evidence_ledger: list[dict[str, Any]],
) -> str:
    """Remove only weak claims while preserving unrelated sections and citations.

    A claim may share a Markdown line with a supported claim. Removing that
    entire line loses valid evidence, so repair operates on the exact sentence
    text and drops a line only when nothing substantive remains. Critical
    claims are deliberately retained: the final gate must fail closed instead
    of silently deleting the direct answer.
    """
    removable = [
        str(claim.get("text") or "").strip().rstrip(".")
        for claim in unsupported_claims
        if claim.get("importance") != "critical"
        and str(claim.get("suggested_action") or "remove") in {"remove", "rewrite"}
        and str(claim.get("text") or "").strip()
    ]
    if not removable:
        return str(draft_answer or "").strip()

    repaired_lines: list[str] = []
    for original_line in str(draft_answer or "").splitlines():
        line = original_line
        for text in removable:
            # Claims extracted from Markdown omit citation keys; keep citations
            # attached to the remaining supported sentence on the same line.
            line = re.sub(
                rf"(?:\s*{re.escape(text)}\s*\.?)(?=\s|$)",
                "",
                line,
                flags=re.IGNORECASE,
            )
        line = re.sub(r"\s{2,}", " ", line).strip()
        line = re.sub(r"\s+([,.;:])", r"\1", line)
        if line and line not in {"-", "*"} and not re.fullmatch(r"\[S\d+\]\. ?", line):
            repaired_lines.append(line)

    return "\n".join(repaired_lines).strip()
