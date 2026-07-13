"""Tests for grounded synthesis fallback and citation validation."""

import unicodedata
from unittest.mock import AsyncMock

import pytest

from app.agents.synthesizer import AnswerSynthesizer
from app.core.exceptions import LLMInvocationError, LLMOutputRejectedError


@pytest.mark.asyncio
async def test_synthesis_does_not_auto_generate_extractive_answer() -> None:
    synthesizer = AnswerSynthesizer()

    result = await synthesizer.synthesize(
            query="Điện Biên Phủ có ý nghĩa gì?",
            intent="factual",
            chunks=[
                {
                    "document_title": "Điện Biên Phủ",
                    "content": "Chiến dịch Điện Biên Phủ kết thúc thắng lợi năm 1954 và tác động lớn tới cục diện đàm phán.",
                }
            ],
    )
    assert result.used_llm is False
    assert result.validation_passed is False
    assert "tóm tắt" in result.answer.lower()


def test_readable_extractive_prefers_relevant_sentences() -> None:
    from app.agents.synthesizer import build_readable_extractive

    answer = build_readable_extractive(
        query="sự kiện điện biên phủ có những gì",
        sources=[
            {
                "citation_key": "S1",
                "content": (
                    "Tuy nhiên, trên đường hành quân về hậu phương, họ xuyên rừng lội suối. "
                    "Chiến dịch Điện Biên Phủ diễn ra từ tháng 3 đến tháng 5 năm 1954. "
                    "Thắng lợi buộc Pháp phải đàm phán tại Hội nghị Genève."
                ),
            },
            {
                "citation_key": "S2",
                "content": (
                    "Quân Pháp sống trong điều kiện khủng khiếp trên diện tích 1 km vuông. "
                    "Ngày 7 tháng 5 năm 1954, tập đoàn cứ điểm Điện Biên Phủ thất thủ."
                ),
            },
        ],
    )
    assert "Tuy nhiên, trên đường hành quân" not in answer
    assert "[S1]" in answer or "[S2]" in answer
    assert answer.count("\n- ") >= 2
    assert "1954" in answer


def test_readable_extractive_filters_wrong_years_and_same_year_entities() -> None:
    from app.agents.synthesizer import build_readable_extractive

    answer = build_readable_extractive(
        query="Hội nghị Genève năm 1954 quy định những gì?",
        sources=[
            {
                "citation_key": "S1",
                "content": (
                    "Hiệp định Genève năm 1954 quy định đình chỉ chiến sự ở Đông Dương "
                    "và lập lại hòa bình."
                ),
            },
            {
                "citation_key": "S2",
                "content": "Năm 1945, nước Việt Nam Dân chủ Cộng hòa được thành lập.",
            },
            {
                "citation_key": "S3",
                "content": "Năm 1968, cuộc Tổng tiến công và nổi dậy Tết Mậu Thân diễn ra.",
            },
            {
                "citation_key": "S4",
                "content": "Năm 1954, chiến dịch Điện Biên Phủ kết thúc thắng lợi.",
            },
            {
                "citation_key": "S5",
                "content": (
                    "Tại Genève, các bên tham dự hội nghị thảo luận việc chấm dứt "
                    "xung đột ở Đông Dương."
                ),
            },
        ],
    )

    assert "Hiệp định Genève năm 1954" in answer
    assert "Tại Genève" in answer
    assert "1945" not in answer
    assert "1968" not in answer
    assert "Điện Biên Phủ" not in answer


def test_readable_extractive_keeps_working_without_explicit_query_year() -> None:
    from app.agents.synthesizer import build_readable_extractive

    answer = build_readable_extractive(
        query="Hội nghị Genève quy định những gì?",
        sources=[
            {
                "citation_key": "S1",
                "content": (
                    "Hiệp định Genève quy định đình chỉ chiến sự ở Đông Dương. "
                    "Hội nghị Genève cũng yêu cầu các bên tôn trọng độc lập, chủ quyền "
                    "và toàn vẹn lãnh thổ."
                ),
            }
        ],
    )

    assert "đình chỉ chiến sự" in answer
    assert "độc lập, chủ quyền" in answer


