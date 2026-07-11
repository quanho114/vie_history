"""Architecture-aware cache key helpers."""

from __future__ import annotations


def architecture_cache_key(key: str, architecture_version: str) -> str:
    version = architecture_version.strip().lower()
    if version not in {"v1", "v2"}:
        raise ValueError(f"Unsupported architecture version: {architecture_version}")
    return f"historiai:{version}:{key}"
