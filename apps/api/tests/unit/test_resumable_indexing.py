"""Idempotent resumable indexing checkpoint tests."""

from types import SimpleNamespace

import pytest

from app.services.ingestion.indexing import (
    IndexProgress,
    normalize_checkpoint,
    run_resumable_batches,
)


@pytest.mark.asyncio
async def test_failed_batch_stops_and_preserves_last_complete_checkpoint() -> None:
    chunks = [SimpleNamespace(id=f"c{i}") for i in range(6)]
    calls: list[list[str]] = []

    async def handler(batch):
        calls.append([chunk.id for chunk in batch])
        return len(batch) if len(calls) == 1 else 1

    progress = await run_resumable_batches(chunks, handler, batch_size=2)

    assert progress.attempted == 4
    assert progress.succeeded == 3
    assert progress.failed == 1
    assert progress.last_processed_chunk_id == "c1"
    assert calls == [["c0", "c1"], ["c2", "c3"]]


@pytest.mark.asyncio
async def test_resume_skips_completed_chunks_without_reprocessing() -> None:
    chunks = [SimpleNamespace(id=f"c{i}") for i in range(6)]
    calls: list[list[str]] = []

    async def handler(batch):
        calls.append([chunk.id for chunk in batch])
        return len(batch)

    progress = await run_resumable_batches(
        chunks,
        handler,
        batch_size=2,
        checkpoint=IndexProgress(last_processed_chunk_id="c1"),
    )

    assert progress.skipped == 2
    assert progress.succeeded == 4
    assert calls == [["c2", "c3"], ["c4", "c5"]]
    assert progress.last_processed_chunk_id == "c5"


@pytest.mark.asyncio
async def test_checkpoint_callback_receives_each_complete_batch() -> None:
    chunks = [SimpleNamespace(id=f"c{i}") for i in range(3)]
    checkpoints = []

    async def handler(batch):
        return len(batch)

    async def save(progress):
        checkpoints.append(progress.to_dict())

    await run_resumable_batches(chunks, handler, batch_size=2, on_checkpoint=save)

    assert [item["last_processed_chunk_id"] for item in checkpoints] == ["c1", "c2"]


def test_stale_checkpoint_id_is_reset_before_resuming() -> None:
    chunks = [SimpleNamespace(id="c1"), SimpleNamespace(id="c2")]

    checkpoint, reset_required = normalize_checkpoint(
        chunks,
        IndexProgress(last_processed_chunk_id="deleted-chunk"),
    )

    assert checkpoint == IndexProgress()
    assert reset_required is True


def test_existing_checkpoint_id_can_resume() -> None:
    chunks = [SimpleNamespace(id="c1"), SimpleNamespace(id="c2")]

    checkpoint, reset_required = normalize_checkpoint(
        chunks,
        IndexProgress(last_processed_chunk_id="c1"),
    )

    assert checkpoint.last_processed_chunk_id == "c1"
    assert reset_required is False
