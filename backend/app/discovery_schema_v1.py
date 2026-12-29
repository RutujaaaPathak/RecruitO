"""Frozen schema for revision 0038. Structured job facts, candidate preferences, saved jobs, feedback and alerts.

The jobs table is not changed. `job_details` holds what the employer entered in structured fields.
`job_index` is derived from the listing and can be rebuilt at any time.
"""
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

from app.resume_schema_v1 import one_of

MODES = "remote hybrid onsite"
KINDS = "full_time part_time internship contract"


def define(metadata):
    def table(name, *args):
        return sa.Table("discovery_"+name, metadata, *args)

    def col(name, typ=sa.Text, **kw):
        return sa.Column(name, typ, nullable=False, **kw)

    def ref(name, target, delete="CASCADE", nullable=False, **kw):
        return sa.Column(name, sa.ForeignKey(target,ondelete=delete), nullable=nullable, **kw)

    def pk():
        return col("id",sa.Integer,primary_key=True)

    def stamp(name="created"):
        return col(name,sa.DateTime(timezone=True),server_default=sa.func.now())

    def facts():
        return (sa.Column("employment",sa.Text), sa.Column("mode",sa.Text), sa.Column("salary_min",sa.Float), sa.Column("salary_max",sa.Float),
            sa.Column("currency",sa.String(3)), sa.Column("period",sa.Text), sa.Column("years_min",sa.Float), sa.Column("years_max",sa.Float),
            sa.Column("graduation_from",sa.Integer), sa.Column("graduation_to",sa.Integer), sa.Column("education",sa.Text),
            one_of("employment",KINDS), one_of("mode",MODES), one_of("period","hour month year"),
            sa.CheckConstraint("salary_min >= 0 AND salary_max >= salary_min"), sa.CheckConstraint("years_min >= 0 AND years_max >= years_min"),
            sa.CheckConstraint("graduation_to >= graduation_from"))

    # What the employer stated. A missing value stays missing.
    details = table("job_details", ref("job","jobs.id",primary_key=True), *facts(), stamp("updated"))
    # Derived from the listing. `sources` says where each fact came from, `notes` what could not be settled.
    index = table("job_index", ref("job","jobs.id",primary_key=True), col("digest",sa.String(32)), *facts(),
        sa.Column("monthly_min",sa.Float), sa.Column("monthly_max",sa.Float), col("places",ARRAY(sa.Text)), col("skills",ARRAY(sa.Text)),
        col("requirements",sa.JSON), col("sources",sa.JSON), col("notes",sa.JSON), col("document"), sa.Column("embedding",Vector(384)), stamp("updated"))
    sa.Index("ix_discovery_skills", index.c.skills, postgresql_using="gin")
    sa.Index("ix_discovery_vector", index.c.embedding, postgresql_using="hnsw", postgresql_ops={"embedding":"vector_cosine_ops"})
    sa.Index("ix_discovery_filters", index.c.employment, index.c.mode)

    preferences = table("preferences", ref("user_id","users.id",None,primary_key=True), col("roles",sa.JSON), col("locations",sa.JSON), col("modes",sa.JSON),
        col("employment",sa.JSON), sa.Column("salary",sa.Float), sa.Column("graduation",sa.Integer), col("companies",sa.JSON),
        col("personalise",sa.Boolean,server_default="true"), col("use_feedback",sa.Boolean,server_default="true"), col("alerts",sa.JSON), col("weights",sa.JSON),
        stamp("updated"), sa.CheckConstraint("salary >= 0"), sa.CheckConstraint("graduation BETWEEN 1980 AND 2100"))
    collections = table("collections", pk(), ref("user_id","users.id",None), col("name",sa.String(60)), stamp(), sa.UniqueConstraint("user_id","name"))
    saved = table("saved_jobs", ref("user_id","users.id",None,primary_key=True), ref("job","jobs.id",primary_key=True),
        ref("collection",collections.c.id,"SET NULL",True), col("note",server_default=""), stamp())
    feedback = table("feedback", ref("user_id","users.id",None,primary_key=True), ref("job","jobs.id",primary_key=True), col("verdict"),
        sa.Column("reason",sa.Text), stamp("updated"), one_of("verdict","good bad hidden"))
    hidden = table("hidden_companies", ref("user_id","users.id",None,primary_key=True), ref("company","companies.id",primary_key=True), stamp())
    views = table("views", ref("user_id","users.id",None,primary_key=True), ref("job","jobs.id",primary_key=True), col("times",sa.Integer,server_default="1"), stamp("viewed"))
    searches = table("saved_searches", pk(), ref("user_id","users.id",None,index=True), col("name",sa.String(80)), col("query"), col("filters",sa.JSON),
        col("alert",sa.Boolean,server_default="false"), stamp())
    # One row per thing a candidate was told. The unique key is what prevents repeats.
    alerts = table("alerts", pk(), ref("user_id","users.id",None), ref("job","jobs.id"), col("kind"), col("key"), col("reason"), stamp(),
        sa.UniqueConstraint("user_id","key"), one_of("kind","matching companies internships deadlines eligible demonstrated searches"))
    # What was true at the last check, so that only a change is announced.
    watch = table("watch", ref("user_id","users.id",None,primary_key=True), col("blocked",sa.JSON), col("skills",sa.JSON),
        sa.Column("due",sa.DateTime(timezone=True),nullable=False,index=True))
    # Computed recommendations. `basis` covers everything they depend on, so an old row is never served.
    feeds = table("feeds", ref("user_id","users.id",None,primary_key=True), col("basis",sa.String(64)), col("items",sa.JSON), col("context",sa.JSON), stamp())
    return dict(details=details,index=index,preferences=preferences,collections=collections,saved=saved,feedback=feedback,hidden=hidden,views=views,
                searches=searches,alerts=alerts,watch=watch,feeds=feeds)