def test_readable_extractive_matches_unaccented_and_decomposed_entities() -> None:
    from app.agents.synthesizer import build_readable_extractive

    source = "Hiệp định Genève năm 1954 quy định đình chỉ chiến sự ở Đông Dương."
    for query in (
        "Hoi nghi Geneve nam 1954 quy dinh gi?",
        unicodedata.normalize("NFD", "Hội nghị Genève năm 1954 quy định gì?"),
    ):
        answer = build_readable_extractive(
            query=query,
            sources=[{"citation_key": "S1", "content": source}],
        )
        assert source in answer


def test_readable_extractive_matches_unaccented_vietnamese_d() -> None:
    from app.agents.synthesizer import build_readable_extractive

    source = "Đức tham gia Hội nghị Genève để thảo luận các vấn đề quốc tế."
    answer = build_readable_extractive(
        query="Duc",
        sources=[{"citation_key": "S1", "content": source}],
    )

    assert source in answer


def test_yearless_entity_query_rejects_unrelated_dated_sources() -> None:
    from app.agents.synthesizer import build_readable_extractive

    answer = build_readable_extractive(
        query="Hội nghị Genève quy định gì?",
        sources=[
            {
                "citation_key": "S1",
                "content": "Năm 1945, nước Việt Nam Dân chủ Cộng hòa được thành lập.",
            },
            {
                "citation_key": "S2",
                "content": "Năm 1968, cuộc Tổng tiến công Tết Mậu Thân diễn ra.",
            },
        ],
    )

    assert "1945" not in answer
    assert "1968" not in answer
    assert "chưa rút được ý chính đủ rõ" in answer


def test_readable_extractive_does_not_use_unsafe_head_fallback() -> None:
    from app.agents.synthesizer import build_readable_extractive

    answer = build_readable_extractive(
        query="Hội nghị Genève năm 1954 quy định gì?",
        sources=[
            {
                "citation_key": "S1",
                "content": "Năm 1968, cuộc Tổng tiến công và nổi dậy Tết Mậu Thân diễn ra.",
            },
            {
                "citation_key": "S2",
                "content": "Năm 1954, chiến dịch Điện Biên Phủ kết thúc thắng lợi.",
            },
        ],
    )

    assert "1968" not in answer
    assert "Điện Biên Phủ" not in answer
    assert "chưa rút được ý chính đủ rõ" in answer


def test_validation_rejects_uncited_claim_line() -> None:
    synthesizer = AnswerSynthesizer()

    assert synthesizer._validate_answer("Đây là một câu lịch sử dài nhưng không có nguồn trích dẫn rõ ràng.") is not None


def test_validation_accepts_cited_claim_line() -> None:
    synthesizer = AnswerSynthesizer()

    assert synthesizer._validate_answer("Chiến dịch kết thúc năm 1954 theo nguồn được cung cấp. [S1]") is None


def test_validation_rejects_mixed_cited_and_uncited_claim_lines() -> None:
    synthesizer = AnswerSynthesizer()
    answer = (
        "- Chiến dịch Điện Biên Phủ kết thúc năm 1954. [S1]\n"
        "- Hiệp định Genève được ký kết sau chiến thắng. [S2]\n"
        "- Thắng lợi này tạo sức ép quyết định trên bàn đàm phán Genève.\n"
    )

    assert synthesizer._validate_answer(answer) == "claim_without_source_marker"


def test_validation_rejects_short_uncited_factual_bullet() -> None:
    synthesizer = AnswerSynthesizer()

    assert synthesizer._validate_answer("- Pháp đầu hàng.") == "claim_without_source_marker"


def test_validation_rejects_short_uncited_plain_prose_claim() -> None:
    synthesizer = AnswerSynthesizer()
    answer = "- Chiến dịch kết thúc năm 1954. [S1]\nPháp đầu hàng."

    assert synthesizer._validate_answer(answer) == "claim_without_source_marker"


def test_validation_allows_short_heading_before_cited_claim() -> None:
    synthesizer = AnswerSynthesizer()
    answer = "- Kết quả:\n- Pháp đầu hàng tại Điện Biên Phủ. [S1]"

    assert synthesizer._validate_answer(answer) is None


