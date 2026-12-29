"""Synthetic only. Run qa_recruitment_data.py --execution.

One disposable cluster, made by the real migrations. The rules are exercised through the HTTP API and by driving
the engine step by step, so that every crash happens at a chosen moment. The runner is a stand-in, except in the
tests named `docker`.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
import re
import threading
import time
from types import SimpleNamespace as NS

import pytest
from db_setup import before_practice

pytestmark = pytest.mark.skipif(os.getenv("EXECUTION_TEST")!="isolated",reason="temporary cluster only")
ASYNC = {"Prefer":"respond-async"}
CASES = [dict(input=f"{a} 1\n",expected=f"{a+1}\n") for a in range(3)]
GOOD, WRONG = "print(sum(map(int,input().split())))  # good","print(0)  # wrong"
SECRET = "hidden-marker-7731"


def sql(statement, **kw):
    from sqlalchemy import text
    from app.database import engine
    with engine.begin() as c:
        r = c.execute(text(statement),kw)
        return r.all() if r.returns_rows else r.rowcount


def one(statement, **kw):
    return sql(statement,**kw)[0][0]


class World:
    n = 0

    def __init__(self, client):
        self.client, self.boss, self.admin = client, self.person("company"), self.person("admin")
        from app import models as m
        from app.database import SessionLocal
        with SessionLocal.begin() as db:
            firm = m.Company(user_id=self.boss.id,name="Exam House",approved=True); db.add(firm); db.flush()
            job = m.Job(company_id=firm.id,title="Engineer",description="x",skills=["Python"],status="open"); db.add(job); db.flush()
            self.firm, self.job = firm.id, job.id

    def person(self, role="user"):
        from app import models as m
        from app.auth import create_access_token
        from app.database import SessionLocal
        World.n += 1
        with SessionLocal.begin() as db:
            u = m.User(name=f"Person {World.n}",email=f"p{World.n}@example.com",password="x",role=role,skills=[]); db.add(u); db.flush()
            return NS(id=u.id,headers={"Authorization":"Bearer "+create_access_token(dict(id=u.id,sub=u.email))})

    def exam(self, who=None, questions=1, minutes=60, ago=0, **more):
        """A person in the middle of a company assessment with coding questions."""
        from app import models as m
        from app.database import SessionLocal
        from app.services.assessment_snapshot import build_paper_snapshot
        who = who or self.person()
        with SessionLocal.begin() as db:
            e = m.Assessment(company_id=self.firm,title="Coding exam",status="published",duration_minutes=minutes,**more); db.add(e); db.flush()
            s = m.AssessmentSection(assessment_id=e.id,title="Code",section_type="coding",section_order=1); db.add(s); db.flush()
            qs = [m.AssessmentQuestion(section_id=s.id,question_order=i+1,question_type="coding",question_text="Add.",title=f"Q{i}",marks=10,sample_cases=CASES[:1],
                hidden_cases=[dict(c,note=SECRET) for c in CASES],supported_languages=["python","java","cpp"],time_limit_seconds=5) for i in range(questions)]
            db.add_all(qs); db.flush()
            a = m.AssessmentAssignment(assessment_id=e.id,candidate_id=who.id,status="in_progress",started_at=m.utc_now_naive()-timedelta(seconds=ago),paper_snapshot=build_paper_snapshot(db,e),paper_version=1)
            db.add(a); db.flush()
            return NS(who=who,id=e.id,aid=a.id,q=[q.id for q in qs])

    def practice(self, who=None, problems=1):
        from app import models as m
        from app.database import SessionLocal
        who = who or self.person()
        with SessionLocal.begin() as db:
            a = db.query(m.Application).filter_by(job_id=self.job,user_id=who.id).first() or m.Application(job_id=self.job,user_id=who.id)
            db.add(a); db.flush()
            t = m.CodingTest(user_id=who.id,application_id=a.id,total_problems=problems,pass_percentage=60); db.add(t); db.flush()
            for i in range(problems):
                db.add(m.CodingProblem(coding_test_id=t.id,problem_index=i,title="Sum",category="math",difficulty="easy",description="Add.",input_format="two",output_format="one",constraints="",
                    sample_cases=CASES[:1],hidden_cases=[dict(c,note=SECRET) for c in CASES],supported_languages=["python","java","cpp"],time_limit_seconds=5))
            return NS(who=who,id=t.id)

    def req(self, who, method, path, body=None, status=200, **headers):
        r = self.client.request(method,path,json=body,headers={**who.headers,**{k.replace("_","-"):v for k,v in headers.items()}})
        assert r.status_code==status,(method,path,r.status_code,r.text[:500])
        return r.json() if r.content and "json" in r.headers.get("content-type","") else r

    def answer(self, x, code=GOOD, q=0, status=202, language="python", **h):
        return self.req(x.who,"POST",f"/me/assessments/{x.id}/answers",dict(question_id=x.q[q],language=language,code=code),status,**{**ASYNC,**h})

    def submit(self, t, code=GOOD, i=0, status=202, what="submit", **h):
        return self.req(t.who,"POST",f"/coding-tests/{t.id}/{what}",dict(problem_index=i,language="python",code=code),status,**{**ASYNC,**h})

    def saved(self, x, q=0):
        return sql("select code,status,score,passed_cases from assessment_answers where assignment_id=:a and question_id=:q",a=x.aid,q=x.q[q])[0]


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    from alembic import command
    from alembic.config import Config
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from app import models as m
    from app.database import engine, SessionLocal
    from app.execution import jobs, runtime
    assert (engine.url.host,engine.url.username,engine.url.database)==("127.0.0.1","testonly","postgres")
    with engine.begin() as c:
        assert c.scalar(text("select count(*) from pg_tables where schemaname='public'"))==0
        c.execute(text("create extension vector"))
        m.Base.metadata.create_all(c,tables=[t for t in m.Base.metadata.sorted_tables if t not in m.execution_tables.values()])
        before_practice(c)
    cfg = Config("alembic.ini")
    command.stamp(cfg,"0043_offers_joining")
    os.environ["UPLOAD_DIR"] = str(tmp_path_factory.mktemp("uploads"))
    from app.main import app
    client = TestClient(app)          # Without the lifespan: no engine runs unless a test starts one.
    w = World(client)
    # Until the migration is applied, everything works as before.
    with SessionLocal() as db:
        assert not jobs.ready(db)
    t = w.practice()
    runtime.state["mode"] = "local"
    fake(["passed"]*3)
    try:
        assert w.submit(t,status=200)["status"]=="passed"
        assert w.req(w.admin,"GET","/admin/execution/overview")["pending"]
        w.req(w.admin,"GET","/admin/execution/jobs",status=503)
        assert w.req(w.admin,"GET","/health/ready")["migrations"]=="pending"
    finally:
        REAL_EXECUTE()
    before = {t:one(f'select count(*) from "{t}"') for t in ("users","assessments","coding_tests","coding_submissions")}
    command.upgrade(cfg,"head")
    command.upgrade(cfg,"head")
    assert before=={t:one(f'select count(*) from "{t}"') for t in before}
    print("\nEXEC migration keeps existing rows, second upgrade changes nothing")
    yield w


STAND_IN = NS(run=None,calls=0)


def REAL_EXECUTE():
    STAND_IN.run = None


def fake(outcome=None, wait=None, error=None):
    """Replace the container by a stand-in. The code's comment decides the verdict unless `outcome` is given."""
    from app.services import code_executor as ex

    def run(language, code, cases, *, time_limit=None, build_scope=None, progress=None, **_):
        STAND_IN.calls += 1
        if progress:
            progress("running",0,len(cases))
        if wait:
            wait(code)
        if error:
            return ex.ExecutionResult(error=error)
        marks = outcome or [("passed" if "good" in code else "failed")]*len(cases)
        return ex.ExecutionResult(test_results=[ex.TestCaseResult(i,s=="passed","passed" if s=="passed" else "wrong_answer","0","",1,0) for i,s in enumerate(marks[:len(cases)])])
    STAND_IN.run = run


