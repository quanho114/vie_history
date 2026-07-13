"""add benchmark claim severity

Revision ID: 9d02f43e6c11
Revises: 6e5d9a71b942
Create Date: 2026-07-13
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "9d02f43e6c11"
down_revision: Union[str, None] = "6e5d9a71b942"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("benchmark_results", sa.Column("internal_weighted_support", sa.Float(), nullable=True))
    op.add_column("benchmark_results", sa.Column("internal_unsupported_supporting_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("benchmark_results", sa.Column("internal_unsupported_contextual_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("benchmark_results", sa.Column("external_unsupported_supporting_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("benchmark_results", sa.Column("external_unsupported_contextual_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("benchmark_results", sa.Column("external_weighted_support", sa.Float(), nullable=True))


def downgrade() -> None:
    for column in (
        "external_weighted_support", "external_unsupported_contextual_count",
        "external_unsupported_supporting_count", "internal_unsupported_contextual_count",
        "internal_unsupported_supporting_count", "internal_weighted_support",
    ):
        op.drop_column("benchmark_results", column)
