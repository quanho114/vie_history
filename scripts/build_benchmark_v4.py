#!/usr/bin/env python3
"""Build a frozen, document-ID based benchmark manifest.

The source dataset contains silver expected titles. This builder resolves only
exact normalized title matches against the current PostgreSQL catalog and keeps
unmatched labels visible for human review. It never uses fuzzy matching and
never mutates the source dataset.

Examples:
    python scripts/build_benchmark_v4.py
    python scripts/build_benchmark_v4.py --output /tmp/benchmark_v4.json
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "apps" / "api"))

DEFAULT_DATASET = PROJECT_ROOT / "evals" / "golden_dataset_v2.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "evals" / "benchmark_v4_manifest.json"
DEFAULT_SPLIT_SEED = 20260827
DEFAULT_TEST_FRACTION = 0.20


def normalize_title(value: str) -> str:
    """Normalize punctuation/case for exact title matching only."""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold().strip()
    text = re.sub(r"^(?:wikipedia|sgk\s*\d+)\s*:\s*", "", text)
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def dataset_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assign_stratified_splits(
    questions: list[dict[str, Any]],
    seed: int = DEFAULT_SPLIT_SEED,
    test_fraction: float = DEFAULT_TEST_FRACTION,
) -> dict[str, str]:
    """Assign deterministic dev/test splits independently within categories."""
    if not 0 < test_fraction < 1:
        raise ValueError("test_fraction must be between 0 and 1")

    by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for question in questions:
        if bool(question.get("corpus_grounded", True)):
            by_category[str(question.get("category", "unknown"))].append(question)

    assignments: dict[str, str] = {}
    for category, category_questions in sorted(by_category.items()):
        ranked = sorted(
            category_questions,
            key=lambda item: hashlib.sha256(
                f"{seed}:{category}:{item.get('id', '')}".encode()
            ).hexdigest(),
        )
        test_count = max(1, round(len(ranked) * test_fraction))
        for index, question in enumerate(ranked):
            assignments[str(question["id"])] = "test" if index < test_count else "dev"
    return assignments


def catalog_digest(catalog: list[dict[str, str]]) -> str:
    canonical = json.dumps(
        sorted(catalog, key=lambda item: (item.get("id", ""), item.get("title", ""))),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def resolve_title_qrels(
    expected_sources: list[str],
    catalog: list[dict[str, str]],
) -> tuple[list[str], list[str]]:
    """Resolve exact normalized titles to document IDs and expose misses."""
    title_to_ids: dict[str, list[str]] = defaultdict(list)
    for document in catalog:
        title = normalize_title(document.get("title", ""))
        document_id = str(document.get("id", ""))
        if title and document_id:
            title_to_ids[title].append(document_id)

    relevant_ids: list[str] = []
    unmatched: list[str] = []
    for source in expected_sources:
        matches = title_to_ids.get(normalize_title(source), [])
        if matches:
            relevant_ids.extend(matches)
        else:
            unmatched.append(source)
    return list(dict.fromkeys(relevant_ids)), unmatched


def build_manifest(
    dataset: dict[str, Any],
    dataset_path: Path,
    catalog: list[dict[str, str]],
    seed: int = DEFAULT_SPLIT_SEED,
    test_fraction: float = DEFAULT_TEST_FRACTION,
) -> dict[str, Any]:
    questions = list(dataset.get("questions", []))
    assignments = assign_stratified_splits(questions, seed, test_fraction)
    cases: list[dict[str, Any]] = []
    for question in questions:
        if not bool(question.get("corpus_grounded", True)):
            continue
        expected_sources = question.get("expected_sources") or []
        if isinstance(expected_sources, str):
            expected_sources = [expected_sources]
        expected_sources = [str(source) for source in expected_sources]
        relevant_ids, unmatched = resolve_title_qrels(expected_sources, catalog)
        cases.append(
            {
                "id": str(question["id"]),
                "question": str(question.get("question", "")),
                "category": str(question.get("category", "unknown")),
                "difficulty": str(question.get("difficulty", "unknown")),
                "split": assignments[str(question["id"])],
                "qrels": {
                    "expected_source_titles": expected_sources,
                    "silver_relevant_document_ids": [f"id:{value}" for value in relevant_ids],
                    "unmatched_expected_sources": unmatched,
                    "status": "silver_pending_human_review",
                    "human_reviewed": False,
                },
            }
        )

    split_counts = defaultdict(int)
    category_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for case in cases:
        split_counts[case["split"]] += 1
        category_counts[case["category"]][case["split"]] += 1

    try:
        dataset_display_path = str(dataset_path.relative_to(PROJECT_ROOT))
    except ValueError:
        dataset_display_path = str(dataset_path)

    return {
        "protocol": "historiai-retrieval-benchmark-v4",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "draft_silver_qrels",
        "source_dataset": {
            "path": dataset_display_path,
            "sha256": dataset_sha256(dataset_path),
            "total_questions": len(questions),
            "grounded_questions": len(cases),
        },
        "split": {
            "method": "deterministic_stratified_hash",
            "seed": seed,
            "test_fraction": test_fraction,
            "counts": dict(split_counts),
            "by_category": {key: dict(value) for key, value in sorted(category_counts.items())},
        },
        "qrels": {
            "unit": "document",
            "matching": "exact_normalized_document_title",
            "human_reviewed": False,
            "review_required_for": "unmatched_expected_sources and multi-hop relevance",
        },
        "catalog": {
            "document_count": len(catalog),
            "sha256": catalog_digest(catalog),
        },
        "cases": cases,
    }


async def load_postgres_catalog() -> list[dict[str, str]]:
    from app.core.database import async_session
    from app.models.document import Document
    from sqlalchemy import select

    async with async_session() as db:
        result = await db.execute(select(Document.id, Document.title))
        return [{"id": str(document_id), "title": str(title)} for document_id, title in result.all()]


def load_catalog_file(path: Path) -> list[dict[str, str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = payload.get("documents", payload) if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        raise TypeError("catalog must be a JSON list or an object with a documents list")
    return [
        {"id": str(item["id"]), "title": str(item["title"])}
        for item in records
        if isinstance(item, dict) and item.get("id") and item.get("title")
    ]


async def main() -> int:
    parser = argparse.ArgumentParser(description="Build the HistoriAI benchmark v4 manifest")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--catalog", type=Path, help="Optional JSON catalog; defaults to PostgreSQL")
    parser.add_argument("--seed", type=int, default=DEFAULT_SPLIT_SEED)
    parser.add_argument("--test-fraction", type=float, default=DEFAULT_TEST_FRACTION)
    args = parser.parse_args()

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    catalog = load_catalog_file(args.catalog) if args.catalog else await load_postgres_catalog()
    manifest = build_manifest(dataset, args.dataset, catalog, args.seed, args.test_fraction)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    unmatched = sum(
        len(case["qrels"]["unmatched_expected_sources"])
        for case in manifest["cases"]
    )
    print(f"Wrote {args.output}")
    print(f"Grounded cases: {manifest['source_dataset']['grounded_questions']}")
    print(f"Split counts: {manifest['split']['counts']}")
    print(f"Catalog documents: {manifest['catalog']['document_count']}")
    print(f"Unmatched silver sources requiring review: {unmatched}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