@pytest.fixture(autouse=True)
def clean(request, world, monkeypatch):
    """Every test starts with an empty queue, its own worker and the stand-in runner."""
    from app import rate_limit
    from app.execution import engine, kinds, runtime
    from app.routes import candidate_assessment_answer, coding_tests
    from app.services import code_executor as ex
    real = ex.execute_code
    call = lambda *a,**k:(STAND_IN.run or real)(*a,**k)
    for module in (ex,coding_tests,candidate_assessment_answer):
        monkeypatch.setattr(module,"execute_code",call)
    monkeypatch.setattr(ex,"prepare_code_runner",lambda *a,**k:None) if "docker" not in request.node.name else None
    fake() if "docker" not in request.node.name else REAL_EXECUTE()
    sql("delete from execution_jobs"); sql("delete from execution_workers"); sql("update execution_closings set finalized=now() where finalized is null")
    rate_limit.reset_rate_limit()
    monkeypatch.setitem(runtime.state,"mode","local")
    e = engine.Engine("local",("official","practice"),4)
    assert e.register()
    world.e, world.kinds = e, kinds
    yield


def worker(slots=1, classes=("official","practice")):
    from app.execution.engine import Engine
    e = Engine("local",classes,slots); assert e.register()
    return e


def drain(e):
    n = 0
    while e.run_one():
        n += 1
    return n


def hurry():
    """Let waiting retries be due now."""
    sql("update execution_jobs set due=now()-interval '1 second' where status='retry_pending'")


def upkeep():
    from app.execution.engine import Steward
    Steward().upkeep(True)


# --- acceptance -------------------------------------------------------------------------------------------------------------------------
def test_official_answer_is_accepted_graded_and_kept_private(world):
    w = world; x = w.exam()
    r = w.answer(x,Idempotency_Key="abcdefgh-1")
    assert r["status"]=="created" and r["answer"]["graded"] is False and SECRET not in json.dumps(r)
    assert w.saved(x)==(GOOD,"pending",None,None)
    again = w.answer(x,Idempotency_Key="abcdefgh-1")
    assert again["id"]==r["id"] and one("select count(*) from execution_jobs")==1
    assert "already used" in w.answer(x,WRONG,status=409,Idempotency_Key="abcdefgh-1")["detail"]
    w.answer(x,status=400,Idempotency_Key="bad key")
    assert drain(w.e)==1 and w.saved(x)==(GOOD,"passed",100,3)
    seen = w.req(x.who,"GET","/executions/"+r["id"])
    assert seen["status"]=="succeeded" and seen["result"] is None and seen["total"] is None
    text = json.dumps(seen)
    assert not any(k in text for k in ("passed","score","hidden",SECRET,"expected"))
    w.req(w.person(),"GET","/executions/"+r["id"],status=404)
    assert not drain(w.e)
    print("\nEXEC official accept, idempotent key, private verdict")


def test_last_accepted_submission_counts_even_when_the_older_one_finishes_later(world):
    w = world; x = w.exam(); hold, begun = threading.Event(), threading.Event()
    def wait(code):
        if "wrong" in code:
            begun.set(); assert hold.wait(20)
    fake(wait=wait)
    first = w.answer(x,WRONG)
    slow = threading.Thread(target=w.e.run_one); slow.start(); assert begun.wait(10)
    second = w.answer(x,GOOD)
    assert worker().run_one()
    assert w.saved(x)[:2]==(GOOD,"passed")
    hold.set(); slow.join(20)
    assert w.saved(x)[:2]==(GOOD,"passed")
    assert w.req(x.who,"GET","/executions/"+first["id"])["status"] in ("cancelled","succeeded")
    assert w.req(x.who,"GET","/executions/"+second["id"])["status"]=="succeeded"
    # Waiting ones are dropped without being run.
    calls = STAND_IN.calls
    for code in (WRONG,WRONG+"2",GOOD):
        w.answer(x,code)
    assert drain(w.e)==1 and STAND_IN.calls==calls+1
    print("\nEXEC the last accepted submission counts, whichever finishes last")


def test_twenty_equal_requests_make_one_job(world):
    w = world; x = w.exam()
    with ThreadPoolExecutor(10) as pool:
        got = list(pool.map(lambda _:w.answer(x,Idempotency_Key="same-key-000001")["id"],range(20)))
    assert len(set(got))==1 and one("select count(*) from execution_jobs")==1
    with ThreadPoolExecutor(10) as pool:
        list(pool.map(lambda i:w.answer(x,GOOD+str(i)),range(20)))
    assert one("select count(*) from execution_jobs where current and scope=:s",s=f"answer:{x.aid}:{x.q[0]}")==1
    calls = STAND_IN.calls
    assert drain(w.e)==1 and STAND_IN.calls==calls+1 and one("select count(*) from assessment_answers where assignment_id=:a",a=x.aid)==1
    print("\nEXEC 20 concurrent requests, one job, one answer row")


