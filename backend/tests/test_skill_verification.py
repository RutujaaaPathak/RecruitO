"""Synthetic identities only. The API test uses a dedicated local in-memory DB by default."""
from datetime import datetime, timedelta
import os
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import models as m
from app.auth import create_access_token
from app.deps import get_db
from app.routes.skill_verification import router
from app.services.skill_verification import claims, Observation, summarize

DAY = datetime(2026,6,10)


def event(i, score=100, age=0, quality=1, task=None):
    return Observation("Coding",i,DAY-timedelta(days=age),task or str(i),score,quality,"Result")


def evaluate(*events):
    return summarize("python",["Profile"],events,DAY.date())


def test_claims_without_demonstration():
    names = claims(["C++","Python"], "Built a Python project. JavaScript and SQL.")
    assert "Self-reported project" in names["python"]
    assert {"c++","python","sql","javascript"} <= names.keys() and "java" not in names
    assert claims(None,None) == {}
    assert evaluate()["confidence"] is None
    assert evaluate()["status"] == "Insufficient Evidence"


def test_consistency_contradictions_and_recency():
    strong = [event(1),event(2,90)]
    assert evaluate(*strong)["status"] == "Verified"
    assert evaluate(*strong) == evaluate(*reversed(strong))
    assert evaluate(event(1))["status"] == "Partially Verified"
    assert evaluate(event(1),event(2,age=800))["status"] != "Verified"
    assert evaluate(event(1,age=365))["confidence"] < evaluate(event(1))["confidence"]
    assert evaluate(event(1,0),event(2,20))["status"] == "Unverified"
    assert evaluate(event(1,quality=0))["confidence"] is None
    assert evaluate(event(1,quality=.45),event(2,quality=.45))["status"] != "Verified"
    assert evaluate(event(1),event(2,task="1"))["confidence"] == evaluate(event(2))["confidence"]
    contradiction = evaluate(*strong,event(3,10))
    assert contradiction["conflict"] and contradiction["confidence"] <= 59
    assert contradiction["deviation"] > evaluate(*strong)["deviation"]


