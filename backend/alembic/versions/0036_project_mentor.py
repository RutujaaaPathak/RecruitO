"""Projects, mentoring, read-only repository evidence, technical viva and portfolios."""
import sqlalchemy as sa
from alembic import op
from app.project_catalog_v1 import seed
from app.project_schema_v1 import define

revision = "0036_project_mentor"
down_revision = "0035_resource_details"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ("users", "career_goals"):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    for name in ("career_skills", "career_roles"):
        sa.Table(name, metadata, sa.Column("name", sa.String(100), primary_key=True))
    conn = op.get_bind()
    tables = define(metadata)
    for table in tables.values():
        table.create(conn, checkfirst=True)
    seed(conn, tables)


def downgrade():
    raise RuntimeError("Project work and submissions are retained. Restore a reviewed backup to roll back.")
