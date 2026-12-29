"""Add durable progress tracking for simple assessment jobs.

Revision ID: 0020_simple_job_progress
Revises: 0019_assessment_types
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "0020_simple_job_progress"
down_revision = "0019_assessment_types"
branch_labels = None
depends_on = None


def _column(inspector, table: str, name: str):
    return next(
        (c for c in inspector.get_columns(table) if c["name"] == name), None
    )


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if _column(inspector, "assessment_generation_jobs", "stage") is None:
        op.add_column(
            "assessment_generation_jobs",
            sa.Column(
                "stage",
                sa.String(),
                nullable=False,
                server_default="requested",
            ),
        )
    assessment_column = _column(
        inspector, "assessment_generation_jobs", "assessment_id"
    )
    if assessment_column is not None and assessment_column["nullable"]:
        return
    op.alter_column(
        "assessment_generation_jobs",
        "assessment_id",
        existing_type=sa.Integer(),
        nullable=True,
    )


def downgrade():
    inspector = sa.inspect(op.get_bind())
    assessment_column = _column(
        inspector, "assessment_generation_jobs", "assessment_id"
    )
    null_jobs = op.get_bind().execute(
        sa.text(
            "SELECT COUNT(*) FROM assessment_generation_jobs "
            "WHERE assessment_id IS NULL"
        )
    ).scalar()
    if assessment_column is not None and not assessment_column["nullable"] and not null_jobs:
        op.alter_column(
            "assessment_generation_jobs",
            "assessment_id",
            existing_type=sa.Integer(),
            nullable=False,
        )
    if _column(inspector, "assessment_generation_jobs", "stage") is not None:
        op.drop_column("assessment_generation_jobs", "stage")