def test_validation_accepts_cited_bullet_lines() -> None:
    """Prompt encourages bullets; validation must not reject bullet-only answers."""
    synthesizer = AnswerSynthesizer()
    answer = (
        "Các điểm chính:\n"
        "- Chiến dịch Điện Biên Phủ kết thúc năm **1954**. [S1]\n"
        "- Thắng lợi buộc Pháp đàm phán tại Genève. [S2]\n"
    )
    assert synthesizer._validate_answer(answer) is None


def test_validation_rejects_uncited_factual_heading() -> None:
    synthesizer = AnswerSynthesizer()
    answer = (
        "# Điện Biên Phủ kết thúc năm 1954\n"
        "- Pháp đàm phán tại Genève. [S1]\n"
    )
    assert synthesizer._validate_answer(answer) == "claim_without_source_marker"


@pytest.mark.asyncio
async def test_provider_failure_is_not_hidden_by_extractive_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingClient:
        async def generate(self, *_args: object, **_kwargs: object) -> str:
            raise RuntimeError("provider connection failed")

    monkeypatch.setattr("app.agents.synthesizer.settings.APP_ENV", "development")
    monkeypatch.setattr("app.services.llm.client.get_llm_client", lambda: FailingClient())

    with pytest.raises(LLMInvocationError) as caught:
        await AnswerSynthesizer().synthesize(
            query="Diễn biến Điện Biên Phủ 1954",
            intent="timeline",
            chunks=[{"content": "Chiến dịch Điện Biên Phủ diễn ra năm 1954."}],
        )

    assert caught.value.details["cause_type"] == "RuntimeError"
    assert "provider connection failed" not in caught.value.public_message


@pytest.mark.asyncio
@pytest.mark.parametrize("light_verify", [False, True])
async def test_invalid_llm_answer_removes_only_uncited_lines(
    monkeypatch: pytest.MonkeyPatch,
    light_verify: bool,
) -> None:
    synthesizer = AnswerSynthesizer()
    invalid_answer = (
        "- Chiến dịch kết thúc năm 1954 theo một nguồn. [S1]\n"
        "- Tuyên bố lịch sử quan trọng này không có citation hợp lệ và chưa được kiểm chứng."
    )
    monkeypatch.setattr(
        synthesizer,
        "_try_llm",
        AsyncMock(return_value=invalid_answer),
    )
    if not light_verify:
        class RejectingVerifier:
            async def verify(self, *_args: object, **_kwargs: object) -> dict[str, str]:
                return {"verified_answer": invalid_answer}

        monkeypatch.setattr(
            "app.services.citation.verifier.CitationVerifier",
            RejectingVerifier,
        )

    result = await synthesizer.synthesize(
        query="Điện Biên Phủ năm 1954 có ý nghĩa gì?",
        intent="factual",
        chunks=[
            {
                "content": "Chiến thắng Điện Biên Phủ năm 1954 tạo bước ngoặt cho đàm phán.",
            }
        ],
        light_verify=light_verify,
    )

    assert result.used_llm is True
    assert result.llm_called is True
    assert result.validation_passed is False
    assert result.failure_reason in {
        "citation_lines_removed",
    }
    assert "[S1]" in result.answer
    assert "Tuyên bố lịch sử quan trọng này" not in result.answer


@pytest.mark.asyncio
async def test_synthesizer_uses_single_outer_verification_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    synthesizer = AnswerSynthesizer()
    monkeypatch.setattr(
        synthesizer,
        "_try_llm",
        AsyncMock(return_value="Một câu trả lời có cấu trúc nhưng chưa được kiểm chứng. [S1]"),
    )

    result = await synthesizer.synthesize(
        query="Điện Biên Phủ năm 1954 có ý nghĩa gì?",
        intent="factual",
        chunks=[
            {
                "content": "Chiến thắng Điện Biên Phủ năm 1954 tạo bước ngoặt cho đàm phán.",
            }
        ],
    )

    assert result.used_llm is True
    assert result.llm_called is True


def test_numeric_citations_are_normalized_to_source_markers() -> None:
    synthesizer = AnswerSynthesizer()
    assert synthesizer._normalize_citation_markers("Sự kiện diễn ra năm 1954. [1]") == (
        "Sự kiện diễn ra năm 1954. [S1]"
    )
