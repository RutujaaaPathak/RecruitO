"""Add candidate career plans. No updates to existing tables."""
from alembic import op
import sqlalchemy as sa
from app.roadmap_schema_v1 import define
from app.roadmap_catalog_v1 import seed

revision = "0031_career_roadmap"
down_revision = "0030_code_review"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    sa.Table("users",metadata,sa.Column("id",sa.Integer,primary_key=True))
    conn = op.get_bind()
    tables = define(metadata)
    for table in tables:
        table.create(conn)
    seed(conn,tables)


def downgrade():
    raise RuntimeError("Career history is retained. Restore a reviewed backup to roll back.")
