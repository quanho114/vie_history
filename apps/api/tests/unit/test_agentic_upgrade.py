"""Unit tests for latency-aware Adaptive V2 upgrades (grade, subgoals, fast path, repair)."""

from __future__ import annotations

import pytest

from app.agents.v2.budgets import get_mode_budget, normalize_execution_mode
from app.agents.v2.evidence_builder import build_evidence_ledger
from app.agents.v2.evidence_grade import grade_evidence, rule_rewrite_query
from app.agents.v2.evaluator import evaluate_claims, should_publish, should_publish_light
from app.agents.v2.repair import apply_local_repair, create_repair_plan
from app.agents.v2.research_agent import plan_research
from app.agents.v2.subgoals import decompose_subgoals, score_subgoal_coverage
from app.agents.v2.tool_executor import ToolExecutor
from app.agents.v2.workflow import build_agent_graph


def test_normalize_modes_frozen_three() -> None:
    assert normalize_execution_mode("fast_rag") == "fast"
    assert normalize_execution_mode("agentic") == "adaptive"
    assert normalize_execution_mode("deep_research") == "deep"
    assert get_mode_budget("fast")["max_tool_calls"] == 1
    assert get_mode_budget("adaptive")["max_repair_attempts"] == 1


def test_subgoal_compare_decomposition() -> None:
    goals = decompose_subgoals("So sánh chiến thuật nhà Trần và Tây Sơn")
    assert len(goals) >= 3
    assert any("Trần" in g or "trần" in g.lower() for g in goals)
    assert any("Tây Sơn" in g or "tây sơn" in g.lower() for g in goals)


def test_subgoal_causal_decomposition() -> None:
    goals = decompose_subgoals("Tại sao Pháp thất bại ở Điện Biên Phủ?")
    assert len(goals) == 3
    assert any("Nguyên nhân" in g for g in goals)


def test_evidence_grade_correct_and_incorrect() -> None:
    good = [
        {
            "content": "Chiến thắng Điện Biên Phủ năm 1954 là mốc lịch sử.",
            "rerank_score": 0.9,
            "section_path": ["Điện Biên Phủ"],
        }
    ]
    bad = [{"content": "Thời tiết hôm nay nắng đẹp.", "rerank_score": 0.05}]
    g1 = grade_evidence("Điện Biên Phủ năm nào?", good)
    g2 = grade_evidence("Điện Biên Phủ năm nào?", bad)
    assert g1["evidence_grade"] == "Correct"
    assert g2["evidence_grade"] == "Incorrect"


def test_evidence_grade_rejects_cross_era_distractors_per_item() -> None:
    evidence = [
        {
            "content": "Hiệp định Genève năm 1954 lập lại hòa bình ở Đông Dương.",
            "rerank_score": 0.91,
        },
        {
            "content": "Cách mạng tháng Tám năm 1945 dẫn tới sự ra đời của nước Việt Nam Dân chủ Cộng hòa.",
            "rerank_score": 0.95,
        },
        {
            "content": "Tổng tiến công và nổi dậy Tết Mậu Thân năm 1968 tạo bước ngoặt của cuộc kháng chiến.",
            "rerank_score": 0.94,
        },
    ]

    grade = grade_evidence("Ý nghĩa của Hiệp định Genève năm 1954?", evidence)

    assert grade["evidence_grade"] == "Correct"
    assert grade["relevant_items"] == [evidence[0]]
    assert [item["item"] for item in grade["rejected_items"]] == evidence[1:]
    assert all(item["reason"] == "year_conflict" for item in grade["rejected_items"])


def test_evidence_grade_rejects_same_year_different_entity_distractor() -> None:
    geneva = {
        "content": "Nội dung cốt lõi của Hiệp định Giơ-ne-vơ là đình chỉ chiến sự ở Đông Dương.",
        "rerank_score": 0.89,
    }
    dien_bien_phu = {
        "content": (
            "Nội dung cốt lõi của một hiệp định trong lịch sử Việt Nam năm 1954 "
            "được đặt trong bối cảnh chiến thắng Điện Biên Phủ."
        ),
        "rerank_score": 0.96,
    }

    grade = grade_evidence("Nội dung cốt lõi của Hiệp định Genève năm 1954?", [geneva, dien_bien_phu])

    assert grade["relevant_items"] == [geneva]
    assert grade["rejected_items"] == [
        {"item": dien_bien_phu, "reason": "subject_mismatch"}
    ]


