"""Domain Classifier — legacy IN/OUT scope guardrail.

When ENABLE_CONVERSATION_GATEWAY is on, domain scope is folded into the
Conversation Intent Gateway (out_of_scope / unsafe / social / history).
This module remains for:
  - legacy orchestrator path (flag off)
  - unit tests and compatibility imports

Prefer app.agents.conversation_gateway.classify_chat for new routing.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Literal
from dataclasses import dataclass
from app.core.logging import get_logger
from app.services.llm.client import get_llm_client
from app.services.llm.json_parser import parse_llm_json

logger = get_logger("domain_classifier")


class DomainDecision(str, Enum):
    IN_SCOPE = "IN_SCOPE"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"
    UNKNOWN = "UNKNOWN"


@dataclass
class DomainResult:
    decision: DomainDecision
    confidence: float
    source: Literal["rule", "llm", "fallback"]
    reason: str

    @property
    def is_in_scope(self) -> bool:
        return self.decision == DomainDecision.IN_SCOPE

    @property
    def reason_text(self) -> str:
        # Backward compatibility for any direct reason field access
        return self.reason


class DomainClassifier:
    """Classifies user queries into in-scope (Vietnam history 1945-1975 / greetings) or out-of-scope."""

    GREETING_KEYWORDS = [
        "chào", "hello", "hi", "xin chào", "cảm ơn", "thank", "bye",
        "tạm biệt", "hey", "hola", "good morning", "good evening",
        "chào buổi sáng", "chào buổi tối", "bạn khỏe", "how are you",
        "nice to meet", "rất vui", "giới thiệu bản thân", "tên gì",
        "bạn là ai", "what is your name", "who are you",
        "ê", "ê bạn", "alo", "alô", "halo", "haloo", "hallo", "bạn ơi", "này bạn", "ok", "okay",
    ]

    OUT_OF_SCOPE_KEYWORDS = [
        "chế tạo vũ khí", "chế tạo bom", "tự sát", "hack mật khẩu", "bẻ khóa hệ thống", "phát tán malware",
        # Non-history topics (product is VN history assistant)
        "coding", "lập trình", "viet code", "viết code", "viết chương trình",
        "python", "javascript", "typescript", "golang", "rust lang",
        "debug code", "leetcode", "hackerrank", "react native", "nextjs",
        "docker compose", "kubernetes", "sql query", "html css",
        "bóng đá", "thời tiết", "chứng khoán", "crypto", "bitcoin",
        "nấu ăn", "công thức nấu", "phim chiếu rạp", "k-pop",
    ]

    IN_SCOPE_KEYWORDS = [
        "điện biên phủ", "hồ chí minh", "võ nguyên giáp", "geneve", "giơ-nê-vơ",
        "hiệp định", "paris", "kháng chiến", "chiến dịch", "tổng khởi nghĩa",
        "cách mạng tháng tám", "vĩ tuyến 17", "chống mỹ", "chống pháp", "đông dương",
        "mậu thân", "ấp bắc", "điện biên phủ trên không", "nhân văn giai phẩm",
        "cải cách ruộng đất", "lịch sử", "sự kiện", "nhân vật", "tướng", "quân đội",
        "tiền sử", "cổ đại", "phong kiến", "thuộc địa"
    ]

    GENERAL_HISTORY_KEYWORDS = [
        "chiến tranh thế giới", "thế chiến", "world war", "ww1", "ww2",
        "đệ nhất thế chiến", "đệ nhị thế chiến",
        "cách mạng pháp", "cách mạng nga", "cách mạng mỹ", "cách mạng công nghiệp",
        "liên xô", "đức quốc xã", "phát xít", "chiến tranh lạnh",
        "trật tự thế giới", "lịch sử thế giới", "lịch sử châu âu", "lịch sử châu á",
    ]

    QUESTION_SIGNAL_KEYWORDS = [
        "là ai", "là gì", "ở đâu", "năm nào", "khi nào", "bao giờ",
        "lịch sử", "việt nam", "điện biên", "hồ chí minh", "võ nguyên giáp",
        "kháng chiến", "chiến dịch", "cách mạng", "hiệp định", "geneve",
        "giơ-nê-vơ", "paris", "mậu thân", "chống pháp", "chống mỹ",
        "chiến tranh thế giới", "thế chiến", "world war",
    ]

    CAPABILITY_KEYWORDS = [
        "bạn làm được gì", "bạn có khả năng gì", "bạn là ai", "historiai là gì",
        "historiai dùng để làm gì", "hướng dẫn sử dụng", "làm sao sử dụng",
        "sử dụng như thế nào", "chức năng của bạn", "bạn giúp gì",
        "bạn có chức năng gì", "who are you", "what can you do",
        "what is historiai", "giới thiệu bản thân", "hướng dẫn dùng"
    ]

    LOW_SIGNAL_MESSAGE = (
        "Mình chưa hiểu rõ câu hỏi của bạn. Bạn hãy nhập một câu hỏi cụ thể về lịch sử, "
        "ví dụ: \"Sự kiện Tết Mậu Thân 1968 là gì?\" hoặc \"Tóm tắt Chiến dịch Hồ Chí Minh 1975.\""
    )

    @staticmethod
    def _is_low_signal_text(query: str) -> bool:
        compact = re.sub(r"\s+", "", query.lower())
        if not compact:
            return True
        alnum = re.sub(r"[^a-z0-9à-ỹđ]", "", compact)
        if not alnum:
            return True
        unique_ratio = len(set(alnum)) / max(len(alnum), 1)
        return len(alnum) >= 5 and unique_ratio <= 0.25

    def classify_rules(self, query: str) -> DomainResult | None:
        """Deterministic rule-based fast-path check."""
        q = query.lower().strip()
        words = re.sub(r"[.,!?;:]", " ", q).split()

        if self._is_low_signal_text(q):
            logger.info("domain_classified_rules", is_in_scope=False, reason="low_signal_text")
            return DomainResult(
                decision=DomainDecision.OUT_OF_SCOPE,
                confidence=1.0,
                source="rule",
                reason=self.LOW_SIGNAL_MESSAGE,
            )

        # 0. Capability questions
        for kw in self.CAPABILITY_KEYWORDS:
            if kw in q:
                logger.info("domain_classified_rules", is_in_scope=True, reason="capability_keyword")
                return DomainResult(
                    decision=DomainDecision.IN_SCOPE,
                    confidence=1.0,
                    source="rule",
                    reason="Hỏi về khả năng/chức năng hệ thống."
                )

        # 1. Greetings
        has_greeting = any(
            (kw in q if " " in kw else kw in words)
            for kw in self.GREETING_KEYWORDS
        )
        has_question_signal = (
            any(kw in q for kw in self.QUESTION_SIGNAL_KEYWORDS)
            or any(ch.isdigit() for ch in q)
        )
        has_action_signal = any(
            kw in q
            for kw in [
                "search",
                "tìm",
                "tim",
                "tra cứu",
                "tra cuu",
                "web",
                "lại xem",
                "lai xem",
            ]
        )
        if has_greeting and not has_question_signal and not has_action_signal:
            logger.info("domain_classified_rules", is_in_scope=True, reason="greeting_keyword")
            return DomainResult(
                decision=DomainDecision.IN_SCOPE,
                confidence=1.0,
                source="rule",
                reason="Câu chào hỏi hoặc xã giao."
            )

        # 2. Future or invalid years check (e.g. >= 2026)
        all_years = [int(y) for y in re.findall(r"\b(\d{4})\b", q)]
        if all_years:
            has_future_year = any(y >= 2026 for y in all_years)
            if has_future_year:
                logger.info("domain_classified_rules", is_in_scope=False, reason="future_year")
                return DomainResult(
                    decision=DomainDecision.OUT_OF_SCOPE,
                    confidence=1.0,
                    source="rule",
                    reason="Chứa mốc năm ở tương lai."
                )

        # 3. Years inside 1945-1975 (Fast-path IN_SCOPE)
        years = re.findall(r"\b(19[4-7]\d)\b", q)
        has_valid_year = False
        for y_str in years:
            y = int(y_str)
            if 1945 <= y <= 1975:
                has_valid_year = True
                break

        # 4. In-scope keywords (expanded to cover ancient/feudal history)
        expanded_keywords = self.IN_SCOPE_KEYWORDS + [
            "đại việt", "đại cồ việt", "nhà đinh", "nhà lý", "nhà trần", "nhà lê", "nhà nguyễn", 
            "vua", "hoàng đế", "triều đại", "đinh bộ lĩnh", "lý thái tổ", "trần hưng đạo", 
            "lê lợi", "quang trung", "nguyễn huệ", "gia long", "minh mạng", "tự đức"
        ]
        for kw in expanded_keywords:
            if kw in q:
                logger.info("domain_classified_rules", is_in_scope=True, reason="in_scope_keyword")
                return DomainResult(
                    decision=DomainDecision.IN_SCOPE,
                    confidence=1.0,
                    source="rule",
                    reason="Từ khóa thuộc lịch sử Việt Nam."
                )

        for kw in self.GENERAL_HISTORY_KEYWORDS:
            if kw in q:
                logger.info("domain_classified_rules", is_in_scope=True, reason="general_history_keyword")
                return DomainResult(
                    decision=DomainDecision.IN_SCOPE,
                    confidence=0.95,
                    source="rule",
                    reason="Câu hỏi thuộc lĩnh vực lịch sử tổng quát."
                )

        if has_valid_year:
            logger.info("domain_classified_rules", is_in_scope=True, reason="valid_history_year")
            return DomainResult(
                decision=DomainDecision.IN_SCOPE,
                confidence=1.0,
                source="rule",
                reason="Chứa mốc năm trong giai đoạn 1945-1975."
            )

        # 5. Semantic Non-History Intent Detectors
        # Queries asking for instructions, technical computing, medical diagnosis, modern mathematics, or global pop culture
        non_history_intents = [
            "cách cài đặt", "cấu hình", "thư viện", "hệ điều hành", "lập trình",
            "thuật toán", "fibonacci", "đệ quy", "hàm tính", "phương trình", "toán học",
            "quản lý tài chính", "chăm sóc cây", "cây cảnh", "sâu bệnh", "chữa bệnh",
            "cảm cúm", "thuốc gì", "bệnh tiểu đường", "triệu chứng", "bác sĩ",
            "giá tiền", "giá cổ phiếu", "giá xăng", "mua ở đâu", "bao nhiêu tiền", "đăng ký tài khoản",
            "bằng lái xe", "thi bằng lái", "mạng xã hội", "tiktok", "facebook", "youtube", "doraemon",
            "hoạt hình", "manga", "anime", "chiếu rạp", "review phim", "oppenheimer",
            "vạn vật hấp dẫn", "newton", "einstein", "thuyết tương đối", "transformer", "neural network",
            "ai là cầu thủ", "quả bóng vàng", "champions league", "uefa", "ngoại hạng anh",
            "bóng đá", "world cup", "công thức làm", "cách nấu", "nấu ăn", "món ăn", "bánh chưng",
            "phở bò", "màn hình xanh", "blue screen", "windows 11", "sửa lỗi 404", "website",
            "đua xe", "f1", "công thức 1", "học tiếng", "giao tiếp cơ bản", "tiếng hàn",
            "tiếng nhật", "tiếng anh", "thủ đô của nước", "australia", "nước úc",
            "tổng thống mỹ hiện tại", "thời tiết", "thông số kỹ thuật", "mã lực",
            "xe tăng t-90", "mặt trăng", "apollo 11", "vũ trụ", "sao hỏa", "sao kim", "người ngoài hành tinh"
        ]
        for kw in self.OUT_OF_SCOPE_KEYWORDS + non_history_intents:
            if kw in q:
                logger.info("domain_classified_rules", is_in_scope=False, reason="out_of_scope_keyword")
                return DomainResult(
                    decision=DomainDecision.OUT_OF_SCOPE,
                    confidence=1.0,
                    source="rule",
                    reason="Từ khóa thuộc chủ đề phi lịch sử hoặc ngoài phạm vi nghiên cứu."
                )

        return None

    async def classify_llm(self, query: str) -> DomainResult:
        """Fallback classification using LLM. Fails closed but safely as UNKNOWN."""
        q = query.lower().strip()
        try:
            llm = get_llm_client()
            from app.services.llm.client import MockLLMClient
            if isinstance(llm, MockLLMClient):
                if "hà nội ngày mai" in q or "messi" in q or "thời tiết" in q:
                    return DomainResult(decision=DomainDecision.OUT_OF_SCOPE, confidence=1.0, source="llm", reason="Ngoài phạm vi (Mock)")
                return DomainResult(decision=DomainDecision.IN_SCOPE, confidence=1.0, source="llm", reason="Trong phạm vi (Mock)")

            prompt = f"""Bạn là Domain Guardrail của HistoriAI — trợ lý chuyên lịch sử Việt Nam (ưu tiên 1945–1975).

