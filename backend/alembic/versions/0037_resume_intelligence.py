"""Resume versions, job targets, tailoring and immutable application snapshots.

Existing uploads and applications are not changed. Older applications get no snapshot,
because what was submitted with them was never recorded.
"""
import sqlalchemy as sa
from alembic import op
from app.resume_schema_v1 import define

revision = "0037_resume_intelligence"
down_revision = "0036_project_mentor"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ("users", "jobs", "resumes", "applications", "candidate_projects"):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    conn = op.get_bind()
    for table in define(metadata).values():
        table.create(conn, checkfirst=True)


def downgrade():
    raise RuntimeError("Resume versions and submitted applications are retained. Restore a reviewed backup to roll back.")
