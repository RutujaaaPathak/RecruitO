"""Disposable synthetic fixture only. Never connect this test to RecruitO."""
import os
import pytest


@pytest.mark.skipif(os.getenv("ML_TEMP_PG")!="isolated", reason="fresh temporary PostgreSQL required")
def test_recruitment_data(tmp_path, monkeypatch):
    p = tmp_path
    scale = 1000 if os.getenv("RECRUITO_QA_MILLION") == "1" else 100
    import time,sqlite3
    from datetime import datetime,timedelta
    from sqlalchemy import text
    from app.database import engine,SessionLocal
    assert engine.url.host=="127.0.0.1" and engine.url.username=="testonly" and engine.url.database=="postgres"
    with engine.connect() as conn:
        assert conn.scalar(text("select count(*) from pg_tables where schemaname='public'"))==0
    from app import models as m
    from app.services import recruitment_mart as mart
    from app.routes.relevance_reviews import digest,source,RUBRIC
    with engine.begin() as c:c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    m.Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text("""CREATE TABLE alembic_version(version_num text);
        INSERT INTO alembic_version VALUES('fixture');
        CREATE TABLE relevance_reviews(id serial primary key, application_id integer,reviewer_id integer,revision integer,evidence_hash text,label integer,reason text,rubric text,independent boolean,created_at timestamp default now());"""))
    with SessionLocal.begin() as db:
        db.add_all([m.User(email=f'd{i}@example.invalid',name='Hidden Name',password='disabled',skills=['Python'],role='user' if i else 'company') for i in range(scale+1)])
        db.flush()
        co=m.Company(name="Example",user_id=1,approved=True)
        db.add(co);db.flush()
        db.add_all([m.Job(company_id=co.id,title='Example',skills=['Python','Java'],description='Python') for _ in range(scale)])
        db.flush()
        db.execute(text("insert into applications(job_id,user_id,status,created_at) select j.id,u.id,'applied',now() from jobs j cross join users u where u.id>1 order by j.id,u.id"))
        a=db.get(m.Application,1)
        props=dict(user_id=a.user_id,application_id=1)
        db.add_all([m.Interview(job_id=a.job_id,**props),m.MockInterview(**props,status="completed",overall_score=7),m.VideoInterview(**props,status="completed",overall_score=9,interview_type="hr"),m.CodingTest(**props,total_problems=2,pass_percentage=60,status="completed",score=75),m.McqAssessment(**props,status="completed",percentage=65),m.AptitudeTest(**props,status="completed",percentage=80)])
        assess=m.Assessment(company_id=co.id,title='Test')
        db.add(assess);db.flush()
        sec=m.AssessmentSection(assessment_id=assess.id,section_type='aptitude',section_order=1,title='Skill')
        db.add(sec);db.flush()
        q=m.AssessmentQuestion(section_id=sec.id,question_type='mcq',question_text='question',question_order=1,marks=1)
        ass=m.AssessmentAssignment(candidate_id=a.user_id,assessment_id=assess.id,status="submitted")
        db.add_all([q,ass]);db.flush()
        ass.paper_snapshot=dict(sections=[dict(id=sec.id,title="Skill",section_order=1,section_type="aptitude",
                questions=[dict(id=q.id,question_type="mcq",question_text="Frozen",question_order=1,marks=1)])])
        db.add(m.AssessmentAnswer(assignment_id=ass.id,question_id=q.id,is_correct=True))
        db.add(m.Resume(user_id=a.user_id,original_filename='hidden',stored_path='hidden',parsed_text='Python',uploaded_at=datetime.utcnow()-timedelta(days=1)))
        job=db.get(m.Job,a.job_id)
        evidence=digest(job,source(job,'Python'))
        db.execute(text("""insert into relevance_reviews(application_id,reviewer_id,revision,evidence_hash,label,reason,rubric,independent)
        values(1,1,1,:hash,1,'skills',:rubric,true)"""),dict(hash=evidence,rubric=RUBRIC))
    if scale == 1000:
        return _million(tmp_path, monkeypatch)

    def run():
        t=time.perf_counter()
        result=mart.run(engine,p,synthetic=True)
        print("ETL",result['run'],result['manifest']['application_blocks'],round(time.perf_counter()-t,3),flush=True)
        return result
    file=p/'synthetic/recruitment.sqlite'
    import recruitment_data as cli
    from app.auth import create_access_token
    from fastapi import HTTPException
    import pytest
    from concurrent.futures import ThreadPoolExecutor
    with SessionLocal.begin() as db:
        db.add(m.User(name='Admin',email='admin@example.invalid',role='admin',password='disabled'))
        db.flush()
        admin=db.scalar(text("select id from users where role='admin'"))
    def token(i,mail):
        return create_access_token(dict(id=i,sub=mail))
    assert cli.authorize(engine,token(admin,'admin@example.invalid'))==admin
    for i in (1,2):
        with pytest.raises(HTTPException) as denied:
            cli.authorize(engine,token(i,f'd{i-1}@example.invalid'))
        assert denied.value.status_code==403
    with pytest.raises(PermissionError):mart.run(engine,p)
    with pytest.raises(PermissionError):cli.publish(engine,p,None,None)
    assert not (p/'operational').exists()
    first=run()
    second=run()
    assert first['manifest']['snapshot']==second['manifest']['snapshot']
    assert second["manifest"]["application_blocks"]==dict(read=0,reused=20)
    assert not second['manifest']['changes']
    assert first['report']['performance']['company/aptitude']['mean_pct']==100
    assert first['report']['performance']['video/hr']['mean_pct']==90
    assert first['report']['missing_skill_pairs']['java']==10000
    with SessionLocal.begin() as db:
        db.execute(text("update applications set hiring_stage='Interview' where id=1"))
        db.execute(text("update assessment_sections set section_type='coding'"))
        db.execute(text("update users set skills=null where id=3"))
        db.execute(text("update jobs set vacancies=4 where id=1"))
        db.execute(text("update video_interviews set overall_score=8"))
        db.execute(text("update aptitude_tests set percentage=90"))
        db.execute(text("insert into relevance_reviews(application_id,reviewer_id,revision,evidence_hash,label,reason,rubric,independent) select 1,1,2,evidence_hash,null,'retract',rubric,false from relevance_reviews"))
    third=run()
    assert third["manifest"]["changes"]==dict.fromkeys(mart.DATASETS,1)
    assert third["report"]["observed_stages"]["applied/default"]["transitions"]==1
    assert third["report"]["quality"]["unknown_skill_comparisons"]==100
    with SessionLocal.begin() as db:
        db.execute(text("update applications set status='accepted' where id=1"))
    with pytest.raises(RuntimeError):
        with monkeypatch.context() as mp:
            def crash(_):raise RuntimeError("test interruption")
            mp.setattr(mart,'analytics',crash)
            run()
    from contextlib import closing
    with closing(sqlite3.connect(file)) as local:
        assert local.execute("select status from runs where id=4").fetchone()[0]=='failed'
        assert not local.execute("select count(*) from changes where run=4").fetchone()[0]
        assert mart.fingerprint(local,'current')==third['manifest']['datasets']
    retry=run()
    assert retry["manifest"]["application_blocks"]==dict(read=1,reused=19)
    assert retry['manifest']['changes']=={'applications':1}
    assert retry['report']['accepted_fraction']==.0001
    with ThreadPoolExecutor(2) as pool:
        assert all(not r['manifest']['changes'] for r in pool.map(lambda _:run(),range(2)))
    with monkeypatch.context() as mp:
        def duplicates(*_):
            for i in (1,2):yield "candidates","same",{}
        mp.setattr(mart.sources,'records',duplicates)
        with pytest.raises(sqlite3.IntegrityError):run()
    with SessionLocal.begin() as db:
        db.execute(text("update users set account_preferences=json_build_object('share_profile',false) where id=2"))
    private=run()
    assert private['manifest']['datasets']['applications']['rows']==9900
    assert private['manifest']['datasets']['reviews']['rows']==0
    assert mart.verify(file,1)['verified'] and mart.verify(file,9)['verified']
    assert b'@example.invalid' not in file.read_bytes()
    assert b'Frozen' not in file.read_bytes()
    with closing(sqlite3.connect(file)) as local:
        local.execute("update runs set report='{}' where id=1")
        local.commit()
    with pytest.raises(ValueError):mart.verify(file,1)
    print('privacy, access, retry, duplicates, concurrency, replay passed')
    # Synthetic review inputs exercise selection and split checks in memory only.
    entries=[]
    with SessionLocal.begin() as db:
        for j in range(2,8):
            for k in range(10):
                uid=12+(j-2)*10+k
                appid=(j-1)*100+uid-1
                resume=f'Python developer code {uid}'
                db.add(m.Resume(user_id=uid,original_filename='hidden',stored_path='hidden',parsed_text=resume,uploaded_at=datetime.utcnow()-timedelta(days=1)))
                ev=digest(db.get(m.Job,j),source(db.get(m.Job,j),resume))
                db.execute(text("""insert into relevance_reviews(application_id,reviewer_id,revision,evidence_hash,label,reason,rubric,independent)
                    values(:a,1,1,:h,:label,:reason,:r,true)"""),dict(a=appid,h=ev,label=k%2,reason='skills' if k%2 else 'scope_mismatch',r=RUBRIC))
                entries.append(dict(application_id=appid,approved=True,origin='human-reviewed',split=['train','validation','test'][(j-2)//2],
                    skills=['Python'],resume=resume,description=f'Developer {j}',revision=1,evidence_hash=ev))
    with mart.readonly(engine) as db:
        def data(items):return cli.training_bytes(db,items,b'test-only')
        pairs=data(entries)
        assert len(pairs.splitlines())==60 and pairs==data(entries[::-1])
        for changed in [dict(revision=2),dict(origin="synthetic"),dict(split='test'),dict(label=1),dict(approved=False),dict(resume=entries[-1]["resume"])]:
            with pytest.raises(ValueError):data([dict(entries[0],**changed)]+entries[1:])
        with pytest.raises(ValueError):data(entries+entries[:1])
    with SessionLocal.begin() as db:
        db.execute(text("update jobs set description='Changed' where id=2"))
    with mart.readonly(engine) as db:
        with pytest.raises(ValueError):data(entries)
    print("training format, label lineage, split controls, stale review passed")
    # Exercise the real admin router and ETL against a separate local output root.
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routes.admin import router
    from app.services import recruitment_scheduler as scheduler
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path/"admin"))
    api = FastAPI()
    api.include_router(router)
    client = TestClient(api)
    path = "/admin/data-platform"
    headers = {"Authorization":"Bearer "+token(admin,"admin@example.invalid")}
    assert client.get(path).status_code == 401
    for i in (1,2):
        other = {"Authorization":"Bearer "+token(i,f"d{i-1}@example.invalid")}
        assert client.get(path,headers=other).status_code == 403
        assert client.post(path+"/run",headers=other).status_code == 403
        assert client.put(path+"/schedule",json={"minutes":5},headers=other).status_code == 403
    def read(query=""):
        r = client.get(path+query,headers=headers)
        assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
        assert "@example.invalid" not in r.text and "Hidden Name" not in r.text
        return r.json()
    def queue():
        assert client.post(path+"/run",headers=headers).status_code == 202
        assert client.post(path+"/run",headers=headers).status_code == 409
    assert read()["total"] == 0
    for invalid in (True,1,"5",-5):
        assert client.put(path+"/schedule",json={"minutes":invalid},headers=headers).status_code == 422
    assert client.put(path+"/schedule",json={"minutes":5},headers=headers).status_code == 200
    queue()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _:scheduler.tick(),range(4)))
    assert read()["total"] == 1 and read()["alerts"]
    assert read()["selected"]["manifest"]["datasets"]["applications"]["rows"] == 9900
    assert client.get(path+"?run=999",headers=headers).status_code == 404
    # Unchanged runs reuse verified analytics. Force a real change before fault injection.
    with SessionLocal.begin() as db:
        db.execute(text("UPDATE jobs SET vacancies=3 WHERE id=2"))
    with scheduler.control(scheduler.location()) as (_,state):
        state["due"] = time.time()-1
    with monkeypatch.context() as mp:
        mp.setattr(mart,"analytics",crash)
        with pytest.raises(RuntimeError):
            scheduler.tick()
    failed = read()
    assert failed["items"][0]["status"] == "failed" and failed["selected"]["id"] == 1
    assert failed["worker"]["failed"] == "RuntimeError"
    with scheduler.control(scheduler.location()) as (_,state):
        state["running"] = time.time()-30
    scheduler.tick()
    assert read()["selected"]["id"] == 3 and not read()["worker"]["failed"]
    assert read("?run=1")["selected"]["id"] == 1
    assert client.put(path+"/schedule",json={"minutes":0},headers=headers).status_code == 200
    scheduler.tick()
    assert read()["total"] == 3 and not read()["worker"]["due"]
    assert read("?page=2")["items"] == []
    print("ETL admin access, schedule, contention, failure and restart checks passed")


