import time
from uuid import uuid4
from sqlalchemy import update, select, func
from app.services.benchmark.broker import benchmark_broker
from app.agents.orchestrator import AgentOrchestrator
from app.models.benchmark import BenchmarkRun, BenchmarkResult

async def run_benchmark_task(
    run_id: str,
    queries: list[dict],
    user_id: str | None,
    db_session_factory,
    context_data: dict = None
):
    if context_data:
        from app.core.context import (
            active_provider_var, gemini_key_var, gemini_model_var,
            groq_key_var, groq_model_var, openai_key_var, openai_model_var,
            openai_base_url_var, ollama_url_var, ollama_model_var,
            router_key_var, router_model_var, router_url_var,
            rag_mode_var, chunk_limit_var, llm_temperature_var
        )
        if context_data.get("active_provider"):
            active_provider_var.set(context_data["active_provider"])
        if context_data.get("gemini_key"):
            gemini_key_var.set(context_data["gemini_key"])
        if context_data.get("gemini_model"):
            gemini_model_var.set(context_data["gemini_model"])
        if context_data.get("groq_key"):
            groq_key_var.set(context_data["groq_key"])
        if context_data.get("groq_model"):
            groq_model_var.set(context_data["groq_model"])
        if context_data.get("openai_key"):
            openai_key_var.set(context_data["openai_key"])
        if context_data.get("openai_model"):
            openai_model_var.set(context_data["openai_model"])
        if context_data.get("openai_base_url"):
            openai_base_url_var.set(context_data["openai_base_url"])
        if context_data.get("ollama_url"):
            ollama_url_var.set(context_data["ollama_url"])
        if context_data.get("ollama_model"):
            ollama_model_var.set(context_data["ollama_model"])
        if context_data.get("router_key"):
            router_key_var.set(context_data["router_key"])
        if context_data.get("router_model"):
            router_model_var.set(context_data["router_model"])
        if context_data.get("router_url"):
            router_url_var.set(context_data["router_url"])
        if context_data.get("rag_mode"):
            rag_mode_var.set(context_data["rag_mode"])
        if context_data.get("chunk_limit"):
            chunk_limit_var.set(context_data["chunk_limit"])
        if context_data.get("llm_temperature"):
            llm_temperature_var.set(context_data["llm_temperature"])

    orchestrator = AgentOrchestrator(enable_safety=False)
    completed = 0
    failed = 0
    total_latency = 0.0
    total_coverage = 0.0
    total_unsupported = 0
    passed_gates = 0

    for idx, item in enumerate(queries):
        # Check if run was aborted
        async with db_session_factory() as db:
            run_status_res = await db.execute(
                select(BenchmarkRun.status).where(BenchmarkRun.id == run_id)
            )
            current_status = run_status_res.scalar()
            if current_status == "aborted":
                return

        query_text = item["query"]
        expected_mode = item.get("mode") or "adaptive"
        query_id = item.get("id") or f"acc_{idx+1:03d}"
        ground_truth = item.get("ground_truth") or ""

        # Publish query start event
        await benchmark_broker.publish(run_id, {
            "type": "query_start",
            "index": idx,
            "query_id": query_id,
            "query_text": query_text
        })

        t0 = time.perf_counter()
        result_row = None
        
        try:
            async with db_session_factory() as db:
                res = await orchestrator.answer(
                    query=query_text,
                    db=db,
                    mode=expected_mode
                )
                latency_ms = int((time.perf_counter() - t0) * 1000)
                trace = res.trace or {}
                metrics = dict(trace.get("run_metrics") or {})
                ver = dict(trace.get("verification_result") or {})

                gate_pass = bool((trace.get("final_quality_gate") or {}).get("pass"))
                citation_coverage = ver.get("citation_coverage") or 0.0
                unsupported_count = ver.get("unsupported_critical_count") or 0

                if gate_pass:
                    passed_gates += 1
                total_latency += latency_ms
                total_coverage += citation_coverage
                total_unsupported += unsupported_count
                completed += 1

                factual_correctness, correctness_explanation = await evaluate_factual_correctness(
                    query_text, res.answer, ground_truth
                )

                result_row = BenchmarkResult(
                    id=str(uuid4()),
                    run_id=run_id,
                    query_id=query_id,
                    query_text=query_text,
                    expected_mode=expected_mode,
                    actual_mode=res.mode or expected_mode,
                    latency_ms=latency_ms,
                    tool_call_count=metrics.get("tool_call_count") or 0,
                    llm_compose_calls=metrics.get("llm_compose_calls") or 0,
                    gate_pass=gate_pass,
                    citation_coverage=citation_coverage,
                    unsupported_critical_count=unsupported_count,
                    generated_answer=res.answer,
                    ground_truth=ground_truth,
                    error_message=None,
                    factual_correctness=factual_correctness,
                    correctness_explanation=correctness_explanation
                )
                db.add(result_row)
                
                await db.execute(
                    update(BenchmarkRun)
                    .where(BenchmarkRun.id == run_id)
                    .values(completed_queries=completed)
                )
                await db.commit()

        except Exception as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            failed += 1
            
            async with db_session_factory() as db:
                result_row = BenchmarkResult(
                    id=str(uuid4()),
                    run_id=run_id,
                    query_id=query_id,
                    query_text=query_text,
                    expected_mode=expected_mode,
                    actual_mode=expected_mode,
                    latency_ms=latency_ms,
                    gate_pass=False,
                    citation_coverage=0.0,
                    unsupported_critical_count=0,
                    ground_truth=ground_truth,
                    error_message=str(exc)
                )
                db.add(result_row)
                
                await db.execute(
                    update(BenchmarkRun)
                    .where(BenchmarkRun.id == run_id)
                    .values(failed_queries=failed)
                )
                await db.commit()

        if result_row:
            await benchmark_broker.publish(run_id, {
                "type": "query_result",
                "index": idx,
                "query_id": result_row.query_id,
                "query_text": result_row.query_text,
                "expected_mode": result_row.expected_mode,
                "actual_mode": result_row.actual_mode,
                "latency_ms": result_row.latency_ms,
                "gate_pass": result_row.gate_pass,
                "citation_coverage": result_row.citation_coverage,
                "unsupported_critical_count": result_row.unsupported_critical_count,
                "generated_answer": result_row.generated_answer,
                "ground_truth": result_row.ground_truth,
                "error_message": result_row.error_message,
                "factual_correctness": result_row.factual_correctness,
                "correctness_explanation": result_row.correctness_explanation
            })

    async with db_session_factory() as db:
        run_res = await db.execute(select(BenchmarkRun).where(BenchmarkRun.id == run_id))
        run = run_res.scalar_one()
        
        run.status = "completed"
        run.completed_at = func.now()
        
        if completed > 0:
            run.pass_rate = round(passed_gates / completed, 4)
            run.average_latency_ms = round(total_latency / completed, 2)
            run.average_citation_coverage = round(total_coverage / completed, 4)
            run.total_unsupported_critical = total_unsupported

        await db.commit()
        
        await benchmark_broker.publish(run_id, {
            "type": "done",
            "status": "completed",
            "summary": {
                "pass_rate": run.pass_rate,
                "average_latency_ms": run.average_latency_ms,
                "average_citation_coverage": run.average_citation_coverage,
                "total_unsupported_critical": run.total_unsupported_critical
            }
        })


