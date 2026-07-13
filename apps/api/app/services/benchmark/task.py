import time
from uuid import uuid4
from sqlalchemy import update, select, func
from app.services.benchmark.broker import benchmark_broker
from app.services.benchmark.evaluator import evaluate_benchmark_result
from app.agents.orchestrator import AgentOrchestrator
from app.models.benchmark import BenchmarkRun, BenchmarkResult


def build_evaluation_contexts(
    chunks: list[dict] | None,
    citations: list[dict] | None,
) -> list[str]:
    """Give the external judge complete evidence, never citation UI excerpts first."""
    full_chunks = [str(chunk.get("content") or "") for chunk in chunks or [] if chunk.get("content")]
    if full_chunks:
        return full_chunks
    return [
        str(citation.get("content") or citation.get("excerpt") or "")
        for citation in citations or []
        if citation.get("content") or citation.get("excerpt")
    ]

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
            rag_mode_var, chunk_limit_var, llm_temperature_var, benchmark_cache_policy_var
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
        benchmark_cache_policy_var.set(context_data.get("benchmark_cache_policy") or "cold")

    orchestrator = AgentOrchestrator(enable_safety=False)
    completed = 0
    failed = 0
    cold_latencies: list[int] = []
    warm_latencies: list[int] = []
    total_coverage = 0.0
    total_unsupported = 0
    internal_gate_passes = 0
    final_benchmark_passes = 0
    ground_truth_matches = 0
    false_gate_passes = 0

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
        expected_mode = item.get("expected_mode") or item.get("mode") or "adaptive"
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
                    mode=expected_mode,
                    # The external evaluator must see complete evidence spans, not UI excerpts.
                    return_chunks=True,
                )
                latency_ms = int((time.perf_counter() - t0) * 1000)
                trace = res.trace or {}
                metrics = dict(trace.get("run_metrics") or {})
                ver = dict(trace.get("verification_result") or {})

                gate_pass = bool((trace.get("final_quality_gate") or {}).get("pass"))
                citation_coverage = ver.get("citation_coverage") or 0.0
                unsupported_count = ver.get("unsupported_critical_count") or 0

                # Gather steps and replans
                agent_trace = trace.get("agent_trace") or trace.get("trace") or []
                steps_count = len(agent_trace)

                research_round = int(metrics.get("research_round") or 0)
                repair_attempts = int(metrics.get("repair_attempts") or 0)
                replan_count = research_round + repair_attempts

                # Extract retrieved contexts for RAGAS evaluation
                contexts = build_evaluation_contexts(res.chunks, res.citations)

                eval_metrics = await evaluate_query_metrics(
                    query_text, res.answer, ground_truth, contexts
                )
                actual_tools = list(metrics.get("actual_tools") or trace.get("tools_used") or [])
                raw_tool_calls = metrics.get("tool_calls") or trace.get("tool_calls") or []
                tool_calls = raw_tool_calls if isinstance(raw_tool_calls, list) else []
                evidence_snapshots = list(metrics.get("evidence_snapshots") or [])
                repair_history = list(metrics.get("repair_history") or [])
                retrieved_source_ids = [
                    str(chunk.get("document_id") or "")
                    for chunk in (res.chunks or res.citations or [])
                    if chunk.get("document_id")
                ]
                actual_mode = res.mode or expected_mode
                cache_policy = context_data.get("benchmark_cache_policy") if context_data else "cold"
                cache_status = "answer_hit" if trace.get("cache_hit") else str(cache_policy or "cold")
                termination_reason = str(
                    trace.get("termination_reason")
                    or (trace.get("final_quality_gate") or {}).get("termination_reason")
                    or "unknown"
                )
                budget_violated = bool(
                    metrics.get("budget_violated")
                    or "budget" in termination_reason.lower() and "exhaust" in termination_reason.lower()
                )
                verdict = evaluate_benchmark_result(
                    case=item,
                    generated_answer=res.answer or "",
                    agent_gate_pass=gate_pass,
                    external=eval_metrics,
                    actual_mode=actual_mode,
                    actual_tools=actual_tools,
                    tool_calls=tool_calls,
                    evidence_snapshots=evidence_snapshots,
                    repair_history=repair_history,
                    budget_violated=budget_violated,
                    retrieved_source_ids=retrieved_source_ids,
                )

                if gate_pass:
                    internal_gate_passes += 1
                if verdict["final_benchmark_pass"]:
                    final_benchmark_passes += 1
                if verdict["ground_truth_status"] == "MATCH":
                    ground_truth_matches += 1
                if verdict["verifier_false_negative"]:
                    false_gate_passes += 1
                if cache_status == "cold":
                    cold_latencies.append(latency_ms)
                else:
                    warm_latencies.append(latency_ms)
                total_coverage += citation_coverage
                total_unsupported += unsupported_count
                completed += 1

                result_row = BenchmarkResult(
                    id=str(uuid4()),
                    run_id=run_id,
                    query_id=query_id,
                    query_text=query_text,
                    expected_mode=expected_mode,
                    actual_mode=actual_mode,
                    latency_ms=latency_ms,
                    tool_call_count=metrics.get("tool_call_count") or 0,
                    llm_compose_calls=metrics.get("llm_compose_calls") or 0,
                    gate_pass=gate_pass,
                    citation_coverage=citation_coverage,
                    unsupported_critical_count=unsupported_count,
                    generated_answer=res.answer,
                    ground_truth=ground_truth,
                    error_message=None,
                    factual_correctness=eval_metrics["factual_correctness"],
                    correctness_explanation=eval_metrics["correctness_explanation"],
                    steps_count=steps_count,
                    replan_count=replan_count,
                    faithfulness=eval_metrics["faithfulness"],
                    answer_correctness=eval_metrics["answer_correctness"],
                    citation_precision=eval_metrics["citation_precision"],
                    internal_weighted_support=ver.get("weighted_claim_support"),
                    internal_unsupported_supporting_count=ver.get("unsupported_supporting_count") or 0,
                    internal_unsupported_contextual_count=ver.get("unsupported_contextual_count") or 0,
                    external_unsupported_supporting_count=eval_metrics["external_unsupported_supporting_count"] or 0,
                    external_unsupported_contextual_count=eval_metrics["external_unsupported_contextual_count"] or 0,
                    external_weighted_support=eval_metrics["external_weighted_support"],
                    final_benchmark_status=verdict["final_benchmark_status"],
                    ground_truth_status=verdict["ground_truth_status"],
                    answer_quality_pass=verdict["answer_quality_pass"],
                    agent_behavior_pass=verdict["agent_behavior_pass"],
                    required_fact_total=verdict["required_fact_total"],
                    required_fact_matched=verdict["required_fact_matched"],
                    required_fact_coverage=verdict["required_fact_coverage"],
                    missing_required_facts=verdict["missing_required_facts"],
                    forbidden_fact_hits=verdict["forbidden_fact_hits"],
                    external_unsupported_critical_count=verdict["external_unsupported_critical_count"],
                    external_evaluation_complete=verdict["external_evaluation_complete"],
                    verifier_false_negative=verdict["verifier_false_negative"],
                    routing_correct=verdict["routing_correct"],
                    tool_selection_correct=verdict["tool_selection_correct"],
                    invalid_tool_call_count=verdict["invalid_tool_call_count"],
                    unnecessary_tool_call_count=verdict["unnecessary_tool_call_count"],
                    replan_evidence_gain=verdict["replan_evidence_gain"],
                    replan_helpful=verdict["replan_helpful"],
                    repair_unsupported_before=verdict["repair_unsupported_before"],
                    repair_unsupported_after=verdict["repair_unsupported_after"],
                    repair_success=verdict["repair_success"],
                    retrieval_recall_at_5=verdict["retrieval_recall_at_5"],
                    retrieval_mrr_at_10=verdict["retrieval_mrr_at_10"],
                    relevant_source_hit=verdict["relevant_source_hit"],
                    actual_tools=verdict["actual_tools"],
                    tool_calls=tool_calls,
                    cache_status=cache_status,
                    termination_reason=termination_reason,
                    budget_violated=budget_violated,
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
                    error_message=str(exc),
                    steps_count=0,
                    replan_count=0,
                    faithfulness=None,
                    answer_correctness=None,
                    citation_precision=None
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
                "tool_call_count": result_row.tool_call_count,
                "llm_compose_calls": result_row.llm_compose_calls,
                "gate_pass": result_row.gate_pass,
                "citation_coverage": result_row.citation_coverage,
                "unsupported_critical_count": result_row.unsupported_critical_count,
                "generated_answer": result_row.generated_answer,
                "ground_truth": result_row.ground_truth,
                "error_message": result_row.error_message,
                "factual_correctness": result_row.factual_correctness,
                "correctness_explanation": result_row.correctness_explanation,
                "steps_count": result_row.steps_count,
                "replan_count": result_row.replan_count,
                "faithfulness": result_row.faithfulness,
                "answer_correctness": result_row.answer_correctness,
                "citation_precision": result_row.citation_precision,
                "internal_weighted_support": result_row.internal_weighted_support,
                "internal_unsupported_supporting_count": result_row.internal_unsupported_supporting_count,
                "internal_unsupported_contextual_count": result_row.internal_unsupported_contextual_count,
                "external_unsupported_supporting_count": result_row.external_unsupported_supporting_count,
                "external_unsupported_contextual_count": result_row.external_unsupported_contextual_count,
                "external_weighted_support": result_row.external_weighted_support,
                "final_benchmark_status": result_row.final_benchmark_status,
                "ground_truth_status": result_row.ground_truth_status,
                "answer_quality_pass": result_row.answer_quality_pass,
                "agent_behavior_pass": result_row.agent_behavior_pass,
                "required_fact_total": result_row.required_fact_total,
                "required_fact_matched": result_row.required_fact_matched,
                "required_fact_coverage": result_row.required_fact_coverage,
                "missing_required_facts": result_row.missing_required_facts,
                "forbidden_fact_hits": result_row.forbidden_fact_hits,
                "external_unsupported_critical_count": result_row.external_unsupported_critical_count,
                "external_evaluation_complete": result_row.external_evaluation_complete,
                "verifier_false_negative": result_row.verifier_false_negative,
                "routing_correct": result_row.routing_correct,
                "tool_selection_correct": result_row.tool_selection_correct,
                "invalid_tool_call_count": result_row.invalid_tool_call_count,
                "unnecessary_tool_call_count": result_row.unnecessary_tool_call_count,
                "replan_evidence_gain": result_row.replan_evidence_gain,
                "replan_helpful": result_row.replan_helpful,
                "repair_unsupported_before": result_row.repair_unsupported_before,
                "repair_unsupported_after": result_row.repair_unsupported_after,
                "repair_success": result_row.repair_success,
                "retrieval_recall_at_5": result_row.retrieval_recall_at_5,
                "retrieval_mrr_at_10": result_row.retrieval_mrr_at_10,
                "relevant_source_hit": result_row.relevant_source_hit,
                "actual_tools": result_row.actual_tools,
                "tool_calls": result_row.tool_calls,
                "cache_status": result_row.cache_status,
                "termination_reason": result_row.termination_reason,
                "budget_violated": result_row.budget_violated,
            })

    async with db_session_factory() as db:
        run_res = await db.execute(select(BenchmarkRun).where(BenchmarkRun.id == run_id))
        run = run_res.scalar_one()

        run.status = "completed"
        run.completed_at = func.now()
        
        if completed > 0:
            # Legacy pass_rate remains an internal-gate alias for old clients only.
            run.pass_rate = round(internal_gate_passes / completed, 4)
            run.internal_gate_pass_rate = run.pass_rate
            run.final_benchmark_pass_rate = round(final_benchmark_passes / completed, 4)
            run.ground_truth_match_rate = round(ground_truth_matches / completed, 4)
            run.false_gate_pass_rate = round(false_gate_passes / completed, 4)
            run.cold_average_latency_ms = (
                round(sum(cold_latencies) / len(cold_latencies), 2) if cold_latencies else None
            )
            run.warm_average_latency_ms = (
                round(sum(warm_latencies) / len(warm_latencies), 2) if warm_latencies else None
            )
            all_latencies = [*cold_latencies, *warm_latencies]
            run.average_latency_ms = round(sum(all_latencies) / len(all_latencies), 2)
            run.average_citation_coverage = round(total_coverage / completed, 4)
            run.total_unsupported_critical = total_unsupported
            run.dataset_version = "agentic_acceptance_v3"
            run.evaluator_version = "benchmark_policy_v1"

        await db.commit()
        
        await benchmark_broker.publish(run_id, {
            "type": "done",
            "status": "completed",
            "summary": {
                "pass_rate": run.pass_rate,
                "internal_gate_pass_rate": run.internal_gate_pass_rate,
                "final_benchmark_pass_rate": run.final_benchmark_pass_rate,
                "ground_truth_match_rate": run.ground_truth_match_rate,
                "false_gate_pass_rate": run.false_gate_pass_rate,
                "cold_average_latency_ms": run.cold_average_latency_ms,
                "warm_average_latency_ms": run.warm_average_latency_ms,
                "average_latency_ms": run.average_latency_ms,
                "average_citation_coverage": run.average_citation_coverage,
                "total_unsupported_critical": run.total_unsupported_critical
            }
        })