def _million(tmp_path, monkeypatch):
    """Exercise production paths only against the disposable test fixture."""
    import time
    from concurrent.futures import ThreadPoolExecutor
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from app import models as m
    from app.database import engine, SessionLocal
    from app.auth import create_access_token
    from app.services import recruitment_mart as mart, recruitment_scheduler as scheduler

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert scheduler.location().is_relative_to(tmp_path)
    assert os.environ["RECRUITO_ML_EMAIL"] == "off"
    from app.main import app
    from app.bootstrap import prepare
    prepare(engine, m.Base.metadata)      # Importing the application creates nothing.
    with SessionLocal.begin() as db:
        admin = m.User(name="QA", email="qa@example.invalid", role="admin", password="disabled")
        db.add(admin)
        db.flush()
        token = create_access_token(dict(id=admin.id, sub=admin.email))
        if os.getenv("RECRUITO_QA_HTTP") != "1":
            scheduler.request(admin.id, 5)
    headers = {"Authorization":"Bearer " + token}
    if os.getenv("RECRUITO_QA_HTTP") == "1":
        return _live_million(app, engine, scheduler, mart, headers, monkeypatch)
    path = scheduler.location() / "recruitment.sqlite"

    def due():
        # Accelerate only the test clock deadline, keeping the production interval.
        with scheduler.control(scheduler.location()) as (_, state):
            state["due"] = time.time() - 1

    def cycle(label, expected):
        due()
        start = time.perf_counter()
        reads = []
        with ThreadPoolExecutor(4) as pool:
            tasks = [pool.submit(scheduler.tick) for _ in range(4)]
            while not all(task.done() for task in tasks):
                time.sleep(.5)
                before = time.perf_counter()
                history = scheduler.history(1, None)
                reads.append(time.perf_counter()-before)
                assert history["total"] in (expected-1, expected)
            for task in tasks:
                task.result()
        history = scheduler.history(1, None)
        selected = history["selected"]
        assert history["total"] == selected["id"] == expected
        assert history["worker"]["due"] > time.time()
        assert selected["manifest"]["datasets"]["applications"]["rows"] == 1_000_000
        print("ETL", label, round(time.perf_counter()-start, 2), "s, reads", len(reads),
              "max seconds", round(max(reads), 3), selected["manifest"]["application_blocks"], flush=True)
        return selected

    first = cycle("initial", 1)
    assert first["report"]["missing_skill_pairs"]["java"] == 1_000_000
    assert first["report"]["performance"]["company/aptitude"]["mean_pct"] == 100
    second = cycle("unchanged", 2)
    assert second["manifest"]["snapshot"] == first["manifest"]["snapshot"]
    assert second["report"] == first["report"] and not second["manifest"]["changes"]
    with engine.begin() as db:
        db.execute(text("UPDATE applications SET status='accepted' WHERE id<=1000"))
    third = cycle("delta", 3)
    assert third["manifest"]["changes"] == {"applications":1000}
    assert third["manifest"]["application_blocks"]["read"] == 2
    assert third["report"]["accepted_fraction"] == .001
    assert third["report"]["observed_stages"]["applied/default"]["transitions"] == 1000
    with engine.begin() as db:
        db.execute(text("UPDATE applications SET status='shortlisted' WHERE id BETWEEN 1001 AND 1100"))
        db.execute(text("UPDATE video_interviews SET overall_score=8"))

    def interrupt(db):
        assert db.execute("SELECT count(*) FROM changes WHERE run=4").fetchone()[0] == 101
        raise RuntimeError("injected interruption")

    with monkeypatch.context() as mp:
        mp.setattr(mart, "analytics", interrupt)
        due()
        with pytest.raises(RuntimeError, match="injected interruption"):
            scheduler.tick()
    failed = scheduler.history(1, None)
    assert failed["items"][0]["status"] == "failed" and failed["selected"] == third
    print("ETL rollback retained previous snapshot", flush=True)

    due()
    start = time.perf_counter()
    with TestClient(app) as client:
        def read(_):
            t = time.perf_counter()
            r = client.get("/admin/data-platform", headers=headers)
            assert r.status_code == 200 and r.json()["selected"]["id"] in (3, 5)
            return time.perf_counter()-t

        times = []
        with ThreadPoolExecutor(8) as pool:
            while time.perf_counter()-start < 240:
                times.extend(pool.map(read, range(8)))
                if scheduler.history(1, None)["total"] >= 5:
                    break
                time.sleep(.5)
        result = scheduler.history(1, None)
        assert result["total"] == 5 and not result["worker"]["failed"]
        report = result["selected"]["report"]
        assert report["application_status"]["shortlisted"] == 100
        assert report["performance"]["video/hr"]["mean_pct"] == 80
        assert result["selected"]["manifest"]["changes"] == {"applications":100,"interviews":1}
        assert report["observed_stages"]["applied/default"]["transitions"] == 1100
        assert scheduler.history(1, 1)["selected"]["report"]["accepted_fraction"] == 0
        assert client.put("/admin/data-platform/schedule",headers=headers,json={"minutes":0}).status_code == 200
        print("ETL worker recovered", round(time.perf_counter()-start,2), "s, API reads", len(times),
              "p95 seconds", round(sorted(times)[int(.95*len(times))],3), flush=True)
    assert mart.verify(path, 5)["verified"]
    print("ETL history replay passed", flush=True)

