"""Opt-in loopback load test. Run via qa_recruitment_data.py --skill-load only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
import socket
import threading
import time

import httpx
import pytest
from sqlalchemy import text
import uvicorn

pytestmark = pytest.mark.skipif(os.getenv("SKILL_LOAD") != "isolated", reason="disposable PostgreSQL only")


def seed(engine):
    from app.database import SessionLocal
    from app import models as m
    from datetime import timedelta
    assert engine.url.host == "127.0.0.1" and engine.url.username == "testonly"
    assert engine.url.database == "postgres" and os.environ["RECRUITO_ML_EMAIL"] == "off"
    with engine.begin() as db:
        assert db.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'")) == 0
        db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    m.Base.metadata.create_all(engine)
    at = m.utc_now_naive() - timedelta(days=1)
    with SessionLocal.begin() as db:
        db.add_all([m.User(email=f"u{i}@example.invalid",name="QA",password="disabled",
                           role="company" if i <= 2 else "user",skills=["Python","SQL","Java","Rust"])
                    for i in range(1,10003)])
        db.flush()
        db.add_all([m.Company(user_id=i,name="QA",approved=True) for i in (1,2)])
        db.flush()
        db.add_all([m.Job(company_id=i,title="Engineer",skills=["Python","SQL"]) for i in (1,2)])
        db.flush()
        db.add_all([m.Assessment(company_id=1 if i<3 else 2,title="QA") for i in range(4)])
        db.flush()
        db.execute(text("""
          INSERT INTO resumes(user_id,original_filename,stored_path,parsed_text,uploaded_at)
          SELECT id,'test','test','Built Python project. Java SQL Rust PRIVATE_CANARY',:at
          FROM users WHERE role='user';
          INSERT INTO applications(user_id,job_id,status,created_at)
          SELECT id,1,'applied',now() FROM users WHERE role='user' ORDER BY id;
          INSERT INTO mcq_assessments(user_id,application_id,status,total_questions,time_limit_minutes,
            started_at,completed_at,expired,used_fallback,created_at,updated_at)
          SELECT user_id,id,'completed',30,30,:at,:at,false,false,:at,:at
          FROM applications CROSS JOIN generate_series(1,3);
          INSERT INTO mcq_questions(assessment_id,question_index,category,question_text,options,correct_option_index,created_at)
          SELECT id,n,'technical','SQL query '||id||' case '||n,'["a","b","c","d"]',0,:at
          FROM mcq_assessments CROSS JOIN generate_series(1,30) n;
          INSERT INTO mcq_answers(assessment_id,question_id,selected_option,is_correct,answered_at)
          SELECT assessment_id,id,CASE WHEN question_index%5=0 THEN 1 ELSE 0 END,question_index%5<>0,:at
          FROM mcq_questions;
          INSERT INTO coding_tests(user_id,application_id,status,total_problems,pass_percentage,solved_count,
              started_at,completed_at,created_at,updated_at)
          SELECT user_id,id,'completed',2,60,2,:at,:at,:at,:at
          FROM applications CROSS JOIN generate_series(1,2);
          INSERT INTO coding_problems(coding_test_id,problem_index,title,category,difficulty,description,
              input_format,output_format,constraints,sample_cases,hidden_cases,time_limit_seconds,
              guide_usage,supported_languages,created_at)
          SELECT id,n,'Task','arrays','easy','Problem '||id||'-'||n,'x','y','none','[]','[]',5,
              json_build_object('first_solve','independent'),'["python"]',:at
          FROM coding_tests CROSS JOIN generate_series(1,2) n;
          INSERT INTO coding_submissions(coding_test_id,problem_id,user_id,language,code,status,passed_cases,total_cases,score,created_at,updated_at)
          SELECT t.id,p.id,t.user_id,'python','PRIVATE_CANARY','passed',4,4,100,:at,:at
          FROM coding_tests t JOIN coding_problems p ON t.id=p.coding_test_id;
          INSERT INTO mock_interviews(user_id,application_id,status,max_questions,started_at,completed_at,used_fallback,created_at,updated_at)
          SELECT user_id,id,'completed',3,:at,:at,false,:at,:at FROM applications;
          INSERT INTO mock_interview_questions(interview_id,question_index,category,question_text,answer_text,
               score,evaluation_generated_by,evaluated_at,created_at)
          SELECT id,n,'technical','Java thread '||n,'PRIVATE_CANARY',8,'llm',:at,:at
          FROM mock_interviews CROSS JOIN generate_series(1,3) n;
          INSERT INTO assessment_assignments(assessment_id,candidate_id,status,assigned_at,started_at,submitted_at,
              paper_version,paper_snapshot,created_at,updated_at)
          SELECT n,user_id,'submitted',:at,:at,:at,1,json_build_object('sections',json_build_array(
            json_build_object('id',n,'section_type','coding','title','Test','section_order',1,'questions',
            json_build_array(json_build_object('id',n,'question_type','coding','question_text','Employer task '||n,
            'question_order',1,'marks',1))))),:at,:at
          FROM applications CROSS JOIN generate_series(1,3) n;
          INSERT INTO assessment_answers(assignment_id,question_id,language,code,status,score,total_cases,passed_cases,created_at,updated_at)
          SELECT id,assessment_id,'python','PRIVATE_CANARY','passed',100,4,4,:at,:at FROM assessment_assignments;
        """),dict(at=at))
    with engine.begin() as db:
        db.execute(text("ANALYZE"))
        assert db.scalar(text("""SELECT (SELECT count(*) FROM mcq_answers)+(SELECT count(*) FROM coding_submissions)
          +(SELECT count(*) FROM mock_interview_questions)+(SELECT count(*) FROM assessment_answers)""")) == 1_000_000
    print("SKILL seeded 10000 candidates, 1000000 scored items",flush=True)

@contextmanager
def loopback(app):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1",port=port,access_log=False,log_config=None))
        thread = threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(400):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            with httpx.Client(base_url=f"http://127.0.0.1:{port}",trust_env=False,timeout=60,
                              limits=httpx.Limits(max_connections=64,max_keepalive_connections=48)) as client:
                yield client
        finally:
            server.should_exit=True
            thread.join(45)
            assert not thread.is_alive()


def test_skill_load(tmp_path,monkeypatch):
    from app.database import engine
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    seed(engine)
    from app.auth import create_access_token
    from app.main import app
    from app.models import utc_now_naive
    tokens = {i:{"Authorization":"Bearer "+create_access_token(dict(id=i,sub=f"u{i}@example.invalid"))}
              for i in range(1,243)}
    own = "/profile/skill-verification"
    def company(i):
        return f"/jobs/1/applications/{i}/skill-verification"

    duration = int(os.getenv("SKILL_CLUSTER_SECONDS","0"))
    if duration:
        return multi_instance(engine,tmp_path,tokens,duration)
    with loopback(app) as client, ThreadPoolExecutor(48) as pool:
        def get(path,user):
            response = client.get(path,headers=tokens[user])
            assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
            assert "PRIVATE_CANARY" not in response.text and "example.invalid" not in response.text
            return response.json()

        for path,user,status in [(own,1,403),(company(1),2,404),(company(1),3,403),
                                 (company(10001),1,404),("/jobs/2/applications/1/skill-verification",2,404)]:
            assert client.get(path,headers=tokens[user]).status_code == status
        assert client.get(own).status_code == 401
        def index(report):
            return {s["skill"]:s for s in report["skills"]}
        personal = get(own,3)
        shared = get(company(1),1)
        mine = index(personal)
        assert mine["python"]["status"]=="Verified" and mine["sql"]["confidence"]==80
        assert mine["rust"]["confidence"] is None and mine["java"]["weighted_mean"] == 80
        assert set(index(shared))=={"python","sql"} and index(shared)["sql"]["confidence"] is None
        assert len(index(shared)["python"]["history"])==3
        def read(n):
            private = n%2==0
            i = n//2+1
            start = time.perf_counter()
            result = get(own,i+2) if private else get(company(i),1)
            elapsed = time.perf_counter()-start
            assert result == (personal if private else shared)
            return private,elapsed
        for wave in range(2):
            start=time.perf_counter()
            values=list(pool.map(read,range(480)))
            print("SKILL wave",wave+1,"seconds",round(time.perf_counter()-start,3),
                  "requests",len(values),flush=True)
            for private in [True,False]:
                times=sorted(v for flag,v in values if flag==private)
                print("SKILL", "candidate" if private else "company","median/p95/max ms",
                      [round(times[j]*1000) for j in (119,227,239)],flush=True)

        # Finalize new private evidence and check that the other scope is unchanged.
        with engine.begin() as db:
            db.execute(text("""
              INSERT INTO coding_tests(user_id,application_id,status,total_problems,pass_percentage,solved_count,
                 started_at,created_at,updated_at) VALUES(3,1,'in_progress',1,60,0,now(),now(),now());
              INSERT INTO coding_problems(coding_test_id,problem_index,title,category,difficulty,description,
                 input_format,output_format,constraints,sample_cases,hidden_cases,time_limit_seconds,supported_languages,created_at)
              VALUES(20001,1,'Task','arrays','easy','New private task','x','y','none','[]','[]',5,'["python"]',now());
              INSERT INTO coding_submissions(coding_test_id,problem_id,user_id,language,code,status,passed_cases,total_cases,score,created_at,updated_at)
              VALUES(20001,40001,3,'python','PRIVATE_CANARY','failed',0,4,0,now(),now())
            """))
        assert get(own,3)==personal
        # Readers racing the commit may see the last or next complete report.
        def mixed(n):
            return get(*[(own,3),(own,4),(company(1),1),(company(2),1)][n%4])
        pending = [pool.submit(mixed,n) for n in range(96)]
        with engine.begin() as db:
            db.execute(text("UPDATE coding_tests SET status='completed',completed_at=:at WHERE id=20001"),
                       dict(at=utc_now_naive()))
        changed=get(own,3)
        assert index(changed)["python"]["conflict"] and index(changed)["python"]["confidence"]<=59
        for i,future in enumerate(pending):
            observed = future.result()
            if i%4 == 0:
                assert observed in (personal,changed)
            else:
                assert observed == (personal if i%4 == 1 else shared)
        assert get(own,4)==personal and get(company(1),1)==shared
        with engine.begin() as db:
            db.execute(text("UPDATE assessment_answers SET status='failed',score=0,passed_cases=0 WHERE assignment_id IN (SELECT id FROM assessment_assignments WHERE candidate_id=3 AND assessment_id=1)"))
        employer_changed = get(company(1),1)
        assert index(employer_changed)["python"]["conflict"]
        expected = [changed,personal,employer_changed,shared]
        for i,observed in enumerate(pool.map(mixed,range(192))):
            assert observed == expected[i%4]
        print("SKILL 288 mixed reads during and after evidence updates passed",flush=True)
        assert get(own,3)==changed and get(company(2),1)==shared
        with engine.begin() as db:
            db.execute(text("UPDATE users SET account_preferences=json_build_object('share_profile',false) WHERE id=3"))
            db.execute(text("UPDATE applications SET status='withdrawn' WHERE id=2"))
        def denied(n):
            return client.get(company(1+n%2),headers=tokens[1]).status_code
        assert list(pool.map(denied,range(48))) == [404]*48
        print("SKILL 48 revoked access checks passed",flush=True)
        assert get(own,3)==changed
        print("SKILL consistency, contradictory updates, audience isolation and revocation passed",flush=True)


@contextmanager
def instance(tmp_path, number, *, keepalive=20, setup=""):
    """Serve the real app in an independent interpreter, with private loopback port."""
    import subprocess
    import sys
    import secrets

    stop = tmp_path / secrets.token_hex(12)
    ready = tmp_path / secrets.token_hex(12)
    code = """
