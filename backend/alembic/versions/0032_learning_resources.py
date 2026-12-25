"""Add a learning library alongside existing career plans."""
from alembic import op
import sqlalchemy as sa
from app.learning_schema_v1 import define
from app.learning_catalog_v1 import seed

revision = "0032_learning_resources"
down_revision = "0031_career_roadmap"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ("users", "career_milestones", "career_tasks"):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table("career_skills", metadata, sa.Column("name", sa.String(100), primary_key=True))
    conn = op.get_bind()
    tables = define(metadata)
    for table in tables:
        table.create(conn)
    seed(conn, tables)


def downgrade():
    raise RuntimeError("Learning history is retained. Restore a reviewed backup to roll back.")
