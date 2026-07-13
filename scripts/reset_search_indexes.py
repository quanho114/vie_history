#!/usr/bin/env python3
"""Safely rebuild both retrieval indexes without deleting Qdrant collections.

The full rebuild path delegates to the canonical ingestion service so every
document is indexed and reconciled before it can become approved. This command
never changes the active Qdrant alias.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.rebuild_retrieval_corpus import rebuild


def validate_args(args: argparse.Namespace) -> None:
    """Reject one-sided indexing because it leaves stale searchable records."""
    if bool(args.qdrant_embed) != bool(args.meili):
        raise ValueError("Reindexing requires both --qdrant-embed and --meili")


async def main_async(args: argparse.Namespace) -> int:
    if args.qdrant:
        from app.core.config import settings
        from app.services.retrieval.vector_search import VectorSearch

        vector = VectorSearch(vector_size=settings.EMBEDDING_DIMENSION)
        await vector.connect()
        print(json.dumps({"qdrant": {"collection": vector.collection_name, "ensured": True}}))

    if args.qdrant_embed and args.meili:
        report = await rebuild()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ready"] else 1

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qdrant", action="store_true", help="Ensure the versioned Qdrant collection exists.")
    parser.add_argument("--qdrant-embed", action="store_true", help="Rebuild Qdrant and Meilisearch from canonical sources.")
    parser.add_argument("--meili", action="store_true", help="Rebuild Qdrant and Meilisearch from canonical sources.")
    args = parser.parse_args()
    if not args.qdrant and not args.qdrant_embed and not args.meili:
        parser.error("Pass --qdrant or both --qdrant-embed and --meili")
    try:
        validate_args(args)
    except ValueError as exc:
        parser.error(str(exc))
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
