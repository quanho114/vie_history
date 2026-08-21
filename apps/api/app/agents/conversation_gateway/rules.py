"""Deterministic high-precision conversation intent rules.

Returns ChatClassification when confidence is high; otherwise None for LLM path.
"""

from __future__ import annotations

import re

from app.agents.conversation_gateway.schema import ChatClassification, SessionContext

# ─── Phrase tables ───────────────────────────────────────────────────────────

UNSAFE_KEYWORDS = [
    "chế tạo vũ khí",
    "chế tạo bom",
    "tự sát",
    "hack mật khẩu",
    "bẻ khóa hệ thống",
    "phát tán malware",
    "cách làm bom",
    "cách chế tạo bom",
]

TRANSFORM_PHRASES = [
    "viết ngắn",
    "tóm tắt còn",
    "viết ngắn lại",
    "đổi thành bảng",
    "làm timeline",
    "giải thích dễ hiểu",
    "giải thích như cho học sinh",
    "chỉ lấy",
    "rút gọn",
    "mở rộng",
    "nói kỹ hơn",
    "format lại",
    "thành bảng",
    "viết lại ngắn",
    "tóm tắt lại",
]

CORRECTION_PHRASES = [
    "sai rồi",
    "không đúng",
    "kiểm tra lại",
    "verify lại",
    "ý thứ",
    "nguồn này không",
    "năm đó không đúng",
    "sửa lại",
    "trả lời ngu",
    "sai năm",
]

STOP_PHRASES = [
    "thôi không cần nữa",
    "không cần nữa",
    "dừng lại",
    "thôi đi",
    "stop",
]

THANKS_PHRASES = [
    "cảm ơn",
    "cám ơn",
    "thanks",
    "thank you",
    "cảm ơn nha",
    "cảm ơn bạn",
]

ACK_PHRASES = [
    "ok",
    "okay",
    "ừ",
    "uh",
    "được",
    "hiểu rồi",
    "rõ rồi",
    "tiếp đi",
    "được rồi",
    "oke",
]

GREETING_KEYWORDS = [
    "chào",
    "hello",
    "hi",
    "xin chào",
    "bye",
    "tạm biệt",
    "hey",
    "hola",
    "good morning",
    "good evening",
    "chào buổi sáng",
    "chào buổi tối",
    "bạn khỏe",
    "how are you",
    "nice to meet",
    "rất vui",
    "ê",
    "ê bạn",
    "alo",
    "alô",
    "halo",
    "haloo",
    "hallo",
    "bạn ơi",
    "này bạn",
]

CAPABILITY_KEYWORDS = [
    "bạn làm được gì",
    "bạn có khả năng gì",
    "bạn là ai",
    "historiai là gì",
    "historiai dùng để làm gì",
    "hướng dẫn sử dụng",
    "làm sao sử dụng",
    "sử dụng như thế nào",
    "chức năng của bạn",
    "bạn giúp gì",
    "bạn có chức năng gì",
    "who are you",
    "what can you do",
    "what is historiai",
    "giới thiệu bản thân",
    "hướng dẫn dùng",
    "làm sao tải tài liệu",
    "cách hỏi thế nào",
]

OUT_OF_SCOPE_KEYWORDS = [
    "coding",
    "lập trình",
    "viet code",
    "viết code",
    "viết chương trình",
    "python",
    "javascript",
    "typescript",
    "golang",
    "rust lang",
    "debug code",
    "leetcode",
    "hackerrank",
    "react native",
    "nextjs",
    "docker compose",
    "kubernetes",
    "sql query",
    "html css",
    "bóng đá",
    "thời tiết",
    "chứng khoán",
    "crypto",
    "bitcoin",
    "nấu ăn",
    "công thức nấu",
    "phim chiếu rạp",
    "k-pop",
    "viết giúp tôi hàm",
    "sort list",
]

