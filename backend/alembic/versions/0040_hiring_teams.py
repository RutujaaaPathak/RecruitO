"""Hiring team members, invitations, the audit trail and the event outbox. Existing accounts stay owners of their company."""
import sqlalchemy as sa
from alembic import op
from app.team_schema_v1 import define

revision = "0040_hiring_teams"
down_revision = "0039_job_deadlines"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ('users', 'companies', 'interview_calendars'):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    conn = op.get_bind()
    for table in define(metadata).values():
        table.create(conn, checkfirst=True)


def downgrade():
    raise RuntimeError("Team membership and audit history are retained. Restore a reviewed backup to roll back.")
