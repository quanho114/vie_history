"""FastAPI dependency injection container.

Usage:
    from app.containers import get_db, get_orchestrator, get_query_service
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, AsyncGenerator

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.agents.orchestrator import AgentOrchestrator
    from app.services.agent.safety_integration import SafetyIntegration
    from app.services.llm.client import BaseLLMClient
    from app.services.retrieval.embedder import Embedder
    from app.services.retrieval.fusion import FusionSearch
    from app.services.retrieval.query_service import QueryService
    from app.services.retrieval.vector_search import VectorSearch


@dataclass
class AppContainer:
    """Lazy service container for FastAPI injection."""

    _embedder: Embedder | None = field(default=None, repr=False)
    _vector_search: VectorSearch | None = field(default=None, repr=False)
    _fusion: FusionSearch | None = field(default=None, repr=False)
    _query_service: QueryService | None = field(default=None, repr=False)
    _safety_integration: SafetyIntegration | None = field(default=None, repr=False)
    _orchestrator: AgentOrchestrator | None = field(default=None, repr=False)
    _init_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def get_embedder(self) -> Embedder:
        if self._embedder is None:
            from app.services.retrieval.embedder import Embedder

            self._embedder = Embedder()
        return self._embedder

    def get_vector_search(self) -> VectorSearch:
        if self._vector_search is None:
            from app.core.config import settings
            from app.services.retrieval.vector_search import VectorSearch

            self._vector_search = VectorSearch(
                collection_name=settings.QDRANT_ACTIVE_ALIAS,
                ensure_collection=False,
            )
        return self._vector_search

    def get_fusion(self) -> FusionSearch:
        if self._fusion is None:
            from app.services.retrieval.fusion import FusionSearch

            self._fusion = FusionSearch(rrf_k=60)
        return self._fusion

    def get_query_service(self) -> QueryService:
        if self._query_service is None:
            from app.services.retrieval.query_service import QueryService

            self._query_service = QueryService(
                embedder=self.get_embedder(),
                vector_search=self.get_vector_search(),
                fusion=self.get_fusion(),
                candidate_size=20,
                final_top_k=5,
            )
        return self._query_service

    def get_safety_integration(self) -> SafetyIntegration:
        if self._safety_integration is None:
            from app.services.agent.safety_integration import get_safety_integration

            self._safety_integration = get_safety_integration()
        return self._safety_integration

    def get_orchestrator(self) -> AgentOrchestrator:
        if self._orchestrator is None:
            from app.agents.orchestrator import AgentOrchestrator

            self._orchestrator = AgentOrchestrator(
                enable_safety=True,
                retriever=self.get_query_service(),
            )
        return self._orchestrator


_container: AppContainer | None = None


def get_container() -> AppContainer:
    global _container
    if _container is None:
        _container = AppContainer()
    return _container


def reset_container() -> None:
    global _container
    _container = None


def get_db() -> AsyncGenerator[AsyncSession, None]:
    from app.core.database import async_session

    return async_session()


def get_llm() -> BaseLLMClient:
    from app.services.llm.client import get_llm_client

    return get_llm_client()


def get_orchestrator() -> AgentOrchestrator:
    return get_container().get_orchestrator()


def get_query_service() -> QueryService:
    return get_container().get_query_service()


def get_safety() -> SafetyIntegration:
    return get_container().get_safety_integration()
