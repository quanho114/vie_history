"""add user and project scope to ingestion jobs"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "ingest_scope_001"
down_revision: Union[str, None] = "add_acad_meta_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "ingest_jobs",
        sa.Column("user_id", sa.UUID(as_uuid=False), nullable=True),
    )
    op.add_column(
        "ingest_jobs",
        sa.Column("project_id", sa.UUID(as_uuid=False), nullable=True),
    )
    op.create_foreign_key(
        "fk_ingest_jobs_user_id_users",
        "ingest_jobs",
        "users",
        ["user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_ingest_jobs_project_id_projects",
        "ingest_jobs",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("idx_ingest_jobs_user_id", "ingest_jobs", ["user_id"])
    op.create_index("idx_ingest_jobs_project_id", "ingest_jobs", ["project_id"])


def downgrade() -> None:
    op.drop_index("idx_ingest_jobs_project_id", table_name="ingest_jobs")
    op.drop_index("idx_ingest_jobs_user_id", table_name="ingest_jobs")
    op.drop_constraint("fk_ingest_jobs_project_id_projects", "ingest_jobs", type_="foreignkey")
    op.drop_constraint("fk_ingest_jobs_user_id_users", "ingest_jobs", type_="foreignkey")
    op.drop_column("ingest_jobs", "project_id")
    op.drop_column("ingest_jobs", "user_id")
