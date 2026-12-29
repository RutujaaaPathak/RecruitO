"""Persistent ML incident timeline and retryable admin email deliveries."""
from alembic import op
import sqlalchemy as sa

revision = "0027_ml_incidents"
down_revision = "0026_relevance_reviews"
branch_labels = depends_on = None


def upgrade():
    op.create_table("ml_incidents",
        sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("open_key",sa.String(64),unique=True),
        sa.Column("initial",sa.JSON,nullable=False),
        sa.Column("latest",sa.JSON,nullable=False),
        sa.Column("opened",sa.DateTime(timezone=True),nullable=False),
        sa.Column("observed",sa.DateTime(timezone=True),nullable=False),
        sa.Column("resolved",sa.DateTime(timezone=True)))
    op.create_table("ml_deliveries",
        sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("incident",sa.Integer,sa.ForeignKey("ml_incidents.id"),nullable=False),
        sa.Column("recipient",sa.Integer,sa.ForeignKey("users.id",ondelete="CASCADE"),nullable=False),
        sa.Column("event",sa.String(12),nullable=False),
        sa.Column("state",sa.String(12),nullable=False),
        sa.Column("attempts",sa.Integer,nullable=False,server_default="0"),
        sa.Column("due",sa.DateTime(timezone=True),nullable=False),
        sa.Column("sent",sa.DateTime(timezone=True)),
        sa.UniqueConstraint("incident","recipient","event",name="uq_ml_delivery"))
    op.create_index("ix_ml_due","ml_deliveries",["state","due"])
    op.create_table("ml_worker",
        sa.Column("id",sa.Integer,primary_key=True,autoincrement=False),
        sa.Column("checked",sa.DateTime(timezone=True)),
        sa.Column("mail_enabled",sa.Boolean,nullable=False,server_default=sa.false()))
    op.execute("INSERT INTO ml_worker(id) VALUES (1)")


def downgrade():
    op.drop_table("ml_deliveries")
    op.drop_table("ml_incidents")
    op.drop_table("ml_worker")
