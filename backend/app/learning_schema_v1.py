"""Frozen schema for revision 0032."""
import sqlalchemy as sa


def define(metadata):
    def table(name, *args):
        return sa.Table("learning_" + name, metadata, *args)

    def col(name, typ=sa.Text, **kw):
        return sa.Column(name, typ, nullable=False, **kw)

    def ref(name, target, **kw):
        return col(name, sa.ForeignKey(target), **kw)

    resources = table("resources", col("key", primary_key=True), col("title"),
                      sa.Column("url", sa.Text, unique=True), col("kind"), col("language"),
                      col("level"), col("minutes", sa.Integer), col("cost"), col("source"),
                      col("quality", sa.Float), sa.CheckConstraint("minutes > 0 AND quality BETWEEN 0 AND 1"))
    links = table("topics", ref("topic", "career_skills.name", primary_key=True),
                  ref("resource", resources.c.key, primary_key=True))
    picks = table("recommendations", col("id", sa.Integer, primary_key=True),
                  ref("milestone", "career_milestones.id"),
                  sa.Column("task", sa.ForeignKey("career_tasks.id")),
                  ref("resource", resources.c.key), col("score", sa.Float), col("reason"),
                  col("updated", sa.DateTime(timezone=True), server_default=sa.func.now()))
    sa.Index("uq_learning_scope", picks.c.milestone, sa.func.coalesce(picks.c.task, 0),
             picks.c.resource, unique=True)
    feedback = table("feedback", ref("user_id", "users.id", primary_key=True),
                     col("topic", primary_key=True), ref("resource", resources.c.key, primary_key=True),
                     ref("recommendation", picks.c.id), col("bookmarked", sa.Boolean, server_default="false"),
                     col("completed", sa.Boolean, server_default="false"), sa.Column("rating", sa.Integer),
                     sa.CheckConstraint("rating BETWEEN 1 AND 5"))
    cache = table("cache", col("key", primary_key=True), col("data", sa.JSON),
                  col("expires", sa.DateTime(timezone=True)))
    return resources, links, picks, feedback, cache
