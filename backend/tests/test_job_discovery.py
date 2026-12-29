"""Synthetic only. Run qa_recruitment_data.py --discovery.

One disposable cluster. Listings and applications exist before the migration, then the real
migration runs over them. Every rule is exercised through the HTTP API.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path

import pytest
from db_setup import before_practice

from test_resume_intelligence import JOB, RESUME

pytestmark = pytest.mark.skipif(os.getenv("DISCOVERY_TEST")!="isolated",reason="temporary cluster only")
BASE = "/discovery"
SENTENCE = "Find remote data analyst internships for a 2027 graduate with Python and SQL knowledge paying at least ₹15,000 per month."
FACTS = "matching companies internships deadlines eligible demonstrated".split()


def sql(statement, **kw):
    from sqlalchemy import text
    from app.database import engine
    with engine.begin() as c:
        r = c.execute(text(statement),kw)
        return r.all() if r.returns_rows else r.rowcount


class World:
    def __init__(self, client, headers, ids):
        self.client, self.headers, self.ids, self.jobs, self.sent = client, headers, ids, {}, []

    def req(self, method, path, body=None, i=0, status=200):
        r = self.client.request(method,path if path.startswith("/") else BASE+"/"+path,json=body,headers=self.headers[i])
        assert r.status_code==status,(method,path,r.status_code,r.text[:500])
        return r.json() if r.content else None

    def post(self, key, days=1, owner=2, **k):
        """A listing through the employer API, moved back in time."""
        body = dict(dict(title=key,skills=[],type="Full-time",status="Open"),**k)
        out = self.req("POST","/jobs",body,owner,201)
        sql("update jobs set posted_on=:t where id=:j",t=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(days=days),j=out["id"])
        self.jobs[key] = out["id"]
        return out

    def sync(self):
        from app.database import SessionLocal
        from app.services import job_index
        with SessionLocal() as db:
            while job_index.sync(db):
                pass

    def check(self, i):
        """One alert check of a candidate, as the worker does it."""
        from app import models as m
        from app.database import SessionLocal
        from app.services import job_alerts
        with SessionLocal() as db:
            out = job_alerts.check(db,db.get(m.User,self.ids[i]))
            db.commit()
            return out

    def titles(self, i=0):
        return {s["key"]:[j["title"] for j in s["jobs"]] for s in self.req("GET","feed",i=i)["sections"]}

    def all(self, key, i=0):
        return [j["title"] for j in self.req("GET",f"sections/{key}",i=i)["jobs"]]


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    from alembic import command
    from alembic.config import Config
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from app import models as m
    from app.auth import create_access_token
    from app.database import SessionLocal, engine
    from app.project_catalog_v1 import seed as projects
    from app.roadmap_catalog_v1 import seed
    from app.routes import account_settings, applications, auth_routes, job_discovery, jobs, notifications, profile, resume_workspace, roadmap
    from app.services import job_requirements, job_search
    assert (engine.url.host,engine.url.username,engine.url.database)==("127.0.0.1","testonly","postgres")
    new = (*m.discovery_tables.values(),m.job_deadlines)
    with engine.begin() as c:
        assert c.scalar(text("select count(*) from pg_tables where schemaname='public'"))==0
        c.execute(text("create extension vector"))
        m.Base.metadata.create_all(c,tables=[t for t in m.Base.metadata.sorted_tables if t not in new])
        before_practice(c)
        seed(c,m.career_tables)
        projects(c,m.project_tables)
    cfg = Config("alembic.ini")
    command.stamp(cfg,"0037_resume_intelligence")
    patch = pytest.MonkeyPatch()
    store = tmp_path_factory.mktemp("uploads")
    patch.setattr(profile,"UPLOAD_DIR",str(store))
    patch.setattr(resume_workspace,"UPLOAD_DIR",str(store))
    def closed(*a, **k):
        raise RuntimeError("No model in tests")
    for module in (job_requirements,job_search):
        patch.setattr(module,"build_company_provider",closed)
    headers, ids = [], []
    with SessionLocal.begin() as db:
        for i,role in enumerate(["user","user","company","admin","company"]+["user"]*13):
            u = m.User(name=f"Test {i}",email=f"jobs{i}@example.com",password="disabled",role=role,skills=[])
            db.add(u)
            db.flush()
            ids.append(u.id)
            headers.append({"Authorization":"Bearer "+create_access_token(dict(id=u.id,sub=u.email))})
        for owner in (2,4):
            db.add(m.Company(user_id=ids[owner],name=f"Company {owner}",approved=True))
    app = FastAPI()
    for r in (profile,applications,jobs,job_discovery,resume_workspace,roadmap,notifications,account_settings):
        app.include_router(r.router)
    w = World(TestClient(app),headers,ids)
    w.cfg = cfg
    # No message can leave this machine.
    patch.setattr(auth_routes,"send_email",lambda address,subject,body: w.sent.append((address,subject,body)))
    # Before the update: listings, structured parsing and applications work as they always did.
    old = w.post("Old Backend Job",60,skills=["Python"],salary="15k",location="Pune",details=dict(mode="hybrid"))
    assert old["facts"]["employment"]=="full_time" and old["facts"]["monthly_min"] is None and old["details"] is None
    assert "0038_job_discovery" in w.req("GET","feed",i=0,status=503)["detail"]
    w.req("POST","/applications",dict(job_id=old["id"]),1,201)
    # Deadlines are enforced before the update too. Only another timezone has to wait for it.
    day = datetime.now(timezone.utc).date()
    w.post("Legacy Deadline Job",30,skills=["Rust"],deadline=str(day+timedelta(days=9)))
    late = w.post("Legacy Expired Job",40,skills=["Rust"],deadline=str(day-timedelta(days=2)))
    assert "deadline" in w.req("POST","/applications",dict(job_id=late["id"]),1,400)["detail"]
    w.req("PUT",f"/jobs/{late['id']}",dict(deadline_timezone="Asia/Kolkata"),2)
    assert "0039_job_deadlines" in w.req("PUT",f"/jobs/{late['id']}",dict(deadline_timezone="America/New_York"),2,503)["detail"]
    names = [t.name for t in m.Base.metadata.sorted_tables if t not in new]
    def rows():
        with engine.connect() as c:
            return {n:c.scalar(text(f"select md5(coalesce(string_agg(t::text,'|' order by t::text),'')) from \"{n}\" t")) for n in names}
    before = rows()
    command.upgrade(cfg,"head")
    w.same = rows()==before
    today = datetime.now(timezone.utc).date()
    # The market. Names say what each listing is for.
    w.post("Python Backend Engineer",2,skills=["Python","PostgreSQL","FastAPI"],description=JOB,experience="2-4 years",salary="8-12 LPA",location="Pune",details=dict(mode="hybrid"),deadline=str(today+timedelta(days=2)))
    w.post("Data Analyst Intern",3,skills=["Python","SQL"],type="Internship",salary="₹18,000 per month",location="Remote",description="Prepare weekly SQL reports and dashboards for the sales team.",details=dict(graduation_from=2026,graduation_to=2027))
    w.post("Analytics Intern",4,skills=["Python","SQL"],type="Internship",location="Remote",description="Help the data team analyse survey results.")
    w.post("Business Analyst Intern",5,skills=["Excel"],type="Internship",salary="₹8,000 per month",location="Remote",description="Prepare data analysis slides.")
    w.post("Data Analyst",6,skills=["Python","SQL"],type="Full-time",salary="9 LPA",location="Remote",description="Own weekly dashboards.")
    w.post("DevOps Engineer",7,4,skills=["Python","Docker","Kubernetes","Terraform"],location="Mumbai",salary="10-14 LPA",description="Run our Kubernetes clusters.")
    w.post("Principal Python Architect",8,4,skills=["Python","PostgreSQL"],experience="12+ years",location="Remote",description="Lead the architecture of Python services.")
    w.post("Embedded Firmware Engineer",9,4,skills=["C","RTOS"],location="Chennai",description="Write firmware for motor controllers.")
    w.post("Closed Python Job",1,skills=["Python"],status="Closed")
    w.post("Expired Python Job",9,skills=["Python"],deadline=str(today-timedelta(days=1)))
    w.post("Unclear Job",20)
    w.sync()
    r = w.client.post("/resume",files={"file":("asha.txt",RESUME.encode())},headers=headers[0])
    assert r.status_code==201,r.text
    yield w
    patch.undo()


def test_migration(world):
    from alembic import command
    from sqlalchemy.exc import IntegrityError
    assert world.same and sql("select count(*) from discovery_job_details")[0][0]==2
    assert sql("select count(*) from discovery_job_index where embedding is null")[0][0]==0
    uid,j = world.ids[0],world.jobs["Data Analyst"]
    for bad in (f"insert into discovery_feedback (user_id,job,verdict) values ({uid},{j},'maybe')",f"insert into discovery_job_details (job,salary_min,salary_max) values ({j},9,3)",
                f"insert into discovery_job_details (job,mode) values ({j},'moon')",f"insert into discovery_saved_jobs (user_id,job) values ({uid},99999)"):
        with pytest.raises(IntegrityError):
            sql(bad)
    names = {r[0] for r in sql("select indexname from pg_indexes where tablename='discovery_job_index'")}
    assert {"ix_discovery_skills","ix_discovery_vector","ix_discovery_filters"}<=names
    with pytest.raises(RuntimeError):
        command.downgrade(world.cfg,"0037_resume_intelligence")
    print("DISCOVERY migration, constraints, indexes and unchanged rows passed")


def test_access(world):
    assert world.client.get(BASE+"/feed").status_code==401
    for i in (2,3):
        for method,path,body in (("GET","feed",None),("GET","saved",None),("POST","search",dict(query="python")),("GET","signals",None),("GET",f"jobs/{world.jobs['Data Analyst']}",None)):
            assert world.client.request(method,BASE+"/"+path,json=body,headers=world.headers[i]).status_code==403,(i,path)
    r = world.client.get(BASE+"/feed",headers=world.headers[0])
    assert r.headers["cache-control"]=="private, no-store"
    world.req("POST","search",dict(query=""),status=422)
    world.req("POST","search",dict(query="x",hack=1),status=422)
    world.req("GET","jobs/999999",status=404)
    world.req("GET",f"jobs/{world.jobs['Closed Python Job']}",status=404)
    world.req("GET","sections/unknown",status=404)


def test_feed(world):
    feed = world.req("GET","feed")
    assert [s["key"] for s in feed["sections"]]==["recommended","strong","projects","internships","prepare","recent","remote","similar"]
    seen = [j["id"] for s in feed["sections"] for j in s["jobs"]]
    assert len(seen)==len(set(seen)) and not feed["cold"] and feed["resume"]["name"]=="asha"
    everything = world.all("recommended")
    assert everything[0]=="Python Backend Engineer" and everything.index("Embedded Firmware Engineer")>3
    assert not {"Closed Python Job","Expired Python Job"}&set(everything)
    assert "Principal Python Architect" not in everything            # Asks for 12 years, and the resume shows three.
    assert "Data Analyst" in world.all("strong") and "Python Backend Engineer" not in world.all("strong") and "Python Backend Engineer" in world.all("projects")
    assert set(world.all("internships"))=={"Data Analyst Intern","Analytics Intern","Business Analyst Intern"}
    assert "DevOps Engineer" in world.all("prepare") and set(world.all("remote"))=={"Data Analyst Intern","Analytics Intern","Business Analyst Intern","Data Analyst","Principal Python Architect"}
    top = next(j for s in feed["sections"] for j in s["jobs"] if j["title"]=="Python Backend Engineer")
    assert top["match"]["why"] and "Python" in top["match"]["have"] and top["facts"]["pay"]=="₹8 lakh to ₹12 lakh per year" and top["facts"]["mode"]=="hybrid"
    assert "not a chance of being hired" in feed["notice"]
    assert sum(w["weight"] for w in feed["weights"])==pytest.approx(1)
    print("DISCOVERY feed order, sections and exclusions passed")


def test_cold_start_and_incomplete_profiles(world):
    feed = world.req("GET","feed",i=5)
    assert feed["cold"] and len(feed["tips"])==3 and feed["sections"][0]["jobs"]
    assert all(j["match"]["values"]["coverage"] is None and not j["match"]["have"] for s in feed["sections"] for j in s["jobs"])
    world.req("PUT","preferences",dict(employment=["internship"],modes=["remote"],salary=15000),5)
    assert world.all("recommended",5)[0]=="Data Analyst Intern"
    # Only a profile skill: a claim counts, and is not called evidence.
    sql("update users set skills='[\"SQL\"]' where id=:u",u=world.ids[6])
    page = world.req("GET","sections/recommended",i=6)
    first = page["jobs"][0]
    assert "SQL" in first["match"]["partly"] and not first["match"]["have"] and not world.all("strong",6)
    world.req("PUT","preferences",dict(roles=["DevOps Engineer"]),7)
    assert world.all("recommended",7)[0]=="DevOps Engineer"


def test_applied_jobs_and_cache(world):
    i, jid = 8, world.jobs["Data Analyst"]
    sql("update users set skills='[\"Python\",\"SQL\"]' where id=:u",u=world.ids[i])
    first = world.req("GET","feed",i=i)
    assert world.req("GET","feed",i=i)["computed"]==first["computed"]          # Served from the cache.
    world.req("POST","/applications",dict(job_id=jid),i,201)
    again = world.req("GET","feed",i=i)
    assert again["computed"]!=first["computed"] and "Data Analyst" not in world.all("recommended",i)
    assert any(s["total"] for s in again["sections"] if s["key"]=="similar")
    found = world.req("POST","search",dict(query="data analyst"),i)
    assert next(j for j in found["jobs"] if j["title"]=="Data Analyst")["applied"] is True
    sql("update users set skills='[\"C\"]' where id=:u",u=world.ids[i])
    assert world.req("GET","feed",i=i)["computed"]!=again["computed"]
    # A listing that closes leaves at once.
    j = world.post("Short Lived Python Job",1,skills=["C"])
    assert "Short Lived Python Job" in world.all("recommended",i)
    world.req("PUT",f"/jobs/{j['id']}",dict(status="Closed"),2)
    assert "Short Lived Python Job" not in world.all("recommended",i)
    world.req("DELETE",f"/jobs/{j['id']}",i=2,status=204)
    assert not sql("select 1 from discovery_job_index where job=:j",j=j["id"])


def test_natural_language_search(world):
    out = world.req("POST","search",dict(query=SENTENCE),9)
    assert out["method"]=="rules" and out["filters"]["salary"]==15000 and [r["text"] for r in out["reading"]][0]=="Role: data analyst"
    match = [j["title"] for j in out["jobs"] if j["group"]=="match"]
    maybe = {j["title"]:j["unstated"] for j in out["jobs"] if j["group"]=="unstated"}
    assert match==["Data Analyst Intern"] and maybe=={"Analytics Intern":["pay"]}          # Full-time and lower paid listings are out.
    # The filters can be edited and sent back.
    f = dict(out["filters"],salary=None)
    assert {"Data Analyst Intern","Analytics Intern"}<={j["title"] for j in world.req("POST","search",dict(query=SENTENCE,filters=f),9)["jobs"] if j["group"]=="match"}
    f = dict(out["filters"],graduation=2029)
    assert not [j for j in world.req("POST","search",dict(query="",filters=f),9)["jobs"] if j["title"]=="Data Analyst Intern"]
    names = lambda q,**k: [j["title"] for j in world.req("POST","search",dict(query=q,**k),9)["jobs"]]
    assert "Python Backend Engineer" in names("backend developer jobs in Pune above 8 LPA") and "DevOps Engineer" not in names("backend developer jobs in Pune above 8 LPA")
    assert names("firmware engineer")[0]=="Embedded Firmware Engineer" and "Embedded Firmware Engineer" in names("Company 4")
    assert names("astronaut in Tokyo")==[]
    assert "Closed Python Job" not in names("python") and "Expired Python Job" not in names("python")
    assert names("' or 1=1 -- %")==[]
    ai = world.req("POST","search",dict(query="python jobs",allow_ai=True),9)
    assert ai["method"]=="rules" and "not available" in ai["notes"][-1] and ai["total"]
    print("DISCOVERY search sentence, missing pay, filters and fallback passed")


def test_explanation(world):
    d = world.req("GET",f"jobs/{world.jobs['Python Backend Engineer']}")
    rows = {r["text"]:r for r in d["requirements"]}
    assert rows["Python"]["state"] in ("shown","proven") and rows["Python"]["evidence"][0]["text"] and rows["Docker"]["state"]=="missing"
    assert {c["rule"]:c["status"] for c in d["eligibility"]["checks"]}["Experience"]=="ok"
    assert round(sum(p["points"] for p in d["parts"])*d["factor"],0)==pytest.approx(100*d["match"]["score"],abs=1)
    assert any("Order Reports" in p["label"] and p["supports"] for p in d["projects"])
    docker = next(p for p in d["preparation"] if p["skill"]=="docker")
    assert docker["topic"] and any("Career Roadmap" in s for s in docker["steps"]) and any("practice assessment" in s for s in docker["steps"])
    assert "not an ATS score" in d["notice"] and "chance" in d["notice"]
    # The same job scores the same in the feed and in the details.
    assert d["match"]["score"]==next(j for j in world.req("GET","sections/recommended")["jobs"] if j["id"]==d["id"])["match"]["score"]
    blocked = world.req("GET",f"jobs/{world.jobs['Principal Python Architect']}")
    assert blocked["eligibility"]["status"]=="blocked"
    empty = world.req("GET",f"jobs/{world.jobs['Unclear Job']}")
    assert empty["requirements"]==[] and any("requirements are unknown" in n for n in empty["facts"]["notes"]) and empty["facts"]["pay"] is None
    assert [j["title"] for j in world.req("GET",f"jobs/{world.jobs['Data Analyst']}/similar")["jobs"]][0] in ("Data Analyst Intern","Analytics Intern")


def test_simulation_changes_nothing(world):
    jid = world.jobs["DevOps Engineer"]
    names = [r[0] for r in sql("select tablename from pg_tables where schemaname='public'")]
    count = lambda: {n:sql(f"select md5(coalesce(string_agg(t::text,'|' order by t::text),'')) from \"{n}\" t")[0][0] for n in names}
    before = count()
    studied = world.req("POST",f"jobs/{jid}/simulate",dict(study=["Docker"]))
    shown = world.req("POST",f"jobs/{jid}/simulate",dict(prove=["Docker","Kubernetes"]))
    assert count()==before
    assert studied["current"]==shown["current"] and studied["current"]["coverage"]<studied["hypothetical"]["coverage"]<shown["hypothetical"]["coverage"]
    assert shown["changes"][0]["after"]=="proven" and shown["remaining"]==["Terraform"] and "does not predict" in shown["notice"]
    key = next(p["key"] for r in world.req("GET",f"jobs/{jid}")["preparation"] for p in r["projects"])
    built = world.req("POST",f"jobs/{jid}/simulate",dict(projects=[key]))
    assert built["projects"][0]["hours"]>0 and built["hypothetical"]["coverage"]>built["current"]["coverage"]
    # Proven stays proven: a simulation can never lower a state.
    assert not world.req("POST",f"jobs/{jid}/simulate",dict(study=["Python"]))["changes"]
    for bad in (dict(),dict(study=["Cooking"]),dict(projects=["nope"])):
        world.req("POST",f"jobs/{jid}/simulate",bad,status=422)
    print("DISCOVERY explanations and simulation passed")


def test_saved_jobs_and_collections(world):
    a,b = world.jobs["Data Analyst"],world.jobs["DevOps Engineer"]
    c = world.req("POST","collections",dict(name="Pune"),10,201)["id"]
    world.req("POST","collections",dict(name="Pune"),10,409)
    world.req("PUT",f"saved/{a}",dict(collection=c),10)
    world.req("PUT",f"saved/{a}",dict(note="Ask about the team"),10)     # Each change keeps the other one.
    world.req("PUT",f"saved/{a}",dict(),10)
    world.req("PUT",f"saved/{b}",{},10)
    world.req("PUT",f"saved/{b}",{},10)
    out = world.req("GET","saved",i=10)
    assert len(out["jobs"])==2 and out["collections"]==[dict(id=c,name="Pune",jobs=1)] and next(j for j in out["jobs"] if j["id"]==a)["note"]=="Ask about the team"
    # Another candidate sees and changes nothing.
    assert world.req("GET","saved",i=11)==dict(jobs=[],collections=[])
    for method,path,body in (("PUT",f"saved/{a}",dict(collection=c)),("PATCH",f"collections/{c}",dict(name="Mine")),("DELETE",f"collections/{c}",None)):
        world.req(method,path,body,11,404)
    world.req("DELETE",f"saved/{a}",i=11)
    assert len(world.req("GET","saved",i=10)["jobs"])==2
    world.req("DELETE",f"collections/{c}",i=10)
    assert {j["collection"] for j in world.req("GET","saved",i=10)["jobs"]}=={None}
    world.req("DELETE",f"saved/{a}",i=10)
    assert [j["id"] for j in world.req("GET","saved",i=10)["jobs"]]==[b]
    # A saved listing that closes stays in the list, marked.
    sql("update jobs set status='closed' where id=:j",j=b)
    assert world.req("GET","saved",i=10)["jobs"][0]["state"]=="closed" and world.req("GET",f"jobs/{b}",i=10)["state"]=="closed"
    sql("update jobs set status='open' where id=:j",j=b)


def test_feedback_hiding_and_history(world):
    i = 11
    sql("update users set skills='[\"Python\",\"SQL\"]' where id=:u",u=world.ids[i])
    jid = world.jobs["Data Analyst"]
    score = lambda: {j["title"]:j["match"] for j in world.req("GET","sections/recommended",i=i)["jobs"]}
    before = score()
    world.req("PUT",f"feedback/{jid}",dict(verdict="good"),i)
    liked = score()
    assert before["Data Analyst Intern"]["values"]["feedback"] is None and liked["Data Analyst Intern"]["values"]["feedback"]>.5
    assert liked["Data Analyst Intern"]["score"]>before["Data Analyst Intern"]["score"]
    world.req("PUT",f"feedback/{jid}",dict(verdict="bad",reason="Too much reporting"),i)
    less = score()
    assert "Data Analyst" not in less and less["Data Analyst Intern"]["score"]<before["Data Analyst Intern"]["score"]
    # The candidate can stop this without losing the choices.
    world.req("PUT","preferences",dict(use_feedback=False),i)
    assert score()["Data Analyst Intern"]["values"]["feedback"] is None and "Data Analyst" not in score()
    said = world.req("GET","dismissed",i=i)
    assert said["jobs"][0]["reason"]=="Too much reporting"
    world.req("DELETE",f"feedback/{jid}",i=i)
    assert "Data Analyst" in score()
    world.req("PUT","hidden/2",i=i)
    assert not {"DevOps Engineer","Embedded Firmware Engineer"}&set(score()) and "DevOps Engineer" not in [j["title"] for j in world.req("POST","search",dict(query="devops engineer"),i)["jobs"]]
    assert world.req("GET","dismissed",i=i)["companies"]==[dict(id=2,name="Company 4")]
    world.req("DELETE","hidden/2",i=i)
    assert "DevOps Engineer" in score()
    world.req("GET",f"jobs/{jid}",i=i)
    world.req("GET",f"jobs/{jid}",i=i)
    assert [j["id"] for j in world.req("GET","recent",i=i)["jobs"]]==[jid] and sql("select times from discovery_views where user_id=:u",u=world.ids[i])[0][0]==2
    world.req("DELETE","recent",i=i)
    assert world.req("GET","recent",i=i)["jobs"]==[]
    # Without personalisation the profile is not read at all.
    world.req("PUT","preferences",dict(personalise=False),i)
    assert all(m["values"]["coverage"] is None and m["values"]["meaning"] is None for m in score().values())
    told = world.req("GET","signals",i=i)
    assert told["personalise"] is False and not told["listed"] and any("never used" in n for n in told["notused"])


def test_comparison(world):
    ids = [world.jobs[k] for k in ("Python Backend Engineer","Data Analyst","Unclear Job")]
    out = world.req("POST","compare",dict(jobs=ids))
    first, second, blank = out["jobs"]
    assert first["cells"]["compensation"]["value"]==1 and second["cells"]["compensation"]["value"]==pytest.approx(.75) and blank["cells"]["compensation"]["text"]=="Not stated"
    assert "Docker" in first["gaps"] and "Pay" .lower() in out["unknown"] and out["explanation"].startswith("With your weights")
    assert first["score"]==pytest.approx(sum(c["points"] for c in first["cells"].values()),abs=1)
    zero = dict.fromkeys(out["weights"],0)
    pay = world.req("POST","compare",dict(jobs=ids,weights=dict(zero,compensation=5)))
    assert pay["jobs"][0]["score"]==100 and pay["jobs"][1]["score"]==75 and "pay" in pay["explanation"]
    assert world.req("POST","compare",dict(jobs=ids))["weights"]["compensation"]==5        # Remembered.
    for bad in (ids[:1],ids+ids[:1],[1,2,3,4,5]):
        world.req("POST","compare",dict(jobs=bad),status=422)
    world.req("POST","compare",dict(jobs=ids,weights=zero),status=422)
    world.req("POST","compare",dict(jobs=[ids[0],world.jobs["Closed Python Job"]]),status=404)


def notes(world, i):
    return [(n["title"],n["message"],n["link"]) for n in world.req("GET","/notifications",i=i)]


def test_alerts(world):
    i = 12
    sql("update users set skills='[\"Python\"]' where id=:u",u=world.ids[i])
    world.post("Before Opting In",0,skills=["Python"])
    assert notes(world,i)==[]          # Off until the candidate turns it on.
    world.req("PUT","preferences",dict(alerts_on=True,companies=[2],alerts=dict(internships=True)),i)
    assert world.req("GET","/settings",i=i)["preferences"]["job_alerts"] is True
    one = world.post("Alert Python Job",0,skills=["python3","Flask"])
    first, = notes(world,i)
    assert first[0]=="Matching job" and "Alert Python Job" in first[1] and first[2]==f"/dashboard/jobs?job={one['id']}"
    # The worker, a second check and a reopened listing do not repeat it.
    world.sync()
    world.check(i)
    world.check(i)
    world.req("PUT",f"/jobs/{one['id']}",dict(status="Closed"),2)
    world.req("PUT",f"/jobs/{one['id']}",dict(status="Open"),2)
    assert sum("Alert Python Job" in n[1] for n in notes(world,i))==1
    world.post("Preferred Company Job",0,4,skills=["Rust"])
    world.post("Marketing Intern",0,type="Internship",skills=["Canva"])
    got = notes(world,i)
    assert any(n[0]=="New opening" and "Preferred Company Job" in n[1] for n in got) and any(n[0]=="New internship" and n[2].startswith("/dashboard/internships?job=") for n in got)
    assert world.sent==[]              # Email is a separate choice, and it is off.
    # Deadlines of saved jobs, once per date.
    jid = world.jobs["Python Backend Engineer"]
    world.req("PUT",f"saved/{jid}",{},i)
    world.check(i)
    world.check(i)
    soon = [n for n in notes(world,i) if n[0]=="Deadline soon"]
    assert len(soon)==1 and "Python Backend Engineer" in soon[0][1]
    # Newly eligible, after the graduation year is corrected.
    world.req("PUT","preferences",dict(graduation=2020,alerts_on=True),i)
    world.check(i)
    world.req("PUT","preferences",dict(graduation=2027),i)
    world.check(i)
    world.check(i)
    now_ok = [n for n in notes(world,i) if n[0]=="You are now eligible"]
    assert len(now_ok)==1 and "Data Analyst Intern" in now_ok[0][1]
    # A saved search tells about listings that were opened after it was saved.
    world.req("POST","searches",dict(name="Rust",query="",filters=dict(skills=["Rust"]),alert=True),i,201)
    job = world.req("POST","/jobs",dict(title="Rust Systems Engineer",skills=["Rust"]),2,201)
    world.sync()
    world.check(i)
    world.check(i)
    assert sum("Rust Systems Engineer" in n[1] for n in notes(world,i))==1
    listed = world.req("GET","alerts",i=i)
    assert listed["on"] and {a["kind"] for a in listed["items"]}>={"matching","companies","internships","deadlines","eligible","searches"}
    keys = [r[0] for r in sql("select key from discovery_alerts where user_id=:u",u=world.ids[i])]
    assert len(keys)==len(set(keys)) and world.req("GET","alerts",i=13)["items"]==[]
    world.req("PUT","preferences",dict(alerts_on=False),i)
    world.post("After Opting Out",0,skills=["Python"])
    assert not any("After Opting Out" in n[1] for n in notes(world,i))
    for k in ("Before Opting In","Alert Python Job","Preferred Company Job","Marketing Intern","After Opting Out"):
        world.req("DELETE",f"/jobs/{world.jobs[k]}",i=2 if k!="Preferred Company Job" else 4,status=204)
    world.req("DELETE",f"/jobs/{job['id']}",i=2,status=204)
    print("DISCOVERY alerts, deduplication and opt-out passed")


def test_deadlines_and_timezones(world):
    from zoneinfo import ZoneInfo
    clock = datetime.now(timezone.utc)
    # The migration keeps old dates. They have no chosen timezone and end with the day in India.
    old = world.req("GET",f"/jobs/{world.jobs['Legacy Deadline Job']}",i=2)
    day = datetime.fromisoformat(old["deadline"]).date()
    assert old["deadline_timezone"] is None and datetime.fromisoformat(old["closes_at"])==datetime(day.year,day.month,day.day,18,30,tzinfo=timezone.utc)
    assert sql("select count(*) from job_deadlines where job=:j",j=old["id"])[0][0]==0
    # A direct request after the deadline is refused and leaves nothing behind.
    late, i = world.jobs["Expired Python Job"], 16
    before = sql("select count(*) from applications")
    assert world.req("POST","/applications",dict(job_id=late),i,400)["detail"]=="The application deadline for this job has passed"
    assert sql("select count(*) from applications")==before
    # One calendar day, two timezones: it has ended in Kiritimati (+14) and not yet at -12.
    day = str((clock.astimezone(ZoneInfo("Pacific/Kiritimati"))-timedelta(days=1)).date())
    j = world.post("Zoned Job",1,skills=["Python"],deadline=day,deadline_timezone="Pacific/Kiritimati")
    assert j["deadline"]==day and j["deadline_timezone"]=="Pacific/Kiritimati" and datetime.fromisoformat(j["closes_at"])<=clock
    world.sync()
    shown = lambda: "Zoned Job" in world.all("recommended",i)
    assert not shown() and world.req("GET",f"jobs/{j['id']}",i=i)["state"]=="expired"
    world.req("POST","/applications",dict(job_id=j["id"]),i,400)
    j = world.req("PUT",f"/jobs/{j['id']}",dict(deadline_timezone="Etc/GMT+12"),2)
    assert j["deadline"]==day and datetime.fromisoformat(j["closes_at"])>clock and shown()
    found = world.req("GET",f"jobs/{j['id']}",i=i)
    assert found["state"]=="open" and found["deadline_timezone"]=="Etc/GMT+12" and found["closes_at"].endswith(("Z","+00:00"))
    # A new date keeps the chosen timezone. Other edits change nothing. No date means no moment.
    later = str((clock+timedelta(days=20)).date())
    moved = world.req("PUT",f"/jobs/{j['id']}",dict(deadline=later),2)
    assert moved["deadline_timezone"]=="Etc/GMT+12" and moved["closes_at"][:10]>later
    assert world.req("PUT",f"/jobs/{j['id']}",dict(vacancies=3),2)["closes_at"]==moved["closes_at"]
    # The browser and the lists agree with the server.
    assert next(x for x in world.req("GET","/jobs",i=i) if x["id"]==j["id"])["closes_at"]==moved["closes_at"]
    world.req("POST","/applications",dict(job_id=j["id"]),i,201)
    cleared = world.req("PUT",f"/jobs/{j['id']}",dict(deadline=None),2)
    assert cleared["closes_at"] is None and sql("select count(*) from job_deadlines where job=:j",j=j["id"])[0][0]==0
    world.req("PUT",f"/jobs/{j['id']}",dict(deadline_timezone="Mars/Base"),2,422)
    world.req("DELETE",f"/jobs/{j['id']}",i=2,status=204)
    print("DISCOVERY deadlines, timezones and direct applications passed")


def test_refresh_after_candidate_changes(world):
    """Every kind of evidence reaches the feed at the next request, and nothing changes without a reason."""
    i, uid, jid = 17, world.ids[17], world.jobs["DevOps Engineer"]
    stamp, last = lambda: world.req("GET","feed",i=i)["computed"], []
    def state(name):
        return next(r["state"] for r in world.req("GET",f"jobs/{jid}",i=i)["requirements"] if r["text"]==name)
    def score():
        return next(x["match"]["score"] for x in world.req("GET","sections/recent",i=i)["jobs"] if x["id"]==jid)
    def changed(what):
        now = stamp()
        assert not last or now!=last[-1],what
        assert stamp()==now,what+" is served from the cache"
        last.append(now)
    changed("start")
    points = [score()]
    world.req("PUT","/profile",dict(skills=["Docker"]),i)
    changed("skills")
    points.append(score())
    assert state("Docker")=="listed"
    def upload(name, text):
        r = world.client.post("/resume",files={"file":(name,text.encode())},headers=world.headers[i])
        assert r.status_code==201,r.text
    upload("first.txt","Test Person\nEXPERIENCE\nSystems Engineer | Hosting Co | Jan 2024 - Dec 2025\n- Packaged eight services as Docker images and wrote Python release scripts.\n")
    changed("resume")
    points.append(score())
    assert state("Docker")=="shown" and state("Python")=="shown" and state("Terraform")=="missing"
    # Editing the default version counts as well as uploading.
    v = world.req("GET","/resume-workspace",i=i)["versions"]
    v = next(x for x in v if x["default"])
    whole = world.req("GET",f"/resume-workspace/versions/{v['id']}",i=i)
    content = whole["content"]
    item = next(x for s in content["sections"] if s["kind"]=="experience" for x in s["items"])
    item["bullets"].append("Created cloud networks with Terraform.")
    world.req("PUT",f"/resume-workspace/versions/{v['id']}",dict(content=content,current=whole["current"]),i)
    changed("resume edit")
    assert state("Terraform")=="shown"
    from app.models import project_tables as P
    from app.database import engine
    sql("insert into candidate_projects (user_id,title,origin,status,spec) values (:u,'Cluster Lab','custom','active','{\"problem\":\"x\"}')",u=uid)
    pid = sql("select max(id) from candidate_projects")[0][0]
    row = dict(user_id=uid,skill="Kubernetes",source="viva",project=pid,viva=1,classification="Demonstrated",method="Technical viva",explanation="2 answers averaged 8.0 of 10.",limitation="Practice.",digest="e"*64)
    with engine.begin() as c:
        c.exec_driver_sql("set session_replication_role = replica")         # The viva itself is not needed here.
        c.execute(P["skills"].insert().values(**{k:x for k,x in row.items() if k in P["skills"].c}))
        c.exec_driver_sql("set session_replication_role = origin")
    changed("project evidence")
    points.append(score())
    assert state("Kubernetes")=="proven" and points[1]<points[2]<points[3],points      # The first one is "unknown", not a claim.
    assert jid in [x["id"] for x in world.req("GET","sections/projects",i=i)["jobs"]]
    world.req("PUT","preferences",dict(locations=["Mumbai"],roles=["DevOps Engineer"]),i)
    changed("preferences")
    assert score()>points[-1]
    # A new default resume without the skill takes the claim back, but not what RecruitO checked.
    upload("second.txt","Test Person\nEXPERIENCE\nWriter | Blog | Jan 2024 - Dec 2025\n- Wrote articles about travel.\n")
    changed("new default resume")
    assert state("Terraform")=="missing" and state("Kubernetes")=="proven"
    print("DISCOVERY refresh after resume, skill, project and preference changes passed")


def test_demonstrated_skill_and_worker(world):
    """A skill that RecruitO just checked, found by the worker itself, with the optional email."""
    from app.services import job_alerts
    i = 13
    uid = world.ids[i]
    world.sent.clear()
    sql("update users set account_preferences=cast(:p as json) where id=:u",u=uid,p='{"job_alerts":true,"email_notifications":true}')
    for _ in range(30):
        if not job_alerts.tick():
            break
    assert sql("select count(*) from discovery_watch where user_id=:u",u=uid)[0][0]==1
    sql("delete from notifications where user_id=:u",u=uid)
    world.sent.clear()
    sql("""insert into candidate_projects (user_id,title,origin,status,spec) values (:u,'Cluster Lab','custom','active','{"problem":"x"}')""",u=uid)
    pid = sql("select max(id) from candidate_projects")[0][0]
    from app.models import project_tables as P
    from app.database import engine
    row = dict(user_id=uid,skill="Kubernetes",source="viva",project=pid,classification="Demonstrated",method="Technical viva",explanation="2 answers averaged 8.0 of 10.",limitation="Practice.",digest="d"*64)
    with engine.begin() as c:
        # Evidence belongs to a viva, so one is needed for the reference.
        c.exec_driver_sql("set session_replication_role = replica")
        c.execute(P["skills"].insert().values(**{k:v for k,v in dict(row,viva=1).items() if k in P["skills"].c}))
        c.exec_driver_sql("set session_replication_role = origin")
    sql("update discovery_watch set due=now() where user_id=:u",u=uid)
    while job_alerts.tick():
        pass
    got = notes(world,i)
    assert any(n[0]=="You demonstrated Kubernetes" and "DevOps Engineer" in n[1] for n in got),got
    assert len(world.sent)==1 and world.sent[0][0]=="jobs13@example.com" and "turn these emails off" in world.sent[0][2]
    sql("update discovery_watch set due=now() where user_id=:u",u=uid)
    while job_alerts.tick():
        pass
    assert len(world.sent)==1 and len(notes(world,i))==len(got)


def test_parallel_requests(world):
    """Two tabs at once: one alert, one cached feed, one saved row."""
    i = 14
    sql("update users set skills='[\"Docker\"]', account_preferences=cast(:p as json) where id=:u",u=world.ids[i],p='{"job_alerts":true}')
    jid = world.jobs["DevOps Engineer"]
    with ThreadPoolExecutor(6) as pool:
        feeds = list(pool.map(lambda _:world.req("GET","feed",i=i)["algorithm"],range(6)))
        list(pool.map(lambda _:world.req("PUT",f"saved/{jid}",{},i),range(6)))
        list(pool.map(lambda _:world.check(i),range(4)))
    assert len(set(feeds))==1 and sql("select count(*) from discovery_feeds where user_id=:u",u=world.ids[i])[0][0]==1
    keys = [r[0] for r in sql("select key from discovery_alerts where user_id=:u",u=world.ids[i])]
    assert len(keys)==len(set(keys)) and sum("DevOps" in n[1] and n[0]!="Deadline soon" for n in notes(world,i))<=1


def test_employer_fields(world):
    details = dict(employment="internship",mode="onsite",salary_min=12000,salary_max=15000,currency="INR",period="month",graduation_from=2027)
    j = world.post("Structured Internship",1,type="Internship",location="Thane",salary="",skills=["Java"],details=details)
    assert j["facts"]["pay"]=="₹12,000 to ₹15,000 per month" and j["details"]["graduation_from"]==2027 and j["facts"]["sources"]["mode"]=="employer"
    # Later text replaces the structured fields it contradicts, and only those.
    out = world.req("PUT",f"/jobs/{j['id']}",dict(salary="₹20,000 per month"),2)
    assert out["facts"]["monthly_min"]==20000 and out["facts"]["mode"]=="onsite" and out["details"]["salary_min"] is None
    # Sending an unchanged field again, as an edit form does, changes nothing.
    out = world.req("PUT",f"/jobs/{j['id']}",dict(title="Structured Internship",location="Thane"),2)
    assert out["details"]["mode"]=="onsite"
    for bad in (dict(salary_min=9,salary_max=3,currency="INR",period="month"),dict(salary_min=9),dict(mode="moon"),dict(years_min=4,years_max=2)):
        assert world.client.post("/jobs",json=dict(title="Bad",details=bad),headers=world.headers[2]).status_code==422
    mine = world.req("GET","/jobs",i=2)
    assert next(x for x in mine if x["id"]==j["id"])["details"]["mode"]=="onsite"
    world.req("PUT",f"/jobs/{j['id']}",dict(status="Closed"),4,403)
    world.req("DELETE",f"/jobs/{j['id']}",i=2,status=204)


def test_nothing_private_leaves(world, monkeypatch):
    """With permission only the typed sentence is sent, and employers see no discovery data."""
    from app.services import job_search
    seen = []
    class Fake:
        def generate_json(self, messages, **k):
            seen.append(json.dumps(messages))
            return dict(role=None,skills=[],locations=[])
        def close(self):
            pass
    monkeypatch.setattr(job_search,"build_company_provider",Fake)
    world.req("POST","search",dict(query="python jobs"))
    assert seen==[]
    world.req("POST","search",dict(query="python jobs",allow_ai=True))
    assert len(seen)==1 and "python jobs" in seen[0] and not any(x in seen[0] for x in ("asha","ASHA","Acme","example.com","Pune University"))
    for path in ("/jobs","/applications"):
        assert "discovery" not in json.dumps(world.req("GET",path,i=2)) and "score_parts" not in json.dumps(world.req("GET",path,i=2))


def test_account_closure(world):
    from app.database import SessionLocal
    from app.services import job_alerts
    uid = world.ids[12]
    assert sql("select count(*) from discovery_alerts where user_id=:u",u=uid)[0][0]
    with SessionLocal.begin() as db:
        job_alerts.purge(db,uid)
    for t in ("preferences","collections","saved_jobs","feedback","hidden_companies","views","saved_searches","alerts","watch","feeds"):
        assert sql(f"select count(*) from discovery_{t} where user_id=:u",u=uid)[0][0]==0


@pytest.mark.skipif(os.getenv("DISCOVERY_SCALE")!="1",reason="timing check with 5,000 synthetic listings, run it alone")
def test_scale(world):
    """Timings only. Vectors are copies of real ones with noise, so the index does real work without 5,000 model calls."""
    from time import perf_counter
    import numpy as np
    from sqlalchemy import text
    from app.database import SessionLocal, engine
    from app.services import job_index
    world.sync()
    sql("""insert into jobs(company_id,title,location,type,experience,salary,skills,vacancies,description,status,posted_on)
        select j.company_id,j.title||' '||g,j.location,j.type,j.experience,j.salary,j.skills,1,j.description,'open',now()-(g%90)*interval '1 day'
        from generate_series(1,5000) g join (select *,row_number() over (order by id) n,count(*) over () c from jobs where status='open') j on j.n=g%j.c+1""")
    start = perf_counter()
    with SessionLocal() as db:
        while ids:=job_index.missing(db):
            job_index.refresh(db,ids)
            db.commit()
        indexed = perf_counter()-start
        have = [np.array(json.loads(v)) for v in db.scalars(text("select embedding::text from discovery_job_index where embedding is not null"))]
        rng = np.random.default_rng(1)
        rows = []
        for n,j in enumerate(db.scalars(text("select job from discovery_job_index where embedding is null")).all()):
            v = have[n%len(have)]+rng.normal(0,.02,384)
            rows.append(dict(j=j,v=json.dumps([round(float(x),5) for x in v/np.linalg.norm(v)])))
        db.execute(text("update discovery_job_index set embedding=cast(:v as vector) where job=:j"),rows)
        db.commit()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("analyze"))
    def timed(name, call, times=5):
        out = []
        for n in range(times):
            t = perf_counter()
            call(n)
            out.append(1000*(perf_counter()-t))
        print(f"DISCOVERY scale {name}: median {sorted(out)[times//2]:.0f} ms, slowest {max(out):.0f} ms")
        return sorted(out)[times//2]
    print(f"DISCOVERY scale listings {sql('select count(*) from jobs')[0][0]}, indexed in {indexed:.1f} s")
    fresh = lambda n: (sql("delete from discovery_feeds"),world.req("GET","feed"))
    assert timed("feed computed",fresh)<3000
    assert timed("feed cached",lambda n:world.req("GET","feed"))<1000
    job = sql("select max(id) from jobs where status='open'")[0][0]
    assert timed("details",lambda n:world.req("GET",f"jobs/{job}"))<2000
    timed("section page",lambda n:world.req("GET",f"sections/recent?page={n+1}"))
    timed("simulate",lambda n:world.req("POST",f"jobs/{world.jobs['Python Backend Engineer']}/simulate",dict(prove=["Docker"])))
    assert timed("search",lambda n:world.req("POST","search",dict(query=SENTENCE)))<3000
    timed("plain /jobs",lambda n:world.req("GET","/jobs"))


@pytest.mark.skipif(os.getenv("DISCOVERY_BROWSER")!="1",reason="needs Edge, Playwright and a production build")
def test_browser(world, tmp_path):
    """The whole candidate and employer journey in the built frontend against a real API process. No outside service can be reached."""
    from http.server import ThreadingHTTPServer
    from threading import Thread
    import secrets
    from similarity_browser import Assets, check_browser
    from test_adaptive_learning import CONTRAST
    from test_skill_load import instance
    from app import models as m
    from app.database import SessionLocal
    from app.utils import hash_password
    password = secrets.token_urlsafe(22)
    with SessionLocal.begin() as db:
        for n,role in ((51,"user"),(52,"company")):
            u = m.User(name="Synthetic",email=f"user{n}@recruito.com",role=role,password=hash_password(password),skills=["Python"] if role=="user" else [])
            db.add(u)
            db.flush()
            if role=="company":
                db.add(m.Company(user_id=u.id,name="Browser Company",approved=True))
            else:
                uid = u.id
    shots = Path(os.environ["DISCOVERY_SHOTS"]) if os.getenv("DISCOVERY_SHOTS") else None
    cv = tmp_path/"asha.txt"
    cv.write_text(RESUME,encoding="utf8")

    def verify(login, origin, api):
        page = login(51)
        page.set_default_timeout(15000)
        problems = []
        def watch(p):
            p.on("pageerror",lambda e:problems.append("script error "+str(e)[:200]))
            p.on("dialog",lambda d:d.accept())
        watch(page)
        button = lambda name,**k: page.get_by_role("button",name=name,exact=True,**k)
        shown = lambda text: page.get_by_text(text).first.wait_for()
        def tab(name):
            page.get_by_label("Job sections").get_by_role("button",name=name).click()
        def shoot(name, p=page):
            for dark in (False,True):
                p.evaluate("dark=>document.documentElement.classList.toggle('dark',dark)",dark)
                p.mouse.move(0,0)
                p.wait_for_timeout(300)
                problems.extend(f"{name} shows {w}" for w in ("null","undefined","NaN","[object") if w in " ".join(p.locator("dialog[open], [role=dialog], main").all_inner_texts()))
                problems.extend(name+(" dark " if dark else " light ")+x for x in p.evaluate(CONTRAST.replace("document.querySelector('.max-w-5xl')","document.querySelector('.max-w-5xl')??document.querySelector('form')??document.body")))
                if shots:
                    p.screenshot(path=str(shots/f"{name}-{'dark' if dark else 'light'}.png"),full_page=True)
        page.get_by_role("link",name="Resume",exact=True).click()
        page.locator("input[type=file]").set_input_files(str(cv))
        button("Open asha").wait_for()
        page.get_by_role("link",name="Jobs",exact=True).click()
        page.get_by_role("heading",name="Recommended for You").wait_for()
        page.get_by_role("heading",name="Python Backend Engineer").wait_for()
        assert "Closed Python Job" not in page.locator("body").inner_text() and page.get_by_role("heading",name="Python Backend Engineer").count()==1
        shoot("feed")
        button("Save Python Backend Engineer").click()
        button("Remove from saved: Python Backend Engineer").wait_for()
        button("Details of Python Backend Engineer").click()
        page.get_by_role("heading",name="Why this job").wait_for()
        shown("Not found in this resume.")
        page.get_by_text("How the fit of").click()
        shoot("details")
        page.get_by_label("Plan for Docker").select_option("prove")
        button("Show the effect").click()
        shown("Hypothetical coverage")
        shown("Your skill evidence was not changed")
        shoot("simulator")
        button("Close").click()
        print("DISCOVERY browser feed, details and simulator passed")

        tab("Search")
        button("Use an example").click()
        page.locator("form").get_by_role("button",name="Search",exact=True).click()
        shown("Role: data analyst")
        page.get_by_role("heading",name="Data Analyst Intern").wait_for()
        shown("The listing does not state: pay.")
        shoot("search")
        button("Remove At least ₹15,000 per month").click()
        page.get_by_text("Possible matches with missing information").wait_for(state="detached")
        page.locator("[name=searchname]").fill("Remote analyst")
        button("Save search").click()
        shown("Search saved.")
        for name in ("Data Analyst Intern","Analytics Intern"):
            page.locator("article",has=page.get_by_role("heading",name=name,exact=True)).get_by_label("Compare").check()
        tab("Compare")
        shown("With your weights")
        page.get_by_label("Weight of Pay").fill("5")
        button("Update comparison").click()
        shown("counted as unknown")
        shoot("compare")
        print("DISCOVERY browser search, saved search and comparison passed")

        tab("Saved")
        page.locator("[name=collection]").fill("This week")
        button("Create").click()
        page.get_by_label("Collection of Python Backend Engineer").select_option(label="This week")
        page.get_by_label("Note on Python Backend Engineer").fill("Ask about shifts")
        page.get_by_label("Note on Python Backend Engineer").press("Tab")
        page.wait_for_timeout(600)
        page.get_by_role("heading",name="Recently viewed").wait_for()
        shoot("saved")
        assert sql("select note,collection is not null from discovery_saved_jobs where user_id=:u",u=uid)==[("Ask about shifts",True)]
        tab("Preferences")
        page.locator("[name=roles]").fill("Backend Engineer")
        page.locator("[name=locations]").fill("Pune")
        page.get_by_label("Send me job alerts in RecruitO").check()
        button("Save preferences").click()
        shown("Preferences saved.")
        assert sql("select roles::text from discovery_preferences where user_id=:u",u=uid)[0][0]=='["Backend Engineer"]'
        shoot("preferences")
        for _ in range(20):         # The API process checks alerts by itself.
            tab("Alerts")
            if page.get_by_text("which you saved, closes").count():
                break
            page.wait_for_timeout(1500)
            page.reload()
        shown("which you saved, closes")
        shoot("alerts")
        tab("For you")
        page.get_by_label("Not right for you? DevOps Engineer").click()
        button("Not interested: DevOps Engineer").click()
        button("Details of DevOps Engineer").wait_for(state="detached")
        tab("Saved")
        button("Show DevOps Engineer").click()
        page.get_by_text("Hidden by you").wait_for(state="detached")
        tab("For you")
        page.get_by_role("heading",name="Recommended for You").wait_for()
        page.locator("article",has=page.get_by_role("heading",name="Python Backend Engineer")).get_by_role("button",name="Apply Now").click()
        button("Submit application").click()
        shown("Application submitted!")
        page.get_by_role("heading",name="Python Backend Engineer").wait_for(state="detached")
        print("DISCOVERY browser saved jobs, preferences, alerts, hiding and applying passed")

        page.get_by_role("link",name="Internships",exact=True).click()
        page.get_by_role("heading",name="Explore Internships").wait_for()
        page.get_by_role("heading",name="Internships for You (3)").wait_for()
        names = page.locator("article h3").all_inner_texts()
        assert set(names)=={"Data Analyst Intern","Analytics Intern","Business Analyst Intern"},names
        tab("All listings")
        page.get_by_label("Search listings").wait_for()
        assert set(page.locator("article h3").all_inner_texts())==set(names)
        shoot("internships")
        sql("update jobs set status='closed' where title like '%Intern'")
        page.reload()
        shown("There are no internship listings right now.")          # Full-time jobs never take their place.
        assert page.locator("article").count()==0
        sql("update jobs set status='open' where title like '%Intern'")
        page.set_viewport_size(dict(width=390,height=844))
        page.goto(origin+"/dashboard/jobs")
        page.get_by_role("heading",name="Recommended for You").wait_for()
        for name in ("For you","Search","All listings","Saved","Compare","Alerts","Preferences"):
            tab(name)
            page.wait_for_timeout(600)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),name
            if shots:
                page.screenshot(path=str(shots/f"mobile-{name.replace(' ','-')}.png"))
        page.set_viewport_size(dict(width=1280,height=800))
        # Before the database update the old listings still work.
        page.route("**/discovery/**",lambda r:r.fulfill(status=404,json=dict(detail="Not Found"),headers={"access-control-allow-origin":origin,"access-control-allow-credentials":"true"}))
        page.goto(origin+"/dashboard/jobs")
        shown("will be available after the pending update")
        page.get_by_role("heading",name="Embedded Firmware Engineer").wait_for()
        assert page.get_by_role("button",name="Apply Now").count()
        page.unroute("**/discovery/**")
        print("DISCOVERY browser internships, mobile and pending update passed")

        firm = login(52,company=True)
        firm.set_default_timeout(15000)
        watch(firm)
        firm.goto(origin+"/company/job-postings")
        firm.get_by_role("button",name="Create Job").click()
        firm.locator("[name=title]").fill("Support Intern")
        firm.locator("[name=skills]").fill("Excel, SQL")
        firm.locator("[name=low]").fill("12000")
        firm.locator("form").get_by_role("button",name="Create Job").click()
        firm.get_by_text("Choose whether the pay is per hour, month or year.").wait_for()
        firm.locator("[name=period]").select_option("month")
        firm.locator("[name=employment]").select_option("internship")
        firm.locator("[name=mode]").select_option("remote")
        firm.locator("textarea[name=description]").fill("Help customers with orders.")
        shoot("employer-form",firm)
        firm.locator("form").get_by_role("button",name="Create Job").click()
        firm.get_by_role("heading",name="Support Intern").click()
        firm.get_by_text("₹12,000 per month").wait_for()
        assert sql("select j.type,j.salary,d.mode,d.salary_max from jobs j join discovery_job_details d on d.job=j.id where j.title='Support Intern'")==[("Internship","₹12,000 per month","remote",None)]
        firm.get_by_role("button",name="Edit",exact=True).click()
        assert firm.locator("[name=low]").input_value()=="12000" and firm.locator("[name=mode]").input_value()=="remote"
        firm.locator("[name=high]").fill("15000")
        day = str((datetime.now(timezone.utc)+timedelta(days=9)).date())
        firm.locator("[name=deadline]").fill(day)
        assert firm.locator("[name=zone]").input_value()=="Asia/Kolkata"
        firm.locator("[name=zone]").select_option("America/New_York")
        firm.get_by_role("button",name="Save listing").click()
        firm.get_by_text("₹12,000 - ₹15,000 per month").wait_for()
        firm.get_by_text("11:59").first.wait_for()
        assert "Eastern" in firm.locator("body").inner_text()
        shoot("employer-detail",firm)
        assert sql("select z.timezone,z.day::text from job_deadlines z join jobs j on j.id=z.job where j.title='Support Intern'")==[("America/New_York",day)]
        page.goto(origin+"/dashboard/internships?view=all")
        card = page.locator("article",has=page.get_by_role("heading",name="Support Intern",exact=True))
        card.wait_for()
        assert "Eastern" in card.inner_text() and "your time" in card.inner_text(),card.inner_text()
        if shots:
            page.screenshot(path=str(shots/"deadline.png"))
        # The deadline ends while the page is open. The button is still there, and the server refuses.
        sql("update job_deadlines set closes_at=now()-interval '1 minute' where job=(select id from jobs where title='Support Intern')")
        card.get_by_role("button",name="Apply Now").click()
        button("Submit application").click()
        shown("The application deadline for this job has passed")
        assert sql("select count(*) from applications a join jobs j on j.id=a.job_id where j.title='Support Intern'")[0][0]==0
        page.reload()
        card.get_by_text("Deadline passed").wait_for()
        assert card.get_by_role("button",name="Apply Now").count()==0
        print("DISCOVERY browser employer listing passed")
        assert not problems,problems[:12]

    with ThreadingHTTPServer(("127.0.0.1",0),Assets) as web:
        os.environ["CORS_ORIGINS"] = f"http://127.0.0.1:{web.server_port}"
        setup = f"""
from app.routes import auth_routes, profile, resume_workspace
from app.services import job_requirements, job_search, llm_client
profile.UPLOAD_DIR = resume_workspace.UPLOAD_DIR = {str(tmp_path)!r}
def closed(*a, **k):
    raise llm_client.LLMError("off in tests")
job_requirements.build_company_provider = job_search.build_company_provider = llm_client.generate_json = closed
auth_routes.send_email = lambda *a: None
"""
        with instance(tmp_path,1,setup=setup) as server:
            web.api = str(server.base_url).rstrip("/")
            Thread(target=web.serve_forever,daemon=True).start()
            try:
                check_browser(server,password,None,None,None,None,live=verify)
            except Exception as exc:
                import traceback
                print("DISCOVERY failure",[(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__) if "test_job_discovery" in f.filename],str(exc)[:900])
                raise
            finally:
                web.shutdown()
