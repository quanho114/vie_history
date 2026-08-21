"""Rule-based research subgoal decomposition for Vietnamese history queries."""

from __future__ import annotations

import re
from typing import Any


_COMPARE_MARKERS = (
    "so sánh",
    "khác nhau",
    "giống nhau",
    "đối chiếu",
    "phân biệt",
    " versus ",
    " vs ",
    "vs.",
)
_CAUSAL_MARKERS = (
    "tại sao",
    "vì sao",
    "nguyên nhân",
    "hệ quả",
    "kết quả",
    "ý nghĩa",
    "tác động",
    "ảnh hưởng",
    "phân tích",
)
_TIMELINE_MARKERS = (
    "diễn biến",
    "niên biểu",
    "trình tự",
    "mốc thời gian",
    "quá trình",
    "tiến trình",
    "các sự kiện",
)


def _split_compare_subjects(query: str) -> list[str]:
    q = query.strip()
    for sep in (" và ", " vs ", " versus ", " với ", " & "):
        if sep in q.lower():
            # find case-insensitive
            idx = q.lower().find(sep)
            left = q[:idx].strip()
            right = q[idx + len(sep) :].strip()
            # strip leading compare phrase from left
            left = re.sub(
                r"^(so sánh|đối chiếu|phân biệt|khác nhau giữa|giống nhau giữa)\s+",
                "",
                left,
                flags=re.IGNORECASE,
            ).strip(" ?")
            right = right.strip(" ?")
            if left and right:
                return [left, right]
    return []


def decompose_subgoals(query: str) -> list[str]:
    """Return ordered research subgoals. Always at least the original query."""
    q = (query or "").strip()
    if not q:
        return []

    lower = q.lower()

    # Comparison
    if any(m in lower for m in _COMPARE_MARKERS):
        subjects = _split_compare_subjects(q)
        if len(subjects) >= 2:
            return [
                f"Chiến thuật / đặc điểm của {subjects[0]}",
                f"Chiến thuật / đặc điểm của {subjects[1]}",
                f"Điểm giống và khác giữa {subjects[0]} và {subjects[1]}",
            ]
        return [q, f"Đối chiếu hai phía trong: {q}"]

    # Causal / analytical — keep original query as first hop (high recall).
    # Prefixed rewrites like "Bối cảnh lịch sử liên quan: …" dilute BM25/Meili.
    if any(m in lower for m in _CAUSAL_MARKERS):
        core = re.sub(
            r"^(tại sao|vì sao|phân tích|nêu|trình bày)\s+",
            "",
            q,
            flags=re.IGNORECASE,
        ).strip(" ?")
        core = core or q
        return [
            q,
            f"Nguyên nhân {core}",
            f"Ý nghĩa hệ quả {core}",
        ]

    # Timeline / event list
    if any(m in lower for m in _TIMELINE_MARKERS):
        return [
            f"Các mốc thời gian chính: {q}",
            f"Diễn biến theo trình tự: {q}",
        ]

    # Factoid / default — single subgoal
    return [q]


_STOPWORDS = {
    "chiến",
    "thuật",
    "đặc",
    "điểm",
    "của",
    "và",
    "với",
    "các",
    "những",
    "giống",
    "khác",
    "giữa",
    "liên",
    "quan",
    "bối",
    "cảnh",
    "lịch",
    "sử",
    "nguyên",
    "nhân",
    "hệ",
    "quả",
    "ý",
    "nghĩa",
    "yếu",
    "tố",
    "thúc",
    "đẩy",
    "mốc",
    "thời",
    "gian",
    "chính",
    "diễn",
    "biến",
    "theo",
    "trình",
    "tự",
    "trả",
    "lời",
    "câu",
    "hỏi",
}


def score_subgoal_coverage(subgoal: str, evidence_ledger: list[dict[str, Any]]) -> float:
    """Token-overlap coverage emphasizing distinctive subject tokens.

    Proper-noun-like tokens (capitalized in original subgoal, or multi-word tails)
    must appear in evidence or the score is capped low — avoids false cover when
    only generic words match (chiến thuật, đặc điểm, …).
    """
    raw_tokens = re.findall(r"\w+", subgoal, flags=re.UNICODE)
    raw_lower = {t.lower() for t in raw_tokens if len(t) > 2}
    tokens = {t for t in raw_lower if t not in _STOPWORDS and len(t) > 3} or raw_lower
    # Subject anchors: tokens that were capitalized or length >= 4 non-stop
    anchors = {
        t.lower()
        for t in raw_tokens
        if len(t) > 2 and t.lower() not in _STOPWORDS and (t[0].isupper() or len(t) >= 4)
    }
    if not tokens or not evidence_ledger:
        return 0.0
    best = 0.0
    for item in evidence_ledger:
        text = " ".join(
            [
                str(item.get("content", "")),
                " ".join(item.get("section_path") or []),
                str(item.get("source_url") or ""),
            ]
        ).lower()
        ev_tokens = {t for t in re.findall(r"\w+", text, flags=re.UNICODE) if len(t) > 2}
        if not ev_tokens:
            continue
        score = len(tokens & ev_tokens) / max(len(tokens), 1)
        if anchors and not (anchors & ev_tokens):
            score = min(score, 0.15)  # generic overlap only — not covered
        if score > best:
            best = score
    return round(best, 4)


def compute_subgoal_coverage(
    research_questions: list[str],
    evidence_ledger: list[dict[str, Any]],
    *,
    threshold: float,
) -> dict[str, Any]:
    scores = {
        q: score_subgoal_coverage(q, evidence_ledger) for q in research_questions
    }
    covered = [q for q, s in scores.items() if s >= threshold]
    gaps = [q for q, s in scores.items() if s < threshold]
    return {
        "subgoal_coverage": scores,
        "covered_questions": covered,
        "information_gaps": gaps,
        "evidence_sufficient": bool(evidence_ledger) and not gaps,
    }
