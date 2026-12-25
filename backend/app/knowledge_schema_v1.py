"""Frozen schema for migration 0033."""
import sqlalchemy as sa


def define(metadata):
    table = sa.Table("career_knowledge_attempts", metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("milestone", sa.ForeignKey("career_milestones.id"), nullable=False, index=True),
        sa.Column("task", sa.ForeignKey("career_tasks.id")),
        sa.Column("difficulty", sa.Text, nullable=False),
        sa.Column("paper", sa.JSON, nullable=False),
        sa.Column("answers", sa.JSON),
        sa.Column("report", sa.JSON),
        sa.Column("started", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("submitted", sa.DateTime(timezone=True)),
        sa.CheckConstraint("difficulty IN ('Beginner','Intermediate','Advanced')"),
        sa.CheckConstraint("(submitted IS NULL) = (report IS NULL)"))
    sa.Index("uq_knowledge_active", table.c.milestone, unique=True,
             postgresql_where=table.c.submitted.is_(None))
    return table
