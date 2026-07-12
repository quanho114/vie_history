import json
import random
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, status, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field

from app.core.database import get_db, async_session
from app.core.security import CurrentUser
from app.core.logging import get_logger
from app.models.benchmark import BenchmarkRun, BenchmarkResult
from app.services.benchmark.broker import benchmark_broker
from app.services.benchmark.task import run_benchmark_task

logger = get_logger("benchmark_router")
router = APIRouter()

class BenchmarkRequest(BaseModel):
    limit: int = Field(default=10, ge=1, le=200)
    mode_filter: Literal["all", "fast", "adaptive"] = "all"
    difficulty_filter: Literal["all", "easy", "medium", "hard"] = "all"

@router.get("/runs")
async def list_runs(current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(BenchmarkRun).order_by(BenchmarkRun.created_at.desc())
    )
    runs = result.scalars().all()
    return {"runs": runs, "total": len(runs)}

@router.get("/runs/{run_id}")
async def get_run(run_id: str, current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(BenchmarkRun).where(BenchmarkRun.id == run_id)
    )
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Benchmark run not found")
        
    result_details = await db.execute(
        select(BenchmarkResult)
        .where(BenchmarkResult.run_id == run_id)
        .order_by(BenchmarkResult.created_at)
    )
    details = result_details.scalars().all()
    
    return {
        "run": run,
        "results": details
    }

