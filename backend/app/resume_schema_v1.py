"""Frozen schema for revision 0037. Resume versions, analysis, job targets, tailoring and application snapshots.

A revision is never updated, so an analysis or an application can point at exactly what it used.
An application snapshot also carries its own copy, so deleting a resume cannot change it.
"""
import sqlalchemy as sa


def one_of(column, values):
    return sa.CheckConstraint(f"{column} IN ({','.join(repr(v) for v in values.split())})")


def define(metadata):
    def table(name, *args):
        return sa.Table(name, metadata, *args)

    def col(name, typ=sa.Text, **kw):
        return sa.Column(name, typ, nullable=False, **kw)

    def ref(name, target, delete="CASCADE", nullable=False, **kw):
        return sa.Column(name, sa.ForeignKey(target,ondelete=delete), nullable=nullable, **kw)

    def kept(name, target, **kw):       # The row outlives what it points at.
        return ref(name,target,"SET NULL",True,**kw)

    def owner():
        return ref("user_id","users.id",None,index=True)

    def pk():
        return col("id",sa.Integer,primary_key=True)

    def stamp(name="created"):
        return col(name,sa.DateTime(timezone=True),server_default=sa.func.now())

    # What a resume is compared with: a RecruitO job as it was, or a pasted description.
    targets = table("resume_targets", pk(), owner(), kept("job","jobs.id"), col("title"), sa.Column("company",sa.Text),
        col("description"), col("skills",sa.JSON), sa.Column("experience",sa.Text), col("digest",sa.String(64)), col("method"), stamp(),
        sa.UniqueConstraint("user_id","digest"), one_of("method","rules rules+ai"))
    requirements = table("resume_requirements", pk(), ref("target",targets.c.id), col("position",sa.Integer), col("text"), col("kind"),
        col("importance"), col("skills",sa.JSON), sa.Column("years",sa.Float), sa.Column("quote",sa.Text), col("origin"),
        sa.UniqueConstraint("target","position"), one_of("kind","skill soft experience education certification eligibility duty"),
        one_of("importance","mandatory preferred mentioned"), one_of("origin","listed rules ai"))

    versions = table("resume_versions", pk(), owner(), col("name"), col("origin"), kept("resume","resumes.id",unique=True),
        kept("parent","resume_versions.id"), kept("target",targets.c.id), col("template",server_default="classic"),
        col("status",server_default="active"), col("is_default",sa.Boolean,server_default="false"), col("current",sa.Integer,server_default="1"),
        stamp(), stamp("updated"), one_of("origin","upload builder tailored copy"), one_of("status","active archived"),
        one_of("template","classic modern compact"), sa.CheckConstraint("NOT is_default OR status = 'active'"), sa.CheckConstraint("current > 0"))
    sa.Index("uq_resume_default", versions.c.user_id, unique=True, postgresql_where=versions.c.is_default)
    revisions = table("resume_revisions", pk(), ref("version",versions.c.id), col("number",sa.Integer), col("content",sa.JSON), col("text"),
        col("digest",sa.String(64)), col("reason"), col("issues",sa.JSON), stamp(), sa.UniqueConstraint("version","number"))
    analyses = table("resume_analyses", pk(), ref("revision",revisions.c.id), col("algorithm"), col("report",sa.JSON), stamp(),
        sa.UniqueConstraint("revision","algorithm"))
    matches = table("resume_matches", pk(), ref("revision",revisions.c.id), ref("target",targets.c.id,index=True), col("algorithm"),
        col("report",sa.JSON), stamp(), sa.UniqueConstraint("revision","target","algorithm"))

    # Results and details the candidate stated and confirmed. Never inferred.
    facts = table("resume_facts", pk(), owner(), ref("project","candidate_projects.id",nullable=True), col("text"), stamp())

    tailorings = table("resume_tailorings", pk(), owner(), ref("revision",revisions.c.id), ref("target",targets.c.id), col("status",server_default="open"),
        col("ai",sa.Boolean,server_default="false"), col("notes",sa.JSON), kept("result",versions.c.id), stamp(),
        sa.Column("finished",sa.DateTime(timezone=True)), one_of("status","open applied discarded"),
        sa.CheckConstraint("status = 'open' OR finished IS NOT NULL"))
    suggestions = table("resume_suggestions", pk(), ref("tailoring",tailorings.c.id), col("position",sa.Integer), col("kind"), col("change",sa.JSON),
        col("before"), col("after"), col("reason"), col("effect"), col("origin"), col("decision",server_default="pending"), sa.Column("edited",sa.Text),
        sa.UniqueConstraint("tailoring","position"), one_of("effect","wording order evidence"), one_of("origin","rules ai"),
        one_of("decision","pending accepted rejected"))
    evidence = table("resume_suggestion_evidence", pk(), ref("suggestion",suggestions.c.id,index=True), col("source"), col("label"), col("excerpt"))

    # What was submitted. Written once with the application.
    snapshots = table("application_snapshots", ref("application","applications.id",primary_key=True), owner(), kept("revision",revisions.c.id),
        sa.Column("resume_name",sa.Text), sa.Column("content",sa.JSON), sa.Column("resume_text",sa.Text), sa.Column("resume_digest",sa.String(64)),
        col("template",server_default="classic"), col("job_title"), sa.Column("company",sa.Text), sa.Column("description",sa.Text), col("skills",sa.JSON),
        sa.Column("experience",sa.Text), col("requirements",sa.JSON), sa.Column("analysis",sa.JSON), col("algorithm"), stamp("submitted"))
    return dict(targets=targets,requirements=requirements,versions=versions,revisions=revisions,analyses=analyses,matches=matches,facts=facts,
                tailorings=tailorings,suggestions=suggestions,evidence=evidence,snapshots=snapshots)