async def evaluate_query_metrics(
    query_text: str,
    generated_answer: str,
    ground_truth: str,
    retrieved_contexts: list[str]
) -> dict:
    default_res = {
        "factual_correctness": None,
        "correctness_explanation": "Không thể đánh giá.",
        "faithfulness": None,
        "answer_correctness": None,
        "citation_precision": None,
        "external_unsupported_critical_count": None,
        "external_unsupported_supporting_count": None,
        "external_unsupported_contextual_count": None,
        "external_weighted_support": None,
    }
    if not generated_answer or not ground_truth:
        default_res["correctness_explanation"] = "Không tìm thấy câu trả lời sinh ra hoặc đáp án chuẩn."
        return default_res
    try:
        from app.services.llm.client import get_llm_client
        from app.services.llm.json_parser import parse_llm_json

        contexts_str = "\n\n".join([f"- {c}" for c in retrieved_contexts if c]) if retrieved_contexts else "Không có ngữ cảnh."

        prompt = (
            f"Bạn là chuyên gia đánh giá hệ thống RAG (Retrieval-Augmented Generation) cho Lịch sử Việt Nam.\n"
            f"Hãy tính toán các chỉ số chất lượng (thang điểm từ 0.0 đến 1.0) cho kết quả sinh ra dưới đây:\n\n"
            f"Câu hỏi (Question): {query_text}\n"
            f"Ngữ cảnh trích xuất (Contexts): {contexts_str}\n"
            f"Đáp án chuẩn (Ground Truth): {ground_truth}\n"
            f"Câu trả lời sinh ra (Generated Answer): {generated_answer}\n\n"
            f"Định nghĩa các chỉ số cần tính:\n"
            f"1. Faithfulness (Độ trung thực): Tỷ lệ các thông tin trong Câu trả lời sinh ra được suy diễn trực tiếp từ Ngữ cảnh trích xuất. (Chỉ lấy thông tin từ Ngữ cảnh, không dùng tri thức bên ngoài).\n"
            f"2. Answer Correctness (Độ chính xác của câu trả lời): Mức độ tương đồng về ngữ nghĩa và độ chính xác của các sự kiện/mốc thời gian/nhân vật giữa Câu trả lời sinh ra so với Đáp án chuẩn.\n"
            f"3. Citation Precision (Độ chính xác trích dẫn): Tỷ lệ các thông tin trích dẫn nguồn trong Câu trả lời sinh ra thực sự chính xác và được hỗ trợ đầy đủ bởi nguồn tài liệu tương ứng trong Ngữ cảnh.\n\n"
            f"Nhiệm vụ của bạn:\n"
            f"1. Đánh giá 'factual_correctness' (true/false) xem câu trả lời có khớp với Đáp án chuẩn không.\n"
            f"2. Tính điểm số thực cho 'faithfulness', 'answer_correctness', 'citation_precision' (từ 0.0 đến 1.0).\n"
            f"3. Trả về đúng định dạng JSON sau, không bọc ngoài bất kỳ văn bản nào khác:\n"
            f"{{\n"
            f"  \"correctness\": true hoặc false,\n"
            f"  \"explanation\": \"Lý do ngắn gọn bằng tiếng Việt (tối đa 2 câu)\",\n"
            f"  \"faithfulness\": <float từ 0.0 đến 1.0>,\n"
            f"  \"answer_correctness\": <float từ 0.0 đến 1.0>,\n"
            f"  \"citation_precision\": <float từ 0.0 đến 1.0>,\n"
            f"  \"external_unsupported_critical_count\": <số claim critical không được ngữ cảnh hỗ trợ>,\n"
            f"  \"external_unsupported_supporting_count\": <số claim supporting không được ngữ cảnh hỗ trợ>,\n"
            f"  \"external_unsupported_contextual_count\": <số claim contextual không được ngữ cảnh hỗ trợ>,\n"
            f"  \"external_weighted_support\": <float từ 0.0 đến 1.0>\n"
            f"}}\n"
        )
        
        text = await get_llm_client().generate(
            prompt,
            system="Bạn là giám khảo RAG khách quan. Chỉ trả về JSON.",
            max_tokens=4000,
        )
        res = parse_llm_json(text)
        if res and isinstance(res, dict):
            return {
                "factual_correctness": bool(res.get("correctness")),
                "correctness_explanation": str(res.get("explanation") or ""),
                "faithfulness": res.get("faithfulness") if isinstance(res.get("faithfulness"), (int, float)) else None,
                "answer_correctness": res.get("answer_correctness") if isinstance(res.get("answer_correctness"), (int, float)) else None,
                "citation_precision": res.get("citation_precision") if isinstance(res.get("citation_precision"), (int, float)) else None,
                "external_unsupported_critical_count": (
                    int(res.get("external_unsupported_critical_count"))
                    if isinstance(res.get("external_unsupported_critical_count"), int)
                    else None
                ),
                "external_unsupported_supporting_count": (
                    int(res.get("external_unsupported_supporting_count"))
                    if isinstance(res.get("external_unsupported_supporting_count"), int)
                    else None
                ),
                "external_unsupported_contextual_count": (
                    int(res.get("external_unsupported_contextual_count"))
                    if isinstance(res.get("external_unsupported_contextual_count"), int)
                    else None
                ),
                "external_weighted_support": (
                    res.get("external_weighted_support")
                    if isinstance(res.get("external_weighted_support"), (int, float))
                    else None
                ),
            }
    except Exception as exc:
        print(f"Error during query metrics evaluation: {exc}")
        default_res["correctness_explanation"] = f"Lỗi đánh giá: {str(exc)}"
    return default_res
