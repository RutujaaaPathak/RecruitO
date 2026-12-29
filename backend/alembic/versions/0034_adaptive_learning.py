"""Concept tags, knowledge tracing, adaptive sessions, revision and roadmap changes."""
import sqlalchemy as sa
from alembic import op
from app.adaptive_schema_v1 import PROTECT, define
from app.concept_catalog_v1 import seed

revision = "0034_adaptive_learning"
down_revision = "0033_knowledge_attempts"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ("users", "career_goals", "career_plans"):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table("career_skills", metadata, sa.Column("name", sa.String(100), primary_key=True))
    conn = op.get_bind()
    tables = define(metadata)
    for table in tables.values():
        # API startup runs create_all, which may have added an empty copy already.
        table.create(conn, checkfirst=True)
    seed(conn, tables["concepts"], tables["edges"])
    op.execute(PROTECT)


def downgrade():
    raise RuntimeError("Learning evidence is retained. Restore a reviewed backup to roll back.")