def test_evidence_grade_requires_distinctive_multi_token_coverage() -> None:
    relevant = {
        "content": "Nguyên nhân chiến thắng Điện Biên Phủ gồm sự chỉ huy và hậu cần.",
        "rerank_score": 0.88,
    }
    generic_overlap = {
        "content": "Chiến thắng Bạch Đằng là một mốc lớn của lịch sử dân tộc.",
        "rerank_score": 0.97,
    }

    grade = grade_evidence("Nguyên nhân chiến thắng Điện Biên Phủ?", [relevant, generic_overlap])

    assert grade["relevant_items"] == [relevant]
    assert grade["rejected_items"] == [
        {"item": generic_overlap, "reason": "subject_mismatch"}
    ]


def test_evidence_grade_rejects_location_query_without_location_evidence() -> None:
    grade = grade_evidence(
        "Nạn đói năm 1945 xảy ra chủ yếu ở miền nào của Việt Nam?",
        [
            {
                "content": "Từ tháng 10 năm 1944 đến tháng 5 năm 1945, nạn đói làm 2 triệu người chết.",
                "rerank_score": 0.96,
            }
        ],
    )

    assert grade["evidence_grade"] == "Incorrect"


def test_ledger_filters_cross_era_candidates_but_keeps_same_subject_context() -> None:
    candidates = [
        {
            "document_id": "geneva-1954",
            "chunk_id": "c1",
            "content": "Hiệp định Genève năm 1954 lập lại hòa bình ở Đông Dương.",
            "rerank_score": 0.91,
        },
        {
            "document_id": "geneva-context",
            "chunk_id": "c2",
            "content": "Các điều khoản của Hiệp định Genève quy định đình chỉ chiến sự và chuyển quân tập kết.",
            "rerank_score": 0.88,
        },
        {
            "document_id": "revolution-1945",
            "chunk_id": "c3",
            "content": "Cách mạng tháng Tám năm 1945 khai sinh nước Việt Nam Dân chủ Cộng hòa.",
            "rerank_score": 0.96,
        },
        {
            "document_id": "tet-1968",
            "chunk_id": "c4",
            "content": "Tổng tiến công Tết Mậu Thân năm 1968 tạo ra một bước ngoặt lớn.",
            "rerank_score": 0.95,
        },
    ]
    tool_results = [
        {"tool_name": "hybrid_search", "status": "success", "data": candidates}
    ]

    update = build_evidence_ledger(
        tool_results,
        [],
        ["Ý nghĩa của Hiệp định Genève năm 1954"],
        query="Ý nghĩa của Hiệp định Genève năm 1954?",
    )

    assert [item["document_id"] for item in update["evidence_ledger"]] == [
        "geneva-1954",
        "geneva-context",
    ]
    assert [item["item"]["document_id"] for item in update["rejected_items"]] == [
        "revolution-1945",
        "tet-1968",
    ]


def test_ledger_filters_unrelated_items_already_in_existing_ledger() -> None:
    existing = [
        {
            "document_id": "geneva-context",
            "chunk_id": "c1",
            "content": "Các điều khoản của Hiệp định Giơ-ne-vơ quy định việc đình chỉ chiến sự.",
            "rerank_score": 0.88,
            "content_hash": "a" * 64,
        },
        {
            "document_id": "dien-bien-phu-1954",
            "chunk_id": "c2",
            "content": (
                "Nội dung cốt lõi của một hiệp định trong lịch sử Việt Nam năm 1954 "
                "được đặt trong bối cảnh chiến thắng Điện Biên Phủ."
            ),
            "rerank_score": 0.95,
            "content_hash": "b" * 64,
        },
    ]

    update = build_evidence_ledger(
        [],
        existing,
        ["Nội dung cốt lõi của Hiệp định Genève năm 1954"],
        query="Nội dung cốt lõi của Hiệp định Genève năm 1954?",
    )

    assert [item["document_id"] for item in update["evidence_ledger"]] == ["geneva-context"]
    assert update["rejected_items"] == [
        {"item": existing[1], "reason": "subject_mismatch"}
    ]


def test_ledger_skips_oversized_candidate_and_keeps_later_candidate() -> None:
    oversized = "Điện Biên Phủ " + "x " * 8000
    tool_results = [
        {
            "tool_name": "hybrid_search",
            "status": "success",
            "data": [
                {"document_id": "large", "chunk_id": "c1", "content": oversized},
                {
                    "document_id": "valid",
                    "chunk_id": "c2",
                    "content": "Điện Biên Phủ là chiến thắng quyết định.",
                    "rerank_score": 0.9,
                },
            ],
        }
    ]

    update = build_evidence_ledger(tool_results, [], ["Điện Biên Phủ"], query="Điện Biên Phủ")

    assert [item["document_id"] for item in update["evidence_ledger"]] == ["valid"]


