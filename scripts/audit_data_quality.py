#!/usr/bin/env python3
"""Audit HistoriAI document-store quality from local artifacts.

The script intentionally avoids database/network dependencies so it can run in
CI or before a demo against the checked-out workspace.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STORAGE_DIR = ROOT / "apps" / "api" / "storage" / "documents"
DEFAULT_COVERAGE_REPORT = ROOT / "evals" / "coverage_report.json"

VIETNAMESE_DIACRITIC_RE = re.compile(
    r"[àáảãạâầấẩẫậăằắẳẵặèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]",
    re.IGNORECASE,
)
CJK_RE = re.compile(r"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]")
WIKI_NOISE_RE = re.compile(
    r"(Bách khoa toàn thư mở Wikipedia|Bước tới nội dung|đổi hướng tới đây|"
    r"quá nhiều hoặc quá dài|Vui lòng cải thiện|Sửa dữ liệu tại Wikidata|"
    r"action=edit|Bản mẫu:|Cổng thông tin)",
    re.IGNORECASE,
)


def normalize_for_hash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def sha256_text(text: str) -> str:
    return hashlib.sha256(normalize_for_hash(text).encode("utf-8")).hexdigest()


def percentile(values: list[int], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = (len(ordered) - 1) * pct
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    if lower == upper:
        return float(ordered[lower])
    weight = index - lower
    return float(ordered[lower] * (1 - weight) + ordered[upper] * weight)


def repeated_paragraph_count(markdown: str) -> int:
    paragraphs = [
        normalize_for_hash(paragraph)
        for paragraph in re.split(r"\n\s*\n", markdown)
        if len(normalize_for_hash(paragraph)) >= 80
    ]
    counts = Counter(paragraphs)
    return sum(count - 1 for count in counts.values() if count > 1)


def read_frontmatter(markdown: str) -> dict[str, str]:
    if not markdown.startswith("---\n"):
        return {}
    end = markdown.find("\n---", 4)
    if end == -1:
        return {}
    metadata: dict[str, str] = {}
    for line in markdown[4:end].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip().strip('"')
    return metadata


def audit_markdown_files(storage_dir: Path) -> dict[str, Any]:
    markdown_files = sorted(storage_dir.glob("*/content.md"))
    raw_html_files = sorted(storage_dir.glob("*/raw.html"))
    lengths: list[int] = []
    token_counts: list[int] = []
    content_hashes: Counter[str] = Counter()
    duplicate_examples: dict[str, list[str]] = defaultdict(list)
    repeated_paragraph_files: list[str] = []
    missing_frontmatter_fields: Counter[str] = Counter()

    counters = Counter()
    required_frontmatter = {
        "document_id",
        "title",
        "source_url",
        "canonical_url",
        "source_type",
        "crawl_at",
        "content_hash",
    }

    for path in markdown_files:
        text = path.read_text(encoding="utf-8", errors="replace")
        normalized_hash = sha256_text(text)
        content_hashes[normalized_hash] += 1
        if len(duplicate_examples[normalized_hash]) < 5:
            duplicate_examples[normalized_hash].append(str(path.relative_to(ROOT)))

        length = len(text)
        lengths.append(length)
        token_counts.append(len(text.split()))

        if length < 500:
            counters["empty_or_too_short"] += 1
        if re.search(r"^#{1,6}\s+\S", text, re.MULTILINE):
            counters["has_heading"] += 1
        if re.search(r"^#\s+\S", text, re.MULTILINE):
            counters["has_h1"] += 1
        if re.search(r"^\|.+\|\s*$", text, re.MULTILINE):
            counters["has_table"] += 1
        if re.search(r"\[[^\]]+\]\(https?://", text):
            counters["has_markdown_links"] += 1
        if re.search(r"^#{1,6}\s*(Tham khảo|Chú thích|Nguồn|References)\b", text, re.MULTILINE | re.IGNORECASE):
            counters["has_reference_section"] += 1
        if VIETNAMESE_DIACRITIC_RE.search(text):
            counters["has_vietnamese_diacritics"] += 1
        if CJK_RE.search(text):
            counters["has_cjk"] += 1
        if WIKI_NOISE_RE.search(text):
            counters["has_wiki_noise_hint"] += 1

        repeated = repeated_paragraph_count(text)
        if repeated > 0:
            counters["files_with_repeated_paragraphs"] += 1
            repeated_paragraph_files.append(str(path.relative_to(ROOT)))

        frontmatter = read_frontmatter(text)
        missing = required_frontmatter - set(frontmatter)
        for field in missing:
            missing_frontmatter_fields[field] += 1

    duplicate_groups = {
        digest: paths
        for digest, paths in duplicate_examples.items()
        if content_hashes[digest] > 1
    }
    duplicate_files = sum(count for count in content_hashes.values() if count > 1)

    total = len(markdown_files)
    return {
        "storage_dir": str(storage_dir.relative_to(ROOT) if storage_dir.is_relative_to(ROOT) else storage_dir),
        "markdown_files": total,
        "raw_html_files": len(raw_html_files),
        "length": {
            "min": min(lengths) if lengths else 0,
            "p25": percentile(lengths, 0.25),
            "median": median(lengths) if lengths else 0,
            "p75": percentile(lengths, 0.75),
            "p95": percentile(lengths, 0.95),
            "max": max(lengths) if lengths else 0,
        },
        "tokens": {
            "min": min(token_counts) if token_counts else 0,
            "median": median(token_counts) if token_counts else 0,
            "p95": percentile(token_counts, 0.95),
            "max": max(token_counts) if token_counts else 0,
        },
        "coverage": {
            "has_heading_pct": ratio(counters["has_heading"], total),
            "has_h1_pct": ratio(counters["has_h1"], total),
            "has_table_pct": ratio(counters["has_table"], total),
            "has_markdown_links_pct": ratio(counters["has_markdown_links"], total),
            "has_reference_section_pct": ratio(counters["has_reference_section"], total),
            "has_vietnamese_diacritics_pct": ratio(counters["has_vietnamese_diacritics"], total),
            "has_cjk_pct": ratio(counters["has_cjk"], total),
            "wiki_noise_hint_pct": ratio(counters["has_wiki_noise_hint"], total),
        },
        "duplicates": {
            "exact_duplicate_groups": len(duplicate_groups),
            "exact_duplicate_files": duplicate_files,
            "exact_duplicate_rate": ratio(duplicate_files, total),
            "examples": list(duplicate_groups.values())[:10],
        },
        "quality_flags": {
            "empty_or_too_short": counters["empty_or_too_short"],
            "files_with_repeated_paragraphs": counters["files_with_repeated_paragraphs"],
            "repeated_paragraph_examples": repeated_paragraph_files[:10],
            "missing_frontmatter_fields": dict(sorted(missing_frontmatter_fields.items())),
        },
    }


def ratio(value: int | float, total: int | float) -> float:
    if not total:
        return 0.0
    return round(float(value) / float(total), 4)


def read_index_coverage(report_path: Path) -> dict[str, Any]:
    if not report_path.exists():
        return {"status": "missing", "path": str(report_path)}
    report = json.loads(report_path.read_text(encoding="utf-8"))
    postgres_documents = report.get("postgres", {}).get("counts", {}).get("documents")
    qdrant_points = report.get("qdrant", {}).get("points_count")
    meili_documents = report.get("meilisearch", {}).get("document_count")
    return {
        "status": "loaded",
        "path": str(report_path.relative_to(ROOT) if report_path.is_relative_to(ROOT) else report_path),
        "postgres_documents": postgres_documents,
        "qdrant_points": qdrant_points,
        "meili_documents": meili_documents,
        "qdrant_points_per_document": (
            round(qdrant_points / postgres_documents, 2)
            if postgres_documents and qdrant_points is not None
            else None
        ),
        "meili_documents_per_document": (
            round(meili_documents / postgres_documents, 2)
            if postgres_documents and meili_documents is not None
            else None
        ),
    }


def evaluate_thresholds(report: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    docs = report["documents"]
    if docs["duplicates"]["exact_duplicate_rate"] > 0.03:
        failures.append(
            f"exact_duplicate_rate={docs['duplicates']['exact_duplicate_rate']:.2%} exceeds 3%"
        )
    if docs["quality_flags"]["empty_or_too_short"] > 0:
        failures.append(f"empty_or_too_short={docs['quality_flags']['empty_or_too_short']} must be 0")
    if docs["coverage"]["has_heading_pct"] < 0.95:
        failures.append(f"has_heading_pct={docs['coverage']['has_heading_pct']:.2%} below 95%")
    if docs["coverage"]["wiki_noise_hint_pct"] > 0.05:
        failures.append(f"wiki_noise_hint_pct={docs['coverage']['wiki_noise_hint_pct']:.2%} exceeds 5%")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit HistoriAI local data quality.")
    parser.add_argument("--storage-dir", type=Path, default=DEFAULT_STORAGE_DIR)
    parser.add_argument("--coverage-report", type=Path, default=DEFAULT_COVERAGE_REPORT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--fail-on-thresholds", action="store_true")
    args = parser.parse_args()

    report = {
        "documents": audit_markdown_files(args.storage_dir),
        "index_coverage": read_index_coverage(args.coverage_report),
    }
    report["threshold_failures"] = evaluate_thresholds(report)

    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)

    if args.fail_on_thresholds and report["threshold_failures"]:
        for failure in report["threshold_failures"]:
            print(f"QUALITY_GATE_FAILED: {failure}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
