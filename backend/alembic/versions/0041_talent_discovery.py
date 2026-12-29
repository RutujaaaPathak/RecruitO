"""Candidate discovery by consent, talent pools and invitations. No candidate is discoverable after this revision until they choose to be."""
import sqlalchemy as sa
from alembic import op
from app.talent_schema_v1 import define

revision = "0041_talent_discovery"
down_revision = "0040_hiring_teams"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ('users', 'companies', 'jobs', 'applications', 'resume_versions'):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    conn = op.get_bind()
    conn.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))
    for table in define(metadata).values():
        table.create(conn, checkfirst=True)


def downgrade():
    raise RuntimeError("Consent records, pools and invitations are retained. Restore a reviewed backup to roll back.")