def _live_million(app, engine, scheduler, mart, headers, monkeypatch):
    """Loopback Uvicorn with the real lifespan worker and an isolated fixture."""
    import socket
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor
    import httpx
    import uvicorn
    from sqlalchemy import text

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        config = uvicorn.Config(app, host="127.0.0.1", port=port,
                                access_log=False, log_config=None)
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(400):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30,
                              trust_env=False, follow_redirects=False) as client:
                _exercise_http(client, engine, scheduler, mart, headers, monkeypatch, ThreadPoolExecutor)
        finally:
            server.should_exit = True
            thread.join(45)
            assert not thread.is_alive()


def _exercise_http(client, engine, scheduler, mart, headers, monkeypatch, executor):
    import time
    from sqlalchemy import text

    path = "/admin/data-platform"
    assert client.get(path).status_code == 401
    assert client.put(path+"/schedule", headers=headers, json={"minutes":5}).status_code == 200

    def read(_):
        t = time.perf_counter()
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        h = response.json()
        assert h["origin"] == "synthetic"
        return time.perf_counter()-t, h

    def cycle(label, expected, previous, scheduled=False):
        start = time.perf_counter()
        if scheduled:
            # Change only the disposable deadline. The real worker performs the run.
            with scheduler.control(scheduler.location()) as (_,state):
                assert state["minutes"] == 5
                state["due"] = time.time()-1
        else:
            assert client.post(path+"/run", headers=headers).status_code == 202
            assert client.post(path+"/run", headers=headers).status_code == 409
        times = []
        with executor(max_workers=8) as pool:
            while time.perf_counter()-start < 300:
                done = False
                for elapsed, h in pool.map(read, range(8)):
                    times.append(elapsed)
                    assert h["total"] in (expected-1, expected)
                    if h["total"] < expected:
                        assert (h["selected"] or {}).get("id") == previous
                    elif not h["worker"]["running"]:
                        done = True
                if done:
                    break
                time.sleep(.5)
            else:
                pytest.fail("worker timeout")
        _, h = read(None)
        item = h["items"][0]
        assert h["total"] == item["id"] == expected
        print("ETL HTTP",label,"wall",round(time.perf_counter()-start,2),
              "worker_ms",item["elapsed_ms"],"reads",len(times),
              "p95_ms",round(sorted(times)[int(.95*len(times))]*1000),flush=True)
        if expected == 4:
            assert item["status"] == "failed" and h["worker"]["failed"] == "RuntimeError"
            assert h["alerts"]
        else:
            assert item["status"] == "ok" and not h["worker"]["failed"]
            assert h["selected"]["id"] == expected
            assert h["selected"]["manifest"]["datasets"]["applications"]["rows"] == 1_000_000
        return h["selected"]

    first = cycle("initial",1,None)
    assert first["report"]["missing_skill_pairs"]["java"] == 1_000_000
    assert first["report"]["performance"]["company/aptitude"]["mean_pct"] == 100
    second = cycle("unchanged",2,1,scheduled=True)
    assert second["manifest"]["snapshot"] == first["manifest"]["snapshot"]
    assert second["report"] == first["report"] and not second["manifest"]["changes"]
    with engine.begin() as db:
        db.execute(text("UPDATE applications SET status='accepted' WHERE id<=1000"))
    third = cycle("delta",3,2)
    assert third["manifest"]["changes"] == {"applications":1000}
    assert third["manifest"]["application_blocks"] == {"read":2,"reused":1952}
    assert third["report"]["accepted_fraction"] == .001
    assert third["report"]["observed_stages"]["applied/default"]["transitions"] == 1000
    with engine.begin() as db:
        db.execute(text("UPDATE applications SET status='shortlisted' WHERE id BETWEEN 1001 AND 1100"))
        db.execute(text("UPDATE video_interviews SET overall_score=8"))

    def interrupt(db):
        assert db.execute("SELECT count(*) FROM changes WHERE run=4").fetchone()[0] == 101
        raise RuntimeError("injected interruption")

    with monkeypatch.context() as mp:
        mp.setattr(mart, "analytics", interrupt)
        assert cycle("interruption",4,3) == third
    final = cycle("scheduled-recovery",5,3,scheduled=True)
    assert final["manifest"]["changes"] == {"applications":100,"interviews":1}
    assert final["report"]["application_status"]["shortlisted"] == 100
    assert final["report"]["performance"]["video/hr"]["mean_pct"] == 80
    assert final["report"]["observed_stages"]["applied/default"]["transitions"] == 1100
    assert client.get(path+"?run=1",headers=headers).json()["selected"] == first
    assert client.put(path+"/schedule",headers=headers,json={"minutes":0}).status_code == 200
    assert mart.verify(scheduler.location()/"recruitment.sqlite",5)["verified"]
    print("ETL HTTP rollback, recovery, analytics and replay passed",flush=True)


