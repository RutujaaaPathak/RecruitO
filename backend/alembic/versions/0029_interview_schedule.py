"""Support multiple interview rounds, calendar rules and append-only events."""
from alembic import op
import sqlalchemy as sa

revision = "0029_interview_schedule"
down_revision = "0028_ml_preferences"
branch_labels = depends_on = None


def upgrade():
    op.add_column("interviews",sa.Column("round_number",sa.Integer(),nullable=False,server_default="1"))
    op.create_index("uq_active_interview_round","interviews",["application_id","round_number"],
                    unique=True,postgresql_where=sa.text("status <> 'cancelled'"),
                    sqlite_where=sa.text("status <> 'cancelled'"))
    op.drop_index("ix_interviews_application_id",table_name="interviews")
    op.create_index("ix_interviews_application_id","interviews",["application_id"])
    op.create_index("ix_interviews_scheduled_at","interviews",["scheduled_at"])
    op.create_table("interview_calendars",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("owner_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("label",sa.String(80),nullable=False),
        sa.Column("rules",sa.JSON(),nullable=False),
        sa.Column("version",sa.Integer(),nullable=False),
        sa.UniqueConstraint("owner_id","label",name="uq_interview_calendar"))
    op.create_table("interview_events",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("actor_id",sa.Integer(),nullable=False),
        sa.Column("interview_id",sa.Integer()),
        sa.Column("action",sa.String(50),nullable=False),
        sa.Column("request_key",sa.String(64)),
        sa.Column("digest",sa.String(64)),
        sa.Column("details",sa.JSON(),nullable=False),
        sa.Column("created_at",sa.DateTime(),nullable=False),
        sa.UniqueConstraint("actor_id","request_key",name="uq_schedule_retry"))
    op.create_index("ix_interview_events_interview_id","interview_events",["interview_id"])


def downgrade():
    raise RuntimeError("A downgrade could discard scheduling history or merge rounds. Review manually.")
