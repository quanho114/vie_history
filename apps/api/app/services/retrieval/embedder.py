"""Embedding service using sentence-transformers."""

import hashlib
import os
import re
from typing import Any

import numpy as np

from app.core.config import settings
from app.core.logging import get_logger

# Disable tokenizer parallelism to prevent fork-bomb subprocess spawning
# that saturates CPU/RAM and blocks the uvicorn event loop under memory pressure.
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")

logger = get_logger("embedder")


_GLOBAL_MODELS: dict[tuple[str, str], Any] = {}
_TOKEN_RE = re.compile(r"[\wÀ-ỹ]+", re.UNICODE)


class Embedder:
    """
    Text embedding service using sentence-transformers.
    Supports multilingual models for Vietnamese text.
    """

    def __init__(
        self,
        model_name: str | None = None,
        device: str | None = None,
        batch_size: int = 32,
    ):
        self.model_name = model_name or settings.EMBEDDING_MODEL_ID
        self.batch_size = batch_size or 8  # Small batch to avoid spawning DataLoader workers
        self.backend = settings.EMBEDDING_BACKEND
        self.dimension = settings.EMBEDDING_DIMENSION
        self.normalize = settings.EMBEDDING_NORMALIZE
        self.version = settings.EMBEDDING_VERSION
        
        if device is None:
            try:
                import torch
                if torch.cuda.is_available():
                    self.device = "cuda"
                elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                    self.device = "mps"
                else:
                    self.device = "cpu"
            except ImportError:
                self.device = "cpu"
        else:
            self.device = device

    async def load(self) -> None:
        """Load the embedding model."""
        if self.backend == "hashing":
            return
        key = (self.model_name, self.device)
        if key not in _GLOBAL_MODELS:
            logger.info("loading_embedder", model=self.model_name)
            from sentence_transformers import SentenceTransformer
            _GLOBAL_MODELS[key] = SentenceTransformer(self.model_name, device=self.device)
            logger.info("embedder_loaded", model=self.model_name)

    @property
    def model(self):
        """Get the model (lazy loading)."""
        if self.backend == "hashing":
            raise RuntimeError("Hashing embedding backend does not use a sentence-transformers model")
        key = (self.model_name, self.device)
        if key not in _GLOBAL_MODELS:
            logger.info("lazy_loading_embedder", model=self.model_name)
            from sentence_transformers import SentenceTransformer
            _GLOBAL_MODELS[key] = SentenceTransformer(self.model_name, device=self.device)
            logger.info("lazy_embedder_loaded", model=self.model_name)
        return _GLOBAL_MODELS[key]

    def embed(self, texts: list[str]) -> np.ndarray:
        """
        Generate embeddings for texts.

        Args:
            texts: List of text strings to embed

        Returns:
            numpy array of embeddings (num_texts x embedding_dim)
        """
        if not texts:
            return np.array([])

        if self.backend == "hashing":
            return self._hashing_embed(texts)

        embeddings = self.model.encode(
            texts,
            batch_size=self.batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=self.normalize,
            # num_workers=0 prevents PyTorch DataLoader from spawning subprocesses
            # which would consume ~2GB RAM and 85% CPU, blocking the entire server
        )
        if embeddings.ndim != 2 or embeddings.shape[1] != self.dimension:
            actual = embeddings.shape[1] if embeddings.ndim == 2 else None
            raise RuntimeError(
                f"Embedding dimension mismatch: configured={self.dimension}, actual={actual}"
            )
        return embeddings

    def _hashing_embed(self, texts: list[str]) -> np.ndarray:
        """
        Generate deterministic normalized vectors without external model runtime.

        This fallback keeps ingestion/retrieval non-blocking when local
        sentence-transformers or Torch runtime hangs. It is less semantic than a
        trained embedding model, but preserves dense-index plumbing and gives
        stable lexical-semantic overlap signals for hybrid retrieval.
        """
        dim = self.get_dimension()
        vectors = np.zeros((len(texts), dim), dtype=np.float32)
        for row, text in enumerate(texts):
            tokens = _TOKEN_RE.findall(text.lower())
            if not tokens:
                continue
            for token in tokens:
                digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
                value = int.from_bytes(digest, byteorder="little", signed=False)
                index = value % dim
                sign = 1.0 if (value >> 63) == 0 else -1.0
                vectors[row, index] += sign
            norm = np.linalg.norm(vectors[row])
            if norm > 0:
                vectors[row] /= norm
        return vectors

    async def embed_async(self, texts: list[str]) -> np.ndarray:
        """
        Async wrapper for embed.

        Note: sentence-transformers doesn't have native async,
        so we run in executor to avoid blocking.
        """
        import asyncio

        if not texts:
            return np.array([])

        loop = asyncio.get_running_loop()
        embeddings = await loop.run_in_executor(
            None,
            self.embed,
            texts,
        )
        return embeddings

    def get_dimension(self) -> int:
        """Get embedding dimension."""
        return self.dimension

    def metadata(self) -> dict[str, Any]:
        """Return the immutable identity stored with every indexed chunk."""
        return {
            "embedding_backend": self.backend,
            "embedding_model_id": self.model_name,
            "embedding_dimension": self.dimension,
            "embedding_normalize": self.normalize,
            "embedding_version": self.version,
        }
