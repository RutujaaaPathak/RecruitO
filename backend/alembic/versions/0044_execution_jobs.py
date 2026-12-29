"""Durable execution jobs, attempts, history, workers and the broker outbox."""
import sqlalchemy as sa
from alembic import op
from app.execution_schema_v1 import define

revision = "0044_execution_jobs"
down_revision = "0043_offers_joining"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ("users","companies","assessment_assignments","coding_tests","assessment_generation_jobs"):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    conn = op.get_bind()
    for table in define(metadata).values():
        table.create(conn, checkfirst=True)


def downgrade():
    raise RuntimeError("Grading history and unresolved submissions are retained. Restore a reviewed backup to roll back.")
