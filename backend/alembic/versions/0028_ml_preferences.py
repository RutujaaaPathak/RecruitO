"""Add optional shared ML settings without changing existing admin preferences."""
from alembic import op
import sqlalchemy as sa

revision = "0028_ml_preferences"
down_revision = "0027_ml_incidents"
branch_labels = depends_on = None


def upgrade():
    op.add_column("admin_settings", sa.Column("ml_preferences", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("admin_settings", "ml_preferences")
