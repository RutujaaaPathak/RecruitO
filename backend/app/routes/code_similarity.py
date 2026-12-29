"""Company-only review of submitted answers. Never serialize ORM answers or papers."""
from hashlib import sha256
import json
from threading import BoundedSemaphore

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models as m
from app.auth import RoleChecker
from app.deps import get_db, get_company_for_user, require_company_approved
from app.routes.company_assessments import _owned_assessment
from app.services.code_similarity import VERSION, Submission, analyze, BudgetExceeded

A, B, Run = m.AssessmentAssignment, m.AssessmentAnswer, m.CodeReviewRun
gate = BoundedSemaphore(1)


def scope(assessment_id: int, response: Response, db: Session = Depends(get_db),
          user=Depends(RoleChecker(["company"]))):
    response.headers["Cache-Control"] = "private, no-store"
    company = get_company_for_user(db, user)
    require_company_approved(company)
    exam = _owned_assessment(db, user, assessment_id)
    return exam.id, company.id, user.id


router = APIRouter(prefix="/assessments/{assessment_id}/similarity", tags=["coding-review"])


def eligible(db, owner):
    exam, company, _ = owner
    applicants = db.query(m.Application.user_id).join(m.Job).filter(m.Job.company_id == company)
    return (db.query(B).join(A, A.id == B.assignment_id).join(m.User, m.User.id == A.candidate_id)
            .filter(A.assessment_id == exam, A.status == "submitted", B.code.isnot(None),
                    B.language.isnot(None), A.candidate_id.in_(applicants),
                    m.User.deleted_at.is_(None), m.User.role == "user"))


def history(db, owner, qid):
    return db.query(Run).filter_by(assessment_id=owner[0], company_id=owner[1], question_id=qid)


@router.get("")
def questions(owner=Depends(scope), db: Session = Depends(get_db)):
    rows = eligible(db, owner).with_entities(B.question_id, func.count()).group_by(
        B.question_id).order_by(B.question_id).all()
    return [dict(question=q, submissions=n) for q,n in rows]


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def inputs(db, owner, qid):
    query = eligible(db, owner).filter(B.question_id == qid)
    count, size = query.with_entities(func.count(), func.sum(func.length(B.code))).one()
    if count > 1000 or (size or 0) > 4000000:
        raise HTTPException(413, "Review limit is 1,000 submissions or four million characters.")
    rows = []
    legacy = (db.query(m.AssessmentQuestion).join(m.AssessmentSection)
              .filter(m.AssessmentSection.assessment_id == owner[0],
                      m.AssessmentQuestion.id == qid,
                      m.AssessmentQuestion.question_type == "coding").first())
    for aid, lang, code, paper in query.with_entities(
            A.id, B.language, B.code, A.paper_snapshot).order_by(A.id).limit(1001).yield_per(20):
        if paper:
            if paper.get("assessment_id") != owner[0]:
                continue
            q = next((q for s in paper.get("sections", []) for q in s.get("questions", [])
                      if q.get("id") == qid and q.get("question_type") == "coding"), None)
            if not q:
                continue
        elif legacy:
            q = vars(legacy)
        else:
            continue
        problem = fingerprint([q.get(k) for k in ("title", "question_text", "input_format",
                                                 "output_format", "constraints", "sample_cases","hidden_cases")])
        starter = q.get("starter_code") or ""
        if isinstance(starter, dict):
            starter = starter.get(lang, "")
        rows.append(Submission(aid, lang, code, problem, starter if isinstance(starter,str) else ""))
    if len(rows) > 1000:
        raise HTTPException(413, "Too many submissions")
    if not rows:
        raise HTTPException(404, "No eligible submitted solutions")
    return rows, fingerprint([vars(row) for row in rows])


def summary(run):
    return dict(id=run.id, version=run.version, created=run.created_at.isoformat()+"Z")


@router.get("/{qid}")
def list_runs(qid: int, owner=Depends(scope), db: Session = Depends(get_db)):
    return [summary(r) for r in history(db, owner, qid).with_entities(
        Run.id, Run.version, Run.created_at).order_by(Run.id.desc()).limit(30)]


@router.post("/{qid}")
def scan(qid: int, owner=Depends(scope), db: Session = Depends(get_db)):
    if not gate.acquire(blocking=False):
        raise HTTPException(429, "A comparison is running. Please retry shortly.")
    try:
        rows, key = inputs(db, owner, qid)
        def existing():
            return history(db, owner, qid).filter_by(fingerprint=key, version=VERSION).first()
        run = existing()
        if not run:
            db.rollback()  # release read connection during CPU work
            try:
                report = analyze(rows)
            except BudgetExceeded:
                raise HTTPException(413, "Comparison budget exceeded. No partial report saved.")
            run = Run(assessment_id=owner[0], company_id=owner[1], reviewer_id=owner[2],
                      question_id=qid, version=VERSION, fingerprint=key, report=report)
            db.add(run)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                run = existing()
                if not run:
                    raise
        return summary(run)
    finally:
        gate.release()


@router.get("/{qid}/{run_id}")
def report(qid: int, run_id: int, pair: int | None = Query(None, ge=0),
           owner=Depends(scope), db: Session = Depends(get_db)):
    run = history(db, owner, qid).filter_by(id=run_id).first()
    if not run:
        raise HTTPException(404, "Review not found")
    rows, key = inputs(db, owner, qid)
    current = {r.assignment:r for r in rows}
    stale = key != run.fingerprint
    if pair is None:
        # Historical evidence is withheld if an applicant loses eligibility.
        visible = [p for p in run.report["pairs"] if p["left"] in current and p["right"] in current]
        return dict(**summary(run), stale=stale, **{**run.report, "pairs":visible,
            "clusters": [] if stale else run.report.get("clusters", [])})
    if stale:
        raise HTTPException(409, "Submissions changed. Run a new comparison.")
    if pair >= len(run.report["pairs"]):
        raise HTTPException(404, "Pair not found")
    p = run.report["pairs"][pair]
    def excerpt(side, offset, region):
        lo, hi = region[offset:offset+2]
        lines = current[p[side]].code.split("\n")
        return "\n".join(lines[lo-1:hi])[:4000]
    return [dict(left=excerpt("left",0,r), right=excerpt("right",2,r)) for r in p["regions"]]
