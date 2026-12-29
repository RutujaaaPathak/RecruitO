"""Practice interviews stand on their own. They no longer need a job application."""
import sqlalchemy as sa
from alembic import op

revision = "0045_practice_interviews"
down_revision = "0044_execution_jobs"
branch_labels = depends_on = None


def upgrade():
    op.alter_column("video_interviews", "application_id", existing_type=sa.Integer(), nullable=True)
    # What the candidate chose: skills and level, or HR sections.
    op.add_column("video_interviews", sa.Column("focus", sa.JSON(), nullable=True))


def downgrade():
    raise RuntimeError("Practice interviews without an application would be lost. Restore a reviewed backup to roll back.")
