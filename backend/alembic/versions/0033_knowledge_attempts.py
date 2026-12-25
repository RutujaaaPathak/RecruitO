"""Private career practice attempts."""
import sqlalchemy as sa
from alembic import op
from app.knowledge_schema_v1 import define

revision = "0033_knowledge_attempts"
down_revision = "0032_learning_resources"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ("career_milestones", "career_tasks"):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    define(metadata).create(op.get_bind())


def downgrade():
    raise RuntimeError("Keep learning history. Use a reviewed restore plan.")
