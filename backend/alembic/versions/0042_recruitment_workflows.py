"""Hiring workflows, interview details, scheduling plans and scorecards. Existing applications and interviews are not changed."""
import sqlalchemy as sa
from alembic import op
from app.workflow_schema_v1 import define

revision = "0042_recruitment_workflows"
down_revision = "0041_talent_discovery"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ('users', 'companies', 'jobs', 'applications', 'assessments', 'assessment_assignments', 'interviews'):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    conn = op.get_bind()
    for table in define(metadata).values():
        table.create(conn, checkfirst=True)


def downgrade():
    raise RuntimeError("Workflow history and scorecards are retained. Restore a reviewed backup to roll back.")