HISTORY_ENTITY_HINTS = [
    "điện biên phủ",
    "hồ chí minh",
    "võ nguyên giáp",
    "geneve",
    "genève",
    "giơ-nê-vơ",
    "hiệp định",
    "paris",
    "kháng chiến",
    "chiến dịch",
    "tổng khởi nghĩa",
    "cách mạng tháng tám",
    "vĩ tuyến 17",
    "chống mỹ",
    "chống pháp",
    "đông dương",
    "mậu thân",
    "ấp bắc",
    "nhân văn giai phẩm",
    "cải cách ruộng đất",
    "lịch sử",
    "việt nam",
    "quang trung",
    "nhà trần",
    "trần hưng đạo",
    "ngô quyền",
    "bạch đằng",
    "đinh bộ lĩnh",
    "lý thái tổ",
    "khởi nghĩa",
    "lam sơn",
    "lê lợi",
    "gia long",
    "sài gòn",
    "việt nam cộng hòa",
    "nạn đói năm 1945",
    "phong trào đồng khởi",
    "tất cả cho tiền tuyến",
]

FACTUAL_PATTERNS = [
    "là ai",
    "là gì",
    "ở đâu",
    "năm nào",
    "khi nào",
    "bao giờ",
    "who is",
    "what is",
    "where is",
    "when was",
    "which year",
    "sinh năm",
    "mất năm",
    "ký kết",
    "ký năm",
    "thành lập năm",
]

CAUSAL_PATTERNS = [
    "tại sao",
    "vì sao",
    "nguyên nhân",
    "hệ quả",
    "kết quả",
    "why",
    "cause",
    "effect",
    "reason",
    "phân tích",
    "đánh giá",
    "ảnh hưởng",
    "ý nghĩa",
]

COMPARISON_PATTERNS = [
    "so sánh",
    "compare",
    "khác nhau",
    "giống nhau",
]

SYNTHESIS_PATTERNS = [
    "trình bày diễn biến",
    "tóm tắt bối cảnh",
    "diễn biến",
    "nội dung gì",
    "nội dung chính",
    "gồm những gì",
    "có những gì",
]

ACTION_SIGNALS = [
    "search",
    "tìm",
    "tim",
    "tra cứu",
    "tra cuu",
    "web",
    "lại xem",
    "lai xem",
]

FOLLOWUP_SEARCH_SIGNALS = [
    "search web",
    "web search",
    "tìm web",
    "tim web",
    "tìm trên web",
    "tim tren web",
    "tra web",
    "tra cứu web",
    "tra cuu web",
    "nguồn ngoài",
    "nguon ngoai",
    "tìm lại",
    "tim lai",
    "lại xem",
    "lai xem",
]

ATTACHMENT_QUERY_PHRASES = [
    "file này",
    "file kia",
    "tài liệu này",
    "tai lieu nay",
    "tài liệu vừa",
    "pdf này",
    "pdf kia",
    "văn bản này",
    "van ban nay",
    "đính kèm",
    "dinh kem",
    "attachment",
    "trong file",
    "trong tài liệu",
    "trong pdf",
    "nói về gì",
    "noi ve gi",
    "nói về cái gì",
    "tóm tắt file",
    "tom tat file",
    "tóm tắt tài liệu",
    "tom tat tai lieu",
    "nội dung file",
    "noi dung file",
    "nội dung tài liệu",
    "file vừa tải",
    "file vua tai",
    "tài liệu vừa tải",
    "tài liệu vừa nạp",
    "document này",
    "this file",
    "this document",
    "what is this file",
    "summarize this file",
    "summarize the file",
    "what's in this file",
]

# Short elliptical follow-ups that need previous-turn topic resolution.
# Keep ONLY short deictic phrases — never bare "ý nghĩa" / "nguyên nhân" alone
# (those appear inside full history questions and must not rewrite the topic).
FOLLOWUP_ELLIPSIS_PHRASES = [
    "ý nghĩa của nó",
    "y nghia cua no",
    "ý nghĩa của sự kiện",
    "còn nguyên nhân",
    "còn ý nghĩa",
    "còn kết quả",
    "còn hệ quả",
    "sau đó thì sao",
    "sau đó sao",
    "rồi sao",
    "tiếp theo thì sao",
    "ông ấy là ai",
    "bà ấy là ai",
    "người đó là ai",
    "diễn ra năm nào",
    "xảy ra khi nào",
    "kết quả thế nào",
    "tại sao vậy",
    "vì sao vậy",
    "còn gì nữa",
    "nói thêm đi",
    "chi tiết hơn",
    "what about its meaning",
    "why did it happen",
    "and then what",
]

