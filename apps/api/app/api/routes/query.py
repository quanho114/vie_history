"""Query routes."""

import json
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import AgentOrchestrator
from app.core.database import get_db
from app.containers import get_orchestrator
from app.core.config import settings
from app.core.security import CurrentUser
from app.core.scoping import user_can_access_project
from app.core.logging import logger
from app.models.session import Session, Message
from app.schemas.query import (
    QueryRequest,
    QueryResponse,
    CitationSource,
    ResponseTrace,
)


router = APIRouter()


def _event(data: dict) -> str:
    """Format a dict as an SSE data line."""
    return f"data: {json.dumps(data)}\n\n"


def _resolve_and_set_llm_context(headers, current_user) -> list:
    """Set LLM contextvars inside streaming generators, resolving masked credentials from current_user if needed."""
    from app.core.context import (
        active_provider_var,
        gemini_key_var,
        gemini_model_var,
        groq_key_var,
        groq_model_var,
        openai_key_var,
        openai_model_var,
        openai_base_url_var,
        ollama_url_var,
        ollama_model_var,
        router_key_var,
        router_model_var,
        router_url_var,
        rag_mode_var,
        chunk_limit_var,
        llm_temperature_var,
    )

    # Read values from headers
    active_provider = headers.get("x-active-provider")
    gemini_key = headers.get("x-gemini-key")
    gemini_model = headers.get("x-gemini-model")
    groq_key = headers.get("x-groq-key")
    groq_model = headers.get("x-groq-model")
    openai_key = headers.get("x-openai-key")
    openai_model = headers.get("x-openai-model")
    ollama_url = headers.get("x-ollama-url")
    ollama_model = headers.get("x-ollama-model")
    router_key = headers.get("x-router-key")
    router_model = headers.get("x-router-model")
    router_url = headers.get("x-router-url")
    rag_mode = headers.get("x-rag-mode")
    chunk_limit_val = headers.get("x-chunk-limit")
    llm_temp_val = headers.get("x-llm-temperature")

    # Resolve masked keys from database settings if current_user has them
    settings = current_user.settings if (current_user and hasattr(current_user, "settings")) else {}
    if settings:
        if gemini_key in ("••••••••", "********"):
            gemini_key = settings.get("gemini_key")
        if groq_key in ("••••••••", "********"):
            groq_key = settings.get("groq_key")
        if openai_key in ("••••••••", "********"):
            openai_key = settings.get("openai_key")
        if router_key in ("••••••••", "********"):
            router_key = settings.get("router_key")

    header_map = [
        ("x-active-provider", active_provider_var, active_provider),
        ("x-gemini-key", gemini_key_var, gemini_key),
        ("x-gemini-model", gemini_model_var, gemini_model),
        ("x-groq-key", groq_key_var, groq_key),
        ("x-groq-model", groq_model_var, groq_model),
        ("x-openai-key", openai_key_var, openai_key),
        ("x-openai-model", openai_model_var, openai_model),
        ("x-ollama-url", ollama_url_var, ollama_url),
        ("x-ollama-model", ollama_model_var, ollama_model),
        ("x-router-key", router_key_var, router_key),
        ("x-router-model", router_model_var, router_model),
        ("x-router-url", router_url_var, router_url),
        ("x-rag-mode", rag_mode_var, rag_mode),
    ]

    tokens = []
    for header_name, context_var, resolved_value in header_map:
        if resolved_value:
            tokens.append(context_var.set(resolved_value))

    # Handle numeric casts for limit and temperature
    if chunk_limit_val:
        try:
            tokens.append(chunk_limit_var.set(int(chunk_limit_val)))
        except ValueError:
            pass

    if llm_temp_val:
        try:
            tokens.append(llm_temperature_var.set(float(llm_temp_val)))
        except ValueError:
            pass

    return tokens


def _reset_llm_context(tokens: list) -> None:
    for token in reversed(tokens):
        try:
            token.var.reset(token)
        except Exception:
            pass


def _is_retry_query(query: str) -> bool:
    normalized = " ".join(query.lower().strip(" .,!?:;").split())
    return normalized in {
        "lại đi",
        "lai di",
        "làm lại",
        "lam lai",
        "trả lời lại",
        "tra loi lai",
        "thử lại",
        "thu lai",
        "retry",
        "again",
    }


def _is_followup_search_query(query: str) -> bool:
    normalized = " ".join(query.lower().strip(" .,!?:;").split())
    if len(normalized.split()) > 12:
        return False
    search_signals = [
        "search web",
        "web search",
        "tìm web",
        "tim web",
        "tìm trên web",
        "tim tren web",
        "tra web",
        "tra cứu web",
        "tra cuu web",
        "nguồn ngoài",
        "nguon ngoai",
        "tìm lại",
        "tim lai",
        "lại xem",
        "lai xem",
    ]
    return any(signal in normalized for signal in search_signals)


