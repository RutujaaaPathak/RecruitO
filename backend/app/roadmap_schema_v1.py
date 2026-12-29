"""Frozen schema for revision 0031. Future revisions must not edit this definition."""
import sqlalchemy as sa


def define(metadata):
    def table(name, *columns):
        return sa.Table("career_"+name, metadata, *columns)

    def col(name, kind=sa.Text, **kw):
        return sa.Column(name, kind, nullable=False, **kw)

    def pk():
        return col("id", sa.Integer, primary_key=True)

    def fk(name, target, **kw):
        return sa.Column(name, sa.ForeignKey(target), nullable=False, **kw)

    def stamp(name="created_at"):
        return col(name, sa.DateTime(timezone=True), server_default=sa.func.now())

    roles = table("roles", col("name", sa.String(100), primary_key=True))
    skills = table("skills", col("name", sa.String(100), primary_key=True),
                   col("category"), col("description"), col("difficulty"), col("hours", sa.Integer),
                   col("target"), col("objective"), sa.CheckConstraint("hours > 0"))
    edges = table("prerequisites", fk("skill", skills.c.name, primary_key=True),
                  fk("requires", skills.c.name, primary_key=True), sa.CheckConstraint("skill <> requires"))
    links = table("role_skills", fk("role", roles.c.name, primary_key=True),
                  fk("skill", skills.c.name, primary_key=True), col("importance", sa.Integer),
                  sa.CheckConstraint("importance BETWEEN 1 AND 5"))
    goals = table("goals", pk(), fk("user_id", "users.id", index=True), col("role"),
                  col("settings", sa.JSON), col("revision", sa.Integer, server_default="1"),
                  stamp(), stamp("updated_at"), sa.Column("archived_at", sa.DateTime(timezone=True)))
    plans = table("plans", pk(), fk("goal_id", goals.c.id, index=True),
                  col("version", sa.Integer), col("goal_revision", sa.Integer),
                  col("snapshot", sa.JSON), stamp(),
                  sa.UniqueConstraint("goal_id","version"), sa.CheckConstraint("version > 0"))
    topics = table("milestones", pk(), fk("plan_id", plans.c.id), col("position", sa.Integer),
                   col("skill"), col("detail", sa.JSON), sa.UniqueConstraint("plan_id","position"),
                   sa.UniqueConstraint("plan_id","skill"))
    tasks = table("tasks", pk(), fk("milestone_id", topics.c.id), col("step", sa.Integer),
                  col("day", sa.Date), col("minutes", sa.Integer), col("status", sa.String(16)),
                  stamp("updated_at"), sa.UniqueConstraint("milestone_id","step"),
                  sa.CheckConstraint("minutes > 0 AND minutes <= 60"),
                  sa.CheckConstraint("status IN ('pending','in_progress','completed')"))
    return roles,skills,edges,links,goals,plans,topics,tasks
