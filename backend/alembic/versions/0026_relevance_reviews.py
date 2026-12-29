# RecruitO ranking — append-only recruiter annotations
from alembic import op
import sqlalchemy as sa

revision = "0026_relevance_reviews"
down_revision = "0025_ranking_history"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "relevance_reviews",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("application_id", sa.Integer, sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("label", sa.Integer),
        sa.Column("reason", sa.String(32), nullable=False),
        sa.Column("rubric", sa.String(24), nullable=False),
        sa.Column("independent", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("application_id", "revision", name="uq_relevance_revision"),
        sa.CheckConstraint("label IN (0, 1) OR label IS NULL", name="ck_relevance_binary"),
    )


def downgrade():
    op.drop_table("relevance_reviews")
