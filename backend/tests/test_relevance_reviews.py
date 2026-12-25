# RecruitO ranking tests
from datetime import datetime, timedelta
import json
import os

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from alembic.migration import MigrationContext
from alembic.operations import Operations


from app import models as m
from app.deps import get_db
from app.auth import create_access_token

from app.routes import relevance_reviews as reviews
from export_reviews import collect

def test_review_lifecycle():
    if os.getenv("REVIEW_QA") == "isolated":
        from app.database import engine
        assert engine.url.username == "testonly" and engine.url.database == "postgres"
    else:
        engine = create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False})
    tables=[x.__table__ for x in (m.User,m.Company,m.Job,m.Application,m.Resume)]
    m.Base.metadata.create_all(engine,tables=tables)
    with engine.begin() as c:
        from importlib.util import module_from_spec,spec_from_file_location
        from pathlib import Path
        spec=spec_from_file_location("migration",Path(__file__).resolve().parents[1]/"alembic/versions/0026_relevance_reviews.py")
        migration=module_from_spec(spec)
        spec.loader.exec_module(migration)
        migration.op=Operations(MigrationContext.configure(c))
        migration.upgrade()
    db=Session(engine)
    api=FastAPI()
    api.include_router(reviews.router)
    api.dependency_overrides[get_db]=lambda:db
    users=[m.User(name=f'Test{i}',email=f'test{i}@example.invalid',role=role,password='disabled',
                  account_preferences={"share_profile":i!=4})
           for i,role in enumerate(["company","company","admin"]+["user"]*6)]
    db.add_all(users)
    db.flush()
    companies=[m.Company(name='Org',user_id=u.id,approved=True) for u in users[:2]]
    db.add_all(companies)
    db.flush()
    job=m.Job(company_id=companies[0].id,title="Developer",description="Python",skills=["Python","Java"])
    db.add(job)
    db.flush()
    for i in range(3,9):
        db.add(m.Application(job_id=job.id,user_id=users[i].id,status="withdrawn" if i==5 else "applied",match_score=50))
        db.add(m.Resume(user_id=users[i].id,original_filename="x",stored_path="x",
               parsed_text="Python secret contact" if i!=8 else "Java",
               uploaded_at=datetime.utcnow()+timedelta(days=1 if i==6 else -1)))
    users[7].deleted_at=datetime.utcnow()
    db.commit()
    def headers(i):
        return {"Authorization":"Bearer "+create_access_token(dict(sub=users[i].email,id=users[i].id))}
    client=TestClient(api)
    url=f"/jobs/{job.id}/reviews"
    def queue():
        return client.get(url,headers=headers(0)).json()["items"]
    items=queue()
    assert len(items)==3
    assert not any(term in json.dumps(items) for term in ["secret contact","Test3","email","score","label"])
    item=next(i for i in items if i["has_document"] and "python" in str(i["matched"]).lower())
    app_id=item["application_id"]
    path=f"{url}/{app_id}"
    def body(i):
        return dict(revision=i["revision"], evidence_hash=i["evidence_hash"],
                    reason="skills",independent=True)
    def write(data):
        return client.post(path,headers=headers(0),json=data)
    initial=body(item)
    assert client.get(url).status_code==401
    for i,status in [(1,404),(2,403),(3,403)]:
        assert client.get(url,headers=headers(i)).status_code==status
        assert client.post(path,headers=headers(i),json=initial).status_code==status
    for data in [dict(initial,independent=False),dict(initial,label=0),dict(initial,reason="unknown")]:
        assert write(data).status_code==422
    absent=next(i for i in items if not i["has_document"])
    assert client.post(url+"/"+str(absent["application_id"]),headers=headers(0),json=body(absent)).status_code==422
    assert write(dict(initial,reason="project")).status_code==422
    assert write(initial).status_code==200
    assert write(initial).status_code==409
    manifest=[dict(approved=True,application_id=app_id,split="train",resume="Python",skills=["Python"],description="Developer")]
    def exported():
        return collect(db,manifest)
    records=exported()
    assert len(records)==1 and records[0]["label"]==1
    assert "secret" not in json.dumps(records) and "application_id" not in records[0]
    for rev,reason,label in [(1,"skill_mismatch",0),(2,"insufficient",None),(3,"skills",1),(4,"retract",None)]:
        assert write(dict(initial,revision=rev,reason=reason)).status_code==200
        assert [x["label"] for x in exported()]==([] if label is None else [label])
    assert write(dict(initial,revision=5)).status_code==200
    job.description="Revised"
    db.commit()
    assert not exported()
    assert write(dict(initial,revision=6)).status_code==409
    changed=next(i for i in queue() if i["application_id"]==app_id)
    assert changed["stale"]
    assert write(body(changed)).status_code==200
    assert db.scalar(text("SELECT count(*) FROM relevance_reviews"))==7
    assert db.get(m.Application,app_id).status=="applied"
    users[3].account_preferences={"share_profile":False}
    db.commit()
    assert not exported() and write(initial).status_code==404
    users[3].account_preferences={}
    db.get(m.Application,app_id).status="withdrawn"
    db.commit()
    assert not exported() and write(initial).status_code==404
    companies[0].approved=False
    db.commit()
    assert client.get(url,headers=headers(0)).status_code==403
    db.close()
