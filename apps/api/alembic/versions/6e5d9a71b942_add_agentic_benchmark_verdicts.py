"""add agentic benchmark verdicts

Revision ID: 6e5d9a71b942
Revises: 1d2199fd2a57
Create Date: 2026-07-13
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "6e5d9a71b942"
down_revision: Union[str, None] = "1d2199fd2a57"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("benchmark_runs", sa.Column("internal_gate_pass_rate", sa.Float(), nullable=True))
    op.add_column("benchmark_runs", sa.Column("final_benchmark_pass_rate", sa.Float(), nullable=True))
    op.add_column("benchmark_runs", sa.Column("ground_truth_match_rate", sa.Float(), nullable=True))
    op.add_column("benchmark_runs", sa.Column("false_gate_pass_rate", sa.Float(), nullable=True))
    op.add_column("benchmark_runs", sa.Column("cold_average_latency_ms", sa.Float(), nullable=True))
    op.add_column("benchmark_runs", sa.Column("warm_average_latency_ms", sa.Float(), nullable=True))
    op.add_column("benchmark_runs", sa.Column("dataset_version", sa.String(length=50), nullable=True))
    op.add_column("benchmark_runs", sa.Column("evaluator_version", sa.String(length=50), nullable=True))
    op.add_column("benchmark_results", sa.Column("final_benchmark_status", sa.String(length=20), nullable=False, server_default="UNSCORED"))
    op.add_column("benchmark_results", sa.Column("ground_truth_status", sa.String(length=20), nullable=True))
    op.add_column("benchmark_results", sa.Column("answer_quality_pass", sa.Boolean(), nullable=True))
    op.add_column("benchmark_results", sa.Column("agent_behavior_pass", sa.Boolean(), nullable=True))
    op.add_column("benchmark_results", sa.Column("required_fact_total", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("benchmark_results", sa.Column("required_fact_matched", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("benchmark_results", sa.Column("required_fact_coverage", sa.Float(), nullable=True))
    op.add_column("benchmark_results", sa.Column("missing_required_facts", sa.JSON(), nullable=True))
    op.add_column("benchmark_results", sa.Column("forbidden_fact_hits", sa.JSON(), nullable=True))
    op.add_column("benchmark_results", sa.Column("external_unsupported_critical_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("benchmark_results", sa.Column("external_evaluation_complete", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("benchmark_results", sa.Column("verifier_false_negative", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("benchmark_results", sa.Column("routing_correct", sa.Boolean(), nullable=True))
    op.add_column("benchmark_results", sa.Column("tool_selection_correct", sa.Boolean(), nullable=True))
    op.add_column("benchmark_results", sa.Column("invalid_tool_call_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("benchmark_results", sa.Column("unnecessary_tool_call_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("benchmark_results", sa.Column("replan_evidence_gain", sa.Float(), nullable=True))
    op.add_column("benchmark_results", sa.Column("replan_helpful", sa.Boolean(), nullable=True))
    op.add_column("benchmark_results", sa.Column("repair_unsupported_before", sa.Integer(), nullable=True))
    op.add_column("benchmark_results", sa.Column("repair_unsupported_after", sa.Integer(), nullable=True))
    op.add_column("benchmark_results", sa.Column("repair_success", sa.Boolean(), nullable=True))
    op.add_column("benchmark_results", sa.Column("retrieval_recall_at_5", sa.Float(), nullable=True))
    op.add_column("benchmark_results", sa.Column("retrieval_mrr_at_10", sa.Float(), nullable=True))
    op.add_column("benchmark_results", sa.Column("relevant_source_hit", sa.Boolean(), nullable=True))
    op.add_column("benchmark_results", sa.Column("actual_tools", sa.JSON(), nullable=True))
    op.add_column("benchmark_results", sa.Column("tool_calls", sa.JSON(), nullable=True))
    op.add_column("benchmark_results", sa.Column("cache_status", sa.String(length=30), nullable=True))
    op.add_column("benchmark_results", sa.Column("termination_reason", sa.String(length=100), nullable=True))
    op.add_column("benchmark_results", sa.Column("budget_violated", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    for column in (
        "budget_violated", "termination_reason", "cache_status", "tool_calls", "actual_tools",
        "relevant_source_hit", "retrieval_mrr_at_10", "retrieval_recall_at_5", "repair_success",
        "repair_unsupported_after", "repair_unsupported_before", "replan_helpful",
        "replan_evidence_gain", "unnecessary_tool_call_count", "invalid_tool_call_count",
        "tool_selection_correct", "routing_correct", "verifier_false_negative",
        "external_evaluation_complete", "external_unsupported_critical_count", "forbidden_fact_hits", "missing_required_facts",
        "required_fact_coverage", "required_fact_matched", "required_fact_total",
        "agent_behavior_pass", "answer_quality_pass", "ground_truth_status", "final_benchmark_status",
    ):
        op.drop_column("benchmark_results", column)
    for column in (
        "evaluator_version", "dataset_version", "warm_average_latency_ms", "cold_average_latency_ms",
        "false_gate_pass_rate", "ground_truth_match_rate", "final_benchmark_pass_rate",
        "internal_gate_pass_rate",
    ):
        op.drop_column("benchmark_runs", column)