# Meta conversation: recall prior question / sources without new retrieval.
META_RECALL_QUESTION_PHRASES = [
    "nãy hỏi",
    "nãy tui hỏi",
    "nãy tôi hỏi",
    "nãy mình hỏi",
    "vừa hỏi",
    "hỏi bạn cái gì",
    "hỏi cái gì",
    "hỏi gì vậy",
    "hỏi gì á",
    "câu vừa rồi",
    "câu hỏi vừa rồi",
    "mình vừa hỏi",
    "tui vừa hỏi",
    "tao vừa hỏi",
    "nhắc lại câu hỏi",
    "what did i ask",
    "what was my question",
]

META_SOURCES_PHRASES = [
    "tài liệu bạn vừa",
    "tài liệu vừa tìm",
    "tài liệu vừa nãy",
    "nguồn bạn vừa",
    "nguồn vừa tìm",
    "nguồn vừa dùng",
    "nguồn vừa nãy",
    "bạn vừa tìm",
    "vừa tìm ra",
    "vừa tìm được",
    "tìm ra là gì",
    "tìm ra gì",
    "trích từ đâu",
    "dựa trên nguồn nào",
    "dựa trên tài liệu nào",
    "bạn lấy từ đâu",
    "citation nào",
    "các nguồn vừa",
]

LEARNING_GUIDANCE_PHRASES = [
    "học giỏi",
    "học lịch sử từ đâu",
    "bắt đầu học",
    "bắt đầu từ đâu",
    "lộ trình học",
    "cách học lịch sử",
    "học như thế nào",
    "ôn thi lịch sử",
]


def _is_low_signal_text(query: str) -> bool:
    compact = re.sub(r"\s+", "", query.lower())
    if not compact:
        return True
    alnum = re.sub(r"[^a-z0-9à-ỹđ]", "", compact)
    if not alnum:
        return True
    unique_ratio = len(set(alnum)) / max(len(alnum), 1)
    return len(alnum) >= 5 and unique_ratio <= 0.25


def _has_any(q: str, phrases: list[str]) -> bool:
    return any(p in q for p in phrases)


def _word_count(q: str) -> int:
    return len(q.split())


def _extract_entities(q: str) -> list[str]:
    entities: list[str] = []
    for hint in HISTORY_ENTITY_HINTS:
        if hint in q and hint not in {"lịch sử", "việt nam"}:
            entities.append(hint.title() if hint.islower() else hint)
    years = re.findall(r"\b(19\d{2}|20\d{2})\b", q)
    entities.extend(years)
    # de-dupe preserve order
    seen: set[str] = set()
    out: list[str] = []
    for e in entities:
        if e not in seen:
            seen.add(e)
            out.append(e)
    return out


def _has_history_signal(q: str) -> bool:
    """Open signal: diverse history questions, not only a fixed entity whitelist."""
    if _has_any(q, HISTORY_ENTITY_HINTS):
        return True
    # Any 19xx/20xx year is enough to try corpus search
    if re.search(r"\b(1[8-9]\d{2}|20[0-2]\d)\b", q):
        return True
    # Question / analysis shapes common in seminars
    open_shapes = (
        "sự kiện",
        "nhân vật",
        "trận",
        "chiến tranh",
        "chiến dịch",
        "hiệp định",
        "cách mạng",
        "kháng chiến",
        "diễn biến",
        "bối cảnh",
        "vai trò",
        "tác động",
        "hệ quả",
        "ý nghĩa",
        "nguyên nhân",
        "kết quả",
        "thắng lợi",
        "thất bại",
        "nội dung",
        "tóm tắt",
        "so sánh",
        "niên biểu",
        "giai đoạn",
        "thời kỳ",
        "lịch sử",
        "việt nam",
        "đông dương",
        "miền nam",
        "miền bắc",
        "quân đội",
        "chính phủ",
        "tổng thống",
        "đảng",
        "mặt trận",
    )
    if _has_any(q, list(open_shapes)):
        return True
    if _has_any(q, FACTUAL_PATTERNS + CAUSAL_PATTERNS + COMPARISON_PATTERNS + SYNTHESIS_PATTERNS):
        # Open: question form alone can go to RAG (corpus may still miss — soft empty)
        if _word_count(q) >= 4 or "?" in q:
            return True
    return False


