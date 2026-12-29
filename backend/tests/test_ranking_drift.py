# RecruitO ranking drift and alert tests
from datetime import datetime, timedelta

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
import pytest

from app.services.ranking_drift import distance, live, checks
from train_ranking import test_panel as panel_fingerprint


NOW = datetime(2026, 12, 10)
ACTIVE = dict(model="ATS",version="v",status="No ML model configured")


@pytest.fixture
def db():
    with Session(create_engine("sqlite://")) as session:
        session.execute(text("""CREATE TABLE ranking_history(
            id INTEGER PRIMARY KEY, job_id INTEGER, application_id INTEGER,
            created_at DATETIME, score FLOAT, model TEXT, version TEXT)"""))
        yield session


def batch(db,days,score,job=1,version="v",size=30):
    db.execute(text("""INSERT INTO ranking_history
      (job_id,application_id,created_at,score,model,version)
      VALUES (:job,:app,:stamp,:score,'ATS',:version)"""),
      [dict(job=job,app=i,stamp=NOW-timedelta(days=days),score=score,version=version)
       for i in range(size)])


def run(score, gap=0, source="synthetic", panel="a", scenario="identity",ratio=1):
    line=dict(jobs=5,gap=gap,ratio=ratio)
    metrics=dict.fromkeys(["ndcg5","ndcg10","mrr","recall10","precision5"],score)
    return dict(source=source,id=str(score),current_schema=True,tie_aware=True,
                timestamp="Trained",panel=panel,results={"test":{"ATS":metrics}},
                fairness={"ATS":{scenario:dict(changed=0,axes={
                    "age":{"metrics":{"tpr":line,"exposure":line}}})}})


def test_admin_thresholds(db):
    from app.services.ml_preferences import MLPreferences
    policy = MLPreferences(performance_drop=.15, fairness_gap=.2, fairness_ratio=.6, minimum_sample=40)
    reports = [run(.7,.12,ratio=.7), run(.8)]
    assert {a["type"] for a in checks(db,ACTIVE,reports,NOW)["alerts"]} == {"performance","fairness"}
    assert not checks(db,ACTIVE,reports,NOW,policy=policy)["alerts"]
    batch(db,15,80)
    batch(db,1,20)
    assert checks(db,ACTIVE,[],NOW)["drift"]["shifted"] == 1
    assert not checks(db,ACTIVE,[],NOW,policy=policy)["drift"]["eligible"]


def test_email_eligibility():
    from app.services.ml_preferences import MLPreferences
    policy = MLPreferences(email_drift=False, email_recovery=False)
    alert = dict(source="reviewed", type="performance")
    assert policy.allows(alert,"opened")
    assert not policy.allows(alert,"resolved")
    assert not policy.allows(dict(alert,source="synthetic"),"opened")
    assert not policy.allows(dict(alert,type="drift"),"opened")


def test_live_capacity_and_score_ties(db):
    assert distance([0,1,1],[1,0,1])==0
    assert distance([1,1],[2,2])==1
    batch(db,15,80)
    batch(db,2,20,version="other")
    batch(db,2,20,job=2)
    batch(db,1,20,size=29)
    batch(db,3,20,size=29)
    assert live(db,ACTIVE,NOW)["eligible"]==0
    batch(db,0.5,20)
    result=checks(db,ACTIVE,[],NOW)
    assert result["drift"]["shifted"]==1 and result["alerts"][0]["type"]=="drift"
    batch(db,0.25,80)
    assert checks(db,ACTIVE,[],NOW)["alerts"]==[]


def test_matched_drop_and_recovery(db):
    previous=run(.8)
    current=run(.75)
    result=checks(db,ACTIVE,[current,previous],NOW)
    assert len(result["alerts"])==1 and result["alerts"][0]["type"]=="performance"
    assert checks(db,ACTIVE,[run(.8),current,previous],NOW)["alerts"]==[]
    for change in [dict(panel=None),dict(panel="b"),dict(source="reviewed"),
                   dict(timestamp="File modified"),dict(current_schema=False),dict(tie_aware=False)]:
        assert not checks(db,ACTIVE,[dict(current,**change),previous],NOW)["comparisons"]


def test_fairness_and_deliberate_stress(db):
    for case in (run(.8,.1),run(.8,.03,ratio=.7)):
        result=checks(db,ACTIVE,[case,case],NOW)
        assert [a["type"] for a in result["alerts"]]==["fairness"]
    for case in (run(.8,.09,ratio=.8),run(.8,.8,scenario="missing"),run(.8,None)):
        assert not checks(db,ACTIVE,[case],NOW)["alerts"]
    case=run(.8)
    case["fairness"]["ATS"]["identity"]["changed"]=1
    assert checks(db,ACTIVE,[case],NOW)["alerts"][0]["type"]=="invariance"
    assert checks(db,dict(ACTIVE,status="Verification failed"),[],NOW)["alerts"][0]["type"]=="deployment"


def test_panel_ignores_aliases_and_preserves_group_boundaries():
    rows=[dict(job="1",candidate=str(i),split="test",label=i) for i in range(2)]
    assert panel_fingerprint(rows)==panel_fingerprint([dict(r,job="x",candidate="X"+r["candidate"]) for r in reversed(rows)])
    assert panel_fingerprint(rows)!=panel_fingerprint([rows[0],dict(rows[1],job="2")])
    assert panel_fingerprint(rows)!=panel_fingerprint([rows[0],dict(rows[1],label=0)])