import asyncio, os, pathlib, socket, sys, uvicorn
from app.database import engine
assert engine.url.username == 'testonly' and engine.url.database == 'postgres'
assert engine.url.host == '127.0.0.1' and os.environ['RECRUITO_ML_EMAIL'] == 'off'
async def serve():
    if os.environ.get("SIM_ENDURANCE") == "1":
        import logging
        logger = logging.getLogger("recruito.runner.retry")
        logger.addHandler(logging.FileHandler(pathlib.Path(sys.argv[1]).with_suffix(".retries")))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        server = uvicorn.Server(uvicorn.Config('app.main:app', host='127.0.0.1',
            port=sock.getsockname()[1], access_log=False, log_level='error'))
        async def watch():
            while not server.started:
                await asyncio.sleep(.05)
            pathlib.Path(sys.argv[1]).write_text(str(sock.getsockname()[1]))
            while not pathlib.Path(sys.argv[2]).exists():
                await asyncio.sleep(.2)
            server.should_exit = True
        watcher = asyncio.create_task(watch())
        await server.serve(sockets=[sock])
        watcher.cancel()
asyncio.run(serve())
"""
    proc = subprocess.Popen([sys.executable, "-B", "-c", setup+code, str(ready), str(stop)],
        env=dict(os.environ, PYTHONHASHSEED=str(number+101), OMP_NUM_THREADS="1",
                 OPENBLAS_NUM_THREADS="1"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(600):
            assert proc.poll() is None
            if ready.exists() and ready.stat().st_size:
                break
            time.sleep(.1)
        port = int(ready.read_text())
        # Retain enough sockets for the selected concurrency. Otherwise HTTPX
        # closes busy connections after each wave and exhausts local ports.
        limits = httpx.Limits(max_connections=100, max_keepalive_connections=keepalive)
        with httpx.Client(base_url=f"http://127.0.0.1:{port}",trust_env=False,
                          limits=limits,timeout=30) as client:
            yield client
    finally:
        stop.touch()
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(10)


def multi_instance(engine, tmp_path, tokens, seconds):
    from contextlib import ExitStack
    from collections import Counter
    own = "/profile/skill-verification"
    def company(i):
        return f"/jobs/1/applications/{i}/skill-verification"

    def fetch(client, path, uid, status=200):
        r = client.get(path, headers=tokens[uid] if uid else {})
        assert r.status_code == status
        if status == 200:
            assert "no-store" in r.headers["cache-control"]
            assert "PRIVATE_CANARY" not in r.text and "example.invalid" not in r.text
            return r.json()

    def update(low):
        # Commit two private evidence changes together. Reads must see either whole state.
        with engine.begin() as db:
            db.execute(text("""UPDATE coding_submissions SET score=:score, passed_cases=:cases, status=:state
                               WHERE user_id=3"""),
                       dict(score=0 if low else 100, cases=0 if low else 4, state="failed" if low else "passed"))
            db.execute(text("""UPDATE mock_interview_questions SET score=:score WHERE interview_id IN
                               (SELECT id FROM mock_interviews WHERE user_id=3)"""),dict(score=2 if low else 8))

    with ExitStack() as stack, ThreadPoolExecutor(48) as pool:
        clients = [stack.enter_context(instance(tmp_path,i)) for i in range(3)]
        high = fetch(clients[0],own,3)
        shared = fetch(clients[0],company(1),1)
        assert {s["skill"] for s in shared["skills"]} == {"python","sql"}
        assert all(not s["history"] for s in shared["skills"] if s["skill"]=="sql")
        update(True)
        low = fetch(clients[0],own,3)
        assert low != high
        for client in clients:
            assert fetch(client,own,3)==low and fetch(client,own,4)==high
            assert fetch(client,company(1),1)==shared
            for path,uid,status in [(own,None,401),(own,1,403),(company(1),3,403),
                                     (company(1),2,404),("/jobs/2/applications/1/skill-verification",2,404)]:
                fetch(client,path,uid,status)
        update(False)
        errors = Counter()
        samples = []
        stop = threading.Event()
        def load(n):
            node = n%3
            client = clients[node]
            i = 0
            while not stop.is_set():
                i += 1
                private = (n+i)%2 == 0
                applicant = 1 if i%4 < 2 else 2+(i*13+n)%239
                t = time.perf_counter()
                try:
                    if private:
                        data = fetch(client,own,applicant+2)
                        if data!=high and (applicant!=1 or data!=low):
                            errors["mixed_private_snapshot"] += 1
                    elif fetch(client,company(applicant),1)!=shared:
                        errors["recruiter_changed"] += 1
                    samples.append((node,private,time.perf_counter()-t))
                except Exception as exc:
                    errors[type(exc).__name__] += 1
                    time.sleep(.1)

        start = time.perf_counter()
        tasks = [pool.submit(load,i) for i in range(48)]
        writes = 0
        try:
            while time.perf_counter()-start < seconds:
                update(writes%2==0)
                writes += 1
                time.sleep(.15)
        finally:
            stop.set()
            for task in tasks:
                task.result()
        elapsed = time.perf_counter()-start
        print("SKILL cluster seconds",round(elapsed,2),"reads",len(samples),"writes",writes,
              "per node",[sum(i==n for i,_,_ in samples) for n in range(3)],"errors",dict(errors))
        for private in (True,False):
            ms = sorted(round(t*1000) for _,flag,t in samples if flag==private)
            print("SKILL", "personal" if private else "employer", len(ms),"p50/p95/p99/max ms",
                  [ms[int((len(ms)-1)*p)] for p in (.5,.95,.99,1)])
        update(True)
        for c in clients:
            assert fetch(c,own,3)==low and fetch(c,company(1),1)==shared
        with engine.begin() as db:
            db.execute(text("""UPDATE assessment_answers SET status='failed',score=0,passed_cases=0
                WHERE assignment_id IN (SELECT id FROM assessment_assignments
                    WHERE candidate_id=3 AND assessment_id=1)"""))
        changed = fetch(clients[0],company(1),1)
        assert changed != shared
        for c in clients:
            assert fetch(c,company(1),1)==changed and fetch(c,own,3)==low
            assert fetch(c,company(2),1)==shared
        with engine.begin() as db:
            db.execute(text("UPDATE users SET account_preferences=json_build_object('share_profile',false) WHERE id=3"))
            db.execute(text("UPDATE applications SET status='withdrawn' WHERE id=2"))
        def revoked(n):
            fetch(clients[n%3],company(1+n%2),1,404)
        list(pool.map(revoked,range(96)))
        for c in clients:
            assert fetch(c,own,3)==low
        print("SKILL cross-instance access checks and 96 revocations passed")
        assert not errors