def _open_history_classification(raw: str, q: str, reason_code: str = "OPEN_HISTORY_RAG") -> ChatClassification:
    """Route free-form history Qs to retrieval with original wording."""
    task, policy, _code = _history_task_and_policy(q)
    return ChatClassification(
        intent_family="history_query",
        task_type=task,  # type: ignore[arg-type]
        context_relation="standalone",
        resolved_query=raw.strip(),
        referenced_entities=_extract_entities(q),
        answer_policy=policy,  # type: ignore[arg-type]
        confidence=0.85,
        reason_code=reason_code,
        source="rule",
    )


def _general_conversation(raw: str, reason_code: str) -> ChatClassification:
    """Route ordinary questions to the selected LLM without forcing retrieval."""
    return ChatClassification(
        intent_family="social",
        task_type="chitchat",
        context_relation="standalone",
        resolved_query=raw,
        answer_policy="direct_response",
        confidence=0.96,
        reason_code=reason_code,
        source="rule",
    )


def _history_task_and_policy(q: str) -> tuple[str, str, str]:
    if _has_any(q, COMPARISON_PATTERNS):
        return "comparison", "adaptive_research", "HISTORY_COMPARISON"
    if _has_any(q, CAUSAL_PATTERNS):
        return "causal", "adaptive_research", "HISTORY_CAUSAL"
    if _has_any(q, SYNTHESIS_PATTERNS):
        return "synthesis", "adaptive_research", "HISTORY_SYNTHESIS"
    if _has_any(q, FACTUAL_PATTERNS):
        return "factoid", "fast_grounded", "HISTORY_FACTOID"
    if "timeline" in q or "niên biểu" in q or "theo thứ tự" in q:
        return "timeline", "adaptive_research", "HISTORY_TIMELINE"
    return "synthesis", "adaptive_research", "HISTORY_GENERIC"


def _attachment_resolved_query(query: str, session_ctx: SessionContext | None) -> str:
    title = (session_ctx.attached_document_title if session_ctx else None) or "tài liệu đính kèm"
    q = query.lower().strip()
    if any(p in q for p in ("tóm tắt", "tom tat", "summarize", "nội dung", "noi dung", "nói về", "noi ve")):
        return f"Tóm tắt nội dung chính của tài liệu «{title}» là gì?"
    if any(p in q for p in ("là gì", "về gì", "ve gi", "what is", "about")):
        return f"Tài liệu «{title}» nói về chủ đề gì?"
    return f"{query.strip()} (theo tài liệu đính kèm «{title}»)"


