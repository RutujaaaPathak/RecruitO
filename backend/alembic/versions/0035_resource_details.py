"""Verified resource details, concept tags and the evidence behind each recommendation."""
import sqlalchemy as sa
from alembic import op
from app.adaptive_schema_v1 import define as adaptive
from app.learning_schema_v1 import define as learning
from app.resource_catalog_v1 import seed
from app.resource_schema_v1 import define

revision = "0035_resource_details"
down_revision = "0034_adaptive_learning"
branch_labels = depends_on = None


def upgrade():
    metadata = sa.MetaData()
    for name in ("users", "career_goals", "career_plans", "career_milestones", "career_tasks"):
        sa.Table(name, metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table("career_skills", metadata, sa.Column("name", sa.String(100), primary_key=True))
    library, links = learning(metadata)[:2]
    adaptive(metadata)
    conn = op.get_bind()
    tables = define(metadata)
    for table in tables.values():
        # API startup runs create_all, which may have added an empty copy already.
        table.create(conn, checkfirst=True)
    seed(conn, library, links, tables)


def downgrade():
    raise RuntimeError("Recommendation history is retained. Restore a reviewed backup to roll back.")