def test_ledger_evidence_ids_include_document_and_chunk_identity() -> None:
    shared_content = "Hiệp định Genève quy định đình chỉ chiến sự."
    tool_results = [
        {
            "tool_name": "hybrid_search",
            "status": "success",
            "data": [
                {"document_id": "d1", "chunk_id": "c1", "content": shared_content},
                {"document_id": "d2", "chunk_id": "c2", "content": shared_content},
            ],
        }
    ]

    first = build_evidence_ledger(tool_results, [], ["Hiệp định Genève"], query="Hiệp định Genève")
    second = build_evidence_ledger(tool_results, [], ["Hiệp định Genève"], query="Hiệp định Genève")
    ids = [item["evidence_id"] for item in first["evidence_ledger"]]

    assert len(ids) == len(set(ids)) == 2
    assert ids == [item["evidence_id"] for item in second["evidence_ledger"]]


def test_ledger_generated_citation_keys_avoid_existing_and_assigned_collisions() -> None:
    existing = [
        {
            "document_id": "existing",
            "chunk_id": "c0",
            "content": "Hiệp định Genève là một văn kiện quốc tế.",
            "content_hash": "a" * 64,
            "citation_key": "S2",
        }
    ]
    tool_results = [
        {
            "tool_name": "hybrid_search",
            "status": "success",
            "data": [
                {"document_id": "d1", "chunk_id": "c1", "content": "Điều khoản Genève thứ nhất."},
                {"document_id": "d2", "chunk_id": "c2", "content": "Điều khoản Genève thứ hai."},
            ],
        }
    ]

    update = build_evidence_ledger(tool_results, existing, ["Hiệp định Genève"], query="Hiệp định Genève")
    keys = [item["citation_key"] for item in update["evidence_ledger"]]

    assert keys == ["S2", "S1", "S3"]
    assert len(keys) == len(set(keys))


def test_rule_rewrite_appends_year() -> None:
    out = rule_rewrite_query("Điện Biên Phủ năm 1954", "chiến dịch Điện Biên Phủ")
    assert "1954" in out


def test_ledger_tracks_subgoal_coverage_not_blind_cover() -> None:
    tool_results = [
        {
            "call_id": "1",
            "tool_name": "hybrid_search",
            "status": "success",
            "data": [
                {
                    "document_id": "d1",
                    "chunk_id": "c1",
                    "content": "Chiến thuật nhà Trần dùng thủy binh và vườn không nhà trống.",
                    "score": 0.8,
                    "rerank_score": 0.7,
                }
            ],
            "duration_ms": 1,
            "error_code": None,
        }
    ]
    questions = [
        "Chiến thuật / đặc điểm của nhà Trần",
        "Chiến thuật / đặc điểm của Tây Sơn",
        "Điểm giống và khác giữa nhà Trần và Tây Sơn",
    ]
    update = build_evidence_ledger(tool_results, [], questions, query="So sánh nhà Trần và Tây Sơn")
    assert "Chiến thuật / đặc điểm của nhà Trần" in update["covered_questions"]
    assert "Chiến thuật / đặc điểm của Tây Sơn" in update["information_gaps"]
    assert update["evidence_sufficient"] is False


def test_research_policy_corrective_hop_on_ambiguous() -> None:
    state = {
        "original_query": "Điện Biên Phủ",
        "active_query": "Điện Biên Phủ",
        "execution_mode": "adaptive",
        "research_questions": ["Điện Biên Phủ"],
        "information_gaps": [],
        "covered_questions": ["Điện Biên Phủ"],
        "evidence_ledger": [{"content": "x", "rerank_score": 0.2, "content_hash": "a" * 64}],
        "evidence_grade": "Ambiguous",
        "research_round": 1,
        "tool_call_count": 1,
        "corrective_hop_used": False,
        "evidence_sufficient": False,
    }
    decision = plan_research(state)
    assert decision["next_action"] == "call_tools"
    assert decision.get("corrective_hop_used") is True


