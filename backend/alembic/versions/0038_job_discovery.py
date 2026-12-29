"""Structured job facts, recommendations, saved jobs, feedback and job alerts.

Existing tables are not changed. The job index is filled by the running application,
because it is derived from the listings and needs the language model.
"""
import sqlalchemy as sa
from alembic import op
from app.discovery_schema_v1 import define

revision = "0038_job_discovery"
down_revision = "0037_resume_intelligence"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ("users", "jobs", "companies"):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    conn = op.get_bind()
    conn.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))
    for table in define(metadata).values():
        table.create(conn, checkfirst=True)


def downgrade():
    raise RuntimeError("Saved jobs, feedback and alert history are retained. Restore a reviewed backup to roll back.")
