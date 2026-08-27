"""Tests for the frozen benchmark v4 manifest protocol."""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[4]))

from scripts.build_benchmark_v4 import assign_stratified_splits, build_manifest
from scripts.eval_retrieval_v4 import load_manifest, query_metrics


def _questions() -> list[dict]:
    return [
        {
            "id": f"q{index}",
            "question": f"Question {index}",
            "category": "fact_lookup" if index < 5 else "multihop_reasoning",
            "corpus_grounded": True,
            "expected_sources": ["Target"],
        }
        for index in range(10)
    ]


def test_split_is_deterministic_and_stratified() -> None:
    first = assign_stratified_splits(_questions(), seed=7, test_fraction=0.2)
    second = assign_stratified_splits(_questions(), seed=7, test_fraction=0.2)

    assert first == second
    assert sum(split == "test" for split in first.values()) == 2
    assert set(first.values()) == {"dev", "test"}


def test_manifest_resolves_only_exact_titles_to_document_ids(tmp_path: Path) -> None:
    dataset_path = tmp_path / "dataset.json"
    dataset_path.write_text('{"questions": []}', encoding="utf-8")
    dataset = {"questions": _questions()}
    catalog = [{"id": "doc-1", "title": "Target"}]

    manifest = build_manifest(dataset, dataset_path, catalog, seed=7, test_fraction=0.2)

    assert manifest["status"] == "draft_silver_qrels"
    assert all(
        case["qrels"]["silver_relevant_document_ids"] == ["id:doc-1"]
        for case in manifest["cases"]
    )
    assert all(case["qrels"]["human_reviewed"] is False for case in manifest["cases"])


def test_manifest_keeps_unmatched_sources_visible_for_review(tmp_path: Path) -> None:
    dataset_path = tmp_path / "dataset.json"
    dataset_path.write_text('{"questions": []}', encoding="utf-8")
    dataset = {"questions": [_questions()[0] | {"expected_sources": ["Missing"]}]}

    manifest = build_manifest(dataset, dataset_path, [], seed=7, test_fraction=0.2)

    assert manifest["cases"][0]["qrels"]["silver_relevant_document_ids"] == []
    assert manifest["cases"][0]["qrels"]["unmatched_expected_sources"] == ["Missing"]


def test_v4_metrics_use_document_ids_and_load_requested_split(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        '{"cases": [{"id": "q1", "question": "Q", "category": "fact_lookup", '
        '"difficulty": "easy", "split": "test", "qrels": '
        '{"silver_relevant_document_ids": ["id:doc-1"], '
        '"unmatched_expected_sources": []}}]}',
        encoding="utf-8",
    )

    cases = load_manifest(manifest_path, "test")

    assert cases[0].qrel_ids == frozenset({"id:doc-1"})
    assert query_metrics([0, 1], 1)["hit_rate_at_5"] == 1.0