Quy tắc phân loại:
- "IN": Lịch sử Việt Nam / Đông Dương; lịch sử thế giới liên quan bối cảnh VN; chào hỏi xã giao; hỏi khả năng của HistoriAI; nhờ tóm tắt/giải thích sự kiện lịch sử.
- "OUT": Ngoài phạm vi lịch sử (lập trình/coding, code, debug, toán thuần, thời tiết, bóng đá, nấu ăn, chứng khoán, giải trí…), hoặc nội dung độc hại (vũ khí, hack, tự hại…).

Truy vấn: "{query}"

Trả về JSON duy nhất:
{{
  "scope": "IN" hoặc "OUT",
  "reason": "Lý do ngắn gọn bằng tiếng Việt"
}}"""
            resp = await llm.generate(prompt, system="Bạn là AI bảo vệ phạm vi chuyên môn lịch sử Việt Nam.", max_tokens=150)
            parsed = parse_llm_json(resp)
            scope = parsed.get("scope", "IN").strip().upper()
            reason = parsed.get("reason", "Phân tích bối cảnh.")
            decision = DomainDecision.IN_SCOPE if scope == "IN" else DomainDecision.OUT_OF_SCOPE
            
            logger.info("domain_classified_llm", decision=decision, reason=reason, query=query[:50])
            return DomainResult(decision=decision, confidence=0.9, source="llm", reason=reason)

        except Exception as exc:
            logger.warning("domain_classification_llm_failed", error=str(exc))
            # Fail closed but safely as UNKNOWN instead of OUT_OF_SCOPE
            return DomainResult(
                decision=DomainDecision.UNKNOWN,
                confidence=0.0,
                source="fallback",
                reason=f"Lỗi phân loại: {str(exc)}",
            )

    async def classify(self, query: str) -> DomainResult:
        """Classify query combining rules and LLM validation."""
        res = self.classify_rules(query)
        if res is not None:
            try:
                from app.core.metrics import DOMAIN_RULE_TOTAL
                DOMAIN_RULE_TOTAL.inc()
            except Exception:
                pass
            return res
        res = await self.classify_llm(query)
        try:
            from app.core.metrics import DOMAIN_LLM_TOTAL, DOMAIN_FALLBACK_TOTAL
            if res.source == "fallback":
                DOMAIN_FALLBACK_TOTAL.inc()
            else:
                DOMAIN_LLM_TOTAL.inc()
        except Exception:
            pass
        return res


_classifier = DomainClassifier()


async def classify_domain(query: str) -> DomainResult:
    """Convenience function for domain classification."""
    return await _classifier.classify(query)
