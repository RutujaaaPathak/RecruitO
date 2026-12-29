"""Frozen schema for revision 0041. Candidate discovery by consent, talent pools and invitations.

`talent_index` and `talent_passages` hold only what a candidate chose to share. They are rebuilt when a
choice changes and deleted when discovery is switched off.
"""
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

from app.schema_parts import col, flag, maybe, number, one_of, person, pk, ref, stamp, when

WORDS = ARRAY(sa.Text)


def define(metadata):
    def table(name, *args):
        return sa.Table("talent_"+name, metadata, *args)

    def words(name):
        return col(name,WORDS,server_default="{}")

    profiles = table("profiles", person("user_id",primary_key=True), col("audience",server_default="private"), col("headline",server_default=""), col("summary",server_default=""),
        words("roles"), words("technologies"), words("locations"), words("modes"), words("employment"), maybe("salary_min",sa.Float), maybe("salary_max",sa.Float), maybe("currency",sa.String(3)), maybe("period"),
        maybe("available",sa.Date), maybe("notice_days",sa.Integer), maybe("graduation",sa.Integer), maybe("years",sa.Float), maybe("relocate",sa.Boolean),
        flag("show_name","true"), flag("invites","true"), flag("external_ai"), ref("resume","resume_versions.id","SET NULL",True),
        col("projects",ARRAY(sa.Integer),server_default="{}"), words("skills"), number("version","1"), when("consented"), stamp("updated"),
        one_of("audience","private approved selected"), one_of("period","hour month year"), sa.CheckConstraint("salary_min >= 0 AND salary_max >= salary_min"),
        sa.CheckConstraint("graduation BETWEEN 1980 AND 2100"), sa.CheckConstraint("notice_days BETWEEN 0 AND 365"), sa.CheckConstraint("years BETWEEN 0 AND 60"))
    sa.Index("ix_talent_audience", profiles.c.audience)
    companies = table("companies", person("user_id",primary_key=True), ref("company","companies.id",primary_key=True), col("rule"), stamp(), one_of("rule","allow block"))
    consent = table("consent_log", pk(), person("user_id"), col("action"), col("details",sa.JSON), stamp())
    sa.Index("ix_talent_consent", consent.c.user_id, consent.c.id)
    index = table("index", ref("user_id","talent_profiles.user_id",primary_key=True), col("digest",sa.String(64)), words("names"), words("shown"), col("evidence",sa.JSON), col("content",sa.JSON),
        col("document"), sa.Column("embedding",Vector(384)), stamp("updated"))
    sa.Index("ix_talent_names", index.c.names, postgresql_using="gin")
    sa.Index("ix_talent_text", sa.func.to_tsvector(sa.literal_column("'simple'"),index.c.document), postgresql_using="gin")
    sa.Index("ix_talent_vector", index.c.embedding, postgresql_using="hnsw", postgresql_ops={"embedding":"vector_cosine_ops"})
    passages = table("passages", pk(), ref("user_id","talent_index.user_id"), col("source"), col("label"), col("text"), maybe("observed",sa.DateTime(timezone=True)), sa.Column("embedding",Vector(384)),
        one_of("source","profile resume project skill"))
    sa.Index("ix_talent_passages", passages.c.user_id)
    views = table("views", ref("company","companies.id",primary_key=True), person("viewer",primary_key=True), person("user_id",primary_key=True), number("times"), stamp("viewed"))
    searches = table("searches", pk(), ref("company","companies.id"), person("created_by"), col("name",sa.String(80)), col("query"), col("filters",sa.JSON), ref("job","jobs.id",nullable=True),
        flag("alert","true"), stamp("due"), stamp(), sa.UniqueConstraint("company","name"))
    hits = table("search_hits", ref("search","talent_searches.id",primary_key=True), person("user_id",primary_key=True), stamp())
    pools = table("pools", pk(), ref("company","companies.id"), col("name",sa.String(80)), col("note",server_default=""), ref("job","jobs.id","SET NULL",True), flag("saved"), person("created_by"), stamp(),
        sa.UniqueConstraint("company","name"))
    sa.Index("uq_talent_saved_pool", pools.c.company, unique=True, postgresql_where=sa.text("saved"))
    entries = table("pool_members", ref("pool","talent_pools.id",primary_key=True), person("user_id",primary_key=True), person("added_by"), col("note",server_default=""), words("tags"), stamp())
    sa.Index("ix_talent_pool_user", entries.c.user_id)
    invitations = table("invitations", pk(), ref("company","companies.id"), ref("job","jobs.id"), person("user_id"), person("sender"), col("message"), col("status",server_default="pending"), flag("contact"),
        ref("resume","resume_versions.id","SET NULL",True), ref("application","applications.id","SET NULL",True), when("expires"), stamp(), when("viewed"), when("responded"),
        one_of("status","pending accepted declined withdrawn expired"))
    sa.Index("uq_talent_invitation_live", invitations.c.job, invitations.c.user_id, unique=True, postgresql_where=sa.text("status IN ('pending','accepted')"))
    sa.Index("ix_talent_invitation_company", invitations.c.company, invitations.c.created)
    sa.Index("ix_talent_invitation_user", invitations.c.user_id, invitations.c.status)
    messages = table("invitation_messages", pk(), ref("invitation","talent_invitations.id"), person("author"), col("body"), stamp())
    sa.Index("ix_talent_messages", messages.c.invitation)
    return dict(profiles=profiles,companies=companies,consent=consent,index=index,passages=passages,views=views,searches=searches,hits=hits,pools=pools,entries=entries,invitations=invitations,messages=messages)
