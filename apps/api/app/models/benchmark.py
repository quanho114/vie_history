from datetime import datetime
from uuid import uuid4
from sqlalchemy import String, Text, DateTime, ForeignKey, Index, func, Float, Boolean, Integer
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
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    run: Mapped["BenchmarkRun"] = relationship("BenchmarkRun", back_populates="results")
