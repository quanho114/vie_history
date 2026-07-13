"""Query routes."""

import json
import os

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import AgentOrchestrator
from app.core.database import get_db
from app.core.config import settings
from app.core.security import CurrentUser
from app.core.logging import logger
from app.models.session import Session, Message
from app.schemas.query import (
    QueryRequest,
    QueryResponse,
    CitationSource,
    ResponseTrace,
)
from app.services.llm.streaming_synthesizer import stream_synthesize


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
    user_settings = current_user.settings if (current_user and hasattr(current_user, "settings")) else {}
    logger.info("DEBUG_HEADERS_INCOMING", active_provider=active_provider, gemini_key_mask=gemini_key, router_key_mask=router_key)
    if user_settings:
        if gemini_key in ("••••••••", "********"):
            gemini_key = user_settings.get("gemini_key")
        if groq_key in ("••••••••", "********"):
            groq_key = user_settings.get("groq_key")
        if openai_key in ("••••••••", "********"):
            openai_key = user_settings.get("openai_key")
        if router_key in ("••••••••", "********"):
            router_key = user_settings.get("router_key")
    logger.info(
        "DEBUG_HEADERS_RESOLVED",
        gemini_key_len=len(gemini_key) if gemini_key else 0,
        router_key_len=len(router_key) if router_key else 0,
    )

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
    """Resolve short follow-up commands to the latest meaningful user query in the session.

    When Conversation Intent Gateway is enabled, resolution is owned by the gateway
    (context_resolver). Route layer returns the raw query unchanged.
    """
    from app.core.config import settings

    if getattr(settings, "ENABLE_CONVERSATION_GATEWAY", False):
        return request_query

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
                logger.info(
                    "retry_query_resolved_to_previous_user_query",
                    session_id=session_id,
                    retry_query=request_query,
                    effective_query=str(previous_query)[:120],
                )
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


@router.post("", response_model=QueryResponse)
async def query(
    request: QueryRequest,
    http_request: Request,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    """
    Synchronous query endpoint.
    Returns complete response after processing.
    """
    llm_context_tokens = _resolve_and_set_llm_context(http_request.headers, current_user)
    try:
        agent = AgentOrchestrator()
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
            filters=request.filters,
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
):
    """
    Streaming query endpoint using Server-Sent Events.
    Runs the full pipeline (classify → plan → retrieve → verify) eagerly,
    then streams LLM tokens as they arrive from the provider.
    """
    async def event_generator():
        llm_context_tokens = _resolve_and_set_llm_context(http_request.headers, current_user)
        agent = AgentOrchestrator()
        message_id = None
        final_answer_parts: list[str] = []
        intent = request.mode or "factual"
        citations = []
        trace = {}

        try:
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

            stream_error: str | None = None

            async for event in agent.answer_stream(
                query=effective_query,
                db=db,
                mode=request.mode,
                filters=request.filters,
                session_id=session.id,
            ):
                event_type = event.get("type")
                if event_type == "stage":
                    yield _event({"type": "stage", "stage": event["stage"]})
                elif event_type == "token":
                    token_text = event.get("token") or ""
                    if token_text:
                        final_answer_parts.append(token_text)
                        yield _event({"type": "token", "token": token_text})
                elif event_type == "citations":
                    citations = event.get("citations") or []
                elif event_type == "trace":
                    trace = event.get("trace") or {}
                    intent = trace.get("intent", intent)
                elif event_type == "trace_step":
                    yield _event({"type": "trace_step", "step": event["step"]})
                elif event_type == "error":
                    # Must forward — previously dropped, causing empty chat bubbles
                    stream_error = str(event.get("error") or "LLM provider request failed")
                    yield _event({"type": "error", "error": stream_error})
                elif event_type == "done":
                    pass

            if stream_error:
                try:
                    from app.core.metrics import QUERY_TOTAL
                    QUERY_TOTAL.labels(intent=intent or "unknown", status="error").inc()
                except Exception:
                    pass
                return

            final_answer = "".join(final_answer_parts).strip()

            # Never finish "successfully" with an empty assistant body
            if not final_answer:
                yield _event(
                    {
                        "type": "error",
                        "error": "Mô hình AI không trả về nội dung. Vui lòng thử lại.",
                    }
                )
                return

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

            yield _event({"type": "message", "message_id": message_id, "answer": final_answer})
            yield _event({"type": "citations", "citations": citations})
            yield _event({"type": "trace", "trace": trace})
            # Include full answer so FE can recover if token events were lost
            yield _event({"type": "done", "answer": final_answer})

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
):
    """
    Debug endpoint that returns detailed processing info.
    Useful for debugging retrieval and agent behavior.
    """
    agent = AgentOrchestrator()
    result = await agent.answer(
        query=request.query,
        db=db,
        mode=request.mode,
        filters=request.filters,
    )
    return {
        "query": request.query,
        "filters": request.filters,
        "mode": result.mode,
        "citations": result.citations,
        "trace": result.trace,
    }
