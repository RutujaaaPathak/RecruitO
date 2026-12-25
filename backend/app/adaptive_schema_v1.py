"""Frozen schema for revision 0034. Future revisions must not edit this definition."""
import sqlalchemy as sa

SOURCES = "source IN ('quiz','adaptive')"


def define(metadata):
    def table(name, *args):
        return sa.Table(name, metadata, *args)

    def col(name, typ=sa.Text, **kw):
        return sa.Column(name, typ, nullable=False, **kw)

    def ref(name, target, **kw):
        return sa.Column(name, sa.ForeignKey(target), nullable=kw.pop("nullable",False), **kw)

    def pk():
        return col("id", sa.Integer, primary_key=True)

    def stamp(name, **kw):
        return sa.Column(name, sa.DateTime(timezone=True), **kw)

    def created(name="created"):
        return stamp(name, nullable=False, server_default=sa.func.now())

    level = "level IN ('Beginner','Intermediate','Advanced')"
    chance = "{0} BETWEEN 0 AND 1".format

    concepts = table("skill_concepts", col("key", primary_key=True), ref("skill","career_skills.name"),
        col("name"), col("position",sa.Integer), col("purpose"),
        sa.UniqueConstraint("skill","name"), sa.UniqueConstraint("skill","position"))
    edges = table("concept_prerequisites", ref("concept",concepts.c.key,primary_key=True),
        ref("requires",concepts.c.key,primary_key=True), sa.CheckConstraint("concept <> requires"))

    # The calendar day used for revision and planning. UTC until the client reports a zone.
    profiles = table("learning_profiles", ref("user_id","users.id",primary_key=True),
        col("timezone",server_default="UTC"), created("updated"))

    # One immutable row per eligible graded answer. The unique key makes grading retries harmless.
    # source_id is an attempt or session ID, so it cannot carry one foreign key.
    evidence = table("learning_evidence", pk(), ref("user_id","users.id"), ref("concept",concepts.c.key),
        col("source"), col("source_id",sa.Integer), col("item",sa.Integer), col("correct",sa.Boolean),
        col("kind"), col("level"), col("question"), created("observed"), created("recorded"),
        sa.UniqueConstraint("source","source_id","item"), sa.CheckConstraint(SOURCES), sa.CheckConstraint(level),
        sa.CheckConstraint("kind IN ('choice','numeric','coding')"))
    sa.Index("ix_evidence_trace", evidence.c.user_id, evidence.c.concept, evidence.c.observed)

    # Cached projection of the evidence. Safe to rebuild at any time.
    states = table("knowledge_states", ref("user_id","users.id",primary_key=True),
        ref("concept",concepts.c.key,primary_key=True), col("probability",sa.Float), col("answers",sa.Integer),
        col("correct",sa.Integer), col("model"), stamp("observed",nullable=False), created("updated"),
        sa.CheckConstraint(chance("probability")), sa.CheckConstraint("correct BETWEEN 0 AND answers"))

    sessions = table("adaptive_sessions", pk(), ref("user_id","users.id"), ref("goal","career_goals.id",index=True),
        ref("skill","career_skills.name"), ref("concept",concepts.c.key,nullable=True), col("purpose"),
        col("policy",sa.JSON), col("extra",sa.JSON), created("started"), stamp("deadline",nullable=False),
        stamp("finished"), sa.Column("stop",sa.Text), sa.Column("report",sa.JSON),
        sa.CheckConstraint("purpose IN ('adaptive','revision')"),
        sa.CheckConstraint("(finished IS NULL) = (stop IS NULL)"), sa.CheckConstraint("deadline > started"))
    sa.Index("uq_adaptive_open", sessions.c.user_id, sessions.c.skill, unique=True,
             postgresql_where=sessions.c.finished.is_(None))
    sa.Index("ix_adaptive_user", sessions.c.user_id, sessions.c.finished)

    questions = table("adaptive_questions", ref("session",sessions.c.id,primary_key=True),
        col("position",sa.Integer,primary_key=True), ref("concept",concepts.c.key), col("level"), col("family"),
        col("question",index=True), col("item",sa.JSON), col("selection",sa.JSON), created("served"),
        sa.Column("answer",sa.Integer), sa.Column("correct",sa.Boolean), stamp("answered"),
        sa.CheckConstraint(level), sa.CheckConstraint("(answered IS NULL) = (correct IS NULL)"))

    schedules = table("revision_schedules", ref("user_id","users.id",primary_key=True),
        ref("concept",concepts.c.key,primary_key=True), col("ease",sa.Float), col("interval",sa.Integer),
        col("streak",sa.Integer), col("successes",sa.Integer), col("lapses",sa.Integer), col("due",sa.Date),
        stamp("reviewed"), col("version",sa.Integer,server_default="1"),
        sa.CheckConstraint("ease >= 1.3"), sa.CheckConstraint("interval >= 1"))
    sa.Index("ix_revision_due", schedules.c.user_id, schedules.c.due)
    reviews = table("revision_reviews", pk(), ref("user_id","users.id"), ref("concept",concepts.c.key),
        col("kind"), sa.Column("quality",sa.Integer), sa.Column("source",sa.Text), sa.Column("source_id",sa.Integer),
        col("day",sa.Date), sa.Column("due_before",sa.Date), col("due_after",sa.Date),
        sa.Column("interval_before",sa.Integer), col("interval_after",sa.Integer),
        sa.Column("ease_before",sa.Float), col("ease_after",sa.Float), created(),
        sa.UniqueConstraint("user_id","concept","source","source_id"),
        sa.CheckConstraint("kind IN ('assessed','manual','postponed')"),
        sa.CheckConstraint("quality BETWEEN 0 AND 5"), sa.CheckConstraint("(kind = 'postponed') = (quality IS NULL)"))
    sa.Index("ix_review_day", reviews.c.user_id, reviews.c.day)

    changes = table("roadmap_revisions", pk(), ref("goal","career_goals.id",index=True), ref("plan","career_plans.id"),
        ref("applied","career_plans.id",nullable=True), col("status",server_default="proposed"),
        col("signals",sa.JSON), col("summary",sa.JSON), col("payload",sa.JSON), col("basis"), created(),
        stamp("decided"), sa.CheckConstraint("status IN ('proposed','accepted','rejected','superseded')"),
        sa.CheckConstraint("(status = 'proposed') = (decided IS NULL)"),
        sa.CheckConstraint("(status = 'accepted') = (applied IS NOT NULL)"))
    sa.Index("uq_revision_open", changes.c.goal, unique=True, postgresql_where=changes.c.status=="proposed")

    days = table("study_days", pk(), ref("goal","career_goals.id"), col("day",sa.Date), ref("plan","career_plans.id"),
        col("minutes",sa.Integer), col("rest",sa.Boolean), col("items",sa.JSON), col("done",sa.JSON), created("updated"),
        sa.UniqueConstraint("goal","day"), sa.CheckConstraint("minutes >= 0"))
    return dict(concepts=concepts,edges=edges,profiles=profiles,evidence=evidence,states=states,sessions=sessions,
                questions=questions,schedules=schedules,reviews=reviews,changes=changes,days=days)


# Evidence and review history may be added but never rewritten.
PROTECT = """
CREATE OR REPLACE FUNCTION learning_history_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'learning history is append-only'; END $$;
CREATE OR REPLACE TRIGGER evidence_append_only BEFORE UPDATE OR DELETE ON learning_evidence
    FOR EACH ROW EXECUTE FUNCTION learning_history_is_append_only();
CREATE OR REPLACE TRIGGER reviews_append_only BEFORE UPDATE OR DELETE ON revision_reviews
    FOR EACH ROW EXECUTE FUNCTION learning_history_is_append_only();
"""
