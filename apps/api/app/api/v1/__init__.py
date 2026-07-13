"""API v1 — stable HistoriAI API surface (MVP).

All routes under /api/v1/* are considered stable.
Breaking changes will require a new version prefix.

Active endpoints (registered in app.factory):
    - /auth/*       Authentication
    - /documents/*  Document management
    - /query/*      Agentic RAG query
    - /ingest/*     Document ingestion
    - /sessions/*   Chat sessions
    - /feedback/*   Feedback
    - /projects/*   Project workspaces
    - /safety/*     Safety & agent ops
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import (
    auth_router,
    documents_router,
    feedback_router,
    ingest_router,
    projects_router,
    query_router,
    safety_router,
    sessions_router,
)

api_router = APIRouter()
api_router.include_router(auth_router, prefix="/auth", tags=["Authentication"])
api_router.include_router(documents_router, prefix="/documents", tags=["Documents"])
api_router.include_router(query_router, prefix="/query", tags=["Query"])
api_router.include_router(ingest_router, prefix="/ingest", tags=["Ingestion"])
api_router.include_router(sessions_router, prefix="/sessions", tags=["Sessions"])
api_router.include_router(feedback_router, prefix="/feedback", tags=["Feedback"])
api_router.include_router(projects_router, prefix="/projects", tags=["Projects"])
api_router.include_router(safety_router, prefix="/safety", tags=["Safety"])

__all__ = ["api_router"]