def test_synchronous_clients_still_work_and_cannot_overwrite_newer_work(world):
    w = world; x = w.exam()
    w.answer(x,GOOD)
    r = w.req(x.who,"POST",f"/me/assessments/{x.id}/answers",dict(question_id=x.q[0],language="python",code=WRONG))
    assert r["graded"] and w.saved(x)[:2]==(WRONG,"failed")
    assert not drain(w.e) and w.saved(x)[:2]==(WRONG,"failed")          # The replaced job never writes.
    begun, hold = threading.Event(), threading.Event()
    def wait(code):
        if "slow" in code:
            begun.set(); assert hold.wait(20)
    fake(wait=wait); out = []
    t = threading.Thread(target=lambda:out.append(w.client.post(f"/me/assessments/{x.id}/answers",json=dict(question_id=x.q[0],language="python",code=WRONG+"slow"),headers=x.who.headers).status_code)); t.start()
    assert begun.wait(10)
    w.answer(x,GOOD); hold.set(); t.join(20)
    assert out==[409]
    drain(w.e); assert w.saved(x)[:2]==(GOOD,"passed")
    print("\nEXEC synchronous path unchanged and never overwrites newer work")


# --- deadlines and closing --------------------------------------------------------------------------------------------------------------
def test_deadline_uses_the_arrival_time_not_the_waiting_time(world, monkeypatch):
    w = world; x = w.exam(minutes=1,ago=57)
    r = w.answer(x)          # Three seconds left.
    sql("update assessment_assignments set started_at=started_at-interval '10 seconds' where id=:a",a=x.aid)
    assert drain(w.e)==1 and w.saved(x)[:2]==(GOOD,"passed")          # Graded after the deadline, accepted before it.
    assert "deadline" in w.answer(x,WRONG,status=409)["detail"].lower()
    assert w.saved(x)[:2]==(GOOD,"passed")
    row = sql("select status::text,submitted_at from assessment_assignments where id=:a",a=x.aid)[0]
    assert row[0]=="submitted"
    # An answer that had arrived in time, but was still waiting inside the server when the attempt was closed.
    y = w.exam(minutes=1,ago=61)
    w.req(y.who,"POST",f"/me/assessments/{y.id}/answers",dict(question_id=y.q[0],language="python",code=GOOD),409)
    assert one("select status::text from assessment_assignments where id=:a",a=y.aid)=="submitted"
    from app.execution import requests
    late = datetime.now(timezone.utc)-timedelta(seconds=3)
    monkeypatch.setattr(requests,"received",lambda r:late)
    assert w.answer(y)["status"]=="created"
    drain(w.e); assert w.saved(y)[:2]==(GOOD,"passed")
    monkeypatch.undo()
    print("\nEXEC an answer that arrived in time counts, later ones do not")


def test_submit_with_open_grading_tells_the_company_once_when_it_is_final(world):
    w = world; x = w.exam(questions=2)
    title = "select count(*) from notifications where user_id=:u and title='Assessment Submitted'"
    before = one(title,u=w.boss.id)
    w.answer(x,GOOD,0); w.answer(x,WRONG,1)
    r = w.req(x.who,"POST",f"/me/assessments/{x.id}/submit")
    assert r["status"]=="submitted" and r["grading_open"]==2 and one(title,u=w.boss.id)==before
    w.answer(x,status=409)
    shown = w.req(w.boss,"GET",f"/assessments/{x.id}/results")
    row = shown[0] if isinstance(shown,list) else shown["results"][0]
    assert row["grading"]=="pending" and row["ungraded_questions"]==2 and "not final" in row["evaluation_summary"]
    w.e.run_one(); assert one(title,u=w.boss.id)==before
    w.e.run_one(); assert one(title,u=w.boss.id)==before+1
    upkeep(); w.req(x.who,"POST",f"/me/assessments/{x.id}/submit")
    assert one(title,u=w.boss.id)==before+1
    row = w.req(w.boss,"GET",f"/assessments/{x.id}/results"); row = row[0] if isinstance(row,list) else row["results"][0]
    assert row["grading"]=="final" and row["total_score"]==10 and row["maximum_score"]==20
    print("\nEXEC the company is told once, after the last grade")


def test_overdue_attempt_is_finished_by_the_steward(world):
    w = world; x = w.exam(minutes=1,ago=61)
    q = "select count(*) from notifications where user_id=:u and title='Assessment Auto-submitted'"; before = one(q,u=w.boss.id)
    w.answer(x,status=409)
    assert one(q,u=w.boss.id)==before and one("select finalized is null from execution_closings where assignment=:a",a=x.aid)
    sql("update execution_closings set closed=closed-interval '10 seconds',created=created-interval '10 seconds' where assignment=:a",a=x.aid)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _:upkeep(),range(4)))
    assert one(q,u=w.boss.id)==before+1
    print("\nEXEC an attempt closed at its deadline is finished once by the steward")


# --- faults -----------------------------------------------------------------------------------------------------------------------------
def test_infrastructure_faults_are_retried_and_never_become_wrong_answers(world):
    w = world; x = w.exam()
    r = w.answer(x); fake(error="Docker is away")
    from app.execution import settings
    for n in range(1,6):
        w.e.docker = True; assert w.e.run_one()
        row = sql("select status,error,attempts,due>now() from execution_jobs")[0]
        assert row==("retry_pending","sandbox",n,True) and w.saved(x)[1:]==("pending",None,None)
        assert not w.e.run_one()          # Not due yet, and this worker has marked Docker as away.
        hurry()
    w.e.docker = True; w.e.run_one()
    assert one("select status from execution_jobs")=="dead_lettered" and w.saved(x)[1:]==("pending",None,None)
    seen = w.req(x.who,"GET","/executions/"+r["id"])
    assert "does not count against you" in seen["message"] and seen["status"]=="dead_lettered"
    assert one("select count(*) from notifications where user_id=:u and title='Assessment grading needs attention'",u=w.admin.id)==1
    r2 = w.req(x.who,"POST",f"/me/assessments/{x.id}/submit"); assert r2["grading_open"]==1
    res = w.req(w.boss,"GET",f"/assessments/{x.id}/results"); res = res[0] if isinstance(res,list) else res["results"][0]
    assert res["grading"]=="attention" and "not because of the candidate" in res["evaluation_summary"]
    # An administrator repairs it. The reason is kept, nobody else may do it.
    path = "/admin/execution/jobs/"+r["id"]
    w.req(w.boss,"POST",path,dict(action="retry",reason="please do"),403); w.req(x.who,"GET",path,status=403)
    w.req(w.admin,"POST",path,dict(action="retry",reason="no"),422)
    w.req(w.admin,"POST",path,dict(action="cancel",reason="not allowed"),409)
    fake(); w.req(w.admin,"POST",path,dict(action="retry",reason="Docker is back"))
    w.req(w.admin,"POST",path,dict(action="retry",reason="Docker is back"),409)
    w.e.docker = True; assert drain(w.e)==1 and w.saved(x)[1:]==("passed",100,3)
    d = w.req(w.admin,"GET",path); text = json.dumps(d)
    assert len(d["tries"])==7 and d["actions"][0]["reason"]=="Docker is back" and d["status"]=="succeeded" and GOOD not in text and SECRET not in text
    assert one("select finalized is not null from execution_closings where assignment=:a",a=x.aid)
    print("\nEXEC 6 attempts, dead letter, no penalty, audited retry, final result")