def test_budget_exhaustion_composes_relevant_partial_evidence() -> None:
    decision = plan_research(
        {
            "original_query": "Nội dung Hiệp định Genève 1954",
            "active_query": "Nội dung Hiệp định Genève 1954",
            "execution_mode": "adaptive",
            "research_questions": ["Nội dung", "Ý nghĩa"],
            "information_gaps": ["Ý nghĩa"],
            "evidence_ledger": [{"content": "Hiệp định Genève năm 1954", "rerank_score": 0.3}],
            "evidence_grade": "Ambiguous",
            "research_round": 2,
            "tool_call_count": 2,
        }
    )
    assert decision["next_action"] == "compose"
    assert decision["partial_evidence"] is True


def test_budget_exhaustion_abstains_on_incorrect_evidence() -> None:
    decision = plan_research(
        {
            "original_query": "Hiệp định Genève 1954",
            "active_query": "Hiệp định Genève 1954",
            "execution_mode": "adaptive",
            "research_questions": ["Hiệp định Genève 1954"],
            "information_gaps": ["Hiệp định Genève 1954"],
            "evidence_ledger": [{"content": "Tết Mậu Thân 1968"}],
            "evidence_grade": "Incorrect",
            "research_round": 2,
            "tool_call_count": 2,
        }
    )
    assert decision["next_action"] == "abstain"


def test_apply_local_repair_strips_and_rebuilds() -> None:
    draft = "Sự kiện năm 1954 [S1].\nClaim sai không có nguồn."
    unsupported = [{"text": "Claim sai không có nguồn", "status": "unsupported"}]
    evidence = [{"content": "Năm 1954 Điện Biên Phủ.", "citation_key": "S1"}]
    repaired = apply_local_repair(draft, unsupported, evidence)
    assert "Claim sai" not in repaired
    assert "1954" in repaired or "S1" in repaired


def test_evaluator_light_vs_full_entity_boost() -> None:
    evidence = [
        {
            "citation_key": "S1",
            "content": "Vo Nguyen Giap chi huy Dien Bien Phu nam 1954.",
            "content_hash": "h" * 64,
            "evidence_id": "ev-1",
        }
    ]
    claims = [
        {
            "text": "Vo Nguyen Giap chi huy Dien Bien Phu nam 1954",
            "importance": "critical",
            "citation_keys": ["S1"],
        }
    ]
    _, full = evaluate_claims(claims, evidence, mode="full")
    _, light = evaluate_claims(claims, evidence, mode="light")
    assert full["unsupported_critical_count"] == 0
    assert light["unsupported_critical_count"] == 0


def test_adaptive_gate_accepts_repaired_five_of_six_citation_coverage() -> None:
    assert should_publish(
        {
            "citation_validity": True,
            "provenance_validity": True,
            "citation_coverage": 5 / 6,
            "weighted_claim_support": 0.9375,
            "unsupported_critical_count": 0,
            "contradiction_count": 0,
        }
    ) is True


def test_claim_extraction_keeps_factual_markdown_headings() -> None:
    from app.agents.v2.fast_path import _extract_claims as extract_fast_claims
    from app.agents.v2.workflow import _extract_claims as extract_workflow_claims

    answer = "# Điện Biên Phủ kết thúc năm 1954 [S1]\n## Ý nghĩa:"
    for extractor in (extract_fast_claims, extract_workflow_claims):
        claims = extractor(answer)
        assert len(claims) == 1
        assert claims[0]["citation_keys"] == ["S1"]
        assert "1954" in claims[0]["text"]


@pytest.mark.asyncio
async def test_fast_path_abstains_on_incorrect_grade() -> None:
    from app.agents.v2.fast_path import run_fast_grounded

    async def search(arguments):
        return [{"document_id": "d", "chunk_id": "c", "content": "Thoi tiet dep.", "score": 0.01}]

    async def compose(q, evidence):
        return "Nam 1999 [S1]."

    state = await run_fast_grounded("Dien Bien Phu nam nao?", hybrid_search=search, compose=compose)
    assert state["termination_reason"] == "abstained_low_evidence_grade"
    assert state["run_metrics"]["tool_call_count"] == 1


@pytest.mark.asyncio
async def test_workflow_subgoals_and_metrics() -> None:
    async def search(arguments):
        q = str(arguments.get("query", ""))
        return [
            {
                "document_id": "doc-1",
                "chunk_id": "chunk-1",
                "content": f"Tai lieu ve {q}. Dien Bien Phu nam 1954.",
                "score": 0.9,
                "rerank_score": 0.88,
            }
        ]

    async def composer(query, evidence):
        return "Dien Bien Phu dien ra nam 1954 [S1]."

    async def source_reader(evidence):
        return evidence["content"]

    graph = build_agent_graph(
        executor=ToolExecutor({"hybrid_search": search}),
        composer=composer,
        source_reader=source_reader,
    )
    result = await graph.ainvoke(
        {
            "original_query": "Dien Bien Phu nam nao?",
            "active_query": "Dien Bien Phu nam nao?",
            "execution_mode": "adaptive",
        }
    )
    assert result.get("run_metrics")
    assert result["run_metrics"]["tool_call_count"] >= 1
    assert result.get("final_answer")
    assert "1954" in result["final_answer"] or result["termination_reason"]