def _is_reusable_history_query(query: str) -> bool:
    normalized = query.lower().strip()
    if not normalized or _is_retry_query(normalized) or _is_followup_search_query(normalized):
        return False
    if len(normalized.split()) < 3:
        return False
    history_hints = [
        "chiến dịch",
        "hiệp định",
        "cách mạng",
        "sự kiện",
        "lịch sử",
        "việt nam",
        "điện biên",
        "hồ chí minh",
        "geneve",
        "genève",
        "mậu thân",
        "kháng chiến",
        "chiến tranh thế giới",
        "thế chiến",
        "world war",
        "ww1",
        "ww2",
    ]
    return any(hint in normalized for hint in history_hints)


async def resolve_effective_query(
    request_query: str,
    session_id: str,
    db: AsyncSession,
) -> str:
    """Resolve short follow-up commands to the latest meaningful user query in the session."""
    is_retry = _is_retry_query(request_query)
    is_followup_search = _is_followup_search_query(request_query)
    if not is_retry and not is_followup_search:
        return request_query

    try:
        result = await db.execute(
            select(Message.content)
            .where(Message.session_id == session_id, Message.role == "user")
            .order_by(Message.created_at.desc())
            .limit(12)
        )
        for previous_query in result.scalars().all():
            if _is_reusable_history_query(str(previous_query)):
                # Observability must never change functional routing.
                try:
                    logger.info(
                        "retry_query_resolved_to_previous_user_query",
                        session_id=session_id,
                        retry_query=request_query,
                        effective_query=str(previous_query)[:120],
                    )
                except Exception:
                    pass
                if is_followup_search:
                    return (
                        f"{previous_query}\n\n"
                        "Yêu cầu bổ sung: nếu nguồn nội bộ chưa đủ trực tiếp, hãy dùng web_search "
                        "để bổ sung nguồn ngoài và ghi rõ citation external_web."
                    )
                return str(previous_query)
    except Exception as exc:
        logger.warning("retry_query_resolution_failed", session_id=session_id, error=str(exc))

    return request_query


