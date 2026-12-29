"""Versioned, source-free similarity evidence. Do not cascade existing deletions."""
from alembic import op
import sqlalchemy as sa

revision = "0030_code_review"
down_revision = "0029_interview_schedule"
branch_labels = depends_on = None


def upgrade():
    op.create_table("code_review_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        *(sa.Column(key, sa.Integer(), nullable=False) for key in
          ("assessment_id", "company_id", "question_id", "reviewer_id")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.UniqueConstraint("assessment_id","company_id","question_id","version","fingerprint",
                            name="uq_code_review_input"))


def downgrade():
    raise RuntimeError("Archive review history and obtain explicit approval before removal.")
