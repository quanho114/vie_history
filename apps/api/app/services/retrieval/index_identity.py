"""Stable identities for embedding collections and vector points."""

from __future__ import annotations

import re
from uuid import UUID, uuid5


_INDEX_NAMESPACE = UUID("d8736df4-3188-5e52-92c6-b3889cceff97")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def model_slug(value: str) -> str:
    """Convert a model or version identifier to a Qdrant-safe slug."""
    slug = _SLUG_RE.sub("_", value.casefold()).strip("_")
    if not slug:
        raise ValueError("Embedding model identifier must contain letters or numbers")
    return slug


def build_collection_name(
    *,
    prefix: str,
    backend: str,
    model_id: str,
    dimension: int,
    normalize: bool,
    version: str,
) -> str:
    """Build an immutable collection name from embedding identity."""
    if dimension <= 0:
        raise ValueError("Embedding dimension must be positive")
    return (
        f"{model_slug(prefix)}__{model_slug(backend)}__{model_slug(model_id)}"
        f"__d{dimension}__norm{int(normalize)}__{model_slug(version)}"
    )


def build_point_id(
    document_id: str,
    revision_id: str,
    chunk_id: str,
    content_hash: str,
) -> str:
    """Return an idempotent UUIDv5 for one revision-specific chunk."""
    identity = f"{document_id}:{revision_id}:{chunk_id}:{content_hash}"
    return str(uuid5(_INDEX_NAMESPACE, identity))
