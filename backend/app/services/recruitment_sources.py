"""Allowlisted source projections. No names, documents, answers or free-text notes in the mart."""
from functools import lru_cache
from sqlalchemy import text
from app import models as m
from app.routes.account_settings import visible
from app.routes.company_assessment_results import _paper, _section_result, _answers_index
from app.services.resume_parser import extract_skills_from_text, normalize_skill
from app.routes.relevance_reviews import RUBRIC


@lru_cache(maxsize=4096)
def recognized(value):
    return tuple(normalize_skill(s) for s in extract_skills_from_text(value))


def skills(values):
    if not isinstance(values, list):
        return []
    return sorted({s for v in values if isinstance(v, str) for s in recognized(v)})


def pct(value):
    if value is None:
        return None
    if not 0 <= value <= 100:
        raise ValueError("Out of range result")
    return round(float(value), 4)


def applications(db, key, candidates, cache):
    # No reliable updated_at on applications. Hash bounded ID ranges in the
    # same PostgreSQL snapshot and only retrieve bodies for changed ranges.
    signatures = db.execute(text("""
        SELECT id / 512 AS bucket, sha256(convert_to(string_agg(
          json_build_array(id,user_id,job_id,status,hiring_stage,created_at)::text,
          E'\\n' ORDER BY id), 'UTF8')) AS digest
        FROM applications GROUP BY id / 512 ORDER BY 1
    """).execution_options(yield_per=128))
    scope = key("scope",sorted(candidates))
    jobs = {}
    for bucket, digest in signatures:
        tag = key(scope,bytes(digest).hex())
        if cache.reuse(bucket,tag):
            continue
        entities = []
        app = m.Application
        for a in db.query(app.id,app.user_id,app.job_id,app.created_at,app.status,app.hiring_stage).filter(
                app.id >= bucket*512, app.id < (bucket+1)*512).order_by(app.id):
            if a.user_id not in candidates:
                continue
            if a.job_id not in jobs:
                jobs[a.job_id] = key("job",a.job_id)
            entity = key("application",a.id)
            entities.append(entity)
            stage = a.hiring_stage
            if stage and stage not in ("Applied","Shortlisted","Interview","Hired"):
                stage = key("stage",stage)
            yield "applications", entity, dict(candidate=candidates[a.user_id],job=jobs[a.job_id],
                status=a.status.name,created=a.created_at,stage=stage or None)
        cache.record(bucket,tag,entities)


