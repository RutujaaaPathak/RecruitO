"""Synthetic only. Use qa_recruitment_data.py --adaptive for disposable PostgreSQL."""
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import timedelta

import pytest
from test_skill_load import instance
from sqlalchemy import text

from app import models as m
from app.services import adaptive_irt as irt
from test_assessment_paper_snapshots import _section, _company, _company_user, _mcq, _user


def test_synthetic_calibration():
    rng = random.Random(162)
    errors = []
    for b in (-1.,0.,1.):
        rows = {}
        for i in range(2000):
            theta = rng.gauss(0,1)
            rows[i] = (theta, rng.random()<irt.probability(theta,b))
        estimate = irt.fit_difficulty(rows)
        item = {"id": 1, "category":"SQL", "difficulty":"medium"}
        params = irt.parameters([item], {"1":rows})
        assert params["fitted_count"]==1 and params["b"]["1"]==estimate
        ability,_=irt.stats([item],{1:True},["sql"],params)
        assert ability==irt.estimate([(estimate,True)])
        errors.append(abs(estimate-b))
        assert abs(estimate-b)<.2
    print("IRT synthetic anchored errors", [round(v,4) for v in errors])
    assert irt.fit_difficulty({i:(0,True) for i in range(400)}) is None
    assert irt.fit_difficulty({i:(0,i%2) for i in range(199)}) is None


def test_posterior_and_missing():
    assert irt.estimate([])==irt.estimate([(0,None)])
    mean,sd = irt.estimate([(0,True)]*5)
    assert 0<mean<4 and sd<1
    assert irt.estimate([(0,False)]*5)[0]==pytest.approx(-mean)
    assert irt.estimate([(1,True)]*5)[0]>mean
    assert irt.estimate([(0,True),(0,False)])[0]==pytest.approx(0)


def test_index_compatibility_and_isolation():
    q=dict(id=1,category="SQL",question_type="mcq",question_text="Test",
           options=["a","b"],correct_index=0,difficulty="easy")
    section=dict(questions=[q])
    policy=irt.Policy(length=3)
    legacy={"parameters":irt.parameters([q])}
    groups=irt.bank_groups(section,policy,legacy)
    assert groups==[["sql",-.75,[[1,irt.fingerprint(q)]]]]
    indexed=dict(legacy,bank_key="synthetic-a")
    assert irt.bank_groups(section,policy,indexed)==groups
    alternate=dict(q,category="Logic")
    assert irt.bank_groups(dict(questions=[alternate]),policy,
                           dict(legacy,bank_key="synthetic-b"))[0][0]=="logic"


def test_constraints():
    for cfg in [dict(length=0),dict(length=5,high="easy",low="hard"),
                dict(length=3,topics=list("abcd")),dict(length=4,calibrated=True)]:
        with pytest.raises(ValueError):
            irt.Policy(**cfg)
    section = {"section_type":"technical","settings":{"adaptive_v1":{"length":3}},
               "questions":[dict(question_text=t,category="SQL",question_type="mcq",
                                 options=["a","b"],correct_index=0,difficulty=None)
                            for t in ["ABC","  abc ","def","ghi"]]}
    assert len(irt.pool(section,irt.Policy(length=3)))==3
    assert not irt.pool(section,irt.Policy(length=3,high="medium"))
    with pytest.raises(ValueError):
        irt.initialize([section,section])
    section["settings"]["adaptive_v1"]["length"]=4
    with pytest.raises(ValueError):
        irt.initialize([section])


