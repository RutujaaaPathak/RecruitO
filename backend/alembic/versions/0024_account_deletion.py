"""Mark permanent account closure separately from reversible suspension."""
from alembic import op
import sqlalchemy as sa

revision = "0024_account_deletion"
down_revision = "0023_account_preferences"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("users", "deleted_at")
