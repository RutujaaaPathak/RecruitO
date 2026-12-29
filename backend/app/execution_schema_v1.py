"""Frozen schema for revision 0044. Durable execution jobs, their attempts and history, workers and the broker outbox.

PostgreSQL decides what runs and what counts. A broker only wakes workers.
"""
import sqlalchemy as sa

from app.schema_parts import col, flag, maybe, number, one_of, person, pk, ref, stamp, when

STATES = "created queued running retry_pending succeeded failed timed_out cancelled dead_lettered"
KINDS = "assessment_answer assessment_sample practice_submit practice_run ai_generation"


def define(metadata):
    workers = sa.Table("execution_workers", metadata, col("id",sa.String(36),primary_key=True), col("name",sa.String(120)), col("kind"), col("classes",sa.String(80)),
        number("slots"), flag("docker"), maybe("version",sa.String(40)), stamp("started"), stamp("beat"), when("stopped"), one_of("kind","local celery background"))
    sa.Index("ix_execution_workers_beat", workers.c.beat)
    jobs = sa.Table("execution_jobs", metadata, pk(), col("uid",sa.String(36),unique=True), col("kind"), col("klass"), person("user_id"),
        ref("company","companies.id",nullable=True), ref("assignment","assessment_assignments.id",nullable=True), ref("test","coding_tests.id",nullable=True),
        ref("generation","assessment_generation_jobs.id",nullable=True), maybe("question",sa.Integer),
        # What the result belongs to. Only the current job of a scope may write a result.
        maybe("scope",sa.String(80)), flag("current","true"),
        maybe("language",sa.String(16)), maybe("code"), col("digest",sa.String(64)), maybe("context",sa.JSON), maybe("key",sa.String(80)), col("correlation",sa.String(64)),
        col("status",server_default="created"), maybe("stage",sa.String(24)), number("done","0"), number("total","0"), number("attempts","0"), number("most","4"),
        number("allowance","0"), stamp("accepted"), stamp("due"), when("queued"), when("started"), when("finished"), maybe("run_ms",sa.Integer),
        maybe("lease",sa.String(36)), when("leased_until"), maybe("worker",sa.String(36)), maybe("error",sa.String(40)), maybe("outcome",sa.String(24)), maybe("result",sa.JSON),
        maybe("resolution",sa.String(24)), one_of("status",STATES), one_of("kind",KINDS), one_of("klass","official practice background"))
    sa.Index("uq_execution_current", jobs.c.scope, unique=True, postgresql_where=sa.text("current and scope is not null"))
    sa.Index("uq_execution_key", jobs.c.user_id, jobs.c.key, unique=True, postgresql_where=sa.text("key is not null"))
    sa.Index("ix_execution_waiting", jobs.c.klass, jobs.c.due, postgresql_where=sa.text("status in ('created','queued','retry_pending')"))
    sa.Index("ix_execution_running", jobs.c.leased_until, postgresql_where=sa.text("status = 'running'"))
    sa.Index("ix_execution_state", jobs.c.status, jobs.c.id)
    sa.Index("ix_execution_person", jobs.c.user_id, jobs.c.id)
    sa.Index("ix_execution_assignment", jobs.c.assignment, postgresql_where=sa.text("assignment is not null"))
    sa.Index("ix_execution_test", jobs.c.test, postgresql_where=sa.text("test is not null"))
    sa.Index("ix_execution_finished", jobs.c.finished, postgresql_where=sa.text("finished is not null"))
    attempts = sa.Table("execution_attempts", metadata, pk(), ref("job","execution_jobs.id"), number("number"), maybe("worker",sa.String(36)), col("lease",sa.String(36)),
        maybe("message",sa.String(64)), stamp("started"), when("finished"), maybe("outcome",sa.String(24)), maybe("error",sa.String(40)), maybe("run_ms",sa.Integer),
        sa.UniqueConstraint("job","number",name="uq_execution_attempt"))
    events = sa.Table("execution_events", metadata, pk(), ref("job","execution_jobs.id"), maybe("before",sa.String(16)), col("after",sa.String(16)), maybe("reason",sa.String(40)), stamp("at"))
    sa.Index("ix_execution_events", events.c.job, events.c.id)
    # One row per job. `sent` is empty while the broker still has to be told.
    outbox = sa.Table("execution_outbox", metadata, sa.Column("job",sa.ForeignKey("execution_jobs.id",ondelete="CASCADE"),primary_key=True), col("queue",sa.String(24)),
        stamp("due"), number("attempts","0"), when("sent"), stamp())
    sa.Index("ix_execution_outbox", outbox.c.due, postgresql_where=sa.text("sent is null"))
    # An attempt that ended for the candidate. `finalized` is set once, when no grading is open.
    closings = sa.Table("execution_closings", metadata, pk(), ref("assignment","assessment_assignments.id",nullable=True,unique=True), ref("test","coding_tests.id",nullable=True,unique=True),
        col("closed",sa.DateTime(timezone=True)), flag("auto"), stamp(), when("finalized"), sa.CheckConstraint("(assignment is null) <> (test is null)",name="ck_execution_closing"))
    sa.Index("ix_execution_closing_open", closings.c.id, postgresql_where=sa.text("finalized is null"))
    actions = sa.Table("execution_actions", metadata, pk(), ref("job","execution_jobs.id"), person("actor"), col("action",sa.String(16)), col("reason",sa.String(500)),
        col("before",sa.String(16)), stamp("at"), one_of("action","retry cancel void"))
    sa.Index("ix_execution_actions", actions.c.job, actions.c.id)
    return dict(workers=workers,jobs=jobs,attempts=attempts,events=events,outbox=outbox,closings=closings,actions=actions)
