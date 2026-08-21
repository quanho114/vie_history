"""API v1 — stable release of HistoriAI API.

All active routes under /api/v1/* are considered stable.

Endpoint conventions:
    - /auth/*      → Authentication & user management
    - /documents/* → Document management
    - /query/*     → RAG query pipeline (Fast & Agentic)
    - /ingest/*    → Document ingestion
    - /sessions/*  → Chat session management
    - /feedback/*  → Quality feedback
    - /safety/*    → Agent safety & operations
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import (
    auth_router,
    documents_router,
    query_router,
    ingest_router,
    sessions_router,
    feedback_router,
    safety_router,
)

api_router = APIRouter()

api_router.include_router(auth_router, prefix="/auth", tags=["Authentication"])
api_router.include_router(documents_router, prefix="/documents", tags=["Documents"])
api_router.include_router(query_router, prefix="/query", tags=["Query"])
api_router.include_router(ingest_router, prefix="/ingest", tags=["Ingestion"])
api_router.include_router(sessions_router, prefix="/sessions", tags=["Sessions"])
api_router.include_router(feedback_router, prefix="/feedback", tags=["Feedback"])
api_router.include_router(safety_router, prefix="/safety", tags=["Safety & Agent Operations"])

__all__ = ["api_router"]