async def evaluate_factual_correctness(query_text: str, generated_answer: str, ground_truth: str) -> tuple[bool | None, str | None]:
    if not generated_answer or not ground_truth:
        return None, "Không tìm thấy câu trả lời sinh ra hoặc câu trả lời chuẩn."
    try:
        from app.services.llm.client import get_llm_client
        from app.services.llm.json_parser import parse_llm_json
        
        prompt = (
            f"Bạn là một chuyên gia lịch sử Việt Nam, hãy đánh giá xem Câu trả lời sinh ra (Generated Answer) "
            f"có chính xác về mặt lịch sử và khớp với các thông tin cốt lõi trong Câu trả lời chuẩn (Ground Truth) "
            f"cho câu hỏi dưới đây hay không.\n\n"
            f"Câu hỏi: {query_text}\n"
            f"Câu trả lời chuẩn (Ground Truth): {ground_truth}\n"
            f"Câu trả lời sinh ra (Generated Answer): {generated_answer}\n\n"
            f"Nhiệm vụ của bạn:\n"
            f"1. Xác định xem các mốc thời gian, sự kiện, nhân vật chính trong Câu trả lời sinh ra có khớp và chính xác so với Câu trả lời chuẩn hay không.\n"
            f"2. Bỏ qua các sự khác biệt về cách diễn đạt hoặc văn phong.\n"
            f"3. Trả về đúng định dạng JSON sau, không bọc ngoài bất kỳ từ nào khác:\n"
            f"{{\n"
            f"  \"correctness\": true hoặc false,\n"
            f"  \"explanation\": \"Lý do ngắn gọn bằng tiếng Việt (tối đa 2 câu)\"\n"
            f"}}\n"
        )
        
        text = await get_llm_client().generate(
            prompt,
            system="Bạn là giám khảo lịch sử khách quan. Chỉ trả về JSON.",
            max_tokens=250,
        )
        res = parse_llm_json(text)
        if res and isinstance(res, dict):
            correctness = bool(res.get("correctness"))
            explanation = str(res.get("explanation") or "")
            return correctness, explanation
    except Exception as exc:
        print(f"Error during factual correctness evaluation: {exc}")
    return None, "Không thể đánh giá."
