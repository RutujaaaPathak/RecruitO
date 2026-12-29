"""Frozen schema for revision 0039. The exact moment at which an application deadline ends.

`jobs.deadline` keeps the calendar day the employer typed. A row here exists only when the employer chose a
timezone. `closes_at` is stored in UTC. `day` ties the row to one date, so an older row can never apply to a new date.
"""
import sqlalchemy as sa


def define(metadata):
    return sa.Table("job_deadlines", metadata,
        sa.Column("job", sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("closes_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
