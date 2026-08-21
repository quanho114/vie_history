"""Cache key helpers for the V2 agent runtime."""

from __future__ import annotations


def architecture_cache_key(key: str, architecture_version: str = "v2") -> str:
    """Namespace cache keys under historiai:v2 (single architecture)."""
    version = (architecture_version or "v2").strip().lower()
    if version != "v2":
        # Accept only v2; map legacy callers to v2 to avoid dual-arch keys.
        version = "v2"
    return f"historiai:{version}:{key}"
