#!/usr/bin/env python3
"""Grid-search CRAG-lite grade thresholds on labeled retrieval rows (dry).

Input JSONL rows:
  {"query": "...", "chunks": [{"content": "...", "rerank_score": 0.8}], "label": "Correct|Ambiguous|Incorrect"}

If no labels file, runs synthetic smoke and prints default thresholds.
"""

from __future__ import annotations

import argparse
import json
import sys
from itertools import product
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1] / "apps" / "api"
sys.path.insert(0, str(API_ROOT))

from app.agents.v2.evidence_grade import grade_evidence  # noqa: E402


def accuracy(rows, cs, csub, as_, asub) -> float:
    ok = 0
    for row in rows:
        g = grade_evidence(
            row["query"],
            row.get("chunks") or [],
            correct_score=cs,
            correct_subject=csub,
            ambiguous_score=as_,
            ambiguous_subject=asub,
        )
        if g["evidence_grade"] == row["label"]:
            ok += 1
    return ok / max(len(rows), 1)


def synthetic_rows():
    return [
        {
            "query": "Điện Biên Phủ năm nào?",
            "chunks": [
                {
                    "content": "Chiến thắng Điện Biên Phủ năm 1954.",
                    "rerank_score": 0.9,
                    "section_path": ["Điện Biên Phủ"],
                }
            ],
            "label": "Correct",
        },
        {
            "query": "Điện Biên Phủ năm nào?",
            "chunks": [{"content": "Chiến tranh Đông Dương.", "rerank_score": 0.2}],
            "label": "Ambiguous",
        },
        {
            "query": "Điện Biên Phủ năm nào?",
            "chunks": [{"content": "Thời tiết đẹp.", "rerank_score": 0.05}],
            "label": "Incorrect",
        },
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", type=str, default="")
    parser.add_argument("--out", type=str, default="evals/grade_threshold_calibration.json")
    args = parser.parse_args()

    if args.labels and Path(args.labels).exists():
        rows = [json.loads(l) for l in Path(args.labels).read_text().splitlines() if l.strip()]
    else:
        rows = synthetic_rows()

    best = (0.0, None)
    grid = []
    for cs, csub, as_, asub in product(
        [0.3, 0.35, 0.4],
        [0.2, 0.25, 0.3],
        [0.1, 0.15, 0.2],
        [0.1, 0.15, 0.2],
    ):
        if as_ >= cs or asub >= csub:
            continue
        acc = accuracy(rows, cs, csub, as_, asub)
        grid.append({"correct_score": cs, "correct_subject": csub, "ambiguous_score": as_, "ambiguous_subject": asub, "accuracy": acc})
        if acc > best[0]:
            best = (acc, grid[-1])

    payload = {"n": len(rows), "best": best[1], "grid_top5": sorted(grid, key=lambda x: -x["accuracy"])[:5]}
    Path(args.out).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