@router.post("/run", status_code=status.HTTP_202_ACCEPTED)
async def start_benchmark(
    request: BenchmarkRequest,
    http_request: Request,
    background_tasks: BackgroundTasks,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db)
):
    from app.core.context import active_provider_var
    logger.info("start_benchmark_headers", headers=dict(http_request.headers))
    logger.info("start_benchmark_provider", active_provider=active_provider_var.get())
    # Load queries from agentic_acceptance_set.jsonl
    evals_file = Path(__file__).resolve().parents[5] / "evals" / "agentic_acceptance_set.jsonl"
    if not evals_file.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Benchmark dataset file not found at {evals_file}"
        )
        
    all_queries = []
    with open(evals_file, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                all_queries.append(json.loads(line))

    # Apply filters
    filtered = []
    for item in all_queries:
        mode = item.get("mode") or "adaptive"
        diff = item.get("difficulty") or "medium"
        
        if request.mode_filter != "all":
            expected_mode = "fast" if request.mode_filter == "fast" else "adaptive"
            if mode != expected_mode:
                continue
                
        if request.difficulty_filter != "all" and diff.lower() != request.difficulty_filter:
            continue
            
        filtered.append(item)

    if not filtered:
        raise HTTPException(
            status_code=400,
            detail="No questions match the specified filters."
        )

    # Randomly sample based on limit
    sample_size = min(request.limit, len(filtered))
    sampled_queries = random.sample(filtered, sample_size)

    # Collect context data from request headers populated ContextVars
    from app.core.context import (
        active_provider_var, gemini_key_var, gemini_model_var,
        groq_key_var, groq_model_var, openai_key_var, openai_model_var,
        openai_base_url_var, ollama_url_var, ollama_model_var,
        router_key_var, router_model_var, router_url_var,
        rag_mode_var, chunk_limit_var, llm_temperature_var
    )
    
    active_provider = active_provider_var.get() or "gemini"
    gemini_key = gemini_key_var.get()
    groq_key = groq_key_var.get()
    openai_key = openai_key_var.get()
    router_key = router_key_var.get()

    resolved_model = "gemini-2.0-flash"
    if active_provider == "gemini":
        resolved_model = gemini_model_var.get() or "gemini-1.5-pro"
    elif active_provider == "groq":
        resolved_model = groq_model_var.get() or "llama3"
    elif active_provider == "openai":
        resolved_model = openai_model_var.get() or "gpt-4o"
    elif active_provider == "9router":
        resolved_model = router_model_var.get() or "gemini-3-flash-agent"
    elif active_provider == "ollama":
        resolved_model = ollama_model_var.get() or "llama3"

    # Create BenchmarkRun
    import uuid
    run = BenchmarkRun(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        status="running",
        model=resolved_model,
        provider=active_provider,
        total_queries=sample_size
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    
    # Resolve masked keys from database settings if current_user has them
    user_settings = current_user.settings if (current_user and hasattr(current_user, "settings")) else {}
    if user_settings:
        if gemini_key in ("••••••••", "********"):
            gemini_key = user_settings.get("gemini_key")
        if groq_key in ("••••••••", "********"):
            groq_key = user_settings.get("groq_key")
        if openai_key in ("••••••••", "********"):
            openai_key = user_settings.get("openai_key")
        if router_key in ("••••••••", "********"):
            router_key = user_settings.get("router_key")
            
    context_data = {
        "active_provider": active_provider,
        "gemini_key": gemini_key,
        "gemini_model": gemini_model_var.get(),
        "groq_key": groq_key,
        "groq_model": groq_model_var.get(),
        "openai_key": openai_key,
        "openai_model": openai_model_var.get(),
        "openai_base_url": openai_base_url_var.get(),
        "ollama_url": ollama_url_var.get(),
        "ollama_model": ollama_model_var.get(),
        "router_key": router_key,
        "router_model": router_model_var.get(),
        "router_url": router_url_var.get(),
        "rag_mode": rag_mode_var.get(),
        "chunk_limit": chunk_limit_var.get(),
        "llm_temperature": llm_temperature_var.get(),
    }

    # Launch background task
    background_tasks.add_task(
        run_benchmark_task,
        run.id,
        sampled_queries,
        current_user.id,
        async_session,
        context_data
    )

    return run

@router.get("/runs/{run_id}/stream")
async def stream_benchmark(run_id: str, db: AsyncSession = Depends(get_db)):
    # Verify run exists
    result = await db.execute(
        select(BenchmarkRun).where(BenchmarkRun.id == run_id)
    )
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Benchmark run not found")

    async def event_generator():
        # First send all already completed results
        completed_results = await db.execute(
            select(BenchmarkResult)
            .where(BenchmarkResult.run_id == run_id)
            .order_by(BenchmarkResult.created_at)
        )
        for row in completed_results.scalars().all():
            yield f"data: {json.dumps({
                'type': 'query_result',
                'query_id': row.query_id,
                'query_text': row.query_text,
                'expected_mode': row.expected_mode,
                'actual_mode': row.actual_mode,
                'latency_ms': row.latency_ms,
                'gate_pass': row.gate_pass,
                'citation_coverage': row.citation_coverage,
                'unsupported_critical_count': row.unsupported_critical_count,
                'generated_answer': row.generated_answer,
                'ground_truth': row.ground_truth,
                'error_message': row.error_message,
                'factual_correctness': row.factual_correctness,
                'correctness_explanation': row.correctness_explanation
            })}\n\n"

        if run.status != "running":
            yield f"data: {json.dumps({
                'type': 'done',
                'status': run.status,
                'summary': {
                    'pass_rate': run.pass_rate,
                    'average_latency_ms': run.average_latency_ms,
                    'average_citation_coverage': run.average_citation_coverage,
                    'total_unsupported_critical': run.total_unsupported_critical
                }
            })}\n\n"
            return

        # Listen to live queue
        q = benchmark_broker.register(run_id)
        try:
            while True:
                event = await q.get()
                yield f"data: {json.dumps(event)}\n\n"
                if event.get("type") == "done":
                    break
        finally:
            benchmark_broker.unregister(run_id, q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )

@router.post("/runs/{run_id}/stop")
async def stop_benchmark(
    run_id: str,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(BenchmarkRun).where(BenchmarkRun.id == run_id)
    )
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Benchmark run not found")
    
    if run.status == "running":
        run.status = "aborted"
        run.completed_at = func.now()
        await db.commit()
        
        # Publish done event to stream
        await benchmark_broker.publish(run_id, {
            "type": "done",
            "status": "aborted",
            "summary": {
                "pass_rate": run.pass_rate,
                "average_latency_ms": run.average_latency_ms,
                "average_citation_coverage": run.average_citation_coverage,
                "total_unsupported_critical": run.total_unsupported_critical
            }
        })
        return {"status": "aborted"}
    return {"status": run.status}
