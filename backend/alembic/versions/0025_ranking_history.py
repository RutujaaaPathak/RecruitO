# RecruitO ranking — minimal history. No names, raw evidence or labels.
from alembic import op
import sqlalchemy as sa

revision = "0025_ranking_history"
down_revision = "0024_account_deletion"
branch_labels = depends_on = None


def upgrade():
    op.create_table("ranking_history",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("job_id", sa.Integer, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("application_id", sa.Integer, sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(32), nullable=False),
        sa.Column("model", sa.String(24), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("position", sa.Integer),
        sa.Column("score", sa.Float),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("run_id","application_id",name="uq_rank_run_application"))
    op.create_index("ix_ranking_job","ranking_history",["job_id","created_at"])


def downgrade():
    op.drop_table("ranking_history")