@pytest.mark.skipif(os.getenv("IRT_TEMP_PG")!="isolated",reason="requires disposable cluster")
def test_adaptive_http(tmp_path):
    from app.database import engine, SessionLocal
    from app.auth import create_access_token
    assert engine.url.host=="127.0.0.1" and engine.url.database=="postgres"
    assert engine.url.username=="testonly" and os.environ["RECRUITO_ML_EMAIL"]=="off"
    with engine.begin() as db:
        assert db.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'"))==0
        db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    m.Base.metadata.create_all(engine)
    headers = {}
    with SessionLocal.begin() as db:
        owner=_company_user(db,1)
        company=_company(db,owner)
        _company(db,_company_user(db,2))
        for uid in range(3,10):
            _user(db,uid)
        for u in db.query(m.User):
            headers[u.id]={"Authorization":"Bearer "+create_access_token(dict(id=u.id,sub=u.email))}
        tests=[]
        for kind in ("technical","aptitude","technical"):
            a=m.Assessment(company_id=company.id,title="Synthetic assessment",status="published",
                           duration_minutes=60, starts_at=m.utc_now_naive()-timedelta(days=1),
                           ends_at=m.utc_now_naive()+timedelta(days=1))
            db.add(a)
            db.flush()
            s=_section(db,a,1,m.AssessmentSectionTypeEnum(kind))
            tests.append((a.id,s.id))
            for i in range(30):
                q=_mcq(db,s,i+1,f"{kind} synthetic problem {i}")
                q.category="SQL" if i<15 else "Python"
                q.difficulty=("easy","medium","hard")[i%3]
    with ExitStack() as stack:
        clients=[stack.enter_context(instance(tmp_path,i)) for i in range(3)]
        exercise(clients, tests, headers, SessionLocal)