def test_void_takes_the_question_out_of_the_result(world):
    w = world; x = w.exam(questions=2); w.answer(x,GOOD,0); drain(w.e)
    r = w.answer(x,GOOD,1); sql("update execution_jobs set most=1 where uid=:u",u=r["id"]); fake(error="away"); w.e.run_one()
    w.req(x.who,"POST",f"/me/assessments/{x.id}/submit")
    w.req(w.admin,"POST","/admin/execution/jobs/"+r["id"],dict(action="void",reason="Runner image was broken"))
    res = w.req(w.boss,"GET",f"/assessments/{x.id}/results"); res = res[0] if isinstance(res,list) else res["results"][0]
    assert (res["total_score"],res["maximum_score"],res["percentage"],res["grading"])==(10,10,100,"final")
    print("\nEXEC an ungradable question can be taken out, for and against nobody")


def test_dead_worker_loses_the_job_and_its_late_result_is_discarded(world):
    w = world; x = w.exam(); w.answer(x)
    dead = worker(); row = dead.take(); assert row
    assert not w.e.run_one()          # Still leased.
    sql("update execution_jobs set leased_until=now()-interval '1 second'"); upkeep()
    assert sql("select status,error from execution_jobs")==[("retry_pending","worker_lost")]
    hurry(); assert w.e.run_one() and w.saved(x)[1]=="passed"
    from app.services import code_executor as ex
    bad = ex.ExecutionResult(test_results=[ex.TestCaseResult(i,False,"wrong_answer") for i in range(3)])
    assert dead.settle(row,bad,None,True)=="discarded" and w.saved(x)[1]=="passed"
    assert sql("select number,outcome from execution_attempts order by number")==[(1,"error"),(2,"passed")]
    print("\nEXEC a lost worker's job is repeated, its late result discarded")


def test_heartbeat_keeps_long_jobs_and_stops_replaced_ones(world):
    w = world; x = w.exam(); w.answer(x); row = w.e.take()
    from app.execution.engine import Lease
    lease = w.e.leases[row.id] = Lease(row,60)
    sql("update execution_jobs set leased_until=now()+interval '1 second'"); w.e.beat()
    assert one("select leased_until>now()+interval '20 seconds' from execution_jobs") and lease.stopped is None
    w.answer(x,WRONG); w.e.beat(); assert lease.stopped=="superseded"
    from app.execution import jobs
    with pytest.raises(jobs.Stop):
        lease.step("running",1,3)
    assert w.e.settle(row,None,"superseded",True)=="cancelled"
    w.e.leases.clear(); drain(w.e); assert w.saved(x)[:2]==(WRONG,"failed")
    print("\nEXEC heartbeat extends leases and stops replaced work")


