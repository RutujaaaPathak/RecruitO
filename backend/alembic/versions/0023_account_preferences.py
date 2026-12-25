"""Opt-in account preferences, authentication and applied hiring preferences."""
from alembic import op
import sqlalchemy as sa

revision = "0023_account_preferences"
down_revision = "0022_admin_controls"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("account_preferences", sa.JSON(), nullable=True))
    op.add_column("users", sa.Column("authenticator", sa.JSON(), nullable=True))
    op.add_column("applications", sa.Column("hiring_stage", sa.String(60), nullable=True))
    op.add_column("interviews", sa.Column("interview_preferences", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("interviews", "interview_preferences")
    op.drop_column("applications", "hiring_stage")
    op.drop_column("users", "authenticator")
    op.drop_column("users", "account_preferences")
