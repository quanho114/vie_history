"""Grounded answer synthesis with citation validation."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("answer_synthesizer")

SOURCE_MARKER_RE = re.compile(r"\[S\d+\]")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|(?<=\.)\s+(?=[A-ZÀ-Ỹ\"“])")
_STOPWORDS = {
    "của", "và", "các", "cho", "với", "trong", "là", "một", "những", "được",
    "có", "không", "này", "đó", "từ", "theo", "khi", "để", "như", "về",
    "the", "and", "for", "with", "what", "those", "these", "gì", "những",
    "sự", "kiện", "những", "gồm", "bao", "năm", "hỏi", "quy", "định",
}
_YEAR_RE = re.compile(r"\b(?:1[89]\d{2}|20\d{2})\b")


def _normalize_search_text(text: str) -> str:
    """Canonical, accent-insensitive form used only for lexical matching."""
    vietnamese_d_folded = str(text or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFKD", vietnamese_d_folded)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()


def _search_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", _normalize_search_text(text)))


_NORMALIZED_STOPWORDS = {
    token
    for word in _STOPWORDS
    for token in _search_tokens(word)
}


def compact_sentence(text: str, max_chars: int = 200) -> str:
    """Short readable snippet starting at a clean boundary."""
    normalized = " ".join(str(text or "").split())
    if not normalized:
        return ""
    # Drop discourse openers that read like mid-paragraph continuation
    lowered = normalized.lower()
    for bad in (
        "tuy nhiên, ",
        "tuy nhiên ",
        "do đó, ",
        "vì vậy, ",
        "ngoài ra, ",
        "mặt khác, ",
        "hơn nữa, ",
        "thực ra, ",
    ):
        if lowered.startswith(bad):
            normalized = normalized[len(bad) :].lstrip()
            lowered = normalized.lower()
            break
    if normalized and normalized[0].islower():
        # try next capital after comma/space
        m = re.search(r"[.!?]\s+([A-ZÀ-Ỹ\"“].*)", normalized)
        if m:
            normalized = m.group(1)
    if len(normalized) <= max_chars:
        return normalized.rstrip()
    cut = normalized[: max_chars - 1].rsplit(" ", 1)[0]
    return (cut or normalized[: max_chars - 1]).rstrip(".,;: ") + "…"


def _query_tokens(query: str) -> set[str]:
    tokens = {
        t
        for t in _search_tokens(query)
        if t not in _NORMALIZED_STOPWORDS
    }
    # keep years always
    tokens.update(_YEAR_RE.findall(query or ""))
    return tokens


def _split_sentences(text: str) -> list[str]:
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return []
    parts = _SENTENCE_SPLIT_RE.split(cleaned)
    out: list[str] = []
    for p in parts:
        s = p.strip()
        if len(s) < 28:
            continue
        # Skip meta / wiki noise
        lo = s.lower()
        if any(
            k in lo
            for k in (
                "wikipedia",
                "chú thích",
                "thể loại:",
                "cổng thông tin",
                "bài viết này",
            )
        ):
            continue
        out.append(s)
    return out


def _score_sentence(
    sentence: str,
    q_tokens: set[str],
    query_years: set[str],
) -> float | None:
    s_tokens = _search_tokens(sentence)
    if not s_tokens:
        return None
    sentence_years = set(_YEAR_RE.findall(sentence))
    query_terms = q_tokens - query_years
    entity_overlap = query_terms & s_tokens

    if query_years:
        # Explicit dates are hard constraints. A matching date alone is not enough
        # when the sentence is about a different event or entity.
        if sentence_years and not (query_years & sentence_years):
            return None
        if query_terms and not entity_overlap:
            return None

    overlap = len(q_tokens & s_tokens) / max(len(q_tokens), 1)
    exact_year_bonus = 0.3 if query_years & sentence_years else 0.0
    length_pen = 0.0
    if len(sentence) > 320:
        length_pen = 0.1
    # Penalize discourse fragments
    lo = sentence.lower()
    frag_pen = 0.2 if lo.startswith(("tuy nhiên", "do đó", "vì vậy", "ngoài ra")) else 0.0
    return overlap + exact_year_bonus - length_pen - frag_pen


def build_readable_extractive(
    *,
    query: str,
    intent: str = "factual",
    sources: list[dict[str, Any]],
    verification_message: str | None = None,
    list_like: bool | None = None,
    max_bullets: int = 6,
    max_chars: int = 260,
) -> str:
    """Build a clean bullet summary from sources (no wall-of-text dumps)."""
    if list_like is None:
        ql = (query or "").lower()
        list_like = any(
            m in ql
            for m in (
                "có những gì",
                "gồm những gì",
                "nội dung chính",
                "sự kiện chính",
                "có gì",
                "mốc chính",
            )
        )

    q_tokens = _query_tokens(query)
    query_years = set(_YEAR_RE.findall(query or ""))
    candidates: list[tuple[float, str, str]] = []  # score, text, citation
    seen_norm: set[str] = set()

    for src in sources:
        content = str(src.get("content") or "")
        key = str(src.get("citation_key") or "S?")
        section = " ".join(str(value) for value in src.get("section_path") or [])
        section_bonus = 0.0
        if intent in {"timeline", "adaptive"} and any(
            term in _normalize_search_text(section)
            for term in ("dien bien", "dien bien", "dot tien cong", "ket qua")
        ):
            section_bonus = 0.35
        for sent in _split_sentences(content):
            score = _score_sentence(sent, q_tokens, query_years)
            if score is None:
                continue
            if score < 0.05 and q_tokens:
                continue
            snippet = compact_sentence(sent, max_chars=max_chars)
            if not snippet:
                continue
            norm = re.sub(r"\W+", "", snippet.lower())[:80]
            if norm in seen_norm:
                continue
            seen_norm.add(norm)
            candidates.append((score + section_bonus, snippet, key))

    candidates.sort(key=lambda x: x[0], reverse=True)

    # Diversify by citation key (max 2 per source) then take top
    per_key: dict[str, int] = {}
    picked: list[tuple[str, str]] = []
    for score, snippet, key in candidates:
        if per_key.get(key, 0) >= 2:
            continue
        per_key[key] = per_key.get(key, 0) + 1
        picked.append((snippet, key))
        if len(picked) >= max_bullets:
            break

    if not picked:
        # Never bypass explicit date/entity constraints with arbitrary source heads.
        if not query_years and not q_tokens:
            for i, src in enumerate(sources[:4], 1):
                snippet = compact_sentence(str(src.get("content") or ""), max_chars=max_chars)
                if snippet:
                    picked.append((snippet, str(src.get("citation_key") or f"S{i}")))
        if not picked:
            return (
                "Mình chưa rút được ý chính đủ rõ từ tư liệu đã lập chỉ mục cho câu hỏi này. "
                "Bạn thử hỏi cụ thể hơn (mốc năm, diễn biến, nhân vật, hoặc ý nghĩa) nhé."
            )

    q = (query or "").strip()
    if list_like:
        intro = (
            f"Dựa trên tư liệu đang có, một số điểm chính liên quan tới *“{q}”* như sau:"
            if q
            else "Dựa trên tư liệu đang có, các điểm chính như sau:"
        )
    elif intent == "compare":
        intro = "Dưới đây là các điểm so sánh chính mình rút ra từ tư liệu:"
    elif intent in {"timeline", "adaptive", "synthesis"} or "diễn biến" in q.lower():
        intro = "Mình tóm lại theo mạch sự kiện để bạn dễ theo dõi:"
    else:
        intro = "Mình tóm tắt ngắn từ tư liệu đã lập chỉ mục như sau:"

    lines = [intro, ""]
    for snippet, key in picked[:6]:
        lines.append(f"- {snippet} [{key}]")

    # Verification state belongs in the trace, not in the user-facing answer.
    return "\n".join(lines)


@dataclass
class SynthesisResult:
    """Answer synthesis result."""

    answer: str
    used_llm: bool
    validation_passed: bool
    failure_reason: str | None = None
    llm_called: bool = False


class AnswerSynthesizer:
    """Generate grounded Vietnamese answers with strict citation markers."""

    async def synthesize(
        self,
        query: str,
        intent: str,
        chunks: list[dict[str, Any]],
        verification_message: str | None = None,
        system_prompt: str | None = None,
        user_prompt: str | None = None,
        *,
        light_verify: bool = False,
        require_citations: bool = True,
    ) -> SynthesisResult:
        """Synthesize an answer from chunks.

        light_verify=True (Fast path): only marker validation, no CitationVerifier/NLI.
        require_citations=False (attachment direct-read): publish LLM text even without [S#] markers.
        Full Adaptive path keeps CitationVerifier when available.
        """
        if not chunks:
            return SynthesisResult(
                answer=(
                    "Mình chưa tìm thấy đủ tư liệu đã được lập chỉ mục để trả lời câu hỏi này. "
                    "Bạn có thể nhập thêm tài liệu nguồn hoặc thử hỏi hẹp hơn theo nhân vật, "
                    "sự kiện, địa danh hoặc mốc năm cụ thể."
                ),
                used_llm=False,
                validation_passed=True,
                llm_called=False,
            )

        llm_called = False
        llm_answer = await self._try_llm(
            query=query,
            intent=intent,
            chunks=chunks,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
        )
        if llm_answer:
            llm_called = True
            normalized_answer = self._normalize_citation_markers(llm_answer)
            if not require_citations:
                return SynthesisResult(
                    answer=normalized_answer.strip(),
                    used_llm=True,
                    validation_passed=True,
                    llm_called=True,
                )
            validation = self._validate_answer(normalized_answer)
            if validation is None:
                return SynthesisResult(
                    answer=normalized_answer,
                    used_llm=True,
                    validation_passed=True,
                    llm_called=True,
                )
            repaired = self._remove_uncited_claim_lines(normalized_answer)
            if repaired and self._validate_answer(repaired) is None:
                return SynthesisResult(
                    answer=repaired,
                    used_llm=True,
                    validation_passed=False,
                    failure_reason="citation_lines_removed",
                    llm_called=True,
                )
            logger.warning(
                "llm_answer_failed_citation_format_fallback_extractive",
                reason=validation,
            )

        # Never hard-block the user with a red error banner when we still have
        # retrieved sources — publish a readable extractive answer instead.
        sources = []
        for i, chunk in enumerate(chunks, start=1):
            sources.append(
                {
                    "content": chunk.get("content") or chunk.get("text") or "",
                    "citation_key": chunk.get("citation_key") or f"S{i}",
                    "document_title": chunk.get("document_title") or "",
                    "score": chunk.get("score") or chunk.get("rerank_score") or 0,
                }
            )
        extractive = build_readable_extractive(
            query=query,
            intent=intent,
            sources=sources,
            verification_message=verification_message
            or (
                "Câu trả lời LLM không đủ định dạng trích dẫn; "
                "mình chuyển sang tóm tắt trích từ nguồn đã retrieve."
                if llm_called
                else None
            ),
        )
        return SynthesisResult(
            answer=extractive,
            used_llm=False,
            validation_passed=False,
            failure_reason="citation_validation_failed_extractive_fallback" if llm_called else "llm_unavailable_extractive",
            llm_called=llm_called,
        )

    async def _try_llm(
        self,
        query: str,
        intent: str,
        chunks: list[dict[str, Any]],
        system_prompt: str | None = None,
        user_prompt: str | None = None,
    ) -> str | None:
        if settings.APP_ENV == "testing":
            return None

        try:
            from app.services.llm.client import get_llm_client
            client = get_llm_client()
            prompt = user_prompt or self._build_prompt(query=query, intent=intent, chunks=chunks)
            system = system_prompt or self._system_prompt()
            text = await client.generate(prompt, system=system)
            normalized = (text or "").strip()
            if not normalized:
                raise RuntimeError("empty_completion")
            return normalized
        except Exception as exc:
            from app.core.context import active_provider_var
            from app.core.exceptions import LLMInvocationError

            provider = active_provider_var.get() or settings.LLM_PROVIDER
            logger.error(
                "llm_synthesis_failed",
                provider=provider,
                cause_type=type(exc).__name__,
                error=str(exc),
            )
            if isinstance(exc, LLMInvocationError):
                raise
            raise LLMInvocationError(
                cause_type=type(exc).__name__,
                provider=str(provider),
            ) from exc

    def _system_prompt(self) -> str:
        return (
            "Bạn là HistoriAI — trợ lý lịch sử Việt Nam thân thiện, rõ ràng, đáng tin cậy.\n"
            "\n"
            "GIỌNG ĐIỆU & TRẢI NGHIỆM:\n"
            "- Nói như người hướng dẫn am hiểu: ấm áp, tự nhiên, dễ theo dõi; không khô như dump tài liệu.\n"
            "- Mở bằng 1–2 câu tóm tắt trực tiếp câu trả lời (định hướng người đọc).\n"
            "- Sau đó triển khai mạch lạc: đoạn văn ngắn và/hoặc bullet có chủ đề, không liệt kê rời rạc kiểu scrap.\n"
            "- Có thể kết bằng 1 câu gợi ý hỏi tiếp (tùy chọn, không sáo rỗng).\n"
            "- Tránh giọng báo cáo máy móc, tránh copy-paste đoạn nguồn nguyên xi.\n"
            "\n"
            "NỘI DUNG CÓ CĂN CỨ:\n"
            "1. Chỉ dùng thông tin trong SOURCES. Mỗi ý lịch sử cụ thể gắn citation [S1], [S2]…\n"
            "   Mỗi marker một cặp ngoặc riêng: viết [S1][S4] — KHÔNG viết [S1, S4] hay [S1; S2].\n"
            "2. MÂU THUẪN SỬ LIỆU (Conflict Resolution): Khi có thông tin khác nhau giữa các nguồn (số liệu, ngày, địa điểm), "
            "hãy so sánh đối chiếu rõ ràng một cách trung lập, ví dụ: '[S1] ghi… trong khi [S2] ghi…'.\n"
            "3. Không bịa tên, ngày, số liệu, diễn giải ngoài nguồn.\n"
            "4. Đúng trọng tâm câu hỏi: hỏi Điện Biên Phủ thì không lạc sang sự kiện khác chỉ vì có trong SOURCES.\n"
            "\n"
            "CẤU TRÚC THEO LOẠI CÂU HỎI:\n"
            "- Factoid (năm nào / là ai / ở đâu): 1–3 câu trả lời thẳng + citation.\n"
            "- Diễn biến / timeline: 1 câu mở + các mốc theo thời gian (bullet ngắn, mỗi mốc đủ nghĩa).\n"
            "- Nguyên nhân / ý nghĩa / hệ quả: 1 đoạn mở + 2–4 ý phân tích có dẫn chứng, không chỉ liệt kê sự kiện.\n"
            "- So sánh: nêu điểm giống/khác theo từng khía cạnh, không hai khối copy độc lập.\n"
            "- 'Có những gì / nội dung chính': 1 câu mở + 4–7 bullet gọn; mỗi bullet là một ý trọn, không mẩu rời.\n"
            "\n"
            "ĐỊNH DẠNG:\n"
            "- Markdown gọn: tiêu đề ngắn khi cần, bullet khi liệt kê, **in đậm** mốc năm / nhân vật / địa danh chính.\n"
            "- Ưu tiên dễ đọc trên chat: đoạn ngắn, xuống dòng hợp lý, không tường thuật dài dòng hay brochure.\n"
            "- Không mở bài kiểu 'Theo nguồn được cung cấp…' lặp lại; đi thẳng vào nội dung."
        )

    def _build_prompt(self, query: str, intent: str, chunks: list[dict[str, Any]]) -> str:
        source_blocks = []
        for index, chunk in enumerate(chunks[:8], 1):
            title = chunk.get("document_title") or "Nguồn chưa đặt tên"
            section = chunk.get("section_title") or ""
            content = self._clean_chunk_text(chunk.get("content", ""))[:1800]
            source_blocks.append(f"[S{index}] {title} {section}\n{content}")

        list_like = self._is_list_query(query)
        narrative = self._is_narrative_query(query, intent)
        if list_like:
            style = (
                "CÁCH TRẢ LỜI (câu hỏi liệt kê / nội dung chính / diễn biến mốc):\n"
                "- 1–2 câu mở tóm tắt bức tranh chung (thân thiện, không sáo).\n"
                "- 4–7 bullet; mỗi bullet = một mốc/ý trọn (thời gian + việc + ý ngắn nếu có).\n"
                "- Viết lại bằng lời của bạn; không chép nguyên đoạn SOURCES.\n"
                "- Mỗi bullet kết thúc bằng [S#].\n"
                "- Có thể thêm 1 câu kết gợi ý hỏi sâu hơn (không bắt buộc).\n"
            )
        elif narrative:
            style = (
                "CÁCH TRẢ LỜI (diễn biến / phân tích / ý nghĩa):\n"
                "- Viết mạch văn: đoạn mở trả lời thẳng + 2–4 đoạn/ý triển khai theo logic thời gian hoặc nhân quả.\n"
                "- Có thể xen bullet cho mốc chính, nhưng đừng biến cả câu trả lời thành danh sách rời.\n"
                "- Mỗi ý lịch sử cụ thể có [S#]. Giọng hướng dẫn, rõ ràng.\n"
            )
        else:
            style = (
                "CÁCH TRẢ LỜI:\n"
                "- Trả lời trực tiếp, mạch lạc, thân thiện.\n"
                "- Dùng đoạn văn ngắn; bullet chỉ khi thật sự giúp đọc.\n"
                "- Mỗi claim lịch sử có [S#].\n"
            )

        return (
            f"CÂU HỎI NGƯỜI DÙNG: {query}\n"
            f"INTENT: {intent}\n\n"
            "SOURCES (chỉ được dùng các nguồn này):\n"
            + "\n\n".join(source_blocks)
            + "\n\n"
            + style
            + "Viết tiếng Việt tự nhiên như đang giải thích cho người học/quan tâm lịch sử — "
            "không khô như dump database, không brochure marketing."
        )

    @staticmethod
    def _is_list_query(query: str) -> bool:
        q = (query or "").lower()
        markers = (
            "có những gì",
            "gồm những gì",
            "bao gồm những gì",
            "nội dung chính",
            "sự kiện chính",
            "có gì nổi bật",
            "có gì chính",
            "mốc chính",
            "những sự kiện",
            "các sự kiện",
        )
        return any(m in q for m in markers)

    @staticmethod
    def _is_narrative_query(query: str, intent: str = "") -> bool:
        q = f"{query or ''} {intent or ''}".lower()
        markers = (
            "diễn biến",
            "trình bày",
            "kể lại",
            "tóm tắt bối cảnh",
            "nguyên nhân",
            "ý nghĩa",
            "hệ quả",
            "phân tích",
            "vì sao",
            "tại sao",
            "so sánh",
            "ảnh hưởng",
            "causal",
            "consequence",
            "timeline",
            "adaptive",
            "synthesis",
        )
        return any(m in q for m in markers)

    def _validate_answer(self, answer: str) -> str | None:
        """Validate grounded answers.

        Accepts prose OR bullet/numbered lists (prompt encourages bullets).
        """
        clean_lines = [line.strip() for line in answer.splitlines() if line.strip()]
        if not clean_lines:
            return "answer_empty"

        claim_lines = [line for line in clean_lines if self._is_claim_line(line)]
        if not claim_lines:
            return "answer_has_no_claim_lines"
        missing = [line for line in claim_lines if not SOURCE_MARKER_RE.search(line)]
        if missing:
            return "claim_without_source_marker"
        return None

    @staticmethod
    def _is_claim_line(line: str) -> bool:
        body = re.sub(r"^#{1,6}\s+", "", line).strip()
        body = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", body).strip()
        structural_body = body.strip("*_ ").casefold()
        if structural_body.endswith(":"):
            return False
        if structural_body in {
            "các điểm chính",
            "diễn biến chính",
            "kết quả",
            "nguyên nhân",
            "tóm tắt",
            "ý nghĩa",
            "các điểm chính liên quan tới câu hỏi",
        }:
            return False
        if body.startswith("_") and body.endswith("_"):
            return False
        return bool(body)

    def _remove_uncited_claim_lines(self, answer: str) -> str:
        """Keep structure and cited claims; remove only unsupported-format lines."""
        kept: list[str] = []
        for raw_line in str(answer or "").splitlines():
            line = raw_line.strip()
            if not line:
                if kept and kept[-1] != "":
                    kept.append("")
                continue
            if not self._is_claim_line(line) or SOURCE_MARKER_RE.search(line):
                kept.append(raw_line)
        return "\n".join(kept).strip()

    @staticmethod
    def _normalize_citation_markers(answer: str) -> str:
        """Accept common numeric / compound markers while keeping canonical [S#] form.

        Expands LLM-grouped cites like [S1, S4] → [S1][S4] before validation.
        """
        try:
            from app.agents.v2.workflow import expand_compound_citations

            text = expand_compound_citations(str(answer or ""))
        except Exception:
            text = str(answer or "")
        return re.sub(r"\[(\d+)\]", r"[S\1]", text)

    # ------------------------------------------------------------------
    # Runtime chunk cleaning (for already-indexed documents)
    # ------------------------------------------------------------------

    _WIKI_PIPE_RE = re.compile(r"[|\-]+([|:\-]+[|:\-]+)+")
    _PIPE_RE = re.compile(r"\|+")
    _DOUBLE_DASH_RE = re.compile(r"--+")
    _WIKI_TITLE_RE = re.compile(r"\u2013\s*Wikipedia\s+ti\u1ebfng\s+Vi\u1ec7t\s*$")
    _BLANK_DATE_RE = re.compile(r"\bng\u00e0y\s+th\u00e1ng\s+n\u0103m\b")
    _BARE_MONTH_RE = re.compile(r"(?<!\w)th\u00e1ng\s+n\u0103m(?!\s+\d)")
    _CIT_NUM_RE = re.compile(r"(?<=[\s,.:;!?])\d{2,}(?=[\s]|$)")

    _WARN_KEYWORDS = (
        "ch\u00fa th\u00edch ngu\u1ed3n g\u1ed1c",
        "ki\u1ec3m ch\u1ee9ng th\u00f4ng tin",
        "b\u1ed5 sung ch\u00fa th\u00edch",
        "kh\u00f4ng c\u00f3 ngu\u1ed3n",
        "ngu\u1ed3n \u0111\u00e1ng tin c\u1eady",
        "b\u1ecb nghi ng\u1edd v\u00e0 x\u00f3a b\u1ecf",
        "x\u00f3a th\u00f4ng b\u00e1o n\u00e0y",
        "b\u00e0i vi\u1ebft n\u00e0y c\u1ea7n",
        "t\u00ecm hi\u1ec3u c\u00e1ch th\u1ee9c",
    )

    def _clean_chunk_text(self, text: str) -> str:
        """Strip Wikipedia formatting artifacts from a stored chunk at query time."""
        if not text:
            return text

        # Process line by line first
        clean_lines: list[str] = []
        for line in text.splitlines():
            t = line.strip()
            lo = t.lower()
            # Drop pure table separator lines
            if re.match(r"^[\s|:\-]+$", t):
                continue
            # Drop Wikipedia warning banners
            if any(kw in lo for kw in self._WARN_KEYWORDS):
                continue
            # Drop Wikipedia page title lines
            if self._WIKI_TITLE_RE.search(t):
                continue
            # Drop category / portal lines
            if t.startswith(("Th\u1ec3 lo\u1ea1i:", "C\u1ed5ng th\u00f4ng tin:")):
                continue
            clean_lines.append(line)

        cleaned = "\n".join(clean_lines)

        # Inline substitutions
        cleaned = re.sub(r"Ch\u00fa\s*\u00fd", "", cleaned)          # "Chu y"
        cleaned = re.sub(r"\s*\(en\)", "", cleaned, flags=re.IGNORECASE)
        cleaned = self._BLANK_DATE_RE.sub("", cleaned)
        cleaned = self._BARE_MONTH_RE.sub("", cleaned)
        cleaned = self._WIKI_PIPE_RE.sub(" ", cleaned)
        cleaned = self._PIPE_RE.sub(" ", cleaned)
        cleaned = self._DOUBLE_DASH_RE.sub(" ", cleaned)

        def _drop_non_year(m: re.Match) -> str:
            n = int(m.group(0))
            return m.group(0) if 1000 <= n <= 2100 else ""

        cleaned = self._CIT_NUM_RE.sub(_drop_non_year, cleaned)

        # Collapse extra whitespace
        cleaned = re.sub(r"[ \t]+", " ", cleaned)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()
