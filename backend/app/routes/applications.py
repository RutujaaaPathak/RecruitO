# pyrefly: ignore [missing-import]
from app.routes import account_settings as settings
from fastapi import BackgroundTasks, APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.deps import get_db
from app.auth import get_current_user, RoleChecker
from app import models, schemas
from app.services.resume_parser import compute_match_score
from app.services.skill_gap import analyze_skill_gap
from app.services import match_score, semantic_matcher
from app.services.match_score import job_text
from app.services.semantic_matcher import compute_semantic_score
from app.services.career_recommendations import generate_career_recommendations
from app.services.resume_retriever import RetrievedChunk, retrieve_chunks_for_job
from app.services.llm_client import LLMNotConfigured
from app.services.notifications import create_notification
from app.services import application_snapshot as snapshots, deadlines
from app.services.hiring import invitations, teams, workflow

router = APIRouter(prefix="/applications", tags=["applications"])

company_scoped = RoleChecker(["company", "admin"])
any_auth = RoleChecker(["user", "company", "admin"])


def _enrich(application: models.Application, internal=False) -> schemas.ApplicationOut:
    job = application.job
    applicant = application.user
    return schemas.ApplicationOut(
        id=application.id,
        hiring_stage=getattr(application, "hiring_stage", None) if internal else None,
        job_id=application.job_id,
        user_id=application.user_id,
        status=application.status,
        match_score=application.match_score,
        created_at=application.created_at,
        job_title=job.title if job else None,
        company_name=job.company.name if job and job.company else None,
        applicant_name=applicant.name if applicant else None,
        applicant_email=applicant.email if applicant and settings.visible(applicant) else None,
        applicant_phone=applicant.phone if applicant and settings.visible(applicant) else None,
        applicant_skills=applicant.skills if applicant and settings.visible(applicant) else None,
    )


def _not_allowed(*args, **kwargs):
    raise LLMNotConfigured("The candidate has not allowed AI for this request.")


def _can_manage(db: Session, app_: models.Application, user: models.User) -> bool:
    """True if the user (admin, or owning company) may manage this application."""
    if user.role == models.RoleEnum.admin:
        return True
    if user.role == models.RoleEnum.company:
        company = (
            db.query(models.Company)
            .filter(teams.mine(db, user))
            .first()
        )
        return company is not None and app_.job.company_id == company.id
    # Candidate can manage (withdraw) their own application
    return app_.user_id == user.id


