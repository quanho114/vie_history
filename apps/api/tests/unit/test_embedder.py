"""Unit tests for embedding fallback behavior."""

import numpy as np

from app.core.config import settings
from app.services.retrieval.embedder import Embedder


def test_hashing_embedder_returns_normalized_vectors(monkeypatch) -> None:
    monkeypatch.setattr(settings, "EMBEDDING_BACKEND", "hashing")
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSION", 32)

    embedder = Embedder()
    vectors = embedder.embed(["Chiến dịch Điện Biên Phủ năm 1954"])

    assert vectors.shape == (1, 32)
    assert np.isclose(np.linalg.norm(vectors[0]), 1.0)


def test_hashing_embedder_is_deterministic(monkeypatch) -> None:
    monkeypatch.setattr(settings, "EMBEDDING_BACKEND", "hashing")
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSION", 32)

    embedder = Embedder()
    first = embedder.embed(["Cách mạng tháng Tám"])
    second = embedder.embed(["Cách mạng tháng Tám"])

    np.testing.assert_allclose(first, second)


def test_hashing_embedder_handles_empty_text(monkeypatch) -> None:
    monkeypatch.setattr(settings, "EMBEDDING_BACKEND", "hashing")
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSION", 16)

    embedder = Embedder()
    vectors = embedder.embed([""])

    assert vectors.shape == (1, 16)
    assert np.linalg.norm(vectors[0]) == 0.0