def test_database_failure_during_a_job_repeats_it(world, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from app.execution import engine
    w = world; x = w.exam(); w.answer(x)
    real, n = engine.conclude, []
    def flaky(*a, **k):
        n.append(1)
        if len(n)<3:
            raise OperationalError("select 1",{},Exception("gone"))
        return real(*a,**k)
    monkeypatch.setattr(engine,"conclude",flaky)
    assert w.e.run_one() and len(n)==3 and w.saved(x)[1]=="passed" and one("select count(*) from execution_attempts")==1
    print("\nEXEC a short database outage is waited out")


def test_no_job_is_accepted_when_the_transaction_fails(world, monkeypatch):
    from app.execution import requests
    w = world; x = w.exam()
    monkeypatch.setattr(requests,"reply",lambda *a,**k:1/0)
    monkeypatch.setattr("sqlalchemy.orm.Session.commit",lambda self:(_ for _ in ()).throw(RuntimeError("no commit")))
    with pytest.raises(RuntimeError):
        w.answer(x)
    monkeypatch.undo()
    assert one("select count(*) from execution_jobs")==0==one("select count(*) from execution_outbox") and one("select count(*) from assessment_answers where assignment_id=:a",a=x.aid)==0
    print("\nEXEC answer, job and outbox row are stored together or not at all")


def test_dispatcher_interruption_and_duplicate_delivery(world, monkeypatch):
    """Redis is a stand-in here. The real one is interrupted in bench_execution.py."""
    from app.execution import broker, jobs
    w = world; x = w.exam(); w.answer(x); rung = []
    b = broker.Broker.__new__(broker.Broker); b.up, b.classes = None,("official","practice")
    b.ring = lambda klass,correlation=None:rung.append((klass,correlation)) if rung is not None else None
    b.depth = lambda klass:0
    down = broker.Broker.__new__(broker.Broker); down.up, down.classes = None,b.classes
    down.ring = lambda *a:(_ for _ in ()).throw(ConnectionError("away"))
    assert down.dispatch()==0 and sql("select attempts,sent is null,due>now() from execution_outbox")==[(1,True,True)] and one("select status from execution_jobs")=="created"
    sql("update execution_outbox set due=now()")
    # The dispatcher dies after sending and before its commit. The message goes out again, the job runs once.
    real = jobs.shift
    monkeypatch.setattr(jobs,"shift",lambda *a,**k:1/0)
    with pytest.raises(ZeroDivisionError):
        b.dispatch()
    monkeypatch.setattr(jobs,"shift",real)
    assert b.dispatch()==1 and len(rung)==2 and len(rung[0])==2 and one("select status from execution_jobs")=="queued"
    assert not any(k in str(rung) for k in (GOOD,SECRET,str(x.who.id)+":"))
    calls = STAND_IN.calls
    for _ in rung:
        w.e.run_one("message")
    assert STAND_IN.calls==calls+1 and one("select count(*) from execution_attempts")==1
    # Every message was lost. The reconciliation rings again.
    w.answer(x,WRONG); b.dispatch(); rung.clear(); sql("update execution_jobs set due=now()-interval '1 minute'"); b.reconcile(); assert rung==[("official",None)]
    print("\nEXEC outbox: failed send, crash before commit, duplicate and lost messages")


def test_timeouts_and_forbidden_transitions(world, monkeypatch):
    from app.database import SessionLocal
    from app.execution import engine, jobs
    w = world; x = w.exam(); r = w.answer(x)
    for _ in range(6):
        row = w.e.take(); assert w.e.settle(row,None,"timeout",True) in ("retry_pending","timed_out"); hurry()
    assert one("select status from execution_jobs")=="timed_out" and w.saved(x)[1]=="pending"
    with SessionLocal() as db:
        row = db.execute(jobs.J.select()).first()
        for to in ("succeeded","running","queued"):
            with pytest.raises(ValueError):
                jobs.shift(db,row,to)
        gaps = [jobs.backoff(n) for n in range(1,9)]
        assert 4<=gaps[0]<=6 and all(g<=360 for g in gaps) and gaps[3]>gaps[1]
    lease = engine.Lease(row,-1)
    with pytest.raises(engine.kinds.Fault):
        lease.check()
    assert engine.conclude and not w.e.run_one() and r["id"]
    print("\nEXEC timeouts end as unresolved, forbidden state changes are refused")


# --- fairness ---------------------------------------------------------------------------------------------------------------------------
def test_order_priority_and_no_starvation(world):
    w = world
    t = w.practice(); run = w.submit(t,what="run"); x = w.exam(); w.answer(x)
    assert w.e.take().kind=="assessment_answer"
    sql("delete from execution_jobs")
    w.submit(t,what="run"); sql("update execution_jobs set accepted=now()-interval '31 seconds'")
    w.answer(x)
    assert w.e.take().kind=="practice_run"          # Waited long enough to go first.
    sql("delete from execution_jobs")
    # One person with many questions does not go before another person every time.
    many, other = w.exam(questions=4), w.exam()
    for q in range(4):
        w.answer(many,q=q)
    time.sleep(.01); w.answer(other)
    got = [w.e.take().user_id for _ in range(3)]
    assert got[0]==many.who.id and got[1]==other.who.id
    print("\nEXEC official first, waiting practice gets its turn, people take turns")


def test_one_slot_stays_free_for_assessments(world):
    w = world; sql("update execution_workers set slots=2")
    x = w.exam(); w.answer(x); drain(w.e)          # Assessment work is going on.
    for _ in range(3):
        w.submit(w.practice(),what="run")
    assert w.e.take() and w.e.take() is None
    w.answer(x,WRONG); assert w.e.take().kind=="assessment_answer"
    print("\nEXEC practice cannot take the last slot during assessments")


def test_backpressure_and_limits_never_touch_official_answers(world, monkeypatch):
    from app.execution import settings
    w = world; x = w.exam(); t = w.practice()
    monkeypatch.setattr(settings,"WAITING_MOST",1)
    w.submit(t); r = w.client.post(f"/coding-tests/{w.practice(t.who).id}/submit",json=dict(problem_index=0,language="python",code=GOOD),headers={**t.who.headers,**ASYNC})
    assert r.status_code==503 and r.headers["retry-after"]=="60"
    for i in range(45):
        w.answer(x,GOOD+str(i))
    monkeypatch.setattr(settings,"WAITING_MOST",10**6)
    codes = [w.client.post(f"/coding-tests/{t.id}/run",json=dict(problem_index=0,language="python",code=GOOD),headers={**t.who.headers,**ASYNC}) for _ in range(32)]
    assert [c.status_code for c in codes].count(202)==30 and int(codes[-1].headers["retry-after"])>0
    print("\nEXEC practice is limited with Retry-After, official answers never")


def test_no_runner_means_saved_answers_and_honest_runs(world):
    w = world; x = w.exam(); t = w.practice(); sql("update execution_workers set docker=false")
    r = w.answer(x); assert r["delayed"] and "saved" in r["message"]
    assert w.submit(t)["delayed"]
    r = w.client.post(f"/coding-tests/{t.id}/run",json=dict(problem_index=0,language="python",code=GOOD),headers={**t.who.headers,**ASYNC})
    assert r.status_code==503 and r.headers["retry-after"]
    w.e.docker = False; assert not w.e.run_one() and one("select max(attempts) from execution_jobs")==0
    w.e.docker = True; assert drain(w.e)==2 and w.saved(x)[1]=="passed"
    print("\nEXEC without a runner answers wait, runs are refused, no attempt is used up")


# --- practice ---------------------------------------------------------------------------------------------------------------------------
def test_practice_run_submit_and_finish(world):
    w = world; t = w.practice(problems=2)
    r = w.submit(t,what="run"); w.e.run_one(); seen = w.req(t.who,"GET","/executions/"+r["id"])
    assert seen["result"]["test_results"][0]["passed"] and len(seen["result"]["test_results"])==1 and SECRET not in json.dumps(seen)
    w.submit(t,GOOD,0); w.submit(t,WRONG,1)
    d = w.req(t.who,"GET",f"/coding-tests/{t.id}"); assert len(d["work"])==2 and not d["closed"]
    f = w.req(t.who,"POST",f"/coding-tests/{t.id}/finish"); assert f["closed"] and f["status"]=="in_progress" and f["score"] is None
    w.submit(t,status=400); w.submit(t,what="run",status=400)
    w.req(t.who,"POST",f"/coding-tests/{t.id}/finish")
    drain(w.e); d = w.req(t.who,"GET",f"/coding-tests/{t.id}")
    assert (d["status"],d["score"],d["solved_count"],d["closed"],d["work"])==("completed",50,1,False,[]) and SECRET not in json.dumps(d)
    # A new run replaces the one before it.
    u = w.practice(); a, b = w.submit(u,what="run"),w.submit(u,GOOD+"2",what="run"); drain(w.e)
    assert [w.req(u.who,"GET","/executions/"+k["id"])["status"] for k in (a,b)]==["cancelled","succeeded"]
    c = w.submit(u,what="run"); assert w.req(u.who,"POST",f"/executions/{c['id']}/cancel")["status"]=="cancelled" and not drain(w.e)
    s = w.submit(u); w.req(u.who,"POST",f"/executions/{s['id']}/cancel",status=409)
    print("\nEXEC practice runs, submissions, finish with open grading, cancel")


def test_practice_problem_that_cannot_be_graded_is_left_out_and_can_be_repaired(world):
    w = world; t = w.practice(problems=2); w.submit(t,GOOD,0); drain(w.e)
    r = w.submit(t,GOOD,1); sql("update execution_jobs set most=1 where uid=:u",u=r["id"]); fake(error="away"); w.e.run_one()
    f = w.req(t.who,"POST",f"/coding-tests/{t.id}/finish"); assert f["status"]=="completed" and f["score"]==100
    fake(outcome=["failed"]*3); w.req(w.admin,"POST","/admin/execution/jobs/"+r["id"],dict(action="retry",reason="Fixed the runner")); w.e.docker = True; drain(w.e)
    assert w.req(t.who,"GET",f"/coding-tests/{t.id}")["score"]==50
    print("\nEXEC ungradable practice work is left out, then scored after a repair")


def test_exam_samples_show_public_results_only(world):
    w = world; x = w.exam()
    r = w.req(x.who,"POST",f"/me/assessments/{x.id}/samples",dict(question_id=x.q[0],language="python",code=GOOD),202,**ASYNC); drain(w.e)
    s = w.req(x.who,"GET","/executions/"+r["id"]); assert s["result"]=={"examples":["passed"]}
    assert one("select count(*) from assessment_answers where assignment_id=:a",a=x.aid)==0
    print("\nEXEC exam examples stay examples")


# --- other work, housekeeping, visibility -------------------------------------------------------------------------------------------------
def test_generation_survives_and_is_not_repeated(world, monkeypatch):
    from app import models as m
    from app.database import SessionLocal
    from app.execution import jobs
    from app.routes import company_assessment_questions as q
    w = world; x = w.exam(); calls = []
    monkeypatch.setattr(q,"_run_generation_job",lambda *a:calls.append(a[0]))
    sid = one("select id from assessment_sections where assessment_id=:a",a=x.id)
    def make(status):
        with SessionLocal.begin() as db:
            g = m.AssessmentGenerationJob(assessment_id=x.id,section_id=sid,company_id=w.firm,status=status,request={}); db.add(g); db.flush()
            jobs.accept(db,"ai_generation",w.boss.id,scope=f"generation:{g.id}",generation=g.id); return g.id
    a, b = make("queued"),make("running"); bg = worker(1,("background",)); assert drain(bg)==2
    assert calls==[a] and one("select status::text from assessment_generation_jobs where id=:i",i=b)=="failed"
    print("\nEXEC question generation is stored, an interrupted one is reported and not repeated")


def test_retention_account_closure_and_history(world):
    from app.database import SessionLocal
    from app.execution import jobs
    w = world; x = w.exam(); t = w.practice(x.who); w.answer(x); w.submit(t,what="run"); w.submit(t); drain(w.e)
    sql("update execution_jobs set finished=now()-interval '2 days' where kind='practice_run'"); upkeep()
    assert sql("select kind from execution_jobs order by kind")==[("assessment_answer",),("practice_submit",)]
    sql("update execution_jobs set finished=now()-interval '91 days'"); upkeep()
    assert one("select count(*) from execution_jobs where code is not null")==0 and w.saved(x)[0]==GOOD
    with SessionLocal.begin() as db:
        jobs.purge(db,x.who.id)
    assert sql("select kind from execution_jobs")==[("assessment_answer",)]
    print("\nEXEC retention and account closure")


def test_admin_pages_and_metrics_hold_no_private_data(world, monkeypatch):
    w = world; x = w.exam(); w.answer(x); drain(w.e); w.submit(w.practice(),WRONG); drain(w.e); w.answer(x,WRONG)
    o = w.req(w.admin,"GET","/admin/execution/overview")
    assert o["queues"]["official"]["waiting"]==1 and o["workers"][0]["alive"] and o["hour"]["official"]["graded"]==1
    p = w.req(w.admin,"GET","/admin/execution/jobs?status=all&size=2"); q = w.req(w.admin,"GET",f"/admin/execution/jobs?status=all&size=2&before={p['next']}")
    assert len(p["items"])==2 and len(q["items"])==1
    for who in (w.boss,x.who):
        w.req(who,"GET","/admin/execution/overview",status=403); w.req(who,"GET","/metrics",status=403)
    assert w.client.get("/metrics").status_code==403
    monkeypatch.setenv("RECRUITO_METRICS_TOKEN","scrape-test-token")
    text = w.client.get("/metrics",headers={"Authorization":"Bearer scrape-test-token"}).text
    assert 'recruito_jobs{klass="official",status="created"} 1.0' in text and "recruito_http_request_seconds" in text
    assert not any(k in text+json.dumps([o,p,q]) for k in ("example.com","Person ",GOOD,WRONG,SECRET,p["items"][0]["id"]+'"}'))
    assert "/executions/{uid}" in text or "/me/assessments/{assessment_id}/answers" in text
    r = w.client.get("/health/live",headers={"X-Request-ID":"trace-12345678"}); assert r.headers["x-request-id"]=="trace-12345678"
    assert w.client.get("/health/live",headers={"X-Request-ID":"bad\tvalue"}).headers["x-request-id"]!="bad\tvalue"
    j = w.answer(x,GOOD,X_Request_ID="trace-87654321"); assert one("select correlation from execution_jobs where uid=:u",u=j["id"])=="trace-87654321"
    h = w.client.get("/health/ready").json(); assert h["status"]=="ready" and h["database"]=="ok" and h["code_workers"]==1
    print("\nEXEC admin pages, metrics, health and correlation")


def test_live_updates_reach_only_their_owner(world, tmp_path, monkeypatch):
    """A real server, because the stream needs the running listener."""
    import httpx
    from bench_execution import server
    monkeypatch.setenv("BENCH_DIR",str(tmp_path))
    w = world; x = w.exam(); y = w.exam()
    with server(RECRUITO_EXECUTION="local",RECRUITO_BACKGROUND="external",CODE_RUNNER_IMAGE="recruito-missing:none") as (base,_):
        sql("delete from execution_workers where id=:i",i=w.e.id)
        with httpx.Client(base_url=base,timeout=20) as c:
            assert c.get("/executions/stream").status_code==401
            seen, other, opened = [], [], []
            def listen(who, into):
                try:
                    with httpx.Client(base_url=base,timeout=6) as cc, cc.stream("GET","/executions/stream",headers=who.headers) as r:
                        assert r.status_code==200; opened.append(1)
                        for line in r.iter_lines():
                            if line.startswith("data:"):
                                into.append(json.loads(line[5:]))
                except httpx.HTTPError:
                    pass
            ts = [threading.Thread(target=listen,args=a) for a in ((x.who,seen),(y.who,other))]; [t.start() for t in ts]
            for _ in range(100):
                if len(opened)==2: break
                time.sleep(.05)
            r = c.post(f"/me/assessments/{x.id}/answers",json=dict(question_id=x.q[0],language="python",code=GOOD),headers={**x.who.headers,**ASYNC})
            assert r.status_code==202,r.text
            [t.join(20) for t in ts]
        assert seen and all(s["id"]==r.json()["id"] for s in seen) and not other and seen[0]["delayed"] and GOOD not in json.dumps(seen)
    print("\nEXEC live updates, owner only, no code")


# --- the real runner ---------------------------------------------------------------------------------------------------------------------
def test_docker_verdicts_and_limits(world):
    w = world; x = w.exam(questions=3); t = w.practice()
    w.e.probe(); assert w.e.docker,"The code runner image is needed"
    w.answer(x,GOOD,0)
    w.answer(x,"import java.util.*; public class Main{public static void main(String[] a){Scanner s=new Scanner(System.in);System.out.println(s.nextInt()+s.nextInt());}}",1,language="java")
    w.answer(x,"int main( {",2,language="cpp")
    with ThreadPoolExecutor(3) as pool:
        assert all(pool.map(lambda _:w.e.run_one(),range(3)))
    assert [w.saved(x,q)[1] for q in range(3)]==["passed","passed","error"]
    assert sorted(r[0] for r in sql("select outcome from execution_jobs"))==["compile_error","passed","passed"]
    bad = dict(loop="while True: pass",net="import socket; socket.create_connection(('1.1.1.1',53),2)",disk="f=open('/tmp/x','wb')\nwhile True: f.write(b'0'*2**20)",
        fork="import os\nwhile True: os.fork()",who="import os; print(os.getuid(), os.path.exists('/var/run/docker.sock'))",flood="while True: print('x'*9999)")
    for name,code in bad.items():
        u = w.practice(); r = w.submit(u,code,what="run"); began = time.monotonic(); w.e.run_one()
        s = w.req(u.who,"GET","/executions/"+r["id"]); c = s["result"]["test_results"][0]
        assert s["status"]=="succeeded" and not c["passed"] and time.monotonic()-began<30 and len(json.dumps(s))<60000,(name,s)
        if name=="who":
            assert c["stdout"].split()[0]!="0" and "False" in c["stdout"]
    print("\nEXEC real runner: 3 languages, endless loop, network, disk, forks, output flood")


def test_docker_containers_are_removed_when_work_is_replaced(world):
    import subprocess
    w = world; w.e.probe(); t = w.practice(); r = w.submit(t,"import time; time.sleep(4)",what="run")
    th = threading.Thread(target=w.e.run_one); th.start()
    for _ in range(100):
        if w.req(t.who,"GET","/executions/"+r["id"])["status"]=="running": break
        time.sleep(.05)
    w.req(t.who,"POST",f"/executions/{r['id']}/cancel"); th.join(40)
    assert w.req(t.who,"GET","/executions/"+r["id"])["status"]=="cancelled"
    out = subprocess.run(["docker","ps","-aq","--filter","label=recruito.sandbox="+os.getenv("CODE_RUNNER_GROUP","local")],capture_output=True,text=True).stdout.split()
    assert not out
    print("\nEXEC no container is left behind")


# --- the pages ----------------------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not os.getenv("EXECUTION_BROWSER"),reason="needs the built frontend and Edge")
@pytest.mark.parametrize("mode",(os.getenv("EXECUTION_BROWSER") or "local").split(","))
def test_browser_docker(world, tmp_path, monkeypatch, mode):
    """Run, submit, refresh, finish, company result, and a repair by an administrator, with real grading."""
    from http.server import ThreadingHTTPServer
    from pathlib import Path
    from playwright.sync_api import expect, sync_playwright
    from similarity_browser import Assets
    from test_adaptive_learning import CONTRAST
    import bench_execution as bench
    monkeypatch.setenv("BENCH_DIR",str(tmp_path))
    web = ThreadingHTTPServer(("127.0.0.1",0),Assets); origin = f"http://127.0.0.1:{web.server_port}"
    monkeypatch.setenv("CORS_ORIGINS",origin)
    sql("delete from execution_workers"); w = world; problems, pages, shots = [],[],os.getenv("EXECUTION_SHOTS")
    setup = bench.stack(1,2) if mode=="distributed" else bench.server(RECRUITO_EXECUTION="local",RECRUITO_BACKGROUND="external",RATE_LIMIT_ENABLED="false")
    with setup as (base,_), sync_playwright() as pw:
        web.api = base; threading.Thread(target=web.serve_forever,daemon=True).start()
        browser = pw.chromium.launch(channel="msedge",headless=True,args=["--no-proxy-server"])
        def page(who, role, width=1280):
            ctx = browser.new_context(service_workers="block",viewport=dict(width=width,height=900))
            ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith((base+"/",origin+"/")) else r.abort())
            token = who.headers["Authorization"][7:]
            ctx.add_init_script("localStorage.setItem('recruito-auth',"+json.dumps(json.dumps(dict(state=dict(token=token,role=role,name="Test",email="t@example.test"),version=0)))+")")
            p = ctx.new_page(); p.set_default_timeout(12000)
            p.on("pageerror",lambda e:problems.append("script "+str(e)[:200])); p.on("dialog",lambda d:d.accept()); p.on("console",lambda m:print("EXEC console",m.text[:300]) if m.type=="error" else None)
            p.on("response",lambda r:problems.append(f"{r.status} {r.url}") if r.status>=500 else None)
            p.on("request",lambda r:problems.append("token in address") if token in r.url else None)
            pages.append(p); return p
        def look(p, name):
            text = p.locator("body").inner_text()
            problems.extend(f"{name} shows {x}" for x in ("undefined","NaN","[object",SECRET,"dead_lettered","dead lettered","retry_pending","Reopen this submission") if x in text)
            for size in (1280,390):
                p.set_viewport_size(dict(width=size,height=900)); p.wait_for_timeout(200)
                if p.evaluate("document.documentElement.scrollWidth>innerWidth+1"):
                    problems.append(f"{name} is too wide at {size}")
                if shots:
                    p.screenshot(path=str(Path(shots)/f"{mode}-{name}-{size}.png"),full_page=True)
            p.set_viewport_size(dict(width=1280,height=900))
        slow = "import time; time.sleep(1.5)\n"+GOOD
        def journey():
            # Practice: run, cancel, submit, refresh while it runs, finish with open work.
            t = w.practice(problems=2); me = page(t.who,"user"); me.goto(origin+"/dashboard/coding-test")
            b = lambda n,p=me:p.get_by_role("button",name=n,exact=True)
            me.locator("textarea").fill(slow); b("Run Sample Cases").click()
            me.locator("[data-job]").first.wait_for(); look(me,"run")
            me.get_by_text("1 / 1 samples passed").wait_for()
            me.locator("textarea").fill("import time; time.sleep(4)"); b("Run Sample Cases").click(); b("Cancel").click()
            expect(b("Run Sample Cases")).to_be_enabled(); expect(me.locator("[data-job]")).to_have_count(0)
            me.locator("textarea").fill(slow); b("Submit Solution").click()
            me.locator("[data-job]").first.wait_for(); expect(me.locator("textarea")).to_be_enabled()          # Work can go on.
            me.reload(); me.locator("[data-job]").first.wait_for()                                               # The grading is still there.
            me.get_by_text("3/3").first.wait_for(); look(me,"graded")
            assert one("select count(*) from coding_submissions where coding_test_id=:t",t=t.id)==1
            me.locator("textarea").fill(slow+"#again"); b("Submit Solution").click(); me.locator("[data-job]").first.wait_for()
            b("Finish Test").click(); me.get_by_text("still being graded").first.wait_for(); look(me,"closing")
            me.get_by_text("50%").first.wait_for(); expect(me.get_by_text("still being graded")).to_have_count(0); look(me,"finished")
            print(f"\\nEXEC browser {mode}: run, cancel, submit, refresh, finish")
            # A company assessment with a second tab, submitted while grading runs.
            x = w.exam(questions=2); c = page(x.who,"user"); c.goto(origin+"/dashboard/company-assessments")
            c.get_by_role("button",name="Resume",exact=False).first.click(); b("Continue",c).click()
            c.locator("textarea").fill(slow); b("Run examples",c).click(); c.get_by_text("Example 1 - passed").wait_for()
            b("Save & Grade",c).click(); c.locator("[data-job]").first.wait_for(); look(c,"exam")
            c.get_by_text("Answer saved and graded").wait_for()
            assert not any(k in c.locator("main").first.inner_text() for k in ("3/3","100%","passed all"))
            # The network drops the answer of an accepted request once. The repeat must not create a second job.
            n = one("select count(*) from execution_jobs where kind='assessment_answer'")
            def lost(route):
                route.fetch(); route.abort("connectionreset")
            c.route("**/answers",lost,times=1)
            c.locator("textarea").fill(slow+"#2"); b("Save & Grade",c).click(); c.locator("[data-job]").first.wait_for()
            assert one("select count(*) from execution_jobs where kind='assessment_answer'")==n+1
            b("Submit Assessment",c).click(); c.get_by_text("Assessment Submitted",exact=False).first.wait_for()
            c.get_by_text("still being graded").wait_for(); look(c,"submitted")
            expect(c.get_by_text("still being graded")).to_have_count(0,timeout=30000)
            f = page(w.boss,"company"); f.goto(origin+f"/company/assessments/{x.id}"); f.get_by_text("10/20").first.wait_for(); look(f,"company")
            print(f"\\nEXEC browser {mode}: assessment, lost answer, submit with open grading, company result")
            # A system fault, and the repair by an administrator.
            y = w.exam(); r = w.answer(y); d = page(y.who,"user")
            for _ in range(300):
                if one("select status from execution_jobs where uid=:u",u=r["id"])=="succeeded": break
                time.sleep(.1)
            sql("update execution_jobs set status='dead_lettered',error='sandbox' where uid=:u",u=r["id"]); sql("update assessment_answers set status='pending',score=null where assignment_id=:a",a=y.aid)
            d.goto(origin+"/dashboard/company-assessments"); d.get_by_role("button",name="Resume",exact=False).first.click()
            a = page(w.admin,"admin"); a.goto(origin+"/admin/system-health")
            a.get_by_text("could not be graded because of a system fault").wait_for(); a.get_by_role("button",name="Details").first.click()
            a.get_by_label("Reason, kept in the history").fill("Runner image repaired"); look(a,"admin")
            problems.extend("admin "+q for q in a.evaluate(CONTRAST.replace("document.querySelector('.max-w-5xl')","document.querySelector('main')")))
            b("Grade again",a).click(); a.get_by_text("Runner image repaired").first.wait_for()
            for _ in range(200):
                if w.saved(y)[1]=="passed": break
                time.sleep(.1)
            assert w.saved(y)[1]=="passed"
            a.reload(); expect(a.get_by_text("could not be graded")).to_have_count(0); look(a,"admin-after")
            # Every other administration page opens with the real API behind it, in both themes.
            # The models do not contain the ranking monitoring tables, so their own migrations add them here.
            from importlib.util import module_from_spec, spec_from_file_location
            from pathlib import Path
            from alembic.migration import MigrationContext
            from alembic.operations import Operations
            from app.database import engine
            for name in ("0025_ranking_history","0027_ml_incidents"):
                with engine.begin() as c2:
                    spec = spec_from_file_location(name,Path(__file__).resolve().parents[1]/f"alembic/versions/{name}.py"); step = module_from_spec(spec); spec.loader.exec_module(step)
                    step.op = Operations(MigrationContext.configure(c2)); step.upgrade()
            for path,title in (("",re.compile("^Good (morning|afternoon|evening)$")),("/users","User management"),("/companies","Company reviews"),("/jobs","Job listings"),("/applications","Applications"),("/interviews","Hiring interviews"),("/assessments","Assessment activity"),
                               ("/data-platform","Data platform"),("/ml-monitoring","ML & fairness"),("/ai-insights","Candidate match insights"),("/reports","Analytics & reports"),("/notifications","Notifications"),("/settings","Settings & audit")):
                for theme in ("light","dark"):
                    a.evaluate("t=>localStorage.setItem('theme',t)",theme); a.goto(origin+"/admin"+path)
                    a.get_by_role("heading",level=1,name=title,exact=True).wait_for(); a.wait_for_load_state("networkidle"); expect(a.get_by_text("Loading records...")).to_have_count(0)
                    assert a.locator("main [role=alert]").count()==0,(path,a.locator("main").inner_text()[:300])
                    problems.extend(f"admin{path} {theme} {q}" for q in a.evaluate(CONTRAST.replace("document.querySelector('.max-w-5xl')","document.querySelector('main')")))
            print(f"\\nEXEC browser {mode}: administrator repaired a failed grading")
        try:
            journey()
        except Exception:
            for f in tmp_path.glob("api-*.log"):
                print("EXEC log",f.read_text(errors="replace")[-600:].replace("\n"," | "))
            for n,p in enumerate(pages):
                print(f"EXEC page {n}:",p.url,p.locator("body").inner_text()[-500:].replace("\n"," | "),problems[:3])
                if shots:
                    p.screenshot(path=str(Path(shots)/f"failed-{n}.png"))
            raise
        browser.close()
    web.shutdown(); assert not problems,problems[:12]
