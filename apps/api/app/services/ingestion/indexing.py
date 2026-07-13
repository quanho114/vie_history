"""Small resumable batch primitive for retrieval indexing."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Awaitable, Callable


@dataclass
class IndexProgress:
    attempted: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    last_processed_chunk_id: str | None = None

    def to_dict(self) -> dict[str, int | str | None]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> "IndexProgress":
        if not value:
            return cls()
        return cls(
            attempted=int(value.get("attempted", 0)),
            succeeded=int(value.get("succeeded", 0)),
            failed=int(value.get("failed", 0)),
            skipped=int(value.get("skipped", 0)),
            last_processed_chunk_id=value.get("last_processed_chunk_id"),
        )


def normalize_checkpoint(
    chunks: list[Any],
    checkpoint: IndexProgress | None,
) -> tuple[IndexProgress, bool]:
    """Reset checkpoints that point at chunks no longer present in this corpus."""
    checkpoint = checkpoint or IndexProgress()
    resume_after = checkpoint.last_processed_chunk_id
    if not resume_after:
        return checkpoint, False
    chunk_ids = {str(chunk.id) for chunk in chunks}
    if str(resume_after) not in chunk_ids:
        return IndexProgress(), True
    return checkpoint, False


async def run_resumable_batches(
    chunks: list[Any],
    handler: Callable[[list[Any]], Awaitable[int]],
    *,
    batch_size: int,
    checkpoint: IndexProgress | None = None,
    on_checkpoint: Callable[[IndexProgress], Awaitable[None]] | None = None,
) -> IndexProgress:
    """Process complete batches once and stop at the first partial failure."""
    if batch_size <= 0:
        raise ValueError("Index batch size must be positive")

    checkpoint, _ = normalize_checkpoint(chunks, checkpoint)
    resume_after = checkpoint.last_processed_chunk_id
    start = 0
    if resume_after:
        for index, chunk in enumerate(chunks):
            if str(chunk.id) == str(resume_after):
                start = index + 1
                break

    progress = IndexProgress(
        skipped=start,
        last_processed_chunk_id=resume_after if start else None,
    )
    for offset in range(start, len(chunks), batch_size):
        batch = chunks[offset : offset + batch_size]
        progress.attempted += len(batch)
        succeeded = max(0, min(int(await handler(batch)), len(batch)))
        progress.succeeded += succeeded
        if succeeded != len(batch):
            progress.failed += len(batch) - succeeded
            break
        progress.last_processed_chunk_id = str(batch[-1].id)
        if on_checkpoint:
            await on_checkpoint(progress)
    return progress
