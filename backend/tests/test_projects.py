"""Synthetic only. Run qa_recruitment_data.py --projects.

One disposable cluster and a fake GitHub. The fixture runs the real migration chain
over rows written before it, and every rule is exercised through the HTTP API.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import io
import json
import os
import re
import uuid

import pytest
from db_setup import before_practice

from github_fixture import API, FILES, FakeGitHub, Repo, TRAIN
from test_adaptive_learning import Clock, goal

pytestmark = pytest.mark.skipif(os.getenv("PROJECTS_TEST")!="isolated",reason="temporary cluster only")


class World:
    def __init__(self, client, headers, ids, clock, hub):
        self.client, self.headers, self.ids, self.clock, self.hub = client, headers, ids, clock, hub

    def req(self, method, path, body=None, i=0, status=200):
        base = "/career/" if path.startswith("goals") else "/projects"
        r = self.client.request(method,base+path,json=body,headers=self.headers[i])
        assert r.status_code==status,(method,path,r.status_code,r.text[:400])
        assert "PRIVATEPERSON" not in r.text and "never-read-this-value" not in r.text and "hidden@example" not in r.text
        return r.json() if "json" in r.headers["content-type"] else r

    def work(self, times=1):
        from app.services import project_jobs
        n = 0
        while project_jobs.tick():
            n += 1
        return n

    def goal(self, i, **kw):
        return self.req("POST","goals",goal(**kw),i)["id"]

    def start(self, i, catalog, **kw):
        return self.req("POST","/start",dict(dict(catalog=catalog),**kw),i)["id"]

    def connect(self, i, login, id):
        self.hub.user(login,id)
        code = self.req("POST","/github/challenge",dict(login=login),i)["code"]
        self.hub.users[login]["bio"] = "Data person "+code
        return self.req("POST","/github/verify",i=i)

    def ask(self, pid, objective, i=0, **kw):
        sid = self.req("POST",f"/{pid}/mentor",dict(objective=objective,**kw),i)["id"]
        self.work()
        return self.req("GET",f"/{pid}/mentor/{sid}",i=i)


def sql(statement, **kw):
    from sqlalchemy import text
    from app.database import engine
    with engine.begin() as c:
        r = c.execute(text(statement),kw)
        return r.all() if r.returns_rows else r.rowcount


def submission(**kw):
    return dict(dict(request=uuid.uuid4().hex,explanation=""),**kw)


@pytest.fixture(scope="module")
def world():
    from alembic import command
    from alembic.config import Config
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from app import models as m
    from app.auth import create_access_token
    from app.database import SessionLocal, engine
    from app.roadmap_catalog_v1 import seed
    from app.routes import adaptive_learning, projects as routes, roadmap
    from app.services import github_client, roadmap as svc
    assert (engine.url.host,engine.url.username,engine.url.database)==("127.0.0.1","testonly","postgres")
    skip = m.career_tables+m.learning_tables+(m.knowledge_attempts,)+tuple(m.adaptive_tables.values())+tuple(m.resource_tables.values())
    new = tuple(m.project_tables.values())+tuple(m.resume_tables.values())+tuple(m.discovery_tables.values())+tuple(t for x in (m.team_tables,m.talent_tables,m.workflow_tables,m.offer_tables) for t in x.values())
    with engine.begin() as c:
        assert c.scalar(text("select count(*) from pg_tables where schemaname='public'"))==0
        c.execute(text("create extension vector"))
        m.Base.metadata.create_all(c,tables=[t for t in m.Base.metadata.sorted_tables if t not in skip+new])
        before_practice(c)
    cfg = Config("alembic.ini")
    command.stamp(cfg,"0030_code_review")
    command.upgrade(cfg,"0035_resource_details")
    with engine.begin() as c:
        seed(c,m.career_tables)
    headers, ids = [], []
    with SessionLocal.begin() as db:
        for i,role in enumerate(["user","user","company","admin"]+["user"]*10):
            u = m.User(name="Test",email=f"maker{i}@example.invalid",password="disabled",role=role,skills=["Python","SQL"] if i==0 else [])
            db.add(u)
            db.flush()
            ids.append(u.id)
            headers.append({"Authorization":"Bearer "+create_access_token(dict(id=u.id,sub=u.email))})
    app = FastAPI()
    for r in (roadmap,adaptive_learning,routes):
        app.include_router(r.router)
    clock, hub, patch = Clock(), FakeGitHub(), pytest.MonkeyPatch()
    patch.setattr(svc,"now",clock)
    patch.setattr(github_client,"transport",hub.transport())
    patch.delenv("GITHUB_TOKEN",raising=False)
    from app.services import mentor, project_index, project_match, projects, viva
    def closed():
        raise RuntimeError("No model in tests")
    for module in (mentor,project_index,project_match,projects,viva):       # Never reach a local or paid model.
        patch.setattr(module,"build_company_provider",closed)
    w = World(TestClient(app),headers,ids,clock,hub)
    w.cfg = cfg
    w.legacy = w.goal(4,role="Machine Learning Engineer")
    w.req("POST",f"goals/{w.legacy}/plans",dict(revision=1),4)
    # Before the update the page explains itself and the queue stays quiet.
    from app.services import project_jobs
    assert "0036_project_mentor" in w.req("GET","",status=503)["detail"]
    assert project_jobs.tick() is False
    project_jobs._down = 0
    names = [t.name for t in m.Base.metadata.sorted_tables if t not in new]
    def counts():
        with engine.connect() as c:
            return {n:c.scalar(text(f'select count(*) from "{n}"')) for n in names}
    w.before = counts()
    command.upgrade(cfg,"head")
    w.after = counts()
    yield w
    patch.undo()


def test_migration(world):
    from alembic import command
    from sqlalchemy.exc import IntegrityError
    from app.project_catalog_v1 import records
    from app.models import project_tables
    assert world.before==world.after and world.before["career_goals"]==1
    assert sql("select count(*) from project_catalog")[0][0]==len(records()[0])==37
    assert not sql("select key from project_catalog where key not in (select project from project_catalog_roles) or key not in (select project from project_catalog_skills)")
    assert len(project_tables)==25
    uid = world.ids[0]
    for bad in (f"insert into project_repositories (user_id,connection,github,name,branch,meta,ai_code) values ({uid},1,1,'a','b','{{}}',true)",
                f"insert into candidate_projects (user_id,title,origin,status,spec) values ({uid},'x','custom','completed','{{}}')",
                f"insert into project_chunks (user_id,source,ref,content,digest) values ({uid},'code','x','x','x')",
                "insert into code_evidence (analysis,capability,level,path,start,\"end\",commit,attribution,note) values (1,'api',9,'x',1,1,'c','sole','n')"):
        with pytest.raises(IntegrityError):
            sql(bad)
    with pytest.raises(RuntimeError):
        command.downgrade(world.cfg,"0035_resource_details")
    print("PROJECTS migration, seed, constraints and row preservation passed")


def test_access(world):
    assert world.client.get("/projects").status_code==401
    for i in (2,3):
        for path in ("","/library","/github","/skills"):
            world.req("GET",path,i=i,status=403)
    assert world.req("GET","")==[]
    r = world.client.get("/projects",headers=world.headers[0])
    assert r.headers["cache-control"]=="private, no-store"


def test_recommendations(world):
    beginner = world.goal(0,role="Data Analyst",technologies=["SQL","Pandas"])
    senior = world.goal(1,role="Machine Learning Engineer",level="Experienced")
    a = world.req("POST","/recommendations",dict(goal=beginner))
    b = world.req("POST","/recommendations",dict(goal=senior),1)
    keys = lambda r: [x["key"] for x in r["items"]]
    assert len(a["items"])==len(b["items"])==3 and not set(keys(a))&set(keys(b))
    for r in (a,b):
        assert abs(sum(w["weight"] for w in r["weights"])-1)<1e-9
        for item in r["items"]:
            total = sum(w["weight"]*item["parts"][w["key"]] for w in r["weights"])
            assert item["score"]==pytest.approx(total,abs=1e-3) and 0<=item["score"]<=1
            assert item["lines"] and item["requires"] and item["data"]["technical"]
    assert a["items"][0]["level"]=="Beginner" or not a["items"][0]["stretch"]
    assert keys(world.req("POST","/recommendations",dict(goal=beginner)))==keys(a)       # Repeating does not reshuffle.
    fresh = world.req("POST","/recommendations",dict(goal=beginner,fresh=True))
    assert not set(keys(fresh))&set(keys(a)) and fresh["batch"]==2
    world.req("POST","/recommendations",dict(goal=beginner),1,404)
    world.req("GET",f"/recommendations/{beginner}",i=1,status=404)
    # A tighter schedule lowers only the time factor.
    from app.services.project_match import score
    item = dict(key="k",level="Beginner",hours=30,roles=["R"],requires=["Python"],develops=["SQL"],data=dict(stack=["Python"],alternatives=[]))
    me = dict(role="R",level="Beginner",technologies=[],weights={"SQL":5},similarity={},hours=60,known={"Python":(.8,""),"SQL":(.2,"")})
    full, tight, ready = score(item,me), score(item,dict(me,hours=15)), score(item,dict(me,known={"SQL":(.2,"")}))
    assert full["parts"]["time"]==1 and tight["parts"]["time"]==.5 and full["score"]>tight["score"]
    assert ready["unmet"]==["Python"] and ready["stretch"] and not full["stretch"]
    print("PROJECTS recommendations",keys(a),keys(b))


def test_workspace(world):
    g = world.goal(0,role="Machine Learning Engineer")
    r = world.req("POST","/recommendations",dict(goal=g))
    pick = r["items"][0]["key"]
    saved = world.start(0,pick,goal=g,start=False)
    with ThreadPoolExecutor(6) as pool:
        ids = set(pool.map(lambda _:world.start(0,pick,goal=g),range(6)))
    assert ids=={saved}
    d = world.req("GET",f"/{saved}")
    assert d["status"]=="active" and d["milestones"][0]["key"] and not d["milestones"][0]["locked"] and d["milestones"][1]["locked"]
    assert sum(m["minutes"] for m in d["milestones"])==pytest.approx(d["spec"]["hours"]*60,rel=.05)
    second, first = d["milestones"][1], d["milestones"][0]
    world.req("PUT",f"/{saved}/milestones/{second['id']}",dict(status="completed"),status=409)
    world.req("PUT",f"/{saved}/milestones/{first['id']}",dict(status="completed"))
    d = world.req("GET",f"/{saved}")
    # A click unlocks the next step but never counts as demonstrated.
    assert d["progress"]["marked"]==1 and d["progress"]["shown"]==0 and d["progress"]["demonstrated"]==0 and not d["milestones"][1]["locked"]
    custom = dict(title="Clinic queue forecast",problem="Clinics cannot predict how many patients arrive each hour.",family="ml",level="Intermediate",hours=40,skills=["Python"],stack=["Python"])
    cid = world.req("POST","/custom",custom)["id"]
    assert cid!=saved and len(world.req("GET",""))==2
    for bad in (dict(custom,family="magic"),dict(custom,hours=0),dict(custom,skills=["Nope"]),dict(custom,extra=1)):
        world.req("POST","/custom",bad,status=422)
    for path in (f"/{saved}",f"/{saved}/mentor",f"/{saved}/vivas",f"/{saved}/portfolio",f"/{saved}/evaluation"):
        world.req("GET",path,i=1,status=404)
    world.req("PUT",f"/{saved}/status",dict(status="archived"))
    world.req("PUT",f"/{saved}/milestones/{first['id']}",dict(status="pending"),status=409)
    again = world.start(0,pick,goal=g)
    assert again!=saved
    world.req("PUT",f"/{saved}/status",dict(status="active"),status=409)
    assert world.req("GET",f"/{again}")["progress"]["reported"]==0
    print("PROJECTS workspace, dependencies, archive and concurrency passed")


ML = ["We predict whether a customer will leave next month so that the retention team can call them first.",
      "I chose recall as the metric because missing a leaving customer costs more than one extra call."]


def test_milestones(world):
    pid = world.req("POST","/custom",dict(title="Churn study",problem="A telecom loses customers without warning.",family="ml",level="Intermediate",hours=40),5)["id"]
    d = world.req("GET",f"/{pid}",i=5)
    # The candidate sees each requirement, never the words the review looks for.
    wanted = [q for m in d["milestones"] for q in m["detail"]["requirements"]]
    assert wanted and all(set(q)=={"id","text","code"} for q in wanted) and '"terms"' not in json.dumps(d)
    first = d["milestones"][0]
    path = f"/{pid}/milestones/{first['id']}/submissions"
    empty = world.req("POST",path,submission(explanation="done"),5)
    assert empty["status"]=="insufficient"
    stuffed = world.req("POST",path,submission(explanation="predict target outcome user team metric accuracy precision because cost since matters worse forecast classify customer manager"),5)
    assert stuffed["status"]!="demonstrated"
    undone = world.req("POST",path,submission(explanation="I have not chosen a metric yet because the team did not decide. I will predict churn for the customer team later."),5)
    assert undone["status"]!="demonstrated"
    body = submission(explanation=" ".join(ML))
    good = world.req("POST",path,body,5)
    assert good["status"]=="demonstrated" and all(r["quote"] for r in good["requirements"])
    assert world.req("POST",path,body,5)["id"]==good["id"]      # Same request, same review.
    assert len(world.req("GET",path,i=5))==4
    world.req("GET",path,i=0,status=404)
    d = world.req("GET",f"/{pid}",i=5)
    assert d["milestones"][0]["demonstrated"] and not d["milestones"][0]["reported"] and d["progress"]["shown"]==1
    second = d["milestones"][1]
    claim = world.req("POST",f"/{pid}/milestones/{second['id']}/submissions",submission(
        explanation="The dataset comes from a public source and its licence allows reuse with attribution. It has missing values and covers only one region. I load the raw csv file with code in one function."),5)
    assert claim["status"]=="partial" and any(r["state"]!="demonstrated" and "no code" in r["reason"].lower() for r in claim["requirements"])
    snippet = "import pandas as pd\n\n\ndef load(path):\n    return pd.read_csv(path)\n"
    shown = world.req("POST",f"/{pid}/milestones/{second['id']}/submissions",submission(
        explanation="The dataset comes from a public source and its licence allows reuse with attribution. It has missing values and covers only one region.",snippet=snippet),5)
    assert shown["status"]=="demonstrated",shown
    third = world.req("GET",f"/{pid}",i=5)["milestones"][2]
    leaked = "from sklearn.preprocessing import StandardScaler\nfrom sklearn.model_selection import train_test_split\ndef f(X,y):\n    X = StandardScaler().fit_transform(X)\n    return train_test_split(X,y)\n"
    r = world.req("POST",f"/{pid}/milestones/{third['id']}/submissions",submission(explanation="I scale the features and then split the rows into train and test sets.",snippet=leaked),5)
    assert r["status"]=="needs_improvement" and r["mistakes"][0]["kind"]=="possible_leakage" and r["next"]
    with ThreadPoolExecutor(5) as pool:
        same = submission(explanation="Parallel submission with enough words to be stored once by the server for this milestone.")
        assert len({x["id"] for x in pool.map(lambda _:world.req("POST",path,same,5),range(5))})==1
    print("PROJECTS milestone rubric, idempotency and self-report separation passed")


def test_github_connection(world):
    hub = world.hub
    assert world.req("GET","/github",i=6)=={"connected":False,"login":None,"verified":None,"token":False,"pending":None}
    for bad in ("https://github.com/x","a b","x@y.z","-bad","../users"):
        world.req("POST","/github/challenge",dict(login=bad),6,422)
    world.req("POST","/github/verify",i=6,status=409)
    hub.user("synthetic-dev",9001)
    first = world.req("POST","/github/challenge",dict(login="synthetic-dev"),6)
    stored = sql("select digest from github_challenges where user_id=:u",u=world.ids[6])[0][0]
    assert first["code"] not in stored and len(stored)==64
    assert "not in that profile" in world.req("POST","/github/verify",i=6,status=409)["detail"]
    code = world.req("POST","/github/challenge",dict(login="synthetic-dev"),6)["code"]
    hub.users["synthetic-dev"]["bio"] = first["code"]           # An older code no longer works.
    world.req("POST","/github/verify",i=6,status=409)
    hub.users["synthetic-dev"]["bio"] = f"hello {code}!"
    world.clock.advance(minutes=16)
    assert "expired" in world.req("POST","/github/verify",i=6,status=409)["detail"]
    code = world.req("POST","/github/challenge",dict(login="synthetic-dev"),6)["code"]
    hub.users["synthetic-dev"]["bio"] = f"hello {code}!"
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(lambda _:world.client.post("/projects/github/verify",headers=world.headers[6]).status_code,range(4)))
    assert codes.count(200)==1 and world.req("GET","/github",i=6)["login"]=="synthetic-dev"
    # Someone else cannot use the code, the profile, or the repositories.
    world.req("GET","/github/available",i=7,status=409)
    code = world.req("POST","/github/challenge",dict(login="synthetic-dev"),7)["code"]
    world.req("POST","/github/verify",i=7,status=409)
    hub.users["synthetic-dev"]["bio"] = code
    assert "another RecruitO account" in world.req("POST","/github/verify",i=7,status=409)["detail"]
    hub.limited = True
    world.req("GET","/github/available",i=6,status=429)
    hub.limited = False
    world.req("POST","/github/challenge",dict(login="missing-user"),7)
    world.req("POST","/github/verify",i=7,status=404)
    print("PROJECTS bio verification passed")


@pytest.fixture(scope="module")
def coder(world):
    """Candidate 8 with one own repository, one shared repository and one fork, linked and analyzed."""
    hub = world.hub
    world.connect(8,"code-owner",9100)
    own = hub.add(Repo(501,"code-owner/churn",FILES,[("code-owner",["churn/train.py","README.md"]),("code-owner",["churn/api.py","tests/test_api.py"])]))
    team = hub.add(Repo(502,"code-owner/team-work",{"app/api.py":API,"app/model.py":TRAIN},[("mate",["app/api.py"]),("mate",["app/model.py"]),("code-owner",["app/model.py"])]))
    fork = hub.add(Repo(503,"code-owner/forked",{"lib/service.py":API},[("upstream",["lib/service.py"])],fork=True))
    hub.add(Repo(504,"code-owner/secret",{},[("code-owner",[])],private=True))
    g = world.goal(8,role="Machine Learning Engineer")
    world.req("POST",f"goals/{g}/plans",dict(revision=1),8)
    pid = world.req("POST","/custom",dict(title="Churn predictor",problem="A telecom loses customers without warning.",family="ml",level="Intermediate",hours=40,
        goal=g,stack=["Python","Pandas","Scikit-learn","Docker","Spark"]),8)["id"]
    return dict(pid=pid,goal=g,own=own,team=team,fork=fork)


def analyzed(world, rid, i=8):
    world.req("POST",f"/github/repositories/{rid}/analyze",i=i)
    world.work()
    return world.req("GET",f"/github/repositories/{rid}/analysis",i=i)


def test_analysis(world, coder):
    hub, pid = world.hub, coder["pid"]
    items = world.req("GET","/github/available",i=8)["items"]
    assert {r["github"] for r in items}=={501,502,503}          # The private one is never listed.
    world.req("POST","/github/repositories",dict(github=999),8,404)
    world.req("POST","/github/repositories",dict(github=501),6,404)
    rid = world.req("POST","/github/repositories",dict(github=501,project=pid,store_code=True),8)["id"]
    world.req("POST","/github/repositories",dict(github=501),8,409)
    coder["rid"] = rid
    with ThreadPoolExecutor(5) as pool:
        assert len({x["id"] for x in pool.map(lambda _:world.req("POST",f"/github/repositories/{rid}/analyze",i=8),range(5))})==1
    hub.fail = 1                # One temporary failure is retried later.
    world.work()
    assert world.req("GET","/github/repositories",i=8)[0]["analysis"]["job"]["stage"]=="Waiting to retry"
    world.clock.advance(minutes=2)
    assert world.work()==1
    a = world.req("GET",f"/github/repositories/{rid}/analysis",i=8)
    found = {e["capability"]:e for e in reversed(a["evidence"])}
    level = {k:v["level"] for k,v in found.items()}
    assert a["status"]=="ready" and a["commit"]==coder["own"].head
    assert level["api"]==6 and level["training"]==5 and level["evaluation"]==5 and level["data_cleaning"]==5 and level["docker"]==5
    assert level["kubernetes"]==1 and level["spark"]==2 and "llm" not in level         # Mentioned and declared stay weak.
    e = found["training"]
    line = TRAIN.splitlines()[e["start"]-1]
    assert e["path"]=="churn/train.py" and "fit" in line and e["attribution"]=="candidate" and e["commit"]==coder["own"].commits[0]["sha"]
    s = a["summary"]
    assert s["skipped"]["may hold credentials"]==1 and "redis" in s["unused"] and s["contribution"]["commits"]==2 and s["contribution"]["share"]==100
    assert {m for m,_ in hub.calls}=={"GET"}
    text = str(sql("select content from project_chunks where user_id=:u",u=world.ids[8]))
    assert "train_test_split" in text and "module.exports" not in text and "import os" not in text
    # An unchanged repository is not downloaded again, and one changed file is read alone.
    before = hub.count("codeload")
    same = analyzed(world,rid)
    assert hub.count("codeload")==before and same["summary"]["read"]==0 and same["summary"]["reused"]>=5 and same["id"]!=a["id"]
    ids = {r[0]:r[1] for r in sql("select path||start,id from project_chunks where repository=:r and source='code'",r=rid)}
    coder["own"].commit("code-owner",["churn/api.py"],files={"churn/api.py":API+"\n\ndef health():\n    return check_database()\n"})
    third = analyzed(world,rid)
    after = {r[0]:r[1] for r in sql("select path||start,id from project_chunks where repository=:r and source='code'",r=rid)}
    assert third["summary"]["read"]==1 and hub.count("codeload")==before and all(after[k]==v for k,v in ids.items() if k.startswith("churn/train"))
    assert len(world.req("GET",f"/github/repositories/{rid}/runs",i=8))==3
    for path in ("analysis","runs"):
        world.req("GET",f"/github/repositories/{rid}/{path}",i=6,status=404)
    print("PROJECTS analysis",dict(sorted(level.items())),"calls",s["calls"])


def test_attribution(world, coder):
    pid = coder["pid"]
    team = world.req("POST","/github/repositories",dict(github=502,project=pid),8)["id"]
    fork = world.req("POST","/github/repositories",dict(github=503),8)["id"]
    t, f = analyzed(world,team), analyzed(world,fork)
    who = {(e["path"],e["attribution"]) for e in t["evidence"]}
    assert ("app/api.py","unknown") in who and ("app/model.py","candidate") in who and ("app/api.py","candidate") not in who
    assert {e["attribution"] for e in f["evidence"]}=={"unknown"} and f["summary"]["fork"]
    assert any("fork" in n for n in f["summary"]["contribution"]["notes"]) and any("Other contributors" in n for n in t["summary"]["contribution"]["notes"])
    # Without permission to store code, only structured evidence is kept.
    assert not sql("select 1 from project_chunks where repository=:r and source='code'",r=team) and sql("select 1 from project_chunks where repository=:r",r=team)
    coder.update(team=team,forked=fork)
    skills = {s["skill"]:s for s in world.req("GET","/skills",i=8)["skills"]}
    ml, api = skills["Machine learning"], skills["REST API"]
    assert ml["classification"] in ("Partially demonstrated","Demonstrated") and api["classification"]=="Demonstrated"
    assert skills["Docker"]["classification"]=="Partially demonstrated"
    # Copies of one file in several repositories count once.
    digests = [e for e in api["evidence"]]
    assert len({(e["path"],e["repository"]) for e in digests})==len(digests)
    assert "Verified" not in {s["classification"] for s in skills.values()} and "Kubernetes" not in skills and "Spark" not in skills
    print("PROJECTS attribution and skills",{k:v["classification"] for k,v in skills.items()})


def test_skill_rules(world):
    from app.services.practical_evidence import classify
    row = lambda c,source="repository",n=1,project=1: dict(classification=c,source=source,repository=n if source=="repository" else None,submission=n if source=="submission" else None,
        viva=n if source=="viva" else None,project=project,limitation="Authorship is not established.",explanation="x")
    P, D, X, Q = "Partially demonstrated","Demonstrated","Detected","Requires further verification"
    say = lambda *a: classify(*a)[0]
    assert say(True,None,[])=="Self-reported" and say(False,None,[])=="Insufficient evidence"
    assert say(True,None,[row(X)])=="Detected" and say(True,None,[row(P)])==P and say(True,None,[row(D)])==D
    assert say(True,None,[row(P,n=1),row(P,n=2)])==D
    assert say(True,None,[row(P,"submission",1),row(P,"submission",2)])==P          # Resubmitting is one unit.
    assert say(True,None,[row(Q)])==Q
    assert say(True,"Verified",[])=="Assessment-supported"
    assert say(True,"Unverified",[row(D)])==Q                      # A repository cannot outrank a failed assessment.
    assert say(True,None,[row(D),row(Q,"viva",3)])==Q
    assert say(True,None,[row(P,"viva",2),row(Q,"viva",1)])==P         # The latest viva of a project counts.


def test_milestone_from_repository(world, coder):
    pid = coder["pid"]
    d = world.req("GET",f"/{pid}",i=8)
    send = lambda n,**kw: world.req("POST",f"/{pid}/milestones/{d['milestones'][n]['id']}/submissions",submission(**kw),8)
    assert send(0,explanation=" ".join(ML))["status"]=="demonstrated"
    r = send(1,explanation="The dataset comes from a public source and its licence allows reuse. It has missing values and covers one region.")
    assert r["status"]=="demonstrated" and next(x for x in r["requirements"] if x["evidence"])["evidence"]["path"]
    r = send(2,explanation="Duplicate customers are removed and rows without a label are dropped. The test split stays unseen.",files=[dict(repository=coder["rid"],path="churn/train.py")])
    assert r["status"]=="demonstrated" and {x["evidence"]["path"] for x in r["requirements"] if x["evidence"]}=={"churn/train.py"}
    r = world.req("POST",f"/{pid}/milestones/{d['milestones'][3]['id']}/submissions",submission(explanation="See file",files=[dict(repository=10**6,path="x")]),8,422)
    # Other people's code is not credited until it is explained.
    world.req("PATCH",f"/github/repositories/{coder['rid']}",dict(project=None),8)
    from app.services.projects import repository_evidence
    from app.database import SessionLocal
    from app.services.project_review import review
    from app.project_stages import STAGES
    with SessionLocal() as db:
        rows,issues,_ = repository_evidence(db,world.ids[8],pid)
    stage = STAGES["ml"]["stages"][8]
    out = review(stage,dict(explanation="The endpoint validates its input."),rows,issues)
    assert out["requirements"][0]["state"]=="partial" and "not established" in out["requirements"][0]["reason"]
    world.req("PATCH",f"/github/repositories/{coder['rid']}",dict(project=pid),8)
    print("PROJECTS milestones from repository evidence passed")


def test_search(world, coder):
    from app.database import SessionLocal
    from app.services import project_index
    pid = coder["pid"]
    with SessionLocal() as db:
        find = lambda q,uid=world.ids[8],**kw: project_index.search(db,uid,pid,q,**kw)
        assert find("How does train_model work?")[0]["symbol"]=="train_model"
        assert any(r["path"]=="churn/api.py" for r in find("Where is the input of the prediction endpoint validated?"))
        assert find("train_model",uid=world.ids[0])==[]                 # Another candidate sees nothing.
        assert find("zzqx unknownword",mode="keyword")==[]
    a = world.ask(pid,"ask",8,question="Which functions train the machine learning model?")
    assert a["status"]=="done" and a["result"]["citations"] and all(c["commit"] for c in a["result"]["citations"] if c["source"]=="code")
    log = world.req("GET",f"/{pid}/mentor",i=8)
    assert [m["role"] for m in log["messages"]]==["candidate","mentor"] and log["messages"][1]["basis"]=="Retrieved evidence"
    world.req("GET",f"/{pid}/mentor/{a['id']}",i=0,status=404)
    print("PROJECTS retrieval passed",[c["title"] for c in a["result"]["citations"]])


def test_agent(world, coder, monkeypatch):
    from app.services import mentor
    from app.services.github_client import GitHubError
    pid = coder["pid"]
    a = world.ask(pid,"next",8)
    tools = [s["tool"] for s in a["steps"]]
    assert tools[:2]==["Retrieve project requirements","Suggest next milestone"] and a["status"] in ("done","waiting") and a["result"]["lines"]
    assert all(s["chosen"]=="policy" for s in a["steps"]) and a["calls"]==0
    # The path depends on what the tools found.
    other = world.req("POST","/custom",dict(title="Empty project",problem="A project without any submitted work.",family="backend",level="Beginner",hours=20,skills=["REST API"]),9)["id"]
    b = world.ask(other,"debug",9,question="The endpoint returns the wrong total")
    c = world.ask(other,"report",9)
    assert [s["tool"] for s in b["steps"]]!=[s["tool"] for s in c["steps"]] and any("smallest input" in l for l in b["result"]["lines"])
    review = world.ask(other,"review",9,milestone=world.req("GET",f"/{other}",i=9)["milestones"][0]["id"])
    assert review["status"]=="waiting" and any("no submission" in l for l in review["result"]["lines"])
    # Nothing changes before approval, and approval applies once.
    prop = next(p for p in world.req("GET",f"/{other}/mentor",i=9)["proposals"] if p["status"]=="proposed")
    tasks = lambda: [t for m in world.req("GET",f"/{other}",i=9)["milestones"] for t in m["detail"]["tasks"]]
    assert tasks()==[]
    world.req("POST",f"/{other}/proposals/{prop['id']}",dict(accept=True),8,404)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _:world.req("POST",f"/{other}/proposals/{prop['id']}",dict(accept=True),9),range(4)))
    assert len(tasks())==1
    world.req("POST",f"/{other}/proposals/{prop['id']}",dict(accept=False),9,409)
    assert world.req("GET",f"/{other}/mentor/{review['id']}",i=9)["status"]=="done"
    mid = world.req("GET",f"/{other}",i=9)["milestones"][0]["id"]
    world.req("PUT",f"/{other}/milestones/{mid}/tasks/0",dict(done=True),9)
    assert tasks()[0]["done"]
    # A temporary tool failure is retried, a permanent one is skipped and disclosed.
    calls = []
    real, schema = mentor.TOOLS["suggest_next_milestone"]
    def flaky(c, a):
        calls.append(1)
        if len(calls)<3:
            raise GitHubError("busy",temporary=True)
        return real(c,a)
    monkeypatch.setitem(mentor.TOOLS,"suggest_next_milestone",(flaky,schema))
    a = world.ask(other,"next",9)
    assert next(s for s in a["steps"] if s["tool"]=="Suggest next milestone")["attempts"]==3
    def broken(c, a):
        raise ValueError("PRIVATEPERSON detail")
    monkeypatch.setitem(mentor.TOOLS,"suggest_next_milestone",(broken,schema))
    a = world.ask(other,"next",9)
    assert any(s["status"]=="failed" for s in a["steps"]) and a["result"]["lines"][-1].startswith("Some information") and a["status"] in ("done","waiting")
    monkeypatch.setitem(mentor.TOOLS,"suggest_next_milestone",(real,schema))
    # The step limit holds.
    monkeypatch.setattr(mentor,"STEPS",2)
    a = world.ask(other,"next",9)
    assert a["status"]=="stopped" and len(a["steps"])==2 and "limit" in a["reason"]
    monkeypatch.setattr(mentor,"STEPS",10)
    # A crash after step two resumes at step three.
    sid = world.req("POST",f"/{other}/mentor",dict(objective="next"),9)["id"]
    world.req("POST",f"/{other}/mentor",dict(objective="next"),9,409)
    step, count = mentor.step, []
    def crash(*a):
        if len(count)==2:
            count.append(1)
            raise RuntimeError("server stopped")
        count.append(1)
        return step(*a)
    monkeypatch.setattr(mentor,"step",crash)
    world.work()
    assert world.req("GET",f"/{other}/mentor/{sid}",i=9)["status"]=="running"
    world.clock.advance(minutes=2)
    world.work()
    a = world.req("GET",f"/{other}/mentor/{sid}",i=9)
    assert a["status"] in ("done","waiting") and [s["seq"] for s in a["steps"]]==list(range(1,len(a["steps"])+1)) and len({s["tool"] for s in a["steps"]})==len(a["steps"])
    monkeypatch.setattr(mentor,"step",step)
    # A server that dies holding the lease does not lose the session.
    sid = world.req("POST",f"/{other}/mentor",dict(objective="gaps"),9)["id"]
    sql("update project_jobs set status='running',attempts=1,lease=now()-interval '1 minute' where kind='agent' and target=:s",s=sid)
    world.work()
    assert world.req("GET",f"/{other}/mentor/{sid}",i=9)["status"] in ("done","waiting")
    sid = world.req("POST",f"/{other}/mentor",dict(objective="next"),9)["id"]
    assert world.req("POST",f"/{other}/mentor/{sid}/stop",i=9)["status"]=="stopped"
    assert world.work()==0
    print("PROJECTS agent branching, approval, retry, limits, checkpoints and recovery passed")


def test_agent_model(world, coder, monkeypatch):
    """The model may choose among valid tools only. Everything it says is checked."""
    from app.services import mentor, project_index
    sent, replies = [], {}
    class Provider:
        def generate_json(self, messages, **kw):
            sent.append(str(messages))
            return replies["tool"] if "Choose the most useful" in messages[0]["content"] else replies["text"]
        def close(self):
            pass
    monkeypatch.setattr(mentor,"build_company_provider",Provider)
    monkeypatch.setattr(project_index,"build_company_provider",Provider)
    pid = coder["pid"]
    world.req("PUT",f"/{pid}/ai",dict(allowed=True),8)
    ask = lambda: world.ask(pid,"ask",8,question="How can I improve train_model? What design problems exist?")
    replies.update(tool=dict(tool="drop_table"),text=dict(answer="Your score is 97 percent. See https://evil.example",used=[1]))
    a = ask()
    assert all(s["chosen"]=="policy" for s in a["steps"]) and a["result"]["explanation"] is None and a["calls"]<=4
    replies.update(tool=dict(tool="inspect_repository"),text=dict(answer="The training function keeps the baseline beside the model, so extend that comparison first.",used=[1]))
    a = ask()
    assert a["result"]["explanation"]["text"].startswith("The training function")
    assert any(s["chosen"]=="model" for s in a["steps"]) or len(a["steps"])<=2
    # Source code stays here until the repository has its own permission.
    assert not any("RandomForestClassifier(random_state" in s for s in sent)
    assert "maker8" not in str(sent) and "hidden@example" not in str(sent)
    world.req("PATCH",f"/github/repositories/{coder['rid']}",dict(ai_code=True),8)
    sent.clear()
    ask()
    assert any("RandomForestClassifier(random_state" in s or "def train_model" in s for s in sent)
    world.req("PATCH",f"/github/repositories/{coder['rid']}",dict(ai_code=False),8)
    world.req("PUT",f"/{pid}/ai",dict(allowed=False),8)
    sent.clear()
    ask()
    assert not sent
    print("PROJECTS AI boundaries passed")


def fake_grade(answer, points, alternatives=None):
    """Exact point text counts as covered. The real local model is measured separately."""
    kept = [p for p in points if p in answer]
    return dict(strengths=kept,missing_points=[p for p in points if p not in kept],score=round(10*len(kept)/3,1))


def test_viva(world, coder, monkeypatch):
    from app.services import technical_grading
    monkeypatch.setattr(technical_grading,"grade",fake_grade)
    pid = coder["pid"]
    v = world.req("POST",f"/{pid}/vivas",i=8)
    assert world.req("POST",f"/{pid}/vivas",i=8)["id"]==v["id"]
    vid = v["id"]
    def guide(position):
        return sql("select guide from project_viva_questions where viva=:v and position=:p",v=vid,p=position)[0][0]
    names, follow, last = set(), 0, None
    while v["status"]=="active":
        q = v["questions"][-1]
        points = guide(q["position"])["points"]
        assert "points" not in q and "guide" not in q and "evaluation" not in q
        assert not points or not any(p in str(q) for p in points)
        follow += q["followup"]
        names.add(q["category"])
        weak = q["topic"]=="Model evaluation" or last is None and points
        if weak:
            last = True
        reply = "I looked at it, because the RandomForestClassifier in train_model had a limit. "+(points[0] if weak and not q["followup"] else " ".join(points) if points and not weak else "The telecom team would notice fewer cancelled contracts in the monthly report.")
        v = world.req("POST",f"/{pid}/vivas/{vid}/answers",dict(position=q["position"],answer=reply),8)
    r = v["report"]
    assert v["asked"]==8 and len(names)>=6 and 1<=follow<=3 and r["score"] is not None and r["checked"]<=8
    assert any(q["source"] and q["source"]["path"] for q in v["questions"]) and "churn" in str([q["question"] for q in v["questions"]])
    assert world.req("POST",f"/{pid}/vivas/{vid}/answers",dict(position=0,answer="Changed answer"),8)["questions"][0]["answer"]!="Changed answer"
    world.req("GET",f"/{pid}/vivas/{vid}",i=0,status=404)
    # Weak work: nothing is right, and gaps become suggestions the candidate decides on.
    w = world.req("POST",f"/{pid}/vivas",i=8)
    assert {q["question"] for q in w["questions"]} and w["number"]==2
    vid = w["id"]
    while w["status"]=="active":
        w = world.req("POST",f"/{pid}/vivas/{vid}/answers",dict(position=w["questions"][-1]["position"],answer="I am not sure how this part works, but I believe the library handles all of it for me."),8)
    assert w["report"]["weaknesses"] and w["report"]["score"]==0 and w["report"]["revise"]
    props = [p for p in world.req("GET",f"/{pid}/mentor",i=8)["proposals"] if p["status"]=="proposed" and p["kind"]=="revision"]
    assert props and not sql("select 1 from revision_schedules where user_id=:u",u=world.ids[8])
    world.req("POST",f"/{pid}/proposals/{props[0]['id']}",dict(accept=True),8)
    assert sql("select count(*) from revision_schedules where user_id=:u",u=world.ids[8])[0][0]==1
    assert not sql("select 1 from knowledge_states where user_id=:u",u=world.ids[8])       # A viva never moves the knowledge model.
    skills = {s["skill"]:s for s in world.req("GET","/skills",i=8)["skills"]}
    assert any(e["source"]=="viva" for s in skills.values() for e in s["evidence"]) and any(s["classification"]=="Requires further verification" for s in skills.values())
    early = world.req("POST",f"/{pid}/vivas",i=8)
    assert world.req("POST",f"/{pid}/vivas/{early['id']}/finish",i=8)["status"]=="abandoned"
    assert [h["status"] for h in world.req("GET",f"/{pid}/vivas",i=8)]==["abandoned","completed","completed"]
    print("PROJECTS viva categories",sorted(names),"follow-ups",follow)


def test_evaluation_and_portfolio(world, coder):
    pid = coder["pid"]
    bare = world.req("POST","/custom",dict(title="Bare idea",problem="Nothing has been built for this idea yet.",family="ml",level="Beginner",hours=20,stack=["Python"]),10)["id"]
    e = world.req("POST",f"/{bare}/evaluation",i=10)["data"]
    assert e["assessed"]==0 and {d["result"] for d in e["dimensions"]}=={"Not assessed"} and len(e["dimensions"])==9
    p = world.req("POST",f"/{bare}/portfolio",i=10)["data"]
    assert all(i["status"]!="evidenced" for s in p["sections"] for i in s["items"])
    world.req("GET",f"/{bare}/portfolio/docx",i=8,status=404)
    e = world.req("POST",f"/{pid}/evaluation",i=8)
    named = {d["key"]:d for d in e["data"]["dimensions"]}
    assert named["testing"]["met"]==2 and named["requirements"]["met"]>=2 and named["requirements"]["known"]==10 and named["implementation"]["met"]>=3 and named["explanation"]["source"]=="Verified assessment result"
    assert world.req("POST",f"/{pid}/evaluation",i=8)["number"]==e["number"]        # Unchanged facts make no new version.
    p = world.req("POST",f"/{pid}/portfolio",i=8)
    bullets = next(s for s in p["data"]["sections"] if s["key"]=="bullets")["items"]
    proof = [b for b in bullets if b["status"]=="evidenced"]
    assert proof and all("commit" in b["evidence"] for b in proof) and any("Not established".lower() in b["evidence"].lower() for b in bullets if b["status"]=="reported") or proof
    text = str(p["data"]).lower()
    assert "spark" in text and "planned, not found in analyzed code: spark" in text and not re.search(r"\d+ ?% (faster|improve|accura)",text)
    r = world.req("PUT",f"/{pid}/portfolio",dict(version=p["version"],sections=dict(summary="My own words about churn.")),8)
    assert r["edits"]["summary"]=="My own words about churn."
    world.req("PUT",f"/{pid}/portfolio",dict(version=p["version"],sections=dict(summary="Old")),8,409)
    world.req("PUT",f"/{pid}/portfolio",dict(version=r["version"],sections=dict(nope="x")),8,422)
    from docx import Document
    raw = world.client.get(f"/projects/{pid}/portfolio/docx",headers=world.headers[8])
    body = "\n".join(x.text for x in Document(io.BytesIO(raw.content)).paragraphs)
    assert raw.status_code==200 and "My own words about churn." in body and ".py, lines " in body and "attachment" in raw.headers["content-disposition"]
    md = world.client.get(f"/projects/{pid}/portfolio/md",headers=world.headers[8]).text
    assert "# Churn predictor" in md and "Edited by the candidate. Not checked." in md
    print("PROJECTS evaluation",{k:d["result"] for k,d in named.items()})


def test_disconnect(world, coder):
    uid, pid = world.ids[8], coder["pid"]
    count = lambda t,where="user_id=:u": sql(f"select count(*) from {t} where {where}",u=uid)[0][0]
    others = count("practical_skill_evidence","user_id<>:u")
    world.req("DELETE",f"/github/repositories/{coder['forked']}",i=6,status=404)
    # Selection removed while a job waits: nothing is written afterwards.
    world.req("POST",f"/github/repositories/{coder['forked']}/analyze",i=8)
    world.req("DELETE",f"/github/repositories/{coder['forked']}",i=8)
    assert world.work()==0
    world.req("PATCH",f"/github/repositories/{coder['rid']}",dict(store_code=False),8)
    assert not sql("select 1 from project_chunks where repository=:r and source='code'",r=coder["rid"])
    world.req("DELETE",f"/github/repositories/{coder['rid']}/analysis",i=8)
    assert not sql("select 1 from practical_skill_evidence where repository=:r",r=coder["rid"]) and len(world.req("GET","/github/repositories",i=8))==2
    analyzed(world,coder["rid"])
    # Disconnecting in the middle of an analysis also leaves nothing behind.
    from app.services import practical_evidence, project_index
    done = []
    real = project_index.code_chunks
    world.req("POST",f"/github/repositories/{coder['rid']}/analyze",i=8)
    from app.services import code_analysis
    combine = code_analysis.combine
    def gone(files):
        if not done:
            done.append(world.req("DELETE","/github",i=8))
        return combine(files)
    code_analysis.combine = gone
    try:
        world.work()
    finally:
        code_analysis.combine = combine
    assert done and world.req("GET","/github",i=8)["connected"] is False
    for t in ("project_repositories","github_cache","github_challenges","github_connections"):
        assert count(t)==0,t
    assert count("project_chunks","user_id=:u and repository is not null")==0 and count("practical_skill_evidence","user_id=:u and source='repository'")==0
    assert sql("select count(*) from repository_analyses a left join project_repositories r on r.id=a.repository where r.id is null")[0][0]==0
    assert world.req("GET",f"/{pid}",i=8)["progress"]["shown"]>=2 and count("practical_skill_evidence","user_id<>:u")==others
    world.connect(8,"code-owner",9100)              # The profile can be connected again.
    print("PROJECTS disconnection and deletion passed")


def test_account_closure(world):
    from app.database import SessionLocal
    from app.services import github_projects
    uid = world.ids[8]
    with SessionLocal() as db:
        github_projects.purge(db,uid)
        db.commit()
    for t in ("candidate_projects","project_chunks","github_connections","practical_skill_evidence","mentor_sessions","project_jobs","project_recommendations"):
        assert sql(f"select count(*) from {t} where user_id=:u",u=uid)[0][0]==0,t
    assert sql("select count(*) from career_goals where user_id=:u",u=uid)[0][0]==1



def test_retrieval_quality(world):
    """Measured on synthetic code. Each question has one correct function."""
    from app.database import SessionLocal
    from app.services import project_index
    from retrieval_fixture import CODE, QUESTIONS
    world.connect(10,"search-dev",9200)
    world.hub.add(Repo(520,"search-dev/tools",CODE,[("search-dev",list(CODE))]))
    pid = world.req("POST","/custom",dict(title="Search data",problem="Measure how well project search finds code.",family="backend",level="Beginner",hours=20),10)["id"]
    rid = world.req("POST","/github/repositories",dict(github=520,project=pid,store_code=True),10)["id"]
    analyzed(world,rid,10)
    table = {}
    with SessionLocal() as db:
        for mode in ("keyword","semantic","hybrid"):
            ranks = []
            for question,symbol in QUESTIONS:
                rows = project_index.search(db,world.ids[10],pid,question,k=5,sources=["code"],mode=mode)
                ranks.append(next((n for n,r in enumerate(rows,1) if (r["symbol"] or "").split(".")[0]==symbol),None))
            table[mode] = {**{f"recall@{k}":round(sum(r is not None and r<=k for r in ranks)/len(ranks),2) for k in (1,3,5)},"mrr@5":round(sum(1/r for r in ranks if r)/len(ranks),3)}
            print("PROJECTS retrieval quality",len(ranks),"questions",mode,table[mode],"missed",[q for (q,_),r in zip(QUESTIONS,ranks) if r is None])
    assert table["hybrid"]["recall@5"]>=.85 and table["hybrid"]["mrr@5"]>=.65

@pytest.mark.skipif(os.getenv("PROJECTS_BROWSER")!="1",reason="needs Edge, Playwright and a production build")
def test_browser(world, tmp_path):
    """The whole workflow in the built frontend, against a real API process, worker and local viva grader."""
    from http.server import ThreadingHTTPServer
    from pathlib import Path
    from threading import Thread
    import secrets
    from similarity_browser import Assets, check_browser
    from test_adaptive_learning import CONTRAST
    from test_skill_load import instance
    from app import models as m
    from app.auth import create_access_token
    from app.database import SessionLocal
    from app.utils import hash_password
    password = secrets.token_urlsafe(22)
    with SessionLocal.begin() as db:
        user = m.User(name="Synthetic",email="user41@recruito.com",role="user",password=hash_password(password),skills=["Python"])
        db.add(user)
        db.flush()
        uid = user.id
        world.headers.append({"Authorization":"Bearer "+create_access_token(dict(id=uid,sub=user.email))})
    me = len(world.headers)-1
    shots = Path(os.environ["PROJECTS_SHOTS"]) if os.getenv("PROJECTS_SHOTS") else None
    bio = tmp_path/"bio.txt"

    def verify(login, origin, api):
        page = login(41)
        page.set_default_timeout(15000)
        problems = []
        page.on("pageerror",lambda e:problems.append("script error "+str(e)[:200]))
        page.on("dialog",lambda d:d.accept())
        button = lambda name,**k: page.get_by_role("button",name=name,exact=True,**k)
        shown = lambda text: page.get_by_text(text).first.wait_for()
        def tab(name, nav="Project workspace"):
            page.get_by_label(nav).get_by_role("button",name=name,exact=True).click()
        def shoot(name):
            for dark in (False,True):
                page.evaluate("dark=>document.documentElement.classList.toggle('dark',dark)",dark)
                page.mouse.move(0,0)
                page.wait_for_timeout(300)
                problems.extend(name+(" dark " if dark else " light ")+x for x in page.evaluate(CONTRAST))
                if shots:
                    page.screenshot(path=str(shots/f"{name}-{'dark' if dark else 'light'}.png"),full_page=True)
        page.get_by_role("link",name="Projects",exact=True).click()
        shown("Create a career goal first")
        gid = world.goal(me,role="Machine Learning Engineer")
        world.req("POST",f"goals/{gid}/plans",dict(revision=1),me)
        page.get_by_role("link",name="Career Roadmap",exact=True).click()
        tab("My Roadmap","Career roadmap sections")
        page.get_by_role("link",name="Choose or continue it in Projects").click()
        button("Recommend projects").click()
        shown("Why it fits")
        first = page.locator("article h2").all_inner_texts()
        page.get_by_text("how it is calculated").first.click()
        page.get_by_text("Project details").first.click()
        shoot("recommended")
        button("Show alternatives").click()
        page.wait_for_function("t=>document.querySelector('article h2').innerText!==t",arg=first[0])
        assert not set(first)&set(page.locator("article h2").all_inner_texts())
        button("Save for later").first.click()
        shown("Saved to My projects.")
        button("Create custom project").click()
        page.locator("[name=title]").fill("Churn predictor")
        page.locator("[name=problem]").fill("A telecom loses customers without any early warning.")
        page.locator("[name=stack]").fill("Python, Pandas, Spark")
        shoot("custom")
        button("Create project").click()
        page.get_by_role("heading",name="Churn predictor").wait_for()
        print("PROJECTS browser recommendations, alternatives, save and custom project passed")

        tab("Development roadmap")
        page.locator("[name=explanation]").fill("done")
        button("Submit for review").click()
        shown("Insufficient evidence")
        page.locator("[name=explanation]").fill(" ".join(ML))
        button("Submit for review").click()
        page.get_by_text("Requirements demonstrated").first.wait_for()
        shoot("milestone")
        page.get_by_role("button",name=re.compile("^2\\. ")).click()
        page.get_by_label("Your own progress").select_option("completed")
        shown("Marked done by you: 1 of")
        page.reload()
        shown("Evidence shown: 1 of")         # The tab and results survive a reload.
        assert "tab=roadmap" in page.url
        print("PROJECTS browser milestones and self-report passed")

        tab("GitHub analysis")
        page.locator("[name=login]").fill("browser-dev")
        button("Get code").click()
        code = page.locator("code").first.inner_text()
        button("Check my bio").click()
        shown("not in that profile's bio yet")
        shoot("github-connect")
        bio.write_text("Builder. "+code)
        button("Check my bio").click()
        shown("GitHub profile browser-dev")
        button("Select a repository").click()
        page.get_by_text("Store code excerpts of repositories I select now").click()
        page.locator("li",has_text="browser-dev/churn").get_by_role("button",name="Select and analyze").click()
        page.get_by_text(re.compile("^Analyzed ")).wait_for(timeout=40000)
        button("Show analysis").click()
        shown("Your contribution")
        page.get_by_text("Backend API development").click()
        shown("Changed in your commits")
        shoot("analysis")
        print("PROJECTS browser bio check, selection and analysis passed")

        tab("AI Mentor")
        page.get_by_label("Ask about your project, or describe a problem").fill("How does train_model work?")
        button("Ask").click()
        page.get_by_text("Finished",exact=True).wait_for(timeout=40000)
        page.get_by_text(re.compile("^Sources")).click()
        page.locator("a[href*='github.com/browser-dev/churn/blob']").first.wait_for()
        page.get_by_text(re.compile("^What the mentor did")).click()
        shoot("mentor")
        page.locator("label",has_text="Milestone").locator("select").select_option(index=5)
        button("Review this milestone").click()
        button("Add task").first.wait_for(timeout=40000)
        button("Add task").first.click()
        shown("Added to ")
        print("PROJECTS browser mentor, citations and approval passed")

        tab("Technical viva")
        button("Start viva").click()
        shown("Question 1 of 8")
        shoot("viva-question")
        for n in range(20):
            if not page.locator("[name=answer]").count():
                break
            asked = page.locator("p.text-lg").inner_text()
            page.locator("[name=answer]").fill("The model must be fitted on training rows only, because test data must stay unseen. I chose this instead of a random check since leakage makes the score too optimistic. "
                "One limit is that rare customers are not covered well.")
            button("Submit answer").click()
            page.wait_for_function("t=>{const q=document.querySelector('p.text-lg');return !q||q.innerText!==t}",arg=asked,timeout=60000)
        page.get_by_role("heading",name="Viva 1 report").wait_for()
        shoot("viva-report")
        tab("Evaluation")
        button("Evaluate project").click()
        shown("Requirement completion")
        page.get_by_text("Checks",exact=True).first.click()
        shoot("evaluation")
        tab("Portfolio")
        button("Generate portfolio").click()
        shown("Resume bullet points")
        shoot("portfolio")
        page.get_by_role("button",name="Edit Portfolio summary").click()
        page.get_by_label("Your wording for Portfolio summary").fill("My own summary.")
        button("Save").click()
        shown("Your wording. Not checked.")
        with page.expect_download() as d:
            button("Export DOCX").click()
        assert d.value.suggested_filename=="churn-predictor.docx" and Path(d.value.path()).read_bytes()[:2]==b"PK"
        tab("Skill evidence")
        page.get_by_text(re.compile("^Practical evidence")).first.click()
        shown("Limitation:")
        shoot("skills")
        print("PROJECTS browser viva, evaluation, portfolio, export and skills passed")

        page.set_viewport_size(dict(width=390,height=844))
        for name in ("Details","Development roadmap","AI Mentor","GitHub analysis","Technical viva","Evaluation","Skill evidence","Portfolio"):
            tab(name)
            page.wait_for_timeout(700)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),name
            if shots:
                page.screenshot(path=str(shots/f"mobile-{name.replace(' ','-')}.png"))
        page.set_viewport_size(dict(width=1280,height=800))
        page.route("**/projects/skills*",lambda r:r.abort())
        tab("Skill evidence")
        page.get_by_role("alert").get_by_text("Retry").wait_for()
        page.unroute("**/projects/skills*")
        page.get_by_role("alert").get_by_text("Retry").click()
        page.get_by_text(re.compile("^Practical evidence")).first.wait_for()
        button("All projects").click()
        shown("Active (1)")
        tab("GitHub","Project sections")
        button("Disconnect").click()
        shown("Connect GitHub (optional)")
        assert not sql("select 1 from project_repositories where user_id=:u",u=uid)
        tab("Skill evidence","Project sections")
        page.get_by_text("Skill evidence").nth(1).wait_for()
        page.get_by_role("link",name="Career Roadmap").click()
        page.get_by_role("heading",name="Career Roadmap").wait_for()
        print("PROJECTS browser mobile, retry, disconnect and navigation passed")
        assert not problems,problems[:12]

    with ThreadingHTTPServer(("127.0.0.1",0),Assets) as web:
        os.environ["CORS_ORIGINS"] = f"http://127.0.0.1:{web.server_port}"
        setup = f"import sys\nsys.path.insert(0,'tests')\nfrom github_fixture import install\ninstall({str(bio)!r})\n"
        with instance(tmp_path,1,setup=setup) as server:
            web.api = str(server.base_url).rstrip("/")
            Thread(target=web.serve_forever,daemon=True).start()
            try:
                check_browser(server,password,None,None,None,None,live=verify)
            except Exception as exc:
                import traceback
                print("PROJECTS browser failure",str(exc).replace("\n"," ")[:600],[f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename==__file__])
                raise
            finally:
                web.shutdown()
