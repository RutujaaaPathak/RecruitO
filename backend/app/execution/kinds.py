"""What each kind of job loads, runs and stores.

`load` reads what is needed and closes its session. `run` has no database transaction. `save` writes in the
transaction that finishes the job, after `lock` took the attempt's row, so a result and its state never differ.
"""
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app import models as m
from app.database import SessionLocal
from app.execution import jobs
from app.services import attempts, code_executor, grading
from app.services.assessment_snapshot import find_snapshot_question
from app.services.coding_tests import time_limit_seconds

STREAM = 16*1024          # Kept output per stream of a public example.


class Fault(Exception):
    def __init__(self, category, transient=True):
        super().__init__(category)
        self.category, self.transient = category, transient


def lock(db, row):
    """Always the attempt before the job, in requests and in workers, so the two cannot block each other."""
    if row.assignment:
        return db.query(m.AssessmentAssignment).filter_by(id=row.assignment).populate_existing().with_for_update().first()
    if row.test:
        return db.query(m.CodingTest).filter_by(id=row.test).populate_existing().with_for_update().first()


def load(row):
    """Test cases are read here, inside the trusted worker. They never travel through the broker."""
    with SessionLocal() as db:
        if row.kind=="ai_generation":
            g = db.get(m.AssessmentGenerationJob,row.generation)
            if not g:
                raise Fault("missing",False)
            return dict(id=g.id,section=g.section_id,request=dict(g.request or {}),status=g.status.value)
        if row.assignment:
            held = db.get(m.AssessmentAssignment,row.assignment)
            q = held and (find_snapshot_question(held.paper_snapshot,row.question) if held.paper_snapshot else db.get(m.AssessmentQuestion,row.question))
        else:
            q = db.query(m.CodingProblem).filter_by(coding_test_id=row.test,id=row.question).first()
        if not q or row.code is None:
            raise Fault("missing",False)
        public = row.kind in ("practice_run","assessment_sample")
        return dict(cases=list((q.sample_cases if public else q.hidden_cases) or []),limit=q.time_limit_seconds or time_limit_seconds())


def run(row, spec, step):
    if row.kind=="ai_generation":
        return generate(spec)
    if not spec["cases"]:
        return None
    scope = (row.user_id,row.assignment or -row.test,row.question)          # Compiled programs are never shared between people.
    result = code_executor.execute_code(row.language,row.code,spec["cases"],time_limit=spec["limit"],build_scope=scope,progress=step)
    if grading.unavailable(result,spec["cases"]):
        raise Fault("sandbox")
    step("evaluating",len(spec["cases"]),len(spec["cases"]))
    return result


def generate(spec):
    """Question generation writes its own rows. A run that died half-way is reported, because repeating it would add questions twice."""
    from app import schemas
    from app.routes import company_assessment_questions as q
    if spec["status"]=="running":
        with SessionLocal() as db:
            q._fail_generation_job(spec["id"],db,"The server stopped during generation. Check the questions that were added, then start it again.")
    elif spec["status"]=="queued":
        q._run_generation_job(spec["id"],spec["section"],schemas.AssessmentGenerationConfig(**spec["request"]))
    return None


def save(db, row, result, owner):
    """Returns (outcome, private result for the owner). `row` is locked and still holds its lease."""
    if row.kind=="ai_generation":
        return "finished",None
    if row.kind=="assessment_sample":
        return "ran",dict(examples=[c.status for c in result.test_results] if result else [])
    if row.kind=="practice_run":
        cases = result.test_results if result else []
        return ("compile_error" if result and result.compile_error else "ran"),dict(compile_error=bool(result and result.compile_error),compile_stderr=result.compile_stderr[:2000] if result else "",
            test_results=[dict(grading.case(c),stdout=code_executor._truncate(c.stdout,STREAM),stderr=code_executor._truncate(c.stderr,STREAM)) for c in cases])
    grade = grading.verdict(result)
    outcome = "compile_error" if result and result.compile_error else grade["status"]
    if not row.current or owner is None:
        return "superseded",None
    if row.kind=="assessment_answer":
        answer = db.query(m.AssessmentAnswer).filter_by(assignment_id=row.assignment,question_id=row.question).first()
        if answer is None:
            return "superseded",None
        for field,value in dict(grade,language=row.language,code=row.code,selected_option=None,is_correct=None).items():
            setattr(answer,field,value)
        flag_modified(answer,"updated_at")          # The time of the answer stays the time it was accepted.
        return outcome,None          # Verdicts of official answers are for the company only.
    problem = db.query(m.CodingProblem).filter_by(id=row.question).with_for_update().one()
    if grade["status"]=="passed":
        usage = dict(problem.guide_usage or {"legacy":True})
        if "first_solve" not in usage:
            problem.guide_usage = {**usage,"first_solve":grading.solved_with((row.context or {}).get("usage") or usage)}
    sub = db.query(m.CodingSubmission).filter_by(coding_test_id=row.test,problem_id=row.question).first()
    if sub is None:
        sub = m.CodingSubmission(coding_test_id=row.test,problem_id=row.question,user_id=row.user_id)
        db.add(sub)
    for field,value in dict(grade,language=row.language,code=row.code).items():
        setattr(sub,field,value)
    db.flush()
    db.expire(owner,["submissions"])
    owner.solved_count = sum(s.status=="passed" for s in owner.submissions)
    return outcome,None


def settled(db, row):
    """The job reached an end. Close the attempt if it was waiting for this one."""
    if row.assignment and row.kind=="assessment_answer":
        attempts.settle_assignment(db,row.assignment)
    elif row.test and row.kind=="practice_submit":
        attempts.settle_test(db,row.test)


def unresolved(db, row):
    """Tell the administrators once. The candidate's answer stays marked as not graded."""
    if row.kind=="assessment_answer":
        from app.services.notifications import create_notification
        for uid in db.scalars(select(m.User.id).where(m.User.role=="admin",m.User.is_active.is_(True),m.User.deleted_at.is_(None))):
            create_notification(db,uid,type=m.NotificationType.system,title="Assessment grading needs attention",
                message="An accepted coding answer could not be graded because of a system fault. The candidate has no penalty. Review it under System health.",link=f"/admin/system-health?job={row.uid}")
    elif row.kind=="ai_generation" and row.generation:
        g = db.get(m.AssessmentGenerationJob,row.generation)
        if g and g.status.value in ("queued","running"):
            g.status, g.error, g.finished_at = "failed","Question generation could not finish. Start it again.",m.utc_now_naive()