def exercise(clients, tests, headers, SessionLocal):
    def request(uid,method,path,payload=None,status=200,node=0):
        r=clients[node].request(method,path,headers=headers.get(uid,{}),json=payload)
        assert r.status_code==status,(method,path,r.status_code)
        return r.json()

    for idx,(aid,sid) in enumerate(tests):
        path=f"/assessments/{aid}"
        cfg=dict(length=6 if idx!=1 else 10,topics=["SQL","Python"] if idx!=1 else ["SQL"],
                 target_sd=.8 if idx==1 else None)
        data={"settings":{"adaptive_v1":cfg}}
        request(2,"PUT",path+f"/sections/{sid}",data,403)
        request(1,"PUT",path+f"/sections/{sid}",data)
        if idx==0:
            bank = path+f"/sections/{sid}/questions"
            added = request(1,"POST",bank,dict(question_type="mcq",
                question_text="What keyword filters grouped rows in SQL?",
                options=["HAVING","ORDER BY","SELECT","JOIN"],correct_index=0,marks=1,
                category="Databases",difficulty="easy"),201)
            assert added["category"]=="Databases" and added["difficulty"]=="easy"
            assert any(q["id"]==added["id"] and q["category"]=="Databases"
                       for q in request(1,"GET",bank))
        request(1,"POST",path+"/assignments",dict(candidate_ids=[3,4,5,6,7,8]),201)
    aid=tests[0][0]
    root=f"/me/assessments/{aid}/"
    request(None,"POST",root+"start",status=401)
    request(1,"POST",root+"start",status=403)
    request(9,"POST",root+"start",status=404)
    def race(method,path,payload=None):
        with ThreadPoolExecutor(6) as pool:
            results=list(pool.map(lambda i:clients[i%3].request(method,path,json=payload,headers=headers[3]),range(6)))
        assert sorted(r.status_code for r in results)==[200]+[409]*5
        return next(r.json() for r in results if r.status_code==200)
    def current(doc):
        assert len(doc["sections"][0]["questions"])==1
        q=doc["sections"][0]["questions"][0]
        assert "correct_index" not in q and "explanation" not in q and q["difficulty"] is None
        return q
    doc=race("POST",root+"start")
    q=current(doc)
    assert doc["adaptive"]["position"]==1
    assert current(request(3,"GET",root+"attempt"))==q
    request(3,"POST",root+"submit",status=409)
    request(3,"GET",root+"feedback",status=409)
    request(3,"POST",root+"answers",dict(question_id=1 if q["id"]!=1 else 2,selected_option=0),400)
    request(3,"POST",root+"answers",dict(question_id=q["id"],selected_option=5),400)
    payload=dict(question_id=q["id"],selected_option=0)
    assert "is_correct" not in race("POST",root+"answers",payload)
    request(3,"POST",root+"answers",dict(payload,selected_option=1),409)
    assert current(request(3,"GET",root+"attempt"))["id"] != q["id"]

    def complete(uid,aid,choice):
        path=f"/me/assessments/{aid}/"
        doc=request(uid,"GET",path+"attempt") if uid==3 and aid==tests[0][0] else request(uid,"POST",path+"start")
        seen=[]
        while doc["status"]!="submitted":
            item=current(doc)
            assert item["question_text"] not in seen and len(seen)<10
            seen.append(item["question_text"])
            request(uid,"POST",path+"answers",dict(question_id=item["id"],selected_option=choice))
            doc=request(uid,"GET",path+"attempt")
        assert not doc["sections"][0]["questions"]
        report=request(uid,"GET",path+"feedback")["adaptive"]
        assert "score" not in str(report) and "is_correct" not in str(report)
        assert request(uid,"POST",path+"submit")["status"]=="submitted"
        return report,seen

    start=time.perf_counter()
    with ThreadPoolExecutor(5) as pool:
        runs=list(pool.map(lambda u:complete(u,aid,int(u==4)),range(3,8)))
    print("IRT concurrent 5 synthetic completions ms",round(1000*(time.perf_counter()-start)))
    assert all([v["answered"] for v in report["skills"]]==[3,3] for report,_ in runs)
    assert runs[0][0]["overall"]["ability"]>0>runs[1][0]["overall"]["ability"]
    assert runs[0][0]["progression"][:2]==["medium","hard"]
    assert runs[1][0]["progression"][:2]==["medium","easy"]
    path=f"/assessments/{aid}/results/"+str(doc["attempt_id"])
    request(2,"GET",path,status=403)
    request(3,"GET",path,status=403)
    result=request(1,"GET",path)
    assert result["total_questions"]==6 and result["percentage"]==100
    r,seen=complete(3,tests[2][0],0)
    assert not set(seen).intersection([q["question_text"]]+runs[0][1])
    r,_=complete(3,tests[1][0],0)
    assert r["stop"]=="experimental precision target" and len(r["progression"])<10
    doc=request(8,"POST",root+"start")
    with SessionLocal.begin() as db:
        row=db.get(m.AssessmentAssignment,doc["attempt_id"])
        row.started_at=m.utc_now_naive()-timedelta(hours=2)
        assert db.query(m.AssessmentAnswer).count()==36+len(r["progression"])
        assert db.query(m.Notification).filter_by(user_id=1).count()==7
        for saved in db.query(m.AssessmentAssignment).filter_by(status="submitted"):
            delivery=irt.state(saved)
            assert len(set(delivery["exposures"]))==len(delivery["ids"])
            assert delivery["parameters"]["fitted_count"]==0
            assert len(saved.paper_snapshot["sections"][0]["questions"])>=30
    assert request(8,"GET",root+"attempt")["status"]=="submitted"
    report=request(8,"GET",root+"feedback")["adaptive"]
    assert report["overall"]["ability"] is None and report["missing"]==1
    overlapping = [tests[0][0],tests[2][0]]
    for test_id in overlapping:
        request(1,"POST",f"/assessments/{test_id}/assignments",dict(candidate_ids=[9]),201)
    with ThreadPoolExecutor(2) as pool:
        # The two assessments have identical prompts under different bank IDs.
        attempts=list(pool.map(lambda a:request(9,"POST",f"/me/assessments/{a}/start",node=overlapping.index(a)),overlapping))
        assert len({current(v)["question_text"] for v in attempts})==2
    print("IRT assignment, concurrency, authorization, expiry, repeat prevention passed")
