"""Track help per candidate coding problem. NULL means legacy history."""
from alembic import op
import sqlalchemy as sa

revision = "0021_coding_guide_usage"
down_revision = "0020_simple_job_progress"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("coding_problems", sa.Column("guide_usage", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("coding_problems", "guide_usage")
