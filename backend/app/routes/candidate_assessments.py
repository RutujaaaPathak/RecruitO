# pyrefly: ignore [missing-import]
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.deps import get_db
from app.auth import RoleChecker
from app import models, schemas
from app.services.assessment_snapshot import (
    snapshot_assessment,
    snapshot_sections,
)

router = APIRouter(prefix="/me/assessments", tags=["candidate-assessments"])

candidate_only = RoleChecker(["user"])


# ---------------------------------------------------------------------------
# Start availability (shared with candidate_assessment_start)
# ---------------------------------------------------------------------------

# The exact reasons ``POST /me/assessments/{id}/start`` rejects with, in the
# order it checks them. They live here so the candidate list/detail contract can
# report why an attempt cannot be started yet without a second, drifting copy of
# the rule: the frontend disables its Start action from the same string the
# endpoint would reject with.
START_UNAVAILABLE_NOT_PUBLISHED = "Assessment is not currently available"
START_UNAVAILABLE_NOT_STARTED_YET = "Assessment has not started yet"
START_UNAVAILABLE_WINDOW_ENDED = "Assessment window has ended"
START_UNAVAILABLE_NOT_ENOUGH_TIME = (
    "Not enough time remaining to complete the assessment"
)


def start_blocker(
    assessment: models.Assessment, now: datetime | None = None
) -> str | None:
    """The first lifecycle/window reason this assessment cannot be started,
    or ``None`` when it is available right now.

    Deliberately independent of the attempt's own state: ``start`` applies these
    checks to every request, so they must stay ordered and worded exactly as the
    endpoint reports them.
    """
    now = now or datetime.utcnow()
    if assessment.status != models.CompanyAssessmentStatusEnum.published:
        return START_UNAVAILABLE_NOT_PUBLISHED
    if assessment.starts_at is not None and now < assessment.starts_at:
        return START_UNAVAILABLE_NOT_STARTED_YET
    if assessment.ends_at is not None and now > assessment.ends_at:
        return START_UNAVAILABLE_WINDOW_ENDED
    if (
        assessment.duration_minutes is not None
        and assessment.ends_at is not None
        and now + timedelta(minutes=assessment.duration_minutes) > assessment.ends_at
    ):
        return START_UNAVAILABLE_NOT_ENOUGH_TIME
    return None


def start_unavailable_reason(
    assignment: models.AssessmentAssignment,
    assessment: models.Assessment,
    now: datetime | None = None,
) -> str | None:
    """Why this candidate's attempt cannot be started yet, else ``None``.

    Only an untouched (``assigned``) attempt is gated: an in-progress attempt is
    resumed rather than restarted, and a submitted one is a finished snapshot —
    neither is unavailable, so their list rows must not be marked as blocked.
    """
    if assignment.status != models.AssessmentAssignmentStatusEnum.assigned:
        return None
    return start_blocker(assessment, now)


def _my_assignment(
    db: Session, user: models.User, assessment_id: int, *, lock=False
) -> models.AssessmentAssignment:
    """Return the candidate's own assignment for an assessment.

    Scoped to the authenticated candidate: an unknown, unassigned, deleted or
    another candidate's assessment is all indistinguishable (404), so another
    candidate's assignment can never be reached by changing an id.
    """
    query = db.query(models.AssessmentAssignment).filter(
        models.AssessmentAssignment.assessment_id == assessment_id,
        models.AssessmentAssignment.candidate_id == user.id,
    )
    if lock:
        query = query.populate_existing().with_for_update()
    assignment = query.first()
    if assignment is None:
        raise HTTPException(status_code=404, detail="Assessment not found")
    return assignment


def _candidate_out(
    assignment: models.AssessmentAssignment,
    assessment: models.Assessment,
    company: models.Company,
) -> schemas.CandidateAssessmentAssignmentOut:
    paper = snapshot_assessment(assignment.paper_snapshot) or assessment
    return schemas.CandidateAssessmentAssignmentOut(
        id=assignment.id,
        assessment_id=assignment.assessment_id,
        title=paper.title,
        description=paper.description,
        instructions=paper.instructions,
        company_name=company.name,
        duration_minutes=paper.duration_minutes,
        starts_at=paper.starts_at,
        ends_at=paper.ends_at,
        status=assignment.status,
        unavailable_reason=start_unavailable_reason(assignment, paper),
        assigned_at=assignment.assigned_at,
        started_at=assignment.started_at,
        submitted_at=assignment.submitted_at,
        created_at=assignment.created_at,
        updated_at=assignment.updated_at,
    )


def _sections_out(
    db: Session, assignment: models.AssessmentAssignment
) -> list[schemas.CandidateAssessmentSectionOut]:
    snapshot = assignment.paper_snapshot
    if snapshot:
        return [
            schemas.CandidateAssessmentSectionOut(
                id=s.id,
                section_type=s.section_type,
                title=s.title,
                section_order=s.section_order,
            )
            for s in snapshot_sections(snapshot) or []
        ]

    sections = (
        db.query(models.AssessmentSection)
        .filter(
            models.AssessmentSection.assessment_id == assignment.assessment_id
        )
        .order_by(models.AssessmentSection.section_order)
        .all()
    )
    return [
        schemas.CandidateAssessmentSectionOut(
            id=s.id,
            section_type=s.section_type,
            title=s.title,
            section_order=s.section_order,
        )
        for s in sections
    ]


@router.get("", response_model=list[schemas.CandidateAssessmentAssignmentOut])
def list_my_assessments(
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """List the candidate's assigned company assessments, newest first."""
    rows = (
        db.query(models.AssessmentAssignment, models.Assessment, models.Company)
        .join(
            models.Assessment,
            models.AssessmentAssignment.assessment_id == models.Assessment.id,
        )
        .join(models.Company, models.Assessment.company_id == models.Company.id)
        .filter(models.AssessmentAssignment.candidate_id == current_user.id)
        .order_by(models.AssessmentAssignment.assigned_at.desc())
        .all()
    )
    return [_candidate_out(a, assessment, company) for a, assessment, company in rows]


@router.get(
    "/{assessment_id}/assignment",
    response_model=schemas.CandidateAssessmentAssignmentOut,
)
def get_my_assignment(
    assessment_id: int,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """The candidate's own assignment status + timestamps for one assessment."""
    assignment = _my_assignment(db, current_user, assessment_id)
    return _candidate_out(assignment, assignment.assessment, assignment.assessment.company)


@router.get(
    "/{assessment_id}",
    response_model=schemas.CandidateAssessmentAssignmentDetailOut,
)
def get_my_assessment(
    assessment_id: int,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Details of one assigned assessment: description, instructions, company,
    duration, scheduled window, assignment status/timestamps, and sections in
    their configured order."""
    assignment = _my_assignment(db, current_user, assessment_id)
    return schemas.CandidateAssessmentAssignmentDetailOut(
        **_candidate_out(
            assignment, assignment.assessment, assignment.assessment.company
        ).model_dump(),
        sections=_sections_out(db, assignment),
    )