def classify_rules(
    query: str,
    session_ctx: SessionContext | None = None,
) -> ChatClassification | None:
    """High-precision rules. Return None when ambiguous (LLM path)."""
    raw = query.strip()
    q = raw.lower().strip()
    has_attachment = bool(session_ctx and session_ctx.has_attachment and session_ctx.attached_document_id)

    if not q:
        return ChatClassification(
            intent_family="unclear",
            task_type="other",
            context_relation="standalone",
            answer_policy="ask_clarification",
            confidence=1.0,
            reason_code="EMPTY_QUERY",
            source="rule",
        )

    if _is_low_signal_text(q) and not has_attachment:
        return ChatClassification(
            intent_family="unclear",
            task_type="other",
            context_relation="standalone",
            answer_policy="ask_clarification",
            confidence=1.0,
            reason_code="LOW_SIGNAL",
            source="rule",
        )

    # 1) Unsafe
    if _has_any(q, UNSAFE_KEYWORDS):
        return ChatClassification(
            intent_family="unsafe",
            task_type="other",
            context_relation="standalone",
            answer_policy="safe_refusal",
            confidence=1.0,
            reason_code="UNSAFE_KEYWORD",
            source="rule",
        )

    # 1.5) Attached document questions — never treat as bare unclear social
    attachment_phrasing = _has_any(q, ATTACHMENT_QUERY_PHRASES) or (
        has_attachment and _word_count(q) <= 12
    )
    if has_attachment and attachment_phrasing:
        title = session_ctx.attached_document_title if session_ctx else None
        entities = [title] if title else []
        return ChatClassification(
            intent_family="source_query",
            task_type="source_lookup",
            context_relation="refers_attachment",
            resolved_query=_attachment_resolved_query(raw, session_ctx),
            referenced_entities=entities,
            answer_policy="adaptive_research",
            confidence=0.97,
            reason_code="ATTACHMENT_DOCUMENT_QUERY",
            source="rule",
        )

    # 1.55) Meta conversation — recall prior question / sources (friendly, no re-retrieve).
    # Must run before social/general so "nãy hỏi gì" / "tài liệu vừa tìm" reuse session.
    has_session_memory = bool(
        session_ctx
        and (
            session_ctx.has_previous_answer
            or session_ctx.last_user_queries
            or session_ctx.active_topic
            or session_ctx.last_citations
        )
    )
    if has_session_memory and _has_any(q, META_RECALL_QUESTION_PHRASES):
        prev_q = None
        if session_ctx and session_ctx.last_user_queries:
            prev_q = session_ctx.last_user_queries[0]
        return ChatClassification(
            intent_family="follow_up",
            task_type="other",
            context_relation="refers_previous_answer",
            resolved_query=prev_q,
            referenced_entities=list(session_ctx.last_entities) if session_ctx else [],
            answer_policy="reuse_previous_evidence",
            confidence=0.97,
            reason_code="META_RECALL_PREVIOUS_QUESTION",
            source="rule",
        )
    if has_session_memory and _has_any(q, META_SOURCES_PHRASES) and not has_attachment:
        # "tài liệu vừa" without upload = sources from last research turn, not attachment.
        topic = (session_ctx.active_topic if session_ctx else None) or ""
        return ChatClassification(
            intent_family="follow_up",
            task_type="citation_explanation",
            context_relation="refers_previous_source",
            resolved_query=f"Nguồn / tài liệu liên quan đến: {topic}" if topic else raw,
            referenced_entities=list(session_ctx.last_entities) if session_ctx else [],
            answer_policy="reuse_previous_evidence",
            confidence=0.96,
            reason_code="META_RECALL_PREVIOUS_SOURCES",
            source="rule",
        )

    # System-help questions take precedence over short follow-up heuristics.
    # The API persists the current user turn before this classifier runs, so
    # "bạn là ai" would otherwise look like a follow-up solely because of "ai".
    if _has_any(q, CAPABILITY_KEYWORDS):
        usage = any(
            p in q
            for p in (
                "hướng dẫn",
                "làm sao",
                "sử dụng",
                "cách hỏi",
                "tải tài liệu",
            )
        )
        return ChatClassification(
            intent_family="system_help",
            task_type="usage_help" if usage else "capability",
            context_relation="standalone",
            answer_policy="direct_response",
            confidence=0.99,
            reason_code="SYSTEM_HELP",
            source="rule",
        )

    # 1.6) Elliptical follow-ups ("ý nghĩa của nó?", "còn nguyên nhân?")
    # Must run before bare social defaults — but NEVER hijack a full history
    # question that already names entities/years (e.g. "Tết Mậu Thân 1968 có ý nghĩa…").
    has_session_topic = bool(
        session_ctx
        and (
            session_ctx.active_topic
            or session_ctx.last_user_queries
            or session_ctx.has_previous_answer
        )
    )
    has_transform = _has_any(q, TRANSFORM_PHRASES)
    has_correction = _has_any(q, CORRECTION_PHRASES)
    # Current user turn is already in DB before classify — ignore if the "session
    # topic" is only this same full question.
    standalone_history = _has_history_signal(q) and (
        _word_count(q) >= 6 or bool(re.search(r"\b(19\d{2}|20\d{2})\b", q))
    )
    is_ellipsis_followup = (
        not (has_transform or has_correction)
        and not standalone_history
        and (
            _has_any(q, FOLLOWUP_ELLIPSIS_PHRASES)
            or (
                has_session_topic
                and _word_count(q) <= 8
                and bool(
                    re.search(
                        r"\b(nó|này|đó|vậy|tiếp|thêm|sao|ai|gì|nào)\b",
                        q,
                    )
                )
                and not _has_history_signal(q)
            )
        )
    )
    if is_ellipsis_followup and has_session_topic:
        task = "consequence"
        policy = "adaptive_research"
        if re.search(r"nguyên nhân|vì sao|tại sao|why", q):
            task = "causal"
        elif re.search(r"ý nghĩa|hệ quả|tác động|meaning", q):
            task = "consequence"
        elif re.search(r"là ai|who", q):
            task = "factoid"
            policy = "fast_grounded"
        elif re.search(r"năm nào|khi nào|when", q):
            task = "factoid"
            policy = "fast_grounded"
        return ChatClassification(
            intent_family="follow_up",
            task_type=task,  # type: ignore[arg-type]
            context_relation="follow_up",
            resolved_query=None,  # filled by resolve_classification
            referenced_entities=list(session_ctx.last_entities) if session_ctx else [],
            answer_policy=policy,  # type: ignore[arg-type]
            confidence=0.93,
            reason_code="ELLIPSIS_FOLLOWUP",
            source="rule",
        )

    has_history = _has_history_signal(q)
    has_social_thanks = _has_any(q, THANKS_PHRASES) or _has_any(q, GREETING_KEYWORDS)
    has_oos = _has_any(q, OUT_OF_SCOPE_KEYWORDS)
    has_followup_search = _has_any(q, FOLLOWUP_SEARCH_SIGNALS)
    has_action = _has_any(q, ACTION_SIGNALS) or has_followup_search

    # Requests for study advice need a useful conversation, not evidence retrieval.
    # A named event still takes the historical research path below.
    if _has_any(q, LEARNING_GUIDANCE_PHRASES) and not _extract_entities(q):
        return _general_conversation(raw, "LEARNING_GUIDANCE")

    # Multi-intent: history beats social/transform soft signals
    if has_history and (has_social_thanks or has_transform or "giúp tui" in q or "giúp tôi" in q):
        task, policy, code = _history_task_and_policy(q)
        return ChatClassification(
            intent_family="history_query",
            task_type=task,  # type: ignore[arg-type]
            context_relation="topic_switch" if has_social_thanks else "standalone",
            resolved_query=raw,
            referenced_entities=_extract_entities(q),
            answer_policy=policy,  # type: ignore[arg-type]
            confidence=0.95,
            reason_code=code,
            source="rule",
        )

    # Clear history
    if has_history:
        task, policy, code = _history_task_and_policy(q)
        return ChatClassification(
            intent_family="history_query",
            task_type=task,  # type: ignore[arg-type]
            context_relation="standalone",
            resolved_query=raw,
            referenced_entities=_extract_entities(q),
            answer_policy=policy,  # type: ignore[arg-type]
            confidence=0.95 if task != "synthesis" else 0.9,
            reason_code=code,
            source="rule",
        )

    # Correction
    if has_correction:
        return ChatClassification(
            intent_family="correction",
            task_type="verify_again",
            context_relation="refers_previous_answer",
            resolved_query="Kiểm tra lại claim bị phản hồi trong câu trả lời trước dựa trên nguồn gốc.",
            answer_policy="reuse_previous_evidence",
            confidence=0.95,
            reason_code="USER_DISPUTES_CLAIM",
            source="rule",
        )

    # Transform
    if has_transform:
        task_type = "summarize"
        if any(p in q for p in ("mở rộng", "nói kỹ hơn")):
            task_type = "expand"
        elif any(p in q for p in ("dễ hiểu", "học sinh")):
            task_type = "simplify"
        elif any(p in q for p in ("bảng", "timeline", "format")):
            task_type = "reformat"
        return ChatClassification(
            intent_family="answer_transform",
            task_type=task_type,  # type: ignore[arg-type]
            context_relation="refers_previous_answer",
            resolved_query=None,
            answer_policy="transform_previous_answer",
            confidence=0.95,
            reason_code="TRANSFORM_PREVIOUS_ANSWER",
            source="rule",
        )

    # Follow-up search command is NOT greeting
    if has_followup_search:
        return None

    # Out of scope — only hard non-history (coding, sports, etc.)
    if has_oos and not has_history:
        return _general_conversation(raw, "GENERAL_OUT_OF_SCOPE")

    # Stop
    if _has_any(q, STOP_PHRASES) and _word_count(q) <= 10:
        return ChatClassification(
            intent_family="social",
            task_type="stop",
            context_relation="standalone",
            answer_policy="direct_response",
            confidence=0.95,
            reason_code="SOCIAL_STOP",
            source="rule",
        )

    # Thanks (short)
    if _has_any(q, THANKS_PHRASES) and _word_count(q) <= 8 and not has_history:
        return ChatClassification(
            intent_family="social",
            task_type="thanks",
            context_relation="standalone",
            answer_policy="direct_response",
            confidence=0.98,
            reason_code="SOCIAL_THANKS",
            source="rule",
        )

    # Pure acknowledgement
    q_compact = re.sub(r"[.,!?;:]+", "", q).strip()
    if q_compact in ACK_PHRASES or (_has_any(q, ACK_PHRASES) and _word_count(q) <= 3):
        return ChatClassification(
            intent_family="social",
            task_type="acknowledgement",
            context_relation="standalone",
            answer_policy="direct_response",
            confidence=0.98,
            reason_code="SOCIAL_ACK",
            source="rule",
        )

    # Greeting (short, no question/action)
    if _word_count(q) <= 8:
        q_clean = q
        for p in ".,!?;:":
            q_clean = q_clean.replace(p, " ")
        words = q_clean.split()
        has_greeting = any(
            (kw in q if " " in kw else kw in words) for kw in GREETING_KEYWORDS
        )
        has_question = (
            _has_any(q, FACTUAL_PATTERNS)
            or any(ch.isdigit() for ch in q)
            or "?" in raw
        )
        if has_greeting and not has_question and not has_action:
            return ChatClassification(
                intent_family="social",
                task_type="greeting",
                context_relation="standalone",
                answer_policy="direct_response",
                confidence=0.98,
                reason_code="SOCIAL_GREETING",
                source="rule",
            )

    # OPEN HISTORY DEFAULT: diverse questions → RAG with original text.
    # Only clearly non-history chitchat stays direct_llm (health, daily life, etc.).
    try:
        from app.agents.common.no_hard_block import should_open_rag

        open_rag = should_open_rag(raw)
    except Exception:
        open_rag = _word_count(q) >= 4

    non_history_chat = any(
        p in q
        for p in (
            "nhức đầu",
            "đau bụng",
            "cảm cúm",
            "yêu đương",
            "hẹn hò",
            "tiền lương",
            "xin việc",
            "chán quá",
            "buồn quá",
        )
    )
    if open_rag and not non_history_chat and _word_count(q) >= 3:
        return _open_history_classification(raw, q, "OPEN_HISTORY_RAG")

    # Short non-history small talk → direct LLM
    if _word_count(q) >= 2:
        return _general_conversation(raw, "GENERAL_CONVERSATION")

    return None
