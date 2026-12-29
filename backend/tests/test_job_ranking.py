# RecruitO ranking tests
from datetime import datetime, timedelta
import json
import os

import numpy as np
import pytest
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
from app.routes import job_ranking
from app.services import ranking as r


def row(i=1):
    return dict(application_id=i, name="Synthetic", resume="Project built with Python",
                description="Python", skills=["Python","Java"], ats=53)


def test_evidence():
    d = r.evidence(row())
    assert len(d["matched"]) == len(d["missing"]) == len(d["projects"]) == 1
    assert d["values"][-2:] == [None,None]
    assert r.evidence(dict(row(),resume="",skills=[]))["values"] == [None]*5


def test_stable_and_offline():
    def offline():
        raise RuntimeError("private")
    items,model,_,warning = r.rank([row(2),row()],offline)
    assert [i["application_id"] for i in items] == [1,2]
    assert [i["rank"] for i in items] == [1,1]
    assert "private" not in warning and model == "ATS"


def test_missing_imputation_and_load(tmp_path):
    data = dict(kind="logistic", schema=r.SCHEMA, features=r.FEATURES, source="synthetic",
                median=[.5]*5, coef=[1]*5, intercept=-1)
    path = tmp_path/"model.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        r.load_model(path,r.fingerprint(data))
    with pytest.raises(ValueError):
        r.load_model(path,"bad",True)
    model = r.load_model(path,r.fingerprint(data),True)
    scores,terms = r.predict(model,np.full((2,5),np.nan))
    assert scores.tolist() == [1.5,1.5]
    assert np.allclose(scores,terms.sum(axis=1)-1)


def test_splits_and_training(tmp_path,monkeypatch):
    from train_ranking import train,validate,SPLITS
    monkeypatch.setattr(r,"similarities",lambda pairs:[50]*len(pairs))
    rows = [dict(row(),job=s+str(j),candidate=s+str(i),label=i%2,split=s,
                 resume="Python" if i%2 else "JavaScript")
            for s in SPLITS for j in range(4) for i in range(12)]
    report = train(rows,tmp_path,"synthetic")
    assert len(report["versions"])==3 and len(report["results"]["test"])==6
    for key in ("candidate","job"):
        with pytest.raises(ValueError):
            validate(rows[:-1]+[dict(rows[-1],**{key:rows[0][key]})])


def test_api(monkeypatch):
    if os.getenv("RANKING_QA") == "isolated":
        from app.database import engine
        assert engine.url.username == "testonly" and engine.url.database == "postgres"
    else:
        engine = create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False})
    tables=[x.__table__ for x in (m.User,m.Company,m.Job,m.Application,m.Resume)]
    m.Base.metadata.create_all(engine,tables=tables)
    with engine.begin() as c:
        from importlib.util import module_from_spec,spec_from_file_location
        from pathlib import Path
        spec=spec_from_file_location("migration",Path(__file__).resolve().parents[1]/"alembic/versions/0025_ranking_history.py")
        migration=module_from_spec(spec)
        spec.loader.exec_module(migration)
        migration.op=Operations(MigrationContext.configure(c))
        migration.upgrade()
    db=Session(engine)
    api=FastAPI()
    api.include_router(job_ranking.router)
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
    url=f"/jobs/{job.id}/ranking"
    client=TestClient(api)
    monkeypatch.delenv("RECRUITO_RANK_MODEL",raising=False)
    assert client.post(url).status_code==401
    for i,status in [(3,403),(1,404)]:
        assert client.post(url,headers=headers(i)).status_code==status
        assert client.get(url+"/history",headers=headers(i)).status_code==status
    result=client.post(url,headers=headers(0))
    assert result.status_code==200 and "secret contact" not in result.text
    assert {i["name"] for i in result.json()["items"]}=={"Test3","Test8"}
    assert result.json()["manual"][0]["name"]=="Test6"
    assert len(client.get(url+"/history",headers=headers(2)).json())==2
    if os.getenv("RANKING_QA")=="isolated":
        root=Path(os.environ["LOCALAPPDATA"])/"RecruitO/ranking/synthetic"
        report=json.loads(max(root.glob("*.report.json"),key=lambda p:p.stat().st_mtime).read_text())
        original=r.load_model
        for kind,version in report["versions"].items():
            path=root/(version+".json")
            monkeypatch.setenv("RECRUITO_RANK_MODEL",str(path))
            monkeypatch.setenv("RECRUITO_RANK_SHA256",version)
            monkeypatch.setattr(r,"load_model",original)
            assert client.post(url,headers=headers(0)).json()["model"]=="ATS"
            monkeypatch.setattr(r,"load_model",lambda p,v:original(p,v,testing=True))
            run=client.post(url,headers=headers(0)).json()
            assert run["model"]==kind and run["version"]==version
            assert len(run["items"])==2
    assert db.query(m.Application).filter_by(status="applied").count()==5
    db.close()
