"""Offers, joining and the recruiter assistant."""
import sqlalchemy as sa
from alembic import op
from app.offer_schema_v1 import define

revision = "0043_offers_joining"
down_revision = "0042_recruitment_workflows"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ('users', 'companies', 'applications'):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    conn = op.get_bind()
    for table in define(metadata).values():
        table.create(conn, checkfirst=True)


def downgrade():
    raise RuntimeError("Offers, joining records and conversations are retained. Restore a reviewed backup to roll back.")