def records(db, key, cache):
    candidates = {}
    for u in db.query(m.User).options(load(m.User, "id", "skills", "account_preferences",
                                          "deleted_at", "created_at")).filter(
            m.User.role == m.RoleEnum.user, m.User.is_active.is_(True),
            m.User.deleted_at.is_(None)).yield_per(500):
        if visible(u):
            candidates[u.id] = key("candidate", u.id)
            yield "candidates", candidates[u.id], dict(skills=skills(u.skills), created=u.created_at)

    j = m.Job
    for row in db.query(j.id, j.company_id, j.skills, j.status, j.posted_on, j.vacancies).yield_per(500):
        if row.vacancies < 0:
            raise ValueError("Negative vacancies")
        yield "jobs", key("job", row.id), dict(company=key("company", row.company_id),
            status=row.status.name, posted=row.posted_on, vacancies=row.vacancies, skills=skills(row.skills))

    yield from applications(db,key,candidates,cache)

    for model, kind, metric in [(m.McqAssessment, "technical", m.McqAssessment.percentage),
                               (m.AptitudeTest, "aptitude", m.AptitudeTest.percentage),
                               (m.CodingTest, "coding", m.CodingTest.score)]:
        fields = [model.id, model.user_id, model.status, model.started_at, model.completed_at, metric]
        if model is m.AptitudeTest:
            fields.append(model.practice_type)
        for r in db.query(*fields).yield_per(500):
            if r.user_id not in candidates:
                continue
            topic = "technical" if model is m.AptitudeTest and r.practice_type == "technical" else kind
            yield "assessments", key(model.__tablename__, r.id), dict(
                candidate=candidates[r.user_id], kind=topic, channel="practice", status=r.status.name,
                started=r.started_at, ended=r.completed_at, score=pct(r[5]) if r.status.name == "completed" else None)

    for model, channel in [(m.Interview, "scheduled"), (m.MockInterview, "mock"), (m.VideoInterview, "video")]:
        fields = ["id","user_id","status","application_id"]
        fields += (["scheduled_at","job_id"] if channel == "scheduled" else
                   ["started_at","overall_score"] + (["interview_type","ended_at"] if channel == "video"
                                                     else ["skill_gap","completed_at"]))
        for r in db.query(model).options(load(model, *fields)).yield_per(500):
            if r.user_id not in candidates:
                continue
            item = dict(candidate=candidates[r.user_id], channel=channel, status=r.status.name,
                        application=key("application",r.application_id) if r.application_id else None)
            if channel == "scheduled":
                item.update(scheduled=r.scheduled_at, job=key("job",r.job_id))
            else:
                topic = r.interview_type if channel == "video" else (r.skill_gap or {}).get("interview_type")
                item.update(kind="hr" if topic == "hr" else "technical", started=r.started_at,
                            ended=r.ended_at if channel == "video" else r.completed_at,
                            score=pct(10*r.overall_score) if r.status.name == "completed" and r.overall_score is not None else None)
            yield "interviews", key(model.__tablename__,r.id), item

    # Reuse frozen-paper scoring. Batch answer reads per assessment.
    s = m.AssessmentAssignment
    for (assessment,) in db.query(s.assessment_id).distinct():
        offset = 0
        while True:
            group = db.query(s).filter(s.assessment_id == assessment, s.id > offset).order_by(s.id).limit(100).all()
            if not group:
                break
            offset = group[-1].id
            eligible = [a for a in group if a.candidate_id in candidates]
            ids = [a.id for a in eligible if a.status.name == "submitted"]
            answers = _answers_index(db, assessment, ids) if ids else {}
            legacy = None
            for a in eligible:
                outcome = dict(candidate=candidates[a.candidate_id], channel="company",
                    assessment=key("assessment",assessment), status=a.status.name,
                    started=a.started_at, ended=a.submitted_at, frozen=bool(a.paper_snapshot))
                if a.paper_snapshot:
                    paper = _paper(db,assessment,a)
                else:
                    if legacy is None:
                        legacy = _paper(db,assessment,a)
                    paper = legacy
                if not paper:
                    yield "assessments", key("assignment",a.id), dict(outcome,kind="unknown",score=None)
                for section, questions in paper:
                    kind = str(getattr(section.section_type,"value",section.section_type))
                    result = _section_result(section, questions, answers.get(a.id,{})) if a.id in answers else None
                    # A section with an answer that still waits for its grade has no score yet.
                    waits = any((answers.get(a.id,{}).get(q.id) is not None and answers[a.id][q.id].status == "pending") for q in questions)
                    score = pct(result.percentage) if result and result.maximum_score and not waits else None
                    dataset = "interviews" if kind in ("hr","technical_interview") else "assessments"
                    yield dataset, key("assignment",f"{a.id}/{section.id}"), dict(outcome,kind=kind,score=score)

    for r in db.execute(text("""
        SELECT r.id, r.application_id, r.revision, r.label, r.independent, r.rubric,
               r.created_at, a.user_id FROM relevance_reviews r
        JOIN applications a ON a.id=r.application_id
    """).execution_options(yield_per=500)).mappings():
        if r.user_id in candidates:
            if r.label not in (0,1,None) or r.revision < 1:
                raise ValueError("Invalid review")
            yield "reviews", key("review",r.id), dict(application=key("application",r.application_id),
                revision=r.revision,label=r.label, independent=r.independent,
                current_rubric=r.rubric==RUBRIC, created=r.created_at)


def load(model, *names):
    from sqlalchemy.orm import load_only
    return load_only(*(getattr(model,name) for name in names), raiseload=True)
