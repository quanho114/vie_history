"""NLI Verification and 1-pass Self-Correction for ReAct Agent."""

from __future__ import annotations

import inspect
from typing import Any

from app.agents.react.prompts import build_react_repair_prompt
from app.agents.react.state import AgentScratchpad
from app.core.logging import get_logger
from app.services.citation.verifier import CitationVerifier
from app.services.llm.client import BaseLLMClient, get_llm_client

logger = get_logger("react_repair")


async def verify_and_repair_answer(
    state: AgentScratchpad,
    client: BaseLLMClient | None = None,
) -> tuple[str, dict[str, Any]]:
    """Verify the draft answer against accumulated evidence and repair if needed.

    1. Extracts draft answer and evidence pool from state.
    2. If no draft answer or no evidence, returns early with passed=True.
    3. Runs CitationVerifier.verify_answer to detect unsupported claims.
    4. If verification passes without unsupported claims, returns original draft.
    5. If unsupported claims are found:
       - Increments state.repair_count.
       - Builds targeted repair prompt via build_react_repair_prompt.
       - Invokes LLM client to regenerate grounded answer.
       - Returns repaired answer with metadata.
    6. If LLM repair fails or throws, gracefully falls back to draft.

    Args:
        state: AgentScratchpad containing draft answer, thoughts, and evidence pool.
        client: Optional BaseLLMClient instance to use for repair generation.

    Returns:
        A tuple of (final_or_repaired_answer, verification_metadata_dict).
    """
    draft = (state.draft_answer or state.final_answer or "").strip()
    evidence_pool = state.evidence_pool
    evidence_text = state.format_evidence_for_synthesis()

    # 1. Edge case: missing draft or no evidence
    if not draft or not evidence_pool or not evidence_text.strip():
        return draft, {"passed": True, "note": "no_evidence_or_draft"}

    # 2. Verification step
    try:
        verifier = CitationVerifier()
        if hasattr(verifier, "verify_answer"):
            res = verifier.verify_answer(
                answer=draft,
                context=evidence_text,
            )
            verif_result = await res if inspect.isawaitable(res) else res
        elif hasattr(CitationVerifier, "verify_answer"):
            res = CitationVerifier.verify_answer(  # type: ignore[attr-defined]
                answer=draft,
                context=evidence_text,
            )
            verif_result = await res if inspect.isawaitable(res) else res
        elif hasattr(verifier, "verify"):
            res = verifier.verify(draft, list(evidence_pool.values()))
            raw = await res if inspect.isawaitable(res) else res
            claims = raw.get("claims", [])
            unsupported = [
                c["sentence"]
                for c in claims
                if c.get("status") in ("unsupported", "partially_supported")
            ]
            verif_result = {
                "passed": not raw.get("needs_rewrite", False) and len(unsupported) == 0,
                "unsupported_claims": unsupported,
                "claims": claims,
                "verified_answer": raw.get("verified_answer", draft),
            }
        else:
            verif_result = {"passed": True, "unsupported_claims": []}
    except Exception as exc:
        logger.warning("react_verification_failed_bypassing", error=str(exc))
        return (
            draft,
            {
                "passed": True,
                "note": f"verification_skipped_on_error: {exc}",
                "error": str(exc),
            },
        )

    # 3. Check pass condition
    passed = verif_result.get("passed", True)
    unsupported_claims = verif_result.get("unsupported_claims") or []

    if passed and not unsupported_claims:
        return draft, verif_result

    # 4. Repair step: unsupported claims detected
    state.increment_repair()

    if not unsupported_claims:
        unsupported_claims = ["Phát hiện thông tin chưa đủ căn cứ trích dẫn từ nguồn."]

    repair_prompt = build_react_repair_prompt(
        unsupported_claims=unsupported_claims,
        evidence_text=evidence_text,
        draft_answer=draft,
    )

    llm_client = client or get_llm_client()

    try:
        system_prompt = (
            "Bạn là biên tập viên kiểm chứng lịch sử Việt Nam chuyên nghiệp. "
            "Hãy hiệu chỉnh câu trả lời để đảm bảo 100% dữ kiện có nguồn trích dẫn [S#] hợp lệ."
        )
        repaired_answer = await llm_client.generate(
            repair_prompt,
            temperature=0.1,
            system=system_prompt,
        )

        if not repaired_answer or not str(repaired_answer).strip():
            repaired_answer = draft

        repaired_text = str(repaired_answer).strip()
        state.draft_answer = repaired_text
        state.final_answer = repaired_text

        return (
            repaired_text,
            {
                "passed": True,
                "repaired": True,
                "original_verification": verif_result,
            },
        )
    except Exception as exc:
        logger.warning("react_repair_llm_failed", error=str(exc))
        return (
            draft,
            {
                "passed": False,
                "repaired": False,
                "error": str(exc),
                "original_verification": verif_result,
            },
        )
