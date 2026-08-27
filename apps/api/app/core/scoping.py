"""Reusable user/project visibility predicates for persisted resources."""

from __future__ import annotations

from sqlalchemy import and_, or_, select, true

from app.models.document import Document
from app.models.ingest_job import IngestJob
from app.models.project import Project, ProjectMember
from app.models.user import User


def is_admin(user: User) -> bool:
    """Return whether a user may inspect all tenant-scoped resources."""
    return getattr(user, "role", "user") == "admin"


def _member_project_ids(user: User):
    return select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)


def document_visibility(user: User, project_id: str | None = None):
    """Build the SQL visibility predicate for documents.

    Documents without a project are the shared historical corpus. Project-bound
    documents are visible to their creator or to a project member. Admins can
    see all documents, optionally narrowed to one project.
    """
    if is_admin(user):
        return Document.project_id == project_id if project_id else true()

    project_membership = Document.project_id.in_(_member_project_ids(user))
    owner_or_member = or_(Document.created_by == user.id, project_membership)
    if project_id:
        return and_(Document.project_id == project_id, owner_or_member)

    return or_(
        Document.project_id.is_(None),
        Document.created_by == user.id,
        project_membership,
    )


def ingest_job_visibility(user: User, project_id: str | None = None):
    """Build the SQL visibility predicate for ingestion jobs."""
    if is_admin(user):
        return IngestJob.project_id == project_id if project_id else true()

    project_membership = IngestJob.project_id.in_(_member_project_ids(user))
    owner_or_member = or_(IngestJob.user_id == user.id, project_membership)
    if project_id:
        return and_(IngestJob.project_id == project_id, owner_or_member)
    return owner_or_member


async def user_can_access_project(db, user: User, project_id: str) -> bool:
    """Check project membership/ownership without leaking project existence."""
    if is_admin(user):
        result = await db.execute(select(Project.id).where(Project.id == project_id))
        return result.scalar_one_or_none() is not None

    result = await db.execute(
        select(Project.id)
        .outerjoin(ProjectMember, ProjectMember.project_id == Project.id)
        .where(
            Project.id == project_id,
            or_(
                Project.created_by == user.id,
                ProjectMember.user_id == user.id,
            ),
        )
    )
    return result.scalar_one_or_none() is not None
