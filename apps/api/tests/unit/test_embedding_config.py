"""Embedding runtime safety and identity configuration tests."""

import pytest
from pydantic import ValidationError
from pathlib import Path

from app.core.config import Settings


def _settings(**overrides):
    values = {
        "APP_ENV": "testing",
        "SECRET_KEY": "test-secret-key-that-is-at-least-32-characters",
        "EMBEDDING_BACKEND": "hashing",
        "EMBEDDING_MODEL_ID": "test/hashing",
        "EMBEDDING_DIMENSION": 32,
        "EMBEDDING_VERSION": "test-v1",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_hashing_embeddings_are_allowed_in_tests() -> None:
    configured = _settings()

    assert configured.EMBEDDING_BACKEND == "hashing"


def test_api_env_file_does_not_depend_on_process_working_directory() -> None:
    env_file = Path(Settings.model_config["env_file"])

    assert env_file.is_absolute()
    assert env_file == Path(__file__).resolve().parents[2] / ".env"


@pytest.mark.parametrize("environment", ["development", "staging", "production"])
def test_hashing_embeddings_are_rejected_outside_tests(environment: str) -> None:
    with pytest.raises(ValidationError, match="Hashing embeddings are test-only"):
        _settings(APP_ENV=environment)


def test_semantic_embedding_identity_is_explicit() -> None:
    configured = _settings(
        APP_ENV="production",
        EMBEDDING_BACKEND="sentence_transformers",
        EMBEDDING_MODEL_ID="AITeamVN/Vietnamese_Embedding_v2",
        EMBEDDING_DIMENSION=1024,
        EMBEDDING_NORMALIZE=True,
        EMBEDDING_VERSION="v1",
    )

    assert configured.EMBEDDING_MODEL_ID == "AITeamVN/Vietnamese_Embedding_v2"
    assert configured.EMBEDDING_DIMENSION == 1024
    assert configured.EMBEDDING_NORMALIZE is True
    assert configured.EMBEDDING_VERSION == "v1"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("EMBEDDING_MODEL_ID", ""),
        ("EMBEDDING_DIMENSION", 0),
        ("EMBEDDING_VERSION", ""),
    ],
)
def test_semantic_embedding_identity_rejects_incomplete_values(field: str, value) -> None:
    with pytest.raises(ValidationError):
        _settings(
            APP_ENV="production",
            EMBEDDING_BACKEND="sentence_transformers",
            **{field: value},
        )
