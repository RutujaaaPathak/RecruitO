"""Read existing, finalized assessments only. Each audience has a separate collector."""
from collections import defaultdict
from datetime import datetime, timezone
from sqlalchemy import and_, func

from app import models as m
from app.services.assessment_snapshot import snapshot_sections
from app.services.resume_terms import label
from app.services.skill_verification import VERSION, claims, observe, skills, summarize

LANGUAGES = {"python":"python","java":"java","cpp":"c++","c++":"c++"}


def coding(pool, names, attempt, when, task, answer, method):
    if answer.status not in ("passed","failed") or not answer.total_cases or not answer.language:
        return
    language = LANGUAGES.get(answer.language.lower())
    if not language:
        return
    quality, detail = {
        "independent": (1., "Independent solve"),
        "company": (1., "Company coding assessment"),
        "hints": (.45, "Hints viewed"),
        "answer": (0., "Solution viewed · excluded"),
    }.get(method,(.35,"Independence unknown"))
    observe(pool,names,{language},"Coding",attempt,when,task,answer.score,quality,detail)


def practice(db, user_id, names, pool):
    t, p, s = m.CodingTest, m.CodingProblem, m.CodingSubmission
    results = (db.query(t.id,t.completed_at,p.description,p.guide_usage,s.language,s.status,s.score,s.total_cases)
        .select_from(t).join(p,p.coding_test_id==t.id)
        .join(s,and_(s.problem_id==p.id,s.coding_test_id==t.id,s.user_id==t.user_id))
        .filter(t.user_id==user_id,t.status=="completed"))
    for row in results:
        usage = row.guide_usage or {}
        views = usage.get("views",[])
        method = usage.get("first_solve")
        # A later submission can replace the original code. Do not treat a
        # subsequent answer-assisted submission as an independent solve.
        if any(v in LANGUAGES for v in views):
            method = "answer"
        elif views and method == "independent":
            method = "hints"
        coding(pool,names,row.id,row.completed_at,row.description,row,method)

    for test,q,a,field in [(m.McqAssessment,m.McqQuestion,m.McqAnswer,"assessment_id"),
                           (m.AptitudeTest,m.AptitudeQuestion,m.AptitudeAnswer,"aptitude_test_id")]:
        query = (db.query(test.id,test.completed_at,q.question_text,q.category,a.is_correct)
            .select_from(test).join(q,getattr(q,field)==test.id)
            .join(a,and_(a.question_id==q.id,getattr(a,field)==test.id))
            .filter(test.user_id==user_id,test.status=="completed"))
        if test is m.AptitudeTest:
            query = query.filter(test.practice_type=="technical")
        else:
            query = query.filter(q.category.in_(["technical","problem_solving"]))
        for r in query:
            # Keep IDs disjoint across the two practice tables.
            attempt = r.id if test is m.McqAssessment else -r.id
            observe(pool,names,skills(r.question_text),"Technical MCQ",attempt,r.completed_at,
                    r.question_text,100 if r.is_correct else 0,.8,"Scored answers")

    q = m.MockInterviewQuestion
    for session,link,other,ended,kind in [
        (m.MockInterview,q.interview_id,q.video_interview_id,m.MockInterview.completed_at,"Technical interview"),
        (m.VideoInterview,q.video_interview_id,q.interview_id,m.VideoInterview.ended_at,"Technical video")]:
        query = (db.query(session.id,ended.label("finished"),q.question_text,q.score,q.evaluation_generated_by)
            .select_from(session).join(q,link==session.id)
            .filter(session.user_id==user_id,session.status=="completed",other.is_(None),
                    q.score.isnot(None),q.evaluated_at.isnot(None),
                    q.category.in_(["technical","problem_solving","project_experience"])))
        if session is m.VideoInterview:
            query = query.filter(session.interview_type=="technical")
        else:
            query = query.filter(func.coalesce(session.skill_gap["interview_type"].as_string(),"technical")=="technical")
        for r in query:
            quality = .5 if r.evaluation_generated_by=="llm" else .2
            observe(pool,names,skills(r.question_text),kind,r.id,r.finished,r.question_text,
                    10*r.score,quality,"Evaluated response" if quality==.5 else "Heuristic evaluation")


def employer(db, user_id, company_id, names, pool):
    # Assignments belong to companies, not jobs. Never include another
    # employer's evidence or infer a link to a particular job.
    t, a = m.AssessmentAssignment, m.AssessmentAnswer
    papers = (db.query(t.id,t.paper_snapshot,t.submitted_at)
              .join(m.Assessment,m.Assessment.id==t.assessment_id)
              .filter(m.Assessment.company_id==company_id,t.candidate_id==user_id,
                      t.status=="submitted",t.submitted_at.isnot(None)).all())
    if not papers:
        return
    answers = {(r.assignment_id,r.question_id):r for r in
        db.query(a.assignment_id,a.question_id,a.status,a.score,a.language,a.total_cases,a.is_correct)
        .filter(a.assignment_id.in_([p.id for p in papers]))}
    for paper in papers:
        for section in snapshot_sections(paper.paper_snapshot) or []:
            topic = section.section_type.value
            for q in section.questions:
                answer = answers.get((paper.id,q.id))
                if answer is None:
                    continue
                if topic=="coding" and q.question_type=="coding":
                    coding(pool,names,paper.id,paper.submitted_at,q.question_text,answer,"company")
                elif topic=="technical" and q.question_type=="mcq" and answer.is_correct is not None:
                    observe(pool,names,skills(q.question_text),"Technical MCQ",paper.id,paper.submitted_at,
                            q.question_text,100 if answer.is_correct else 0,.8,"Scored answers")
                elif topic=="technical_interview" and q.question_type=="interview" and answer.status=="evaluated":
                    observe(pool,names,skills(q.question_text),"Technical interview",paper.id,paper.submitted_at,
                            q.question_text,answer.score,.5,"Evaluated response")


def report(db,user,document,job=None):
    names = claims(user.skills,document,job)
    pool = defaultdict(list)
    if names:
        if job is None:
            practice(db,user.id,names,pool)
        else:
            employer(db,user.id,job.company_id,names,pool)
    today = datetime.now(timezone.utc).date()
    return dict(version=VERSION,as_of=today.isoformat(),scope="practice" if job is None else "company",
                skills=[dict(summarize(name,origins,pool[name],today),label=label(name)) for name,origins in names.items()])
