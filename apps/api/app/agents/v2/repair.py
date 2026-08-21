"""Targeted repair planning and local draft rewrite helpers."""

from __future__ import annotations

import re
from typing import Any

# Bound repair retrieve: at most this many hybrid queries per repair attempt.
_MAX_REPAIR_SEARCH_QUERIES = 2
_MAX_QUERY_CHARS = 240


def _claim_query(claim: dict[str, Any]) -> str:
    text = str(claim.get("text") or "").strip()
    if len(text) > _MAX_QUERY_CHARS:
        text = text[:_MAX_QUERY_CHARS].rsplit(" ", 1)[0]
    return text


def _years(text: str) -> list[str]:
    return re.findall(r"\b(?:1[0-9]{3}|20[0-2][0-9])\b", text or "")


def _distinct_append(bucket: list[str], query: str) -> None:
    q = (query or "").strip()
    if not q:
        return
    if len(q) > _MAX_QUERY_CHARS:
        q = q[:_MAX_QUERY_CHARS].rsplit(" ", 1)[0]
    key = q.casefold()
    if any(existing.casefold() == key for existing in bucket):
        return
    bucket.append(q)


def build_repair_search_queries(
    claims: list[dict[str, Any]],
    *,
    original_query: str = "",
    max_queries: int = _MAX_REPAIR_SEARCH_QUERIES,
) -> list[str]:
    """Build high-recall repair searches from critical claims + original user query.

    Order:
      1. Claim text (targets the unsupported assertion)
      2. Original user query (anchors retrieval to the real question)
      3. Claim with years stripped of obvious noise markers
    """
    queries: list[str] = []
    for claim in claims:
        _distinct_append(queries, _claim_query(claim))
        if len(queries) >= max_queries:
            return queries[:max_queries]

    _distinct_append(queries, original_query)
    if len(queries) >= max_queries:
        return queries[:max_queries]

    # Lightweight reformulation: years + first proper-noun-ish tokens from first claim
    if claims:
        text = str(claims[0].get("text") or "")
        yrs = _years(text) or _years(original_query)
        tokens = re.findall(r"\b[\wÀ-ỹ]{3,}\b", text, flags=re.UNICODE)
        heads = [t for t in tokens if t[0].isupper() or len(t) >= 5][:4]
        if heads or yrs:
            reform = " ".join(heads + yrs).strip()
            _distinct_append(queries, reform)

    return queries[:max_queries]


def _needs_retrieve(claim: dict[str, Any]) -> bool:
    """Claims that should trigger retrieve_more (critical weak claims only).

    Non-critical unsupported stay on local rewrite so we do not spend tool
    budget on decorative claims.
    """
    importance = str(claim.get("importance") or "supporting")
    status = str(claim.get("status") or "")
    action = str(claim.get("suggested_action") or "")
    score = claim.get("verification_score")
    try:
        score_f = float(score) if score is not None else None
    except (TypeError, ValueError):
        score_f = None

    if importance != "critical":
        # Explicit retrieve_more on non-critical is rare; ignore by default.
        return False

    if status in {"unsupported", "partially_supported", "contradicted"}:
        return True
    if action == "retrieve_more":
        return True
    if status == "partially_supported" and score_f is not None and score_f < 0.45:
        return True
    return False


def create_repair_plan(
    unsupported_claims: list[dict[str, Any]],
    evidence_ledger: list[dict[str, Any]],
    *,
    original_query: str = "",
) -> dict[str, Any]:
    """Plan a single repair step.

    Priority:
      1. critical / weak unsupported → retrieve_more (hybrid from claim + user query)
      2. empty ledger → retrieve_more
      3. otherwise local rewrite of non-critical weak claims
    """
    claim_ids = [str(claim.get("claim_id", "")) for claim in unsupported_claims]
    affected = list(
        dict.fromkeys(
            str(claim.get("section_id") or claim.get("section") or "answer")
            for claim in unsupported_claims
        )
    )

    if not unsupported_claims:
        return {
            "claim_ids": [],
            "action": "abstain",
            "search_queries": [],
            "affected_sections": [],
            "should_retrieve": False,
        }

    critical = [c for c in unsupported_claims if c.get("importance") == "critical"]
    retrieve_pool = [c for c in unsupported_claims if _needs_retrieve(c)]
    if not retrieve_pool and critical:
        retrieve_pool = critical

    if retrieve_pool or not evidence_ledger:
        pool = retrieve_pool if retrieve_pool else unsupported_claims
        queries = build_repair_search_queries(
            pool,
            original_query=original_query,
            max_queries=_MAX_REPAIR_SEARCH_QUERIES,
        )
        if not queries and unsupported_claims:
            q = _claim_query(unsupported_claims[0])
            if q:
                queries = [q]
        return {
            "claim_ids": claim_ids,
            "action": "retrieve_more",
            "search_queries": queries,
            "affected_sections": affected,
            "should_retrieve": True,
            "repair_policy": "retrieve_more_v2",
        }

    # Non-critical only: strip/rewrite locally; do not spend tool budget.
    return {
        "claim_ids": claim_ids,
        "action": "rewrite_with_existing_evidence",
        "search_queries": [],
        "affected_sections": affected,
        "should_retrieve": False,
        "repair_policy": "local_rewrite_v2",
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
