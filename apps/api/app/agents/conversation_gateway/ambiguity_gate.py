"""Semantic candidate resolution and risk-aware clarification decisions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Literal

import numpy as np


Action = Literal["proceed", "clarify", "answer_all", "web_required", "refuse"]
RequestedScope = Literal["single", "overview", "comparison", "unknown"]
Freshness = Literal["historical", "current", "future", "latest", "unknown"]
_OVERVIEW_TASKS = {"comparison", "synthesis", "timeline", "summarize"}
_FAMILY_MATCH_THRESHOLD = 0.35
_CANDIDATE_MARGIN_THRESHOLD = 0.08
_SCOPE_PROTOTYPES = (
    "Tổng quan nhiều sự kiện cùng tên và so sánh các sự kiện đó.",
    "Diễn biến chi tiết của một sự kiện lịch sử cụ thể.",
)


@dataclass(frozen=True)
class QueryUnderstanding:
    """Validated semantic frame used by the preflight router."""

    intent_family: str = "unknown"
    task_type: str = "other"
    requested_scope: RequestedScope = "unknown"
    freshness: Freshness = "unknown"
    referenced_entities: tuple[str, ...] = ()
    constraints: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Candidate:
    """One semantically resolved interpretation of a historical mention."""

    id: str
    label: str
    description: str
    score: float
    score_sources: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CandidateSet:
    """Competing interpretations resolved from the candidate catalog."""

    family_id: str
    family_label: str
    candidates: tuple[Candidate, ...]
    family_score: float


@dataclass(frozen=True)
class PreflightDecision:
    """Decision made before retrieval or answer synthesis."""

    action: Action
    reason: str
    question: str | None = None
    options: list[dict[str, Any]] | None = None
    enriched_query: str | None = None
    web_query: str | None = None
    trace: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class _Family:
    id: str
    label: str
    description: str
    candidates: tuple[Candidate, ...]


@lru_cache(maxsize=1)
def _load_families() -> tuple[_Family, ...]:
    catalog_path = Path(__file__).resolve().parents[5] / "data" / "historical_event_families.json"
    with catalog_path.open(encoding="utf-8") as catalog_file:
        payload = json.load(catalog_file)

    families: list[_Family] = []
    for family in payload.get("families", []):
        candidates = tuple(
            Candidate(
                id=str(candidate["id"]),
                label=str(candidate["label"]),
                description=str(candidate["description"]),
                score=0.0,
                metadata=dict(candidate.get("metadata") or {}),
            )
            for candidate in family.get("candidates", [])
        )
        if candidates:
            families.append(
                _Family(
                    id=str(family["id"]),
                    label=str(family["label"]),
                    description=str(family["description"]),
                    candidates=candidates,
                )
            )
    return tuple(families)


def decide_ambiguity(
    query: str,
    task_type: str,
    candidates: list[Candidate],
    *,
    family_label: str = "chủ đề này",
) -> PreflightDecision:
    """Choose clarification only when materially different candidates compete."""
    ranked = sorted(candidates, key=lambda candidate: candidate.score, reverse=True)
    if len(ranked) < 2:
        return PreflightDecision(action="proceed", reason="insufficient_candidates")

    margin = ranked[0].score - ranked[1].score
    if margin >= _CANDIDATE_MARGIN_THRESHOLD:
        return PreflightDecision(action="proceed", reason="dominant_candidate")

    if task_type in _OVERVIEW_TASKS:
        candidate_lines = "; ".join(candidate.label for candidate in ranked)
        return PreflightDecision(
            action="answer_all",
            reason="overview_request",
            enriched_query=(
                f"{query}\n\nPhạm vi bắt buộc: trả lời tổng quan các cách hiểu liên quan đến {family_label}, "
                f"bao gồm: {candidate_lines}. Không tự chọn một cách hiểu duy nhất."
            ),
        )

    options = [
        {
            "id": candidate.id,
            "label": candidate.label,
            "description": candidate.description,
            "recommended": index == 0,
        }
        for index, candidate in enumerate(ranked)
    ]
    options.append(
        {
            "id": "all",
            "label": f"Tổng quan tất cả các trường hợp của {family_label}",
            "description": "So sánh các cách hiểu theo thời gian, nhân vật và đối thủ.",
            "recommended": False,
        }
    )
    return PreflightDecision(
        action="clarify",
        reason="close_competing_candidates",
        question=f"Bạn muốn tìm hiểu trường hợp nào của {family_label}?",
        options=options,
    )


def _explicit_constraint_boost(query: str, candidate: Candidate) -> float:
    """Reward candidate-specific names and years without making them triggers."""
    from app.services.retrieval.historical_utils import normalize_vietnamese_text

    query_terms = set(re.findall(r"[a-z0-9]+", normalize_vietnamese_text(query)))
    candidate_terms = set(re.findall(r"[a-z0-9]+", normalize_vietnamese_text(candidate.label)))
    generic_terms = {"tran", "nam", "nha", "quan", "chong", "mong", "nguyen"}
    specific_overlap = (query_terms & candidate_terms) - generic_terms
    return min(0.30, 0.12 * len(specific_overlap))


def _get_ready_embedder() -> Any | None:
    from app.services.retrieval.embedder import Embedder, _GLOBAL_MODELS

    embedder = Embedder()
    if embedder.backend != "hashing" and (embedder.model_name, embedder.device) not in _GLOBAL_MODELS:
        return None
    return embedder


async def resolve_semantic_candidates(
    query: str,
    *,
    embedder: Any | None = None,
) -> CandidateSet | None:
    """Resolve a query to candidates using multilingual embedding similarity."""
    families = _load_families()
    if not families or not query.strip():
        return None

    if embedder is None:
        embedder = _get_ready_embedder()
        if embedder is None:
            return None
    family_vectors = await embedder.embed_async(
        [f"{family.label}. {family.description}" for family in families]
    )
    query_vector = (await embedder.embed_async([query]))[0]
    family_scores = np.asarray(family_vectors) @ np.asarray(query_vector)
    family_index = int(np.argmax(family_scores))
    if float(family_scores[family_index]) < _FAMILY_MATCH_THRESHOLD:
        return None

    family = families[family_index]
    candidate_vectors = await embedder.embed_async(
        [f"{candidate.label}. {candidate.description}" for candidate in family.candidates]
    )
    candidate_scores = np.asarray(candidate_vectors) @ np.asarray(query_vector)
    candidates: list[Candidate] = []
    for candidate, score in zip(family.candidates, candidate_scores, strict=True):
        constraint_boost = _explicit_constraint_boost(query, candidate)
        score_sources = ("embedding", "explicit_constraint") if constraint_boost else ("embedding",)
        candidates.append(
            Candidate(
                id=candidate.id,
                label=candidate.label,
                description=candidate.description,
                score=float(score) + constraint_boost,
                score_sources=score_sources,
                metadata=candidate.metadata,
            )
        )
    candidates.sort(key=lambda candidate: candidate.score, reverse=True)
    return CandidateSet(
        family_id=family.id,
        family_label=family.label,
        candidates=tuple(candidates),
        family_score=float(family_scores[family_index]),
    )


async def _infer_request_scope(query: str, embedder: Any) -> str | None:
    """Infer overview versus single-target intent from semantic prototypes."""
    vectors = await embedder.embed_async([query, *_SCOPE_PROTOTYPES])
    query_vector = np.asarray(vectors[0])
    overview_score = float(query_vector @ np.asarray(vectors[1]))
    single_score = float(query_vector @ np.asarray(vectors[2]))
    if single_score - overview_score >= 0.04:
        return "single"
    if overview_score - single_score >= 0.04:
        return "overview"
    return None


async def assess_query_ambiguity(
    query: str,
    task_type: str,
    *,
    embedder: Any | None = None,
) -> PreflightDecision:
    """Return a semantic gate decision, or proceed when no catalog family matches."""
    active_embedder = embedder or _get_ready_embedder()
    resolved = await resolve_semantic_candidates(query, embedder=active_embedder)
    if resolved is None:
        return PreflightDecision(action="proceed", reason="no_semantic_family_match")

    family_label = resolved.family_label
    candidates = list(resolved.candidates)
    effective_task_type = task_type
    if active_embedder is not None:
        scope = await _infer_request_scope(query, active_embedder)
        if scope == "single":
            effective_task_type = "factoid"
        elif scope == "overview":
            effective_task_type = "synthesis"
    decision = decide_ambiguity(query, effective_task_type, candidates, family_label=family_label)
    candidate_margin = candidates[0].score - candidates[1].score if len(candidates) > 1 else None
    return PreflightDecision(
        action=decision.action,
        reason=decision.reason,
        question=decision.question,
        options=decision.options,
        enriched_query=decision.enriched_query,
        web_query=decision.web_query,
        trace={
            **decision.trace,
            "family_id": resolved.family_id,
            "family_score": resolved.family_score,
            "candidate_margin": candidate_margin,
            "candidate_ids": [candidate.id for candidate in candidates],
        },
    )
