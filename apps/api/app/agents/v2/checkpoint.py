"""Persistent PostgreSQL checkpointer construction for production V2."""

from __future__ import annotations

from contextlib import asynccontextmanager

from app.core.config import settings

@asynccontextmanager
async def postgres_checkpointer():
    """Yield an initialized saver; never fall back to process-local memory."""
    try:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    except ImportError as exc:
        raise RuntimeError(
            "V2 persistence requires the langgraph-checkpoint-postgres package"
        ) from exc

    connection_string = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://", 1)
    async with AsyncPostgresSaver.from_conn_string(connection_string) as saver:
        await saver.setup()
        yield saver
