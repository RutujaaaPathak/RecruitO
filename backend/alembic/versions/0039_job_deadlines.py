"""Application deadlines with the employer's timezone. One new table.

Existing deadlines are not rewritten. They have no row here, and end with their day in India.
"""
import sqlalchemy as sa
from alembic import op
from app.deadline_schema_v1 import define

revision = "0039_job_deadlines"
down_revision = "0038_job_discovery"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    sa.Table("jobs", metadata, sa.Column("id", sa.Integer, primary_key=True))
    define(metadata).create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Chosen deadline timezones are retained. Restore a reviewed backup to roll back.")
