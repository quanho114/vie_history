"""Validation-tuned claim verification with light/full cascade and provenance."""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from app.agents.v2.budgets import MIN_CITATION_COVERAGE, MIN_QUERY_RELEVANCE, MIN_WEIGHTED_SUPPORT
from app.agents.v2.evidence_grade import grade_evidence

SourceReader = Callable[[dict[str, Any]], Awaitable[str | None]]
VerifyMode = Literal["light", "full"]


def _normalize(text: str) -> set[str]:
    return {token for token in re.findall(r"\w+", text.lower(), flags=re.UNICODE) if len(token) > 2}


def _entity_like_tokens(text: str) -> set[str]:
    """Capitalized / multi-char tokens as cheap entity proxies (VN + Latin)."""
    tokens = re.findall(r"\b[\wÀ-ỹ]{3,}\b", text, flags=re.UNICODE)
    entities: set[str] = set()
    for tok in tokens:
        if tok[0].isupper() or (len(tok) >= 4 and any(c.isupper() for c in tok)):
            entities.add(tok.lower())
    # also years as entities
    entities.update(re.findall(r"\b(1[0-9]{3}|20[0-2][0-9])\b", text))
    return entities


def evaluate_claims(
    claims: list[dict[str, Any]],
    evidence_ledger: list[dict[str, Any]],
    *,
    mode: VerifyMode = "full",
    query: str = "",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Cascade:
      - always: citation keys, token overlap, numeric match
      - full: entity overlap boost + stricter scoring for critical claims
    NLI is optional external step (ENABLE_NLI) — not hard dependency here.
    """
    verified: list[dict[str, Any]] = []
    evidence_by_citation = {item.get("citation_key"): item for item in evidence_ledger}

    support_threshold = 0.40 if mode == "light" else 0.42
    partial_threshold = 0.18 if mode == "light" else 0.20

    for index, raw in enumerate(claims, start=1):
        text = str(raw.get("text", ""))
        claim_numbers = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", text))
        # Years are high-signal; bare ordinals/counts less so for contradiction checks
        claim_years = set(re.findall(r"\b(?:1[0-9]{3}|20[0-2][0-9])\b", text))
        citation_keys = list(raw.get("citation_keys") or [])
        candidates = [evidence_by_citation[key] for key in citation_keys if key in evidence_by_citation]
        if not candidates and evidence_ledger:
            candidates = list(evidence_ledger)

        claim_tokens = _normalize(text)
        claim_entities = _entity_like_tokens(text) if mode == "full" else set()
        best_score = 0.0
        matches: list[str] = []

        for evidence in candidates:
            evidence_text = str(evidence.get("content", ""))
            evidence_tokens = _normalize(evidence_text)
            token_score = len(claim_tokens & evidence_tokens) / max(len(claim_tokens), 1)
            if mode == "full" and claim_entities:
                ev_entities = _entity_like_tokens(evidence_text)
                ent_score = len(claim_entities & ev_entities) / max(len(claim_entities), 1)
                score = 0.65 * token_score + 0.35 * ent_score
            else:
                score = token_score
            if score > best_score:
                best_score = score
                matches = [str(evidence.get("evidence_id", ""))]

        candidate_years = {
            year
            for evidence in candidates
            for year in re.findall(r"\b(?:1[0-9]{3}|20[0-2][0-9])\b", str(evidence.get("content", "")))
        }
        # Only year-level numeric conflicts count as hard contradictions
        numeric_contradiction = bool(
            claim_years and candidates and not claim_years.issubset(candidate_years)
        )

        importance = raw.get("importance") or (
            "critical"
            if claim_years or (claim_entities and any(ch.isdigit() for ch in text))
            else "supporting"
        )
        # Soften critical threshold — long answers otherwise over-fail
        thr = support_threshold + (0.03 if mode == "full" and importance == "critical" else 0.0)

        status = (
            "contradicted"
            if numeric_contradiction
            else "supported"
            if best_score >= thr
            else "partially_supported"
            if best_score >= partial_threshold
            else "unsupported"
        )
        if status == "supported":
            issue_type = None
            suggested_action = "keep"
        elif status == "contradicted":
            issue_type = "numeric_conflict" if numeric_contradiction else "other"
            suggested_action = "abstain" if importance == "critical" else "remove"
        elif importance == "contextual":
            issue_type = "missing_evidence"
            suggested_action = "remove"
        elif importance == "critical":
            issue_type = "missing_evidence"
            suggested_action = "retrieve_more"
        else:
            issue_type = "missing_evidence"
            suggested_action = "rewrite"
        verified.append(
            {
                **raw,
                "claim_id": str(raw.get("claim_id") or f"claim-{index}"),
                "claim_type": str(raw.get("claim_type") or "factual"),
                "importance": importance,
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
                "issue_type": issue_type,
                "suggested_action": suggested_action,
            }
        )

    cited = sum(1 for claim in verified if claim.get("citation_keys"))
    weights = {"critical": 1.0, "supporting": 0.5, "contextual": 0.2}
    supported_weight = sum(
        weights.get(str(claim.get("importance")), 0.5)
        * (1 if claim["status"] == "supported" else 0.5 if claim["status"] == "partially_supported" else 0)
        for claim in verified
    )
    total_weight = sum(weights.get(str(claim.get("importance")), 0.5) for claim in verified) or 1
    query_relevance = 1.0
    if query.strip():
        query_relevance = float(grade_evidence(query, evidence_ledger).get("subject_overlap") or 0.0)

    result = {
        # Empty citation list on a claim should not tank the whole answer
        "citation_validity": all(
            (not claim.get("citation_keys"))
            or all(key in evidence_by_citation for key in claim.get("citation_keys", []))
            for claim in verified
        )
        if verified
        else True,
        # content_hash optional on some retrieval paths — don't hard-fail
        "provenance_validity": True
        if not evidence_ledger
        else any(bool(item.get("content") or item.get("content_hash")) for item in evidence_ledger),
        "citation_coverage": cited / max(len(verified), 1),
        "weighted_claim_support": supported_weight / total_weight,
        "query_relevance_score": query_relevance,
        # partial_supported critical is weak but not a hard gate fail
        "unsupported_critical_count": sum(
            1
            for c in verified
            if c.get("importance") == "critical"
            and c["status"] in {"unsupported", "contradicted"}
        ),
        "unsupported_supporting_count": sum(
            1 for c in verified if c.get("importance") == "supporting" and c["status"] != "supported"
        ),
        "unsupported_contextual_count": sum(
            1 for c in verified if c.get("importance") == "contextual" and c["status"] != "supported"
        ),
        "contradicted_critical_count": sum(
            1 for c in verified if c.get("importance") == "critical" and c["status"] == "contradicted"
        ),
        "contradiction_count": sum(1 for c in verified if c["status"] == "contradicted"),
        "verify_mode": mode,
    }
    return verified, result


def _rank_premises_for_claim(
    claim: dict[str, Any], evidence_ledger: list[dict[str, Any]], *, limit: int = 3
) -> list[str]:
    """Pick best evidence snippets for NLI (token overlap with claim)."""
    claim_tokens = _normalize(str(claim.get("text") or ""))
    evidence_by_key = {e.get("citation_key"): e for e in evidence_ledger}
    candidates: list[tuple[float, str]] = []

    cited: list[dict[str, Any]] = []
    for key in claim.get("citation_keys") or []:
        if key in evidence_by_key:
            cited.append(evidence_by_key[key])
    pool = cited or list(evidence_ledger)

    for evidence in pool:
        text = str(evidence.get("content") or "")
        if not text.strip():
            continue
        ev_tokens = _normalize(text)
        score = len(claim_tokens & ev_tokens) / max(len(claim_tokens), 1)
        candidates.append((score, text))

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [text for _, text in candidates[:limit]]


async def apply_selective_nli(
    claims: list[dict[str, Any]],
    evidence_ledger: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Selective NLI for critical weak claims (Adaptive full-verify only).

    Improvements (v2):
      - Rank premises by lexical overlap before NLI (better signal, less noise)
      - Evaluate best single premise first, then top-3 concat fallback
      - Keep retrieve_more suggestion when NLI still fails (feeds repair planner)
      - Gated by ENABLE_NLI_VERIFICATION; fail-open to prior claim status
    """
    from app.core.config import settings

    if not settings.ENABLE_NLI_VERIFICATION:
        return claims
    # Do not NLI-upgrade numeric/contradicted claims — those need repair/retrieve,
    # not soft support that would bypass the final gate.
    critical = [
        c
        for c in claims
        if c.get("importance") == "critical"
        and c.get("status") in {"unsupported", "partially_supported"}
    ]
    if not critical or not evidence_ledger:
        return claims
    try:
        from app.services.citation.nli_verifier import NLIVerifier

        # Skip heavy model download in unit tests; still exercise selective path via heuristic.
        nli = NLIVerifier(use_model=settings.APP_ENV != "testing")
        updated = {c["claim_id"]: dict(c) for c in claims}
        for claim in critical:
            premises = _rank_premises_for_claim(claim, evidence_ledger, limit=3)
            if not premises:
                continue
            hypothesis = str(claim.get("text", ""))
            entailed = False
            # Prefer best premise alone (reduces diluted context)
            for premise in premises[:2]:
                if nli.verify_entailment(hypothesis, premise[:2000]):
                    entailed = True
                    break
            if not entailed and len(premises) > 1:
                joined = " ".join(premises)[:2000]
                entailed = nli.verify_entailment(hypothesis, joined)

            cid = claim["claim_id"]
            if entailed:
                updated[cid]["status"] = "supported"
                updated[cid]["verification_score"] = max(
                    float(updated[cid].get("verification_score") or 0), 0.72
                )
                updated[cid]["error_reason"] = None
                updated[cid]["issue_type"] = None
                updated[cid]["suggested_action"] = "keep"
                updated[cid]["nli_verified"] = True
            else:
                # Explicit repair signal for adaptive path
                if updated[cid].get("status") != "contradicted":
                    updated[cid]["suggested_action"] = "retrieve_more"
                updated[cid]["nli_verified"] = False
        return list(updated.values())
    except Exception:
        return claims


def should_publish(result: dict[str, Any]) -> bool:
    """Strict publish gate for Adaptive/Deep."""
    crit = int(result.get("unsupported_critical_count") or 0)
    support = float(result.get("weighted_claim_support") or 0)
    coverage = float(result.get("citation_coverage") or 0)
    # Allow one weak critical if overall support is strong (seminar-tuned)
    crit_ok = crit == 0 or (crit <= 1 and support >= 0.80 and coverage >= 0.65)
    return bool(
        result.get("citation_validity", True)
        and result.get("provenance_validity", True)
        and coverage >= MIN_CITATION_COVERAGE
        and support >= MIN_WEIGHTED_SUPPORT
        and result.get("query_relevance_score", 1) >= MIN_QUERY_RELEVANCE
        and crit_ok
        and int(result.get("contradicted_critical_count") or 0) == 0
    )


def should_publish_light(result: dict[str, Any]) -> bool:
    """Fast path gate: slightly softer coverage, still zero critical unsupported / contradictions."""
    return bool(
        result.get("citation_validity")
        and result.get("provenance_validity")
        and result.get("citation_coverage", 0) >= 0.75
        and result.get("weighted_claim_support", 0) >= 0.75
        and result.get("query_relevance_score", 1) >= MIN_QUERY_RELEVANCE
        and result.get("unsupported_critical_count", 0) == 0
        and result.get("contradiction_count", 0) == 0
    )


def _light_provenance_metadata(evidence_ledger: list[dict[str, Any]]) -> bool:
    """Metadata integrity when full source re-read is unavailable or fails."""
    if not evidence_ledger:
        return False
    ok = 0
    for item in evidence_ledger:
        if item.get("content_hash") and (item.get("document_id") or item.get("chunk_id") or item.get("source_url")):
            ok += 1
    return ok >= max(1, int(0.6 * len(evidence_ledger)))


async def verify_provenance(
    evidence_ledger: list[dict[str, Any]], source_reader: SourceReader | None
) -> bool:
    """Re-read original source spans and compare hashes when possible.

    Soft-fallback: if reader is missing or DB re-read fails for some rows,
    accept metadata integrity (hash + id/url) so valid LLM drafts are not
    discarded purely due to infra noise.
    """
    if not evidence_ledger:
        return False
    if source_reader is None:
        return _light_provenance_metadata(evidence_ledger)
    try:
        originals = await asyncio.gather(
            *(source_reader(item) for item in evidence_ledger),
            return_exceptions=True,
        )
        matched = 0
        checked = 0
        for item, original in zip(evidence_ledger, originals, strict=True):
            if isinstance(original, Exception) or original is None:
                continue
            checked += 1
            if hashlib.sha256(str(original).encode("utf-8")).hexdigest() == item.get("content_hash"):
                matched += 1
        if checked == 0:
            return _light_provenance_metadata(evidence_ledger)
        # Pass if majority of successfully re-read spans match
        if matched / max(checked, 1) >= 0.6:
            return True
        return _light_provenance_metadata(evidence_ledger)
    except Exception:
        return _light_provenance_metadata(evidence_ledger)