@router.post("", response_model=schemas.ApplicationOut, status_code=201)
def create_application(
    payload: schemas.ApplicationCreate,
    current_user: models.User = Depends(RoleChecker(["user"])),
    db: Session = Depends(get_db),
    tasks: BackgroundTasks = None,
):
    """Candidate applies to a job."""
    job = db.query(models.Job).filter(models.Job.id == payload.job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != models.JobStatusEnum.open:
        raise HTTPException(status_code=400, detail="This job is no longer open")
    if deadlines.passed(db, job):
        raise HTTPException(status_code=400, detail="The application deadline for this job has passed")

    duplicate = (
        db.query(models.Application)
        .filter(
            models.Application.job_id == job.id,
            models.Application.user_id == current_user.id,
        )
        .first()
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=409, detail="You have already applied to this job"
        )

    # Freeze the chosen resume, the job as it is now and every result. The ATS score
    # keeps its existing formula. While the migration is pending only the score is stored.
    snapshot = snapshots.prepare(db, current_user, job, payload.resume_version_id)
    match_score = None
    if snapshot is not None:
        match_score = snapshot["analysis"]["ats"] if snapshot.get("analysis") else None
    else:
        resume = (
            db.query(models.Resume)
            .filter(models.Resume.user_id == current_user.id)
            .order_by(models.Resume.uploaded_at.desc())
            .first()
        )
        if resume is not None and resume.parsed_text:
            match_score = compute_match_score(
                resume.parsed_text,
                job.skills or [],
                job.description,
            )

    application = models.Application(
        job_id=job.id,
        user_id=current_user.id,
        status=models.ApplicationStatusEnum.applied,
        match_score=match_score,
    )
    db.add(application)
    try:
        db.flush()
    except IntegrityError:
        # Two requests at once. The unique constraint keeps the first.
        db.rollback()
        raise HTTPException(
            status_code=409, detail="You have already applied to this job"
        ) from None
    if snapshot is not None:
        snapshots.record(db, application, snapshot)
    if teams.ready(db):
        invitations.applied(db, application)
        workflow.start(db, application)
        workflow.arrived(db, application)

    # Notify the job's owning company that a candidate applied.
    company = (
        db.query(models.Company)
        .filter(models.Company.id == job.company_id)
        .first()
    )
    if company is not None:
        create_notification(
            db,
            company.user_id,
            type=models.NotificationType.application,
            title="New Application",
            message=f"{current_user.name} applied for {job.title}",
            link="/company/applicants",
        )

    if tasks and company:
        settings.mail(tasks, company.user, "email_new_applicants", "New RecruitO application",
                      "A candidate has applied. Sign in to review your applicants.")
    db.commit()
    db.refresh(application)
    return _enrich(application)


@router.get("", response_model=list[schemas.ApplicationOut])
def list_applications(
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    if current_user.role == models.RoleEnum.user:
        query = db.query(models.Application).filter(
            models.Application.user_id == current_user.id
        )
    elif current_user.role == models.RoleEnum.company:
        company = (
            db.query(models.Company)
            .filter(teams.mine(db, current_user))
            .first()
        )
        if company is None:
            return []
        job_ids = [j.id for j in company.jobs]
        query = db.query(models.Application).filter(
            models.Application.job_id.in_(job_ids)
        ) if job_ids else db.query(models.Application).filter(False)
    else:
        query = db.query(models.Application)

    applications = (
        query.options(
            joinedload(models.Application.user),
            joinedload(models.Application.job).joinedload(models.Job.company),
        )
        .order_by(models.Application.created_at.desc())
        .all()
    )
    return [_enrich(a, current_user.role == models.RoleEnum.company) for a in applications]


@router.get("/matches", response_model=list[schemas.ApplicationMatchOut])
def list_matches(
    response: Response,
    meaning: bool = False,
    current_user: models.User = Depends(RoleChecker(["user"])),
    db: Session = Depends(get_db),
):
    """How the candidate's resume fits every job they applied to, in one request.

    The skills match needs no model and is ready at once. With `meaning` the
    language model compares all texts in one batch, so the page asks for it
    separately. Submitted copies are read, never changed.
    """
    response.headers["Cache-Control"] = "private, no-store"
    rows = snapshots.sources(db, current_user.id)
    if meaning:
        about = [job_text(r["title"], r["skills"], r["description"]) for r in rows]
        usable = [n for n, r in enumerate(rows) if r["text"] and about[n]]
        found = semantic_matcher.compute_many([(rows[n]["text"], about[n]) for n in usable])
        scores = dict(zip(usable, found))
    out = []
    for n, r in enumerate(rows):
        item = dict(application_id=r["id"], basis=r["basis"], has_resume=bool(r["text"]))
        if meaning:
            s = scores.get(n)
            item.update(meaning_score=s.score if s else None, meaning_fallback=bool(s and s.used_fallback))
        elif r["text"]:
            report = match_score.report(r["text"], r["skills"], r["description"])
            item.update(ats_score=report["score"], skills=report["skills"])
        out.append(item)
    return out


@router.get("/{application_id}", response_model=schemas.ApplicationOut)
def get_application(
    application_id: int,
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    app_ = (
        db.query(models.Application)
        .filter(models.Application.id == application_id)
        .first()
    )
    if app_ is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if not _can_manage(db, app_, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this application",
        )
    return _enrich(app_, current_user.role == models.RoleEnum.company)


@router.get("/{application_id}/submission")
def get_application_submission(
    application_id: int,
    response: Response,
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    """The resume, job description and results exactly as submitted."""
    response.headers["Cache-Control"] = "private, no-store"
    app_ = db.get(models.Application, application_id)
    if app_ is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if current_user.role == models.RoleEnum.company and not settings.visible(app_.user):
        raise HTTPException(403, "Candidate profile sharing is disabled.")
    if not _can_manage(db, app_, current_user):
        raise HTTPException(403, "You do not have access to this application")
    return snapshots.view(db, app_)


@router.get("/{application_id}/skill-gap", response_model=schemas.SkillGapReport)
def get_application_skill_gap(
    application_id: int,
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    """Rule-based skill gap report for an application (no LLM).

    Compares the candidate's most recent resume against the job's required
    skills using the same vocabulary/normalization as the ATS matcher. The
    report is available to the candidate who owns the application and to the
    hiring company / admin who manages it.
    """
    app_ = (
        db.query(models.Application)
        .filter(models.Application.id == application_id)
        .first()
    )
    if app_ is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if current_user.role == models.RoleEnum.company and not settings.visible(app_.user):
        raise HTTPException(403, "Candidate profile sharing is disabled.")
    if not _can_manage(db, app_, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this application",
        )

    snap, resume_text, resume, note = snapshots.current(db, app_)
    if not resume_text:
        raise HTTPException(
            status_code=404, detail="No resume available for skill gap analysis"
        )

    if snap:
        return schemas.SkillGapReport(
            application_id=app_.id, job_id=app_.job_id, job_title=snap.job_title,
            company_name=snap.company, basis="submitted", basis_note=note,
            **snap.analysis["gap"],
        )
    report = analyze_skill_gap(resume_text, app_.job.skills or [], app_.job.description)

    return schemas.SkillGapReport(
        application_id=app_.id,
        job_id=app_.job_id,
        job_title=app_.job.title if app_.job else None,
        company_name=(
            app_.job.company.name if app_.job and app_.job.company else None
        ),
        required_skills=report.required_skills,
        matched_skills=report.matched_skills,
        missing_skills=[
            schemas.SkillGapItem(skill=i.skill, recommendation=i.recommendation)
            for i in report.missing_skills
        ],
        matched_count=report.matched_count,
        missing_count=report.missing_count,
        coverage_percent=report.coverage_percent,
        summary=report.summary,
        basis="current",
        basis_note=note,
    )


@router.get("/{application_id}/semantic-match", response_model=schemas.SemanticMatchOut)
def get_application_semantic_match(
    application_id: int,
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    """Semantic (embedding) similarity between a resume and a job description.

    Uses Sentence Transformers embeddings + cosine similarity to complement the
    rule-based ATS score. The existing `match_score` is returned UNCHANGED; the
    new `semantic_score` is an independent signal. Available to the candidate
    who owns the application and to the hiring company / admin who manages it.
    """
    app_ = (
        db.query(models.Application)
        .filter(models.Application.id == application_id)
        .first()
    )
    if app_ is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if current_user.role == models.RoleEnum.company and not settings.visible(app_.user):
        raise HTTPException(403, "Candidate profile sharing is disabled.")
    if not _can_manage(db, app_, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this application",
        )

    snap, resume_text, resume, note = snapshots.current(db, app_)
    if not resume_text:
        raise HTTPException(
            status_code=404, detail="No resume available for semantic matching"
        )

    if snap:
        frozen = snap.analysis["semantic"]
        return schemas.SemanticMatchOut(
            application_id=app_.id, job_id=app_.job_id, job_title=snap.job_title,
            company_name=snap.company, candidate_name=app_.user.name if app_.user else None,
            match_score=app_.match_score, semantic_score=frozen["score"],
            cosine_similarity=frozen["cosine_similarity"], embedding_model=frozen["embedding_model"],
            used_fallback=frozen["used_fallback"], explanation=frozen["explanation"],
            basis="submitted", basis_note=note,
        )
    result = compute_semantic_score(
        resume_text, job_text(app_.job.title, app_.job.skills, app_.job.description)
    )

    return schemas.SemanticMatchOut(
        application_id=app_.id,
        job_id=app_.job_id,
        job_title=app_.job.title if app_.job else None,
        company_name=(
            app_.job.company.name if app_.job and app_.job.company else None
        ),
        candidate_name=app_.user.name if app_.user else None,
        match_score=app_.match_score,
        semantic_score=result.score,
        cosine_similarity=result.cosine_similarity,
        embedding_model=result.embedding_model,
        used_fallback=result.used_fallback,
        explanation=result.explanation,
        basis="current",
        basis_note=note,
    )


@router.get("/{application_id}/retrieved-chunks", response_model=schemas.RetrievedChunksOut)
def get_application_retrieved_chunks(
    application_id: int,
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    """Retrieve the resume chunks most relevant to an application's job.

    Uses pgvector cosine-distance retrieval over the candidate's latest resume.
    Falls back silently to keyword scoring when embeddings are unavailable
    (model offline / chunks not indexed). Access is scoped to the candidate who
    owns the application and the hiring company / admin who manages it.
    """
    app_ = (
        db.query(models.Application)
        .filter(models.Application.id == application_id)
        .first()
    )
    if app_ is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if current_user.role == models.RoleEnum.company and not settings.visible(app_.user):
        raise HTTPException(403, "Candidate profile sharing is disabled.")
    if not _can_manage(db, app_, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this application",
        )

    snap, resume_text, resume, note = snapshots.current(db, app_)
    if not resume_text:
        raise HTTPException(
            status_code=404, detail="No resume available for retrieval"
        )

    if snap:
        frozen = snap.analysis["retrieved"]
        return schemas.RetrievedChunksOut(
            application_id=app_.id, job_id=app_.job_id, job_title=snap.job_title,
            company_name=snap.company, model_used=frozen["model"],
            used_fallback=frozen["fallback"], chunks=frozen["chunks"],
            basis="submitted", basis_note=note,
        )
    chunks, model_used, used_fallback = retrieve_chunks_for_job(
        db, resume, app_.job.description or ""
    )

    return schemas.RetrievedChunksOut(
        application_id=app_.id,
        job_id=app_.job_id,
        job_title=app_.job.title if app_.job else None,
        company_name=(
            app_.job.company.name if app_.job and app_.job.company else None
        ),
        model_used=model_used,
        used_fallback=used_fallback,
        chunks=[
            schemas.RetrievedChunkOut(
                chunk_id=c.chunk_id,
                chunk_index=c.chunk_index,
                section=c.section,
                score=c.score,
                content=c.content,
            )
            for c in chunks
        ],
        basis="current",
        basis_note=note,
    )


@router.get("/{application_id}/career-recommendations", response_model=schemas.CareerRecommendationsOut)
def get_career_recommendations(
    application_id: int,
    allow_ai: bool = False,
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    """Personalized AI career recommendations for an application.

    Combines the existing rule-based analysis (matched/missing skills from the
    skill-gap analyzer, the stored ATS score, and a freshly computed semantic
    score) with a backend-only LLM call to produce a structured career plan.

    The LLM API key is read from the backend environment and is never exposed.
    If the LLM is unavailable, the endpoint returns a validated rule-based
    fallback plan (generated_by="fallback") so callers always get structured
    JSON. Available to the candidate who owns the application and to the hiring
    company / admin who manages it.
    """
    app_ = (
        db.query(models.Application)
        .filter(models.Application.id == application_id)
        .first()
    )
    if app_ is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if current_user.role == models.RoleEnum.company and not settings.visible(app_.user):
        raise HTTPException(403, "Candidate profile sharing is disabled.")
    if not _can_manage(db, app_, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this application",
        )

    snap, resume_text, resume, note = snapshots.current(db, app_)
    if not resume_text:
        raise HTTPException(
            status_code=404, detail="No resume available for career recommendations"
        )

    if snap:
        skills, description, title = snap.skills, snap.description, snap.job_title
        semantic_score = snap.analysis["semantic"]["score"]
        retrieved_chunks = [RetrievedChunk(**c) for c in snap.analysis["retrieved"]["chunks"]]
    else:
        skills, description, title = app_.job.skills or [], app_.job.description, app_.job.title
        about = job_text(title, skills, description)
        semantic_score = compute_semantic_score(resume_text, about).score if about else None
        retrieved_chunks, _, _ = retrieve_chunks_for_job(db, resume, description or "")

    # The same figure as on the page, also for applications scored by an older formula.
    ats = compute_match_score(resume_text, skills, description)
    # Resume text goes to the AI provider only when the candidate asks for that.
    allowed = allow_ai and current_user.id == app_.user_id
    plan = generate_career_recommendations(
        resume_text=resume_text,
        job_skills=skills,
        job_description=description,
        job_title=title,
        ats_score=ats,
        semantic_score=semantic_score,
        retrieved_chunks=retrieved_chunks,
        **({} if allowed else {"llm_call": _not_allowed}),
    )
    if not allowed:
        plan["notice"] = (
            "Built-in recommendations. Resume text is sent to an AI service only "
            "when the candidate allows it."
        )

    return schemas.CareerRecommendationsOut(
        application_id=app_.id,
        job_id=app_.job_id,
        job_title=title,
        company_name=(
            snap.company if snap
            else app_.job.company.name if app_.job.company else None
        ),
        ats_score=ats,
        semantic_score=semantic_score,
        matched_skills=plan.get("matched_skills", []),
        missing_skills=plan.get("missing_skills", []),
        summary=plan.get("summary", ""),
        priority_skills=plan.get("priority_skills", []),
        learning_path=plan.get("learning_path", []),
        project_ideas=plan.get("project_ideas", []),
        resume_improvements=plan.get("resume_improvements", []),
        generated_by=plan.get("generated_by", "fallback"),
        notice=plan.get("notice"),
        sources=[schemas.ChunkSource(**s) for s in plan.get("sources", [])],
    )


@router.put("/{application_id}", response_model=schemas.ApplicationOut)
def update_application(
    application_id: int,
    payload: schemas.ApplicationUpdate,
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
    tasks: BackgroundTasks = None,
):
    app_ = (
        db.query(models.Application)
        .filter(models.Application.id == application_id)
        .first()
    )
    if app_ is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if not _can_manage(db, app_, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this application",
        )

    # A candidate may only withdraw their own application.
    if (
        current_user.role == models.RoleEnum.user
        and payload.status != models.ApplicationStatusEnum.withdrawn
    ):
        raise HTTPException(
            status_code=403,
            detail="Candidates may only withdraw their own application",
        )

    if tasks and app_.status != payload.status and current_user.role != models.RoleEnum.user:
        settings.mail(tasks, app_.user, "email_notifications", "RecruitO application update",
                      "An application status changed. Sign in to review the update.")
    if app_.status != payload.status:
        if current_user.role == models.RoleEnum.user:
            workflow.withdrawn(db, app_, current_user)
        else:
            workflow.legacy(db, app_, payload.status, current_user.id)
    app_.status = payload.status
    db.commit()
    db.refresh(app_)
    return _enrich(app_, current_user.role == models.RoleEnum.company)
