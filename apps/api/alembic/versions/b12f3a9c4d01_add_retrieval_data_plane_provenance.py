"""add retrieval data plane provenance

Revision ID: b12f3a9c4d01
Revises: 9d02f43e6c11
Create Date: 2026-07-13 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "b12f3a9c4d01"
down_revision: str | None = "9d02f43e6c11"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("page_id", sa.String(length=100), nullable=True))
    op.add_column("documents", sa.Column("revision_id", sa.String(length=255), nullable=True))
    op.add_column("documents", sa.Column("revision_timestamp", sa.DateTime(timezone=True), nullable=True))
    op.add_column("documents", sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "documents",
        sa.Column("is_truncated", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("documents", sa.Column("truncation_reason", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("original_size_bytes", sa.BigInteger(), nullable=True))
    op.add_column("documents", sa.Column("raw_html_hash", sa.String(length=64), nullable=True))
    op.add_column("documents", sa.Column("canonical_text_hash", sa.String(length=64), nullable=True))
    op.add_column("documents", sa.Column("reconciliation_status", sa.String(length=30), nullable=True))
    op.add_column("documents", sa.Column("reconciliation_report", postgresql.JSONB(), nullable=True))
    op.add_column("documents", sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_documents_revision_id", "documents", ["revision_id"], unique=False)

    op.add_column("document_chunks", sa.Column("revision_id", sa.String(length=255), nullable=True))
    op.add_column("document_chunks", sa.Column("content_hash", sa.String(length=64), nullable=True))
    op.add_column("document_chunks", sa.Column("section_path", postgresql.JSONB(), nullable=True))
    op.add_column("document_chunks", sa.Column("paragraph_ids", postgresql.ARRAY(sa.String()), nullable=True))
    op.add_column("document_chunks", sa.Column("char_start", sa.Integer(), nullable=True))
    op.add_column("document_chunks", sa.Column("char_end", sa.Integer(), nullable=True))
    op.add_column("document_chunks", sa.Column("token_start", sa.Integer(), nullable=True))
    op.add_column("document_chunks", sa.Column("token_end", sa.Integer(), nullable=True))
    op.add_column("document_chunks", sa.Column("embedding_model_id", sa.String(length=500), nullable=True))
    op.add_column("document_chunks", sa.Column("embedding_dimension", sa.Integer(), nullable=True))
    op.add_column("document_chunks", sa.Column("embedding_version", sa.String(length=100), nullable=True))
    op.add_column("document_chunks", sa.Column("embedded_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_document_chunks_revision_id", "document_chunks", ["revision_id"], unique=False)
    op.create_index("ix_document_chunks_content_hash", "document_chunks", ["content_hash"], unique=False)
    op.create_unique_constraint(
        "uq_chunks_revision_index_hash",
        "document_chunks",
        ["document_id", "revision_id", "chunk_index", "content_hash"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_chunks_revision_index_hash", "document_chunks", type_="unique")
    op.drop_index("ix_document_chunks_content_hash", table_name="document_chunks")
    op.drop_index("ix_document_chunks_revision_id", table_name="document_chunks")
    for column in (
        "embedded_at",
        "embedding_version",
        "embedding_dimension",
        "embedding_model_id",
        "token_end",
        "token_start",
        "char_end",
        "char_start",
        "paragraph_ids",
        "section_path",
        "content_hash",
        "revision_id",
    ):
        op.drop_column("document_chunks", column)

    op.drop_index("ix_documents_revision_id", table_name="documents")
    for column in (
        "reconciled_at",
        "reconciliation_report",
        "reconciliation_status",
        "canonical_text_hash",
        "raw_html_hash",
        "original_size_bytes",
        "truncation_reason",
        "is_truncated",
        "retrieved_at",
        "revision_timestamp",
        "revision_id",
        "page_id",
    ):
        op.drop_column("documents", column)
