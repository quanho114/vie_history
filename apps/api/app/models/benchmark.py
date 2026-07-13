from datetime import datetime
from uuid import uuid4
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base

class BenchmarkRun(Base):
    __tablename__ = "benchmark_runs"
    __table_args__ = (
        Index("idx_benchmark_runs_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )
    user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(20), # "running" | "completed" | "failed" | "aborted"
        default="running",
        nullable=False,
    )
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)

    total_queries: Mapped[int] = mapped_column(Integer, nullable=False)
    completed_queries: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_queries: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    pass_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_citation_coverage: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_unsupported_critical: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    internal_gate_pass_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_benchmark_pass_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    ground_truth_match_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    false_gate_pass_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    cold_average_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    warm_average_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    dataset_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    evaluator_version: Mapped[str | None] = mapped_column(String(50), nullable=True)

    results: Mapped[list["BenchmarkResult"]] = relationship(
        "BenchmarkResult",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="BenchmarkResult.created_at",
    )


class BenchmarkResult(Base):
    __tablename__ = "benchmark_results"
    __table_args__ = (
        Index("idx_benchmark_results_run_id", "run_id"),
    )

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )
    run_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("benchmark_runs.id", ondelete="CASCADE"),
        nullable=False,
    )

    query_id: Mapped[str] = mapped_column(String(50), nullable=False)
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    
    expected_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    actual_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    tool_call_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    llm_compose_calls: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    
    gate_pass: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    citation_coverage: Mapped[float | None] = mapped_column(Float, nullable=True)
    unsupported_critical_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    
    generated_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    ground_truth: Mapped[str] = mapped_column(Text, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    # LLM-as-a-judge factual evaluation
    factual_correctness: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    correctness_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    # Agent execution details
    steps_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    replan_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # RAGAS-style evaluation metrics
    faithfulness: Mapped[float | None] = mapped_column(Float, nullable=True)
    answer_correctness: Mapped[float | None] = mapped_column(Float, nullable=True)
    citation_precision: Mapped[float | None] = mapped_column(Float, nullable=True)

    # External and deterministic benchmark verdicts. Keep these independent from gate_pass.
    final_benchmark_status: Mapped[str] = mapped_column(
        String(20), default="UNSCORED", nullable=False
    )
    ground_truth_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    answer_quality_pass: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    agent_behavior_pass: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    required_fact_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    required_fact_matched: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    required_fact_coverage: Mapped[float | None] = mapped_column(Float, nullable=True)
    missing_required_facts: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    forbidden_fact_hits: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    external_unsupported_critical_count: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    external_evaluation_complete: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verifier_false_negative: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Agent behavior and performance evidence retained for audit and dashboard detail.
    routing_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    tool_selection_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    invalid_tool_call_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unnecessary_tool_call_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    replan_evidence_gain: Mapped[float | None] = mapped_column(Float, nullable=True)
    replan_helpful: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    repair_unsupported_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    repair_unsupported_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    repair_success: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    retrieval_recall_at_5: Mapped[float | None] = mapped_column(Float, nullable=True)
    retrieval_mrr_at_10: Mapped[float | None] = mapped_column(Float, nullable=True)
    relevant_source_hit: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    internal_weighted_support: Mapped[float | None] = mapped_column(Float, nullable=True)
    internal_unsupported_supporting_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    internal_unsupported_contextual_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    external_unsupported_supporting_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    external_unsupported_contextual_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    external_weighted_support: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_tools: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    tool_calls: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    cache_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    termination_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    budget_violated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    run: Mapped["BenchmarkRun"] = relationship("BenchmarkRun", back_populates="results")