@pytest.mark.asyncio
async def test_web_tool_respects_flag_off(monkeypatch) -> None:
    from app.agents.v2.web_tool import web_search_tool
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH_FALLBACK", False)
    assert await web_search_tool({"query": "Điện Biên Phủ"}) == []


def test_retrieval_cache_key_stable() -> None:
    from app.services.cache.retrieval_cache import _retrieval_cache_key

    a = _retrieval_cache_key("Hello World", None, 5)
    b = _retrieval_cache_key("hello   world", None, 5)
    assert a == b
    assert a.startswith("historiai:v2:retrieval:")


def test_local_repair_removes_only_contextual_claim_and_preserves_citation() -> None:
    draft = (
        "Chiến dịch bắt đầu ngày 13/3/1954 [S1]. "
        "Sự kiện này làm thay đổi toàn bộ trật tự thế giới."
    )
    repaired = apply_local_repair(
        draft,
        [
            {
                "claim_id": "c2",
                "section_id": "section-1",
                "text": "Sự kiện này làm thay đổi toàn bộ trật tự thế giới",
                "importance": "contextual",
                "status": "unsupported",
                "suggested_action": "remove",
            }
        ],
        [],
    )

    assert repaired == "Chiến dịch bắt đầu ngày 13/3/1954 [S1]."


def test_local_repair_keeps_unaffected_section_and_its_citation() -> None:
    draft = "Mốc đúng [S1].\nBối cảnh không có nguồn [S2].\nKết luận đúng [S3]."
    repaired = apply_local_repair(
        draft,
        [
            {
                "claim_id": "c2",
                "section_id": "section-2",
                "text": "Bối cảnh không có nguồn",
                "importance": "contextual",
                "status": "unsupported",
                "suggested_action": "remove",
            }
        ],
        [],
    )

    assert repaired == "Mốc đúng [S1].\nKết luận đúng [S3]."


def test_critical_claim_cannot_be_masked_by_contextual_support() -> None:
    claims, result = evaluate_claims(
        [
            {
                "text": "Chiến dịch bắt đầu năm 1955.",
                "importance": "critical",
                "citation_keys": ["S1"],
            },
            {
                "text": "Chiến dịch có ý nghĩa lớn.",
                "importance": "contextual",
                "citation_keys": ["S1"],
            },
        ],
        [
            {
                "citation_key": "S1",
                "evidence_id": "e1",
                "content": "Chiến dịch bắt đầu năm 1954 và có ý nghĩa lớn.",
                "content_hash": "x",
            }
        ],
    )

    assert claims[0]["status"] == "contradicted"
    assert result["unsupported_critical_count"] == 1
    assert should_publish(result) is False


@pytest.mark.asyncio
async def test_workflow_reverifies_after_local_repair() -> None:
    async def search_tool(arguments):
        return [
            {
                "document_id": "doc-1",
                "chunk_id": "chunk-1",
                "content": "Chien thang Dien Bien Phu dien ra nam 1954.",
                "score": 0.95,
                "rerank_score": 0.9,
            }
        ]

    async def composer(query, evidence):
        return "Chien thang Dien Bien Phu dien ra nam 1954 [S1].\nClaim sai khong co nguon."

    async def source_reader(evidence):
        return evidence["content"]

    graph = build_agent_graph(
        executor=ToolExecutor({"hybrid_search": search_tool}),
        composer=composer,
        source_reader=source_reader,
    )
    result = await graph.ainvoke(
        {
            "original_query": "Dien Bien Phu nam nao?",
            "active_query": "Dien Bien Phu nam nao?",
            "execution_mode": "adaptive",
            "research_round": 0,
            "tool_call_count": 0,
            "repair_attempts": 0,
            "evidence_ledger": [],
            "trace": [],
        }
    )

    assert result["repair_attempts"] == 1
    assert "Claim sai" not in result["final_answer"]
    assert result["termination_reason"] in {
        "post_repair_quality_gate_passed",
        "quality_gate_passed",
        "extractive_fallback",
    }