def test_scoped_reports():
    if os.getenv("SKILL_TEMP_PG")=="isolated":
        from app.database import engine
        assert engine.url.host=="127.0.0.1" and engine.url.database=="postgres" and engine.url.username=="testonly"
        with engine.connect() as c:
            assert c.scalar(text("select count(*) from pg_tables where schemaname='public'"))==0
    else:
        engine=create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False})
    types = [m.User,m.Company,m.Job,m.Application,m.Resume,m.CodingTest,m.CodingProblem,
             m.CodingSubmission,m.McqAssessment,m.McqQuestion,m.McqAnswer,m.AptitudeTest,
             m.AptitudeQuestion,m.AptitudeAnswer,m.MockInterview,m.VideoInterview,
             m.MockInterviewQuestion,m.Assessment,m.AssessmentAssignment,m.AssessmentAnswer,
             m.AssessmentSection,m.AssessmentQuestion]
    m.Base.metadata.create_all(engine,tables=[t.__table__ for t in types])
    app=FastAPI()
    app.include_router(router)
    def session():
        with Session(engine) as s:
            yield s
    app.dependency_overrides[get_db]=session
    client=TestClient(app)
    now=datetime.utcnow()-timedelta(minutes=1)
    def insert(obj):
        db.add(obj)
        db.flush()
        return obj
    with Session(engine) as db:
        users=[insert(m.User(name="Private",email=f"person{i}@example.invalid",role=role,
            password="disabled",skills=["Python","SQL","Java","C++"] if i==0 else []))
            for i,role in enumerate(["user","user","company","company","admin"])]
        def headers(i):
            return {"Authorization":"Bearer "+create_access_token(dict(id=users[i].id,sub=users[i].email))}
        companies=[insert(m.Company(name="Org",user_id=u.id,approved=True)) for u in users[2:4]]
        jobs=[insert(m.Job(company_id=c.id,title="Developer",skills=["Python","SQL"])) for c in companies]
        apps=[insert(m.Application(user_id=users[0].id,job_id=j.id)) for j in jobs]
        insert(m.Resume(user_id=users[0].id,parsed_text="Built Python project PRIVATE_TOKEN",
                 stored_path="x",original_filename="x",uploaded_at=now))
        uid=users[0].id
        props=dict(user_id=uid,application_id=apps[0].id)
        def coding(title,method,status):
            t=insert(m.CodingTest(**props,total_problems=1,pass_percentage=60,status=status,completed_at=now))
            p=insert(m.CodingProblem(coding_test_id=t.id,problem_index=1,title=title,category="arrays",
                difficulty="easy",description=title,input_format="x",output_format="y",constraints="none",
                sample_cases=[],hidden_cases=[],guide_usage={"first_solve":method}))
            insert(m.CodingSubmission(user_id=uid,coding_test_id=t.id,problem_id=p.id,
                language="python",code="PRIVATE_TOKEN",status="passed",passed_cases=4,total_cases=4,score=100))
            return t
        coding("unique one","independent","completed")
        pending=coding("unique two","independent","in_progress")
        coding("unique three","answer","completed")
        for test,question,answer,field in [(m.McqAssessment,m.McqQuestion,m.McqAnswer,"assessment_id"),
                (m.AptitudeTest,m.AptitudeQuestion,m.AptitudeAnswer,"aptitude_test_id")]:
            extra={"practice_type":"technical"} if test is m.AptitudeTest else {}
            t=insert(test(**props,**extra,status="completed",completed_at=now))
            for i in range(3):
                fk={field:t.id}
                q=insert(question(**fk,question_index=i,category="technical",
                    question_text=f"SQL query {i} {field}",options=["a","b","c","d"],correct_option_index=0))
                insert(answer(**fk,question_id=q.id,is_correct=True,selected_option=0))
        mock=insert(m.MockInterview(**props,status="completed",completed_at=now))
        video=insert(m.VideoInterview(**props,status="completed",ended_at=now,interview_type="technical"))
        hr=insert(m.VideoInterview(**props,status="completed",ended_at=now,interview_type="hr"))
        for i,parent in enumerate([mock,video,hr]):
            link={"interview_id":parent.id} if i==0 else {"video_interview_id":parent.id}
            insert(m.MockInterviewQuestion(**link,question_index=0,category="technical",
                question_text=f"Java concurrency {i}",score=8,evaluated_at=now,
                evaluation_generated_by="llm",answer_text="PRIVATE_TOKEN"))
        for i,company in enumerate(companies):
            assessment=insert(m.Assessment(company_id=company.id,title="Private"))
            sections=[]
            for n,(section,kind,prompt) in enumerate([("technical","mcq","SQL joins"),
                    ("coding","coding","Arrays"),("technical_interview","interview","SQL transactions")],1):
                sections.append(dict(id=n,section_type=section,title="Test",section_order=n,questions=[
                    dict(id=n,question_type=kind,question_order=1,question_text=prompt,marks=1)]))
            a=insert(m.AssessmentAssignment(assessment_id=assessment.id,candidate_id=uid,
                submitted_at=now,status="submitted",paper_snapshot={"sections":sections}))
            insert(m.AssessmentAnswer(assignment_id=a.id,question_id=1,is_correct=True,selected_option=0))
            insert(m.AssessmentAnswer(assignment_id=a.id,question_id=2,status="passed",language="python",
                score=100 if i==0 else 0,total_cases=4,code="PRIVATE_TOKEN"))
            insert(m.AssessmentAnswer(assignment_id=a.id,question_id=3,status="evaluated",score=70,
                results={"transcript":"PRIVATE_TOKEN"}))
        db.commit()
        own="/profile/skill-verification"
        path=f"/jobs/{jobs[0].id}/applications/{apps[0].id}/skill-verification"
        def get(url,i):
            r=client.get(url,headers=headers(i))
            assert r.status_code==200 and "no-store" in r.headers["cache-control"]
            assert "PRIVATE_TOKEN" not in r.text and "@example.invalid" not in r.text
            return {s["skill"]:s for s in r.json()["skills"]}
        assert client.get(own).status_code==401 and client.get(path).status_code==401
        assert client.get(own,headers=headers(2)).status_code==403
        assert client.get(path,headers=headers(0)).status_code==403
        assert client.get(path,headers=headers(3)).status_code==404
        assert client.get(path,headers=headers(4)).status_code==403
        assert get(own,1)=={}
        first=get(own,0)
        assert first["python"]["status"]=="Partially Verified"
        assert len(first["python"]["history"])==2
        assert first["sql"]["status"]=="Verified"
        assert len(first["java"]["history"])==2 and first["java"]["status"]!="Verified"
        assert first["c++"]["confidence"] is None
        shared=get(path,2)
        assert set(shared)=={"python","sql"}
        assert len(shared["python"]["history"])==1 and shared["python"]["weighted_mean"]==100
        assert len(shared["sql"]["history"])==2
        pending.status="completed"
        db.commit()
        assert get(own,0)["python"]["status"]=="Verified"
        assert get(path,2)==shared
        assert client.get(f"/jobs/{jobs[0].id}/applications/{apps[1].id}/skill-verification",
                          headers=headers(2)).status_code==404
        companies[0].approved=False
        db.commit()
        assert client.get(path,headers=headers(2)).status_code==403
        companies[0].approved=True
        users[0].account_preferences={"share_profile":False}
        db.commit()
        assert client.get(path,headers=headers(2)).status_code==404
        users[0].account_preferences={}
        apps[0].status="withdrawn"
        db.commit()
        assert client.get(path,headers=headers(2)).status_code==404