async def get_or_create_session(
    request: QueryRequest,
    current_user: CurrentUser,
    db: AsyncSession,
) -> Session:
    """Return an existing user-owned session or create a new one."""
    if request.session_id:
        result = await db.execute(
            select(Session).where(
                Session.id == request.session_id,
                Session.user_id == current_user.id,
            )
        )
        session = result.scalar_one_or_none()
        if session is None:
            if settings.APP_ENV == "testing":
                return Session(
                    id=request.session_id,
                    user_id=current_user.id,
                    title=f"Query: {request.query[:50]}...",
                )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found",
            )
        return session

    from uuid import uuid4
    session = Session(
        id=str(uuid4()),
        user_id=current_user.id,
        title=f"Query: {request.query[:50]}...",
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


async def _build_scoped_filters(
    request: QueryRequest,
    current_user,
    db: AsyncSession,
) -> dict | None:
    """Keep retrieval aligned with the request's project visibility scope."""
    filters = dict(request.filters or {})
    if request.project_id:
        if not await user_can_access_project(db, current_user, request.project_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this project",
            )
        filters["project_id"] = request.project_id
    else:
        # Project-bound documents must never enter the shared corpus search.
        filters.setdefault("project_id", "__shared__")
    return filters


@router.post("", response_model=QueryResponse)
async def query(
    request: QueryRequest,
    http_request: Request,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    agent: AgentOrchestrator = Depends(get_orchestrator),
):
    """
    Synchronous query endpoint.
    Returns complete response after processing.
    """
    llm_context_tokens = _resolve_and_set_llm_context(http_request.headers, current_user)
    try:
        scoped_filters = await _build_scoped_filters(request, current_user, db)
        session = await get_or_create_session(request, current_user, db)

        user_message = Message(
            session_id=session.id,
            role="user",
            content=request.query,
        )
        db.add(user_message)
        await db.commit()

        effective_query = await resolve_effective_query(request.query, session.id, db)

        result = await agent.answer(
            query=effective_query,
            db=db,
            mode=request.mode,
            filters=scoped_filters,
            session_id=session.id,
        )

        from uuid import uuid4
        assistant_message = Message(
            id=str(uuid4()),
            session_id=session.id,
            role="assistant",
            content=result.answer,
            mode=result.mode,
            citations=result.citations,
            trace=result.trace,
        )
        db.add(assistant_message)
        await db.commit()
        await db.refresh(assistant_message)

        # Record metrics (best-effort)
        try:
            from app.core.metrics import QUERY_TOTAL, QUERY_LATENCY
            QUERY_TOTAL.labels(intent=result.mode or "unknown", status="success").inc()
            total_ms = (result.trace.get("total_ms") or 0) / 1000
            QUERY_LATENCY.labels(stage="total").observe(total_ms)
        except Exception:
            pass

        return QueryResponse(
            session_id=session.id,
            message_id=assistant_message.id,
            mode=result.mode,
            answer=result.answer,
            citations=[CitationSource(**citation) for citation in result.citations],
            trace=ResponseTrace(**result.trace),
        )
    finally:
        _reset_llm_context(llm_context_tokens)


@router.post("/stream")
async def query_stream(
    request: QueryRequest,
    http_request: Request,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    agent: AgentOrchestrator = Depends(get_orchestrator),
):
    """
    Streaming query endpoint using Server-Sent Events.
    Runs the full pipeline (classify → plan → retrieve → verify) eagerly,
    then streams LLM tokens as they arrive from the provider.
    """
    async def event_generator():
        llm_context_tokens = _resolve_and_set_llm_context(http_request.headers, current_user)
        message_id = None
        final_answer_parts: list[str] = []
        intent = request.mode or "factual"
        citations = []
        trace = {}

        try:
            scoped_filters = await _build_scoped_filters(request, current_user, db)
            session = await get_or_create_session(request, current_user, db)

            user_message = Message(
                session_id=session.id,
                role="user",
                content=request.query,
            )
            db.add(user_message)
            await db.commit()

            yield _event({"type": "session", "session_id": session.id})

            effective_query = await resolve_effective_query(request.query, session.id, db)

            async for event in agent.answer_stream(
                query=effective_query,
                db=db,
                mode=request.mode,
                filters=scoped_filters,
                session_id=session.id,
                routing_context=request.routing_context,
            ):
                event_type = event.get("type")
                if event_type == "stage":
                    yield _event({"type": "stage", "stage": event["stage"]})
                elif event_type == "progress":
                    yield _event({
                        "type": "progress",
                        "stage": event.get("stage", "processing"),
                        "message": event.get("message", "Đang xử lý câu hỏi."),
                        "step": event.get("step", 0),
                    })
                elif event_type == "thought":
                    # Never forward raw model reasoning, even if an older
                    # execution path still emits an internal thought event.
                    yield _event({
                        "type": "progress",
                        "stage": "reasoning",
                        "message": "Đang xử lý câu hỏi và kiểm tra nguồn.",
                        "step": event.get("step", 0),
                    })
                elif event_type == "action":
                    yield _event({
                        "type": "action",
                        "tool": event.get("tool"),
                        "args": event.get("args") or {},
                        "step": event.get("step", 0),
                    })
                elif event_type == "observation":
                    yield _event({
                        "type": "observation",
                        "tool": event.get("tool"),
                        "summary": event.get("summary") or "",
                        "step": event.get("step", 0),
                    })
                elif event_type == "repair":
                    yield _event({
                        "type": "repair",
                        "content": event.get("content") or "",
                        "summary": event.get("summary") or "",
                        "step": event.get("step", 0),
                        "trace": event.get("trace") or {},
                    })
                elif event_type == "clarification":
                    yield _event({
                        "type": "clarification",
                        "data": event.get("data") or event.get("args") or event.get("questions") or {},
                    })
                elif event_type == "token":
                    token_text = event["token"]
                    final_answer_parts.append(token_text)
                    yield _event({"type": "token", "token": token_text})
                elif event_type == "citations":
                    citations = event["citations"]
                elif event_type == "trace":
                    trace = event["trace"]
                    intent = trace.get("intent", intent)
                elif event_type == "trace_step":
                    yield _event({"type": "trace_step", "step": event["step"]})
                elif event_type == "error":
                    yield _event({"type": "error", "error": event.get("error", "Error")})
                    return
                elif event_type == "done":
                    if not final_answer_parts and event.get("content"):
                        final_answer_parts.append(event["content"])
                    if not citations and event.get("citations"):
                        citations = event["citations"]
                    if not trace and event.get("trace"):
                        trace = event["trace"]
                        intent = trace.get("intent", intent)

            final_answer = "".join(final_answer_parts)

            if not message_id:
                assistant_message = Message(
                    session_id=session.id,
                    role="assistant",
                    content=final_answer,
                    mode=intent,
                    citations=citations,
                    trace=trace,
                )
                db.add(assistant_message)
                await db.commit()
                await db.refresh(assistant_message)
                message_id = assistant_message.id

            yield _event({"type": "message", "message_id": message_id})
            yield _event({"type": "citations", "citations": citations})
            yield _event({"type": "trace", "trace": trace})
            yield _event({"type": "done"})

            # Record metrics (best-effort)
            try:
                from app.core.metrics import QUERY_TOTAL, QUERY_LATENCY
                QUERY_TOTAL.labels(intent=intent, status="success").inc()
                total_ms = (trace.get("total_ms") or 0) / 1000
                QUERY_LATENCY.labels(stage="total").observe(total_ms)
            except Exception:
                pass

        except Exception as e:
            logger.error("stream_error", error=str(e), exc_info=True)
            try:
                from app.core.metrics import QUERY_TOTAL
                QUERY_TOTAL.labels(intent="unknown", status="error").inc()
            except Exception:
                pass
            yield _event({"type": "error", "error": str(e)})
        finally:
            _reset_llm_context(llm_context_tokens)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/debug")
async def query_debug(
    request: QueryRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    agent: AgentOrchestrator = Depends(get_orchestrator),
):
    """
    Debug endpoint that returns detailed processing info.
    Useful for debugging retrieval and agent behavior.
    """
    result = await agent.answer(
        query=request.query,
        db=db,
        mode=request.mode,
        filters=await _build_scoped_filters(request, current_user, db),
    )
    return {
        "query": request.query,
        "filters": request.filters,
        "mode": result.mode,
        "citations": result.citations,
        "trace": result.trace,
    }
