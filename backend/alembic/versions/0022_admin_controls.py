"""Add admin action history and shared monitoring preferences."""
from alembic import op
import sqlalchemy as sa

revision = "0022_admin_controls"
down_revision = "0021_coding_guide_usage"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("admin_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Integer(), nullable=False),
        sa.Column("target", sa.String(32), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_admin_target", "admin_audit", ["target", "target_id", "id"])
    op.create_table("admin_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("report_days", sa.Integer(), nullable=False),
        sa.Column("posting_limit", sa.Integer(), nullable=False),
        sa.Column("application_limit", sa.Integer(), nullable=False))


def downgrade():
    op.drop_table("admin_settings")
    op.drop_table("admin_audit")
