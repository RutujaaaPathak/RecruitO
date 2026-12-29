"""Frozen schema for revision 0036. Projects, mentoring, repository evidence and viva.

Everything derived from a repository references it with ON DELETE CASCADE, so
disconnecting a repository removes its analyses, excerpts and embeddings together.
"""
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


def one_of(column, values):
    return sa.CheckConstraint(f"{column} IN ({','.join(repr(v) for v in values.split())})")


def define(metadata):
    def table(name, *args):
        return sa.Table(name, metadata, *args)

    def col(name, typ=sa.Text, **kw):
        return sa.Column(name, typ, nullable=False, **kw)

    def ref(name, target, cascade=True, **kw):
        link = sa.ForeignKey(target, ondelete="CASCADE" if cascade else None)
        return sa.Column(name, link, nullable=kw.pop("nullable",False), **kw)

    def owner(**kw):
        return ref("user_id","users.id",cascade=False,**kw)

    def pk():
        return col("id", sa.Integer, primary_key=True)

    def stamp(name, **kw):
        return sa.Column(name, sa.DateTime(timezone=True), **kw)

    def created(name="created"):
        return stamp(name, nullable=False, server_default=sa.func.now())

    def flag(name):
        return col(name, sa.Boolean, server_default="false")

    # Curated library. Seeded by the migration and never written by the API.
    catalog = table("project_catalog", col("key",primary_key=True), col("title"), col("family"), col("level"),
        col("hours",sa.Integer), col("data",sa.JSON), one_of("level","Beginner Intermediate Advanced"),
        sa.CheckConstraint("hours > 0"))
    catalog_roles = table("project_catalog_roles", ref("project",catalog.c.key,primary_key=True),
        ref("role","career_roles.name",primary_key=True,index=True))
    catalog_skills = table("project_catalog_skills", ref("project",catalog.c.key,primary_key=True),
        ref("skill","career_skills.name",primary_key=True,index=True), col("kind"), one_of("kind","requires develops"))

    projects = table("candidate_projects", pk(), owner(), ref("goal","career_goals.id",cascade=False,nullable=True,index=True),
        ref("catalog",catalog.c.key,cascade=False,nullable=True), col("title"), col("origin"), col("status"),
        col("spec",sa.JSON), flag("ai"), col("revision",sa.Integer,server_default="1"), created(), created("updated"),
        stamp("started"), stamp("finished"), one_of("origin","recommended custom"),
        one_of("status","saved active completed archived"),
        sa.CheckConstraint("status <> 'completed' OR finished IS NOT NULL"))
    sa.Index("ix_project_user", projects.c.user_id, projects.c.status)
    sa.Index("uq_project_open", projects.c.user_id, projects.c.catalog, unique=True,
             postgresql_where=projects.c.status!="archived")

    picks = table("project_recommendations", pk(), owner(), ref("goal","career_goals.id",cascade=False),
        ref("catalog",catalog.c.key), col("batch",sa.Integer), col("rank",sa.Integer), col("score",sa.Float),
        col("parts",sa.JSON), col("reasons",sa.JSON), created(), sa.UniqueConstraint("goal","batch","catalog"),
        sa.CheckConstraint("score BETWEEN 0 AND 1"))
    sa.Index("ix_project_pick", picks.c.user_id, picks.c.goal, picks.c.batch)

    # status is what the candidate reports. Demonstrated work is derived from submissions only.
    milestones = table("project_milestones", pk(), ref("project",projects.c.id), col("position",sa.Integer), col("key"),
        col("title"), col("detail",sa.JSON), col("minutes",sa.Integer), col("status",server_default="pending"),
        created("updated"), sa.UniqueConstraint("project","position"), sa.UniqueConstraint("project","key"),
        one_of("status","pending in_progress completed"))
    needs = table("project_milestone_links", ref("milestone",milestones.c.id,primary_key=True),
        ref("requires",milestones.c.id,primary_key=True), sa.CheckConstraint("milestone <> requires"))
    submissions = table("project_submissions", pk(), ref("milestone",milestones.c.id), col("number",sa.Integer),
        col("request"), col("content",sa.JSON), col("status",server_default="submitted"), sa.Column("review",sa.JSON),
        created(), stamp("reviewed"), sa.UniqueConstraint("milestone","number"), sa.UniqueConstraint("milestone","request"),
        one_of("status","submitted reviewing demonstrated partial needs_improvement insufficient"))

    connections = table("github_connections", pk(), owner(unique=True), col("login"), col("github",sa.BigInteger,unique=True),
        created("verified"))
    # Only a digest of the code is stored. used is set the first time a check finds it.
    challenges = table("github_challenges", pk(), owner(index=True), col("login"), col("digest"), created(),
        stamp("expires",nullable=False), stamp("used"), col("tries",sa.Integer,server_default="0"))
    repositories = table("project_repositories", pk(), owner(), ref("connection",connections.c.id),
        col("github",sa.BigInteger), col("name"), col("branch"),
        sa.Column("project",sa.ForeignKey(projects.c.id,ondelete="SET NULL"),index=True),
        flag("fork"), col("meta",sa.JSON), flag("store_code"), flag("ai_code"), created(),
        sa.UniqueConstraint("user_id","github"), sa.CheckConstraint("store_code OR NOT ai_code"))
    analyses = table("repository_analyses", pk(), ref("repository",repositories.c.id,index=True), sa.Column("commit",sa.Text),
        col("version"), col("status",server_default="queued"), sa.Column("summary",sa.JSON), sa.Column("error",sa.Text),
        created(), stamp("finished"), one_of("status","queued running ready failed"))
    # Findings per file, keyed by Git blob, so a refresh only reads what changed.
    files = table("repository_files", ref("repository",repositories.c.id,primary_key=True), col("path",primary_key=True),
        col("sha"), col("language"), col("size",sa.Integer), col("version"), col("data",sa.JSON))
    code = table("code_evidence", pk(), ref("analysis",analyses.c.id,index=True), col("capability"), col("level",sa.Integer),
        col("path"), col("start",sa.Integer), col("end",sa.Integer), sa.Column("symbol",sa.Text), col("commit"),
        col("attribution"), col("note"), sa.CheckConstraint("level BETWEEN 1 AND 6"),
        sa.CheckConstraint('"end" >= start'), one_of("attribution","candidate sole unknown"))
    cache = table("github_cache", owner(primary_key=True), col("path",primary_key=True), col("etag"), col("body",sa.JSON),
        created("fetched"))

    chunks = table("project_chunks", pk(), owner(), ref("project",projects.c.id,nullable=True,index=True),
        ref("repository",repositories.c.id,nullable=True,index=True), col("source"), col("ref"), sa.Column("path",sa.Text),
        sa.Column("start",sa.Integer), sa.Column("end",sa.Integer), sa.Column("commit",sa.Text), sa.Column("symbol",sa.Text),
        col("content"), col("digest"), sa.Column("embedding",Vector(384)), created(),
        sa.CheckConstraint("(project IS NULL) <> (repository IS NULL)"))
    sa.Index("uq_project_chunk", chunks.c.user_id, sa.func.coalesce(chunks.c.project,0),
             sa.func.coalesce(chunks.c.repository,0), chunks.c.source, chunks.c.ref, chunks.c.digest, unique=True)

    # One durable queue for slow work. A lease that runs out makes the job available again.
    jobs = table("project_jobs", pk(), owner(index=True), col("kind"), col("target",sa.Integer), col("status",server_default="queued"),
        col("attempts",sa.Integer,server_default="0"), created("due"), stamp("lease"), sa.Column("stage",sa.Text),
        col("done",sa.Integer,server_default="0"), col("total",sa.Integer,server_default="0"), sa.Column("error",sa.Text),
        created(), stamp("finished"), one_of("kind","analysis agent"), one_of("status","queued running done failed cancelled"))
    open_job = jobs.c.status.in_(("queued","running"))
    sa.Index("uq_project_job", jobs.c.kind, jobs.c.target, unique=True, postgresql_where=open_job)
    sa.Index("ix_project_job_due", jobs.c.due, postgresql_where=open_job)

    sessions = table("mentor_sessions", pk(), ref("project",projects.c.id,index=True), owner(), col("objective"),
        sa.Column("question",sa.Text), col("status",server_default="queued"), col("state",sa.JSON),
        col("steps",sa.Integer,server_default="0"), col("calls",sa.Integer,server_default="0"), sa.Column("result",sa.JSON),
        sa.Column("reason",sa.Text), created(), created("updated"), one_of("status","queued running waiting done failed stopped"))
    sa.Index("uq_mentor_open", sessions.c.project, unique=True, postgresql_where=sessions.c.status.in_(("queued","running")))
    steps = table("mentor_steps", ref("session",sessions.c.id,primary_key=True), col("seq",sa.Integer,primary_key=True),
        col("tool"), col("input",sa.JSON), sa.Column("output",sa.JSON), col("summary"), col("status"), col("chosen"),
        col("attempts",sa.Integer), col("ms",sa.Integer), created(), one_of("status","ok failed"), one_of("chosen","policy model"))
    proposals = table("project_proposals", pk(), ref("project",projects.c.id,index=True), col("kind"), col("digest"),
        col("title"), col("reason"), col("payload",sa.JSON), col("status",server_default="proposed"), created(), stamp("decided"),
        one_of("kind","task revision topic"), one_of("status","proposed accepted rejected"),
        sa.CheckConstraint("(status = 'proposed') = (decided IS NULL)"), sa.UniqueConstraint("project","digest"))
    messages = table("project_messages", pk(), ref("project",projects.c.id,index=True), col("role"), col("content"),
        col("citations",sa.JSON), col("basis"), created(), one_of("role","candidate mentor"))

    vivas = table("project_vivas", pk(), ref("project",projects.c.id), col("number",sa.Integer), col("status",server_default="active"),
        col("basis",sa.JSON), sa.Column("report",sa.JSON), created(), stamp("finished"), sa.UniqueConstraint("project","number"),
        one_of("status","active completed abandoned"), sa.CheckConstraint("(status = 'active') = (finished IS NULL)"))
    sa.Index("uq_viva_active", vivas.c.project, unique=True, postgresql_where=vivas.c.status=="active")
    questions = table("project_viva_questions", ref("viva",vivas.c.id,primary_key=True), col("position",sa.Integer,primary_key=True),
        col("category"), col("topic"), col("question"), col("guide",sa.JSON), sa.Column("source",sa.JSON),
        sa.Column("parent",sa.Integer), sa.Column("answer",sa.Text), sa.Column("evaluation",sa.JSON), stamp("answered"),
        sa.CheckConstraint("(answered IS NULL) = (answer IS NULL)"))
    reports = table("project_reports", pk(), ref("project",projects.c.id), col("kind"), col("number",sa.Integer), col("data",sa.JSON),
        sa.Column("edits",sa.JSON), col("version",sa.Integer,server_default="1"), created(), created("updated"),
        sa.UniqueConstraint("project","kind","number"), one_of("kind","evaluation portfolio"))

    skills = table("practical_skill_evidence", pk(), owner(), col("skill"), col("source"), ref("project",projects.c.id,nullable=True),
        ref("repository",repositories.c.id,nullable=True,index=True), ref("submission",submissions.c.id,nullable=True),
        ref("viva",vivas.c.id,nullable=True), col("classification"), sa.Column("path",sa.Text), sa.Column("start",sa.Integer),
        sa.Column("end",sa.Integer), sa.Column("commit",sa.Text), col("method"), col("explanation"), col("limitation"),
        col("digest"), created("observed"), sa.UniqueConstraint("user_id","digest"),
        one_of("source","repository submission viva"),
        sa.CheckConstraint("classification IN ('Detected','Partially demonstrated','Demonstrated','Requires further verification')"))
    sa.Index("ix_practical_skill", skills.c.user_id, skills.c.skill)
    return dict(catalog=catalog,catalog_roles=catalog_roles,catalog_skills=catalog_skills,projects=projects,picks=picks,
        milestones=milestones,needs=needs,submissions=submissions,connections=connections,challenges=challenges,
        repositories=repositories,analyses=analyses,files=files,code=code,cache=cache,chunks=chunks,jobs=jobs,
        sessions=sessions,steps=steps,proposals=proposals,messages=messages,vivas=vivas,questions=questions,
        reports=reports,skills=skills)
