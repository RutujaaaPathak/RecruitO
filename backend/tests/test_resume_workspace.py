"""Synthetic only. Run qa_recruitment_data.py --resumes.

One disposable cluster. Applications and uploads are made before the migration, then the
real migration runs over them. Every rule is exercised through the HTTP API.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import re

import pytest
from db_setup import before_practice

from test_resume_intelligence import JOB, RESUME

pytestmark = pytest.mark.skipif(os.getenv("RESUMES_TEST")!="isolated",reason="temporary cluster only")
BASE = "/resume-workspace"


class World:
    def __init__(self, client, headers, ids):
        self.client, self.headers, self.ids = client, headers, ids

    def req(self, method, path, body=None, i=0, status=200, raw=False):
        r = self.client.request(method,path if path.startswith("/") else BASE+("/"+path if path else ""),json=body,headers=self.headers[i])
        assert r.status_code==status,(method,path,r.status_code,r.text[:400])
        return r if raw or not r.content else r.json() if "json" in r.headers.get("content-type","") else r

    def upload(self, i, text=RESUME, name="asha.txt", status=201):
        r = self.client.post("/resume",files={"file":(name,text if isinstance(text,bytes) else text.encode())},headers=self.headers[i])
        assert r.status_code==status,r.text
        return r.json()

    def versions(self, i=0):
        return self.req("GET","",i=i)["versions"]


def sql(statement, **kw):
    from sqlalchemy import text
    from app.database import engine
    with engine.begin() as c:
        r = c.execute(text(statement),kw)
        return r.all() if r.returns_rows else r.rowcount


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
    from app.routes import account_settings, applications, chat, job_ranking, profile, resume_workspace, roadmap, skill_verification
    from app.services import job_requirements, rag_chat, resume_bullets, resume_tailor
    assert (engine.url.host,engine.url.username,engine.url.database)==("127.0.0.1","testonly","postgres")
    new = tuple(m.resume_tables.values())+tuple(m.discovery_tables.values())+tuple(t for x in (m.team_tables,m.talent_tables,m.workflow_tables,m.offer_tables) for t in x.values())
    with engine.begin() as c:
        assert c.scalar(text("select count(*) from pg_tables where schemaname='public'"))==0
        c.execute(text("create extension vector"))
        m.Base.metadata.create_all(c,tables=[t for t in m.Base.metadata.sorted_tables if t not in new])
        before_practice(c)
        seed(c,m.career_tables)
        projects(c,m.project_tables)
        c.execute(text("create table if not exists ranking_history(id serial primary key,job_id int,application_id int,run_id text,model text,version text,position int,score float,created_at timestamptz default now())"))
    cfg = Config("alembic.ini")
    command.stamp(cfg,"0036_project_mentor")
    patch = pytest.MonkeyPatch()
    store = tmp_path_factory.mktemp("uploads")
    patch.setattr(profile,"UPLOAD_DIR",str(store))
    patch.setattr(resume_workspace,"UPLOAD_DIR",str(store))
    def closed(*a, **k):
        raise RuntimeError("No model in tests")
    for module in (job_requirements,resume_bullets,resume_tailor):
        patch.setattr(module,"build_company_provider",closed)
    def quiet(*a):
        raise rag_chat.ChatUnavailable("Chat model is off in tests.")
    patch.setattr(rag_chat,"_gemini_reply",quiet)
    headers, ids = [], []
    with SessionLocal.begin() as db:
        for i,role in enumerate(["user","user","company","admin","company"]+["user"]*9):
            u = m.User(name=f"Test {i}",email=f"resume{i}@example.com",password="disabled",role=role,skills=["Python"] if i==0 else [])
            db.add(u)
            db.flush()
            ids.append(u.id)
            headers.append({"Authorization":"Bearer "+create_access_token(dict(id=u.id,sub=u.email))})
        for owner in (2,4):
            co = m.Company(user_id=ids[owner],name=f"Company {owner}",approved=True)
            db.add(co)
            db.flush()
            if owner==2:
                for n in range(4):
                    db.add(m.Job(company_id=co.id,title=f"Backend Engineer {n}",skills=["Python","PostgreSQL","Docker"],description=JOB,experience="2-4 years",status="open"))
    app = FastAPI()
    for r in (profile,applications,chat,job_ranking,resume_workspace,roadmap,skill_verification,account_settings):
        app.include_router(r.router)
    w = World(TestClient(app),headers,ids)
    w.cfg, w.store = cfg, store
    # Before the update: uploads and applications work as they always did.
    w.upload(5,RESUME.replace("ASHA","OLDER"))
    w.legacy = w.req("POST","/applications",dict(job_id=1),5,201)
    assert "0037_resume_intelligence" in w.req("GET","",i=5,status=503)["detail"]
    assert w.req("GET",f"/applications/{w.legacy['id']}/submission",i=5)["recorded"] is False
    names = [t.name for t in m.Base.metadata.sorted_tables if t not in new]
    def rows():
        with engine.connect() as c:
            return {n:c.scalar(text(f"select md5(coalesce(string_agg(t::text,'|' order by t::text),'')) from \"{n}\" t")) for n in names}
    before = rows()
    command.upgrade(cfg,"head")
    w.same = rows()==before
    yield w
    patch.undo()


def test_migration(world):
    from alembic import command
    from sqlalchemy.exc import IntegrityError
    assert world.same and sql("select count(*) from application_snapshots")[0][0]==0
    uid = world.ids[0]
    vid = sql(f"insert into resume_versions (user_id,name,origin,is_default) values ({uid},'x','builder',true) returning id")[0][0]
    for bad in (f"insert into resume_versions (user_id,name,origin,is_default) values ({uid},'y','builder',true)",f"insert into resume_versions (user_id,name,origin) values ({uid},'y','other')",
                f"update resume_versions set status='archived' where id={vid}",f"insert into resume_revisions (version,number,content,text,digest,reason,issues) values (999,1,'{{}}','','','','[]')"):
        with pytest.raises(IntegrityError):
            sql(bad)
    sql("delete from resume_versions")
    with pytest.raises(RuntimeError):
        command.downgrade(world.cfg,"0036_project_mentor")
    print("RESUMES migration, constraints and unchanged rows passed")


def test_legacy_application_is_not_invented(world):
    app = world.legacy["id"]
    view = world.req("GET",f"/applications/{app}/submission",i=5)
    assert view["recorded"] is False and "does not guess" in view["notice"] and "resume" not in view
    # My Applications: one request, the candidate's own rows only, and the older application says which resume it used.
    mine = world.req("GET","/applications/matches",i=5)
    assert {r["application_id"] for r in mine}=={r["id"] for r in world.req("GET","/applications",i=5)}
    assert next(r for r in mine if r["application_id"]==app)["basis"]=="current" and all(r["skills"] for r in mine if r["ats_score"] is not None)
    assert {r["application_id"] for r in world.req("GET","/applications/matches?meaning=true",i=5)}=={r["application_id"] for r in mine}
    world.req("GET","/applications/matches",i=2,status=403)
    gap = world.req("GET",f"/applications/{app}/skill-gap",i=5)
    assert gap["basis"]=="current" and "before submitted resumes were recorded" in gap["basis_note"]
    assert world.req("GET",f"/applications/{app}",i=5)["match_score"]==world.legacy["match_score"]
    # The earlier upload becomes a version, and the application still has no snapshot.
    v, = world.versions(5)
    assert v["default"] and v["origin"]=="upload" and v["file"] and not sql("select 1 from application_snapshots where application=:a",a=app)


def test_access_and_isolation(world):
    v, = world.versions(5)
    assert world.client.get(BASE).status_code==401
    for i in (2,3):
        world.req("GET","",i=i,status=403)
    r = world.req("GET",f"versions/{v['id']}",i=5,raw=True)
    assert r.headers["cache-control"]=="private, no-store"
    content = r.json()["content"]
    tid = world.req("POST","targets",dict(job=1),5,201)["id"]
    lid = world.req("POST","tailorings",dict(version=v["id"],target=tid),5,201)
    fid = world.req("POST","facts",dict(text="Cut report time to 2 minutes"),5,201)["id"]
    path = f"versions/{v['id']}"
    for method,p,body in (("GET",path,None),("PUT",path,dict(content=content,current=1)),("PATCH",path,dict(name="mine")),("DELETE",path,None),("POST",path+"/duplicate",None),("POST",path+"/restore",dict(number=1,current=1)),
            ("GET",path+"/analysis",None),("GET",path+"/export",None),("GET",path+"/original",None),("GET",path+"/revisions/1",None),("DELETE",f"targets/{tid}",None),("DELETE",f"facts/{fid}",None),
            ("GET",f"tailorings/{lid['id']}",None),("POST",f"tailorings/{lid['id']}/simulate",None),("POST",f"tailorings/{lid['id']}/apply",dict(name="x")),("POST",f"tailorings/{lid['id']}/discard",None),
            ("PUT",f"tailorings/{lid['id']}/suggestions/{lid['suggestions'][0]['id']}",dict(decision="accepted")),("POST","match",dict(version=v["id"],target=tid)),("POST","compare",dict(versions=[v["id"]],target=tid)),
            ("POST","tailorings",dict(version=v["id"],target=tid)),("POST","bullets",dict(version=v["id"],item="x",bullets=[0]))):
        assert world.req(method,p,body,1,404)["detail"]
    world.req("POST","/applications",dict(job_id=2,resume_version_id=v["id"]),1,404)
    assert world.versions(1)==[] and world.req("GET","evidence",i=1)["facts"]==[]
    assert not sql("select 1 from applications where user_id=:u",u=world.ids[1])
    print("RESUMES ownership and isolation passed")


def test_versions(world):
    world.upload(6)
    v, = world.versions(6)
    d = world.req("GET",f"versions/{v['id']}",i=6)
    assert d["content"]["contact"]["name"]=="ASHA TEST" and d["issues"]==[] and d["name"]=="asha"
    c = d["content"]
    c["contact"]["headline"] = "Platform Developer"
    two = world.req("PUT",f"versions/{v['id']}",dict(content=c,current=1),6)
    assert two["current"]==2 and world.req("PUT",f"versions/{v['id']}",dict(content=c,current=1),6,409)
    assert world.req("PUT",f"versions/{v['id']}",dict(content=c,current=2),6)["current"]==2         # Nothing changed.
    assert world.req("GET",f"versions/{v['id']}/revisions/1",i=6)["content"]["contact"]["headline"]=="Backend Developer"
    back = world.req("POST",f"versions/{v['id']}/restore",dict(number=1,current=2),6)
    assert back["current"]==3 and back["content"]["contact"]["headline"]=="Backend Developer" and [h["number"] for h in back["history"]]==[3,2,1]
    copy = world.req("POST",f"versions/{v['id']}/duplicate",i=6,status=201)
    assert copy["name"]=="asha copy" and not copy["default"] and copy["parent"]==v["id"] and not copy["file"]
    copy["content"]["contact"]["name"] = "Changed Copy"
    world.req("PUT",f"versions/{copy['id']}",dict(content=copy["content"],current=1),6)
    assert world.req("GET",f"versions/{v['id']}",i=6)["content"]["contact"]["name"]=="ASHA TEST"
    assert world.req("PATCH",f"versions/{copy['id']}",dict(name="asha",default=True,template="modern"),6)["name"]=="asha (2)"
    assert [x["default"] for x in world.versions(6)]==[True,False]
    world.req("PATCH",f"versions/{copy['id']}",dict(status="archived"),6)
    rows = {x["id"]:x for x in world.versions(6)}
    assert rows[v["id"]]["default"] and not rows[copy["id"]]["default"] and rows[copy["id"]]["status"]=="archived"
    world.req("POST","/applications",dict(job_id=1,resume_version_id=copy["id"]),6,409)
    r = world.req("GET",f"versions/{v['id']}/original",i=6,raw=True)
    assert r.content==RESUME.encode() and "attachment" in r.headers["content-disposition"]
    bad = dict(c,sections=c["sections"]+[dict(c["sections"][0])])
    world.req("PUT",f"versions/{v['id']}",dict(content=bad,current=3),6,422)
    world.req("PUT",f"versions/{v['id']}",dict(content=dict(c,script="x"),current=3),6,422)
    # A newer upload becomes the default, as before. The old one stays.
    world.upload(6,RESUME.replace("ASHA","NEWER"),"new.txt")
    top = world.versions(6)[0]
    assert top["name"]=="new" and top["default"] and len(world.versions(6))==3
    files = len(list(world.store.iterdir()))
    world.req("DELETE",f"versions/{top['id']}",i=6,status=204)
    assert len(list(world.store.iterdir()))==files-1 and world.versions(6)[0]["default"]
    assert world.client.get("/resume",headers=world.headers[6]).json()["original_filename"]=="asha.txt"
    world.client.delete("/resume",headers=world.headers[6])
    kept = {x["id"]:x for x in world.versions(6)}
    assert not kept[v["id"]]["file"] and world.req("GET",f"versions/{v['id']}/original",i=6,status=404)      # Edited, so only the file is gone.
    print("RESUMES versions, history, restore, default and deletion passed")


def test_uploads(world):
    from app.services import resume_export, resume_structure as structure
    content = structure.parse(RESUME)
    for kind in ("pdf","docx"):
        world.upload(7,resume_export.render(content,kind,"classic"),f"cv.{kind}")
    texts = [structure.text(world.req("GET",f"versions/{v['id']}",i=7)["content"]) for v in world.versions(7)]
    assert texts==[structure.text(content)]*2
    for name,data in (("x.pdf",b"not a pdf"),("x.exe",b"MZ"),("x.docx",b"PK broken"),("x.txt",b""),("x.pdf",b"%PDF-1.4\n"+b"0"*(5*1024*1024+5))):
        world.upload(7,data,name,400)
    assert len(world.versions(7))==2


def test_builder_export_and_analysis(world):
    v = world.req("POST","versions",dict(name="From scratch"),0,201)
    kinds = [s["kind"] for s in v["content"]["sections"]]
    assert v["default"] and kinds==["summary","education","skills","experience","projects","certifications"] and v["content"]["contact"]["email"]=="resume0@example.com"
    from app.services import resume_structure as structure
    c = structure.parse(RESUME)
    c["sections"].reverse()
    v = world.req("PUT",f"versions/{v['id']}",dict(content=c,current=1),0)
    assert [s["kind"] for s in v["content"]["sections"]][0]=="custom"
    from app.services.resume_parser import extract_text_from_bytes
    for kind in ("pdf","docx"):
        for template in ("classic","modern","compact"):
            r = world.req("GET",f"versions/{v['id']}/export?kind={kind}&template={template}",raw=True)
            assert structure.words(extract_text_from_bytes(r.content,kind))==structure.words(structure.text(v["content"]))
            assert f"From-scratch.{kind}" in r.headers["content-disposition"] and r.headers["cache-control"]=="private, no-store"
    a = world.req("GET",f"versions/{v['id']}/analysis")
    assert a["known"]>=20 and a==world.req("GET",f"versions/{v['id']}/analysis") and any(s["name"]=="fastapi" and s["used"] for s in a["skills"])
    c["contact"]["name"] = "आशा"
    world.req("PUT",f"versions/{v['id']}",dict(content=c,current=2),0)
    assert "DOCX" in world.req("GET",f"versions/{v['id']}/export?kind=pdf",status=422)["detail"]
    assert world.req("POST","versions",dict(name="Blank",source="blank"),0,201)["content"]["sections"]==[]


def test_matching(world):
    world.upload(8)
    v, = world.versions(8)
    t = world.req("POST","targets",dict(job=1),8,201)
    assert t["title"]=="Backend Engineer 0" and t["company"]=="Company 2" and t["requirements"]
    assert world.req("POST","targets",dict(job=1),8,201)["id"]==t["id"]
    m = world.req("POST","match",dict(version=v["id"],target=t["id"]),8)
    states = {r["text"]:r["state"] for r in m["requirements"]}
    assert states["Python"]=="demonstrated" and states["Docker"]=="missing" and states["AWS or Azure"]=="listed"
    assert m["learning"]["docker"]["topic"]=="Docker" and m["learning"]["docker"]["projects"] and "chance" in m["notice"]
    assert m==world.req("POST","match",dict(version=v["id"],target=t["id"]),8)
    assert sql("select count(*) from resume_matches m join resume_revisions r on r.id=m.revision join resume_versions v on v.id=r.version where v.user_id=:u",u=world.ids[8])[0][0]==1
    outside = world.req("POST","targets",dict(title="Data role",description="Requirements:\n- Python and Spark are required for this position."),8,201)
    assert outside["job"] is None and {r["text"] for r in outside["requirements"]}=={"Python","Apache Spark"}
    ai = world.req("POST","targets",dict(title="Data role",description="Requirements:\n- Python and Spark are required for this position.",allow_ai=True),8,201)
    assert "not available" in ai["notice"] and ai["id"]==outside["id"]
    world.req("POST","targets",dict(title="x",description="short"),8,422)
    world.req("POST","targets",dict(job=999),8,404)
    d = world.req("POST",f"versions/{v['id']}/duplicate",i=8,status=201)
    skills = next(s for s in d["content"]["sections"] if s["kind"]=="projects")
    skills["items"][0]["bullets"].append("Packaged the client as a Docker image.")
    world.req("PUT",f"versions/{d['id']}",dict(content=d["content"],current=1),8)
    order = world.req("POST","compare",dict(versions=[v["id"],d["id"]],target=t["id"]),8)
    assert order[0]["id"]==d["id"] and order[0]["evidenced"]==order[1]["evidenced"]+1
    print("RESUMES matching, targets, caching and comparison passed")


def test_application_history_is_frozen(world):
    i = 9
    world.upload(i)
    v, = world.versions(i)
    app = world.req("POST","/applications",dict(job_id=2,resume_version_id=v["id"]),i,201)
    paths = [f"/applications/{app['id']}/{p}" for p in ("submission","skill-gap","semantic-match","retrieved-chunks","career-recommendations")]
    before = [world.req("GET",p,i=i) for p in paths]
    sub = before[0]
    assert sub["recorded"] and sub["resume"]["text"]==RESUME and sub["job"]["skills"]==["Python","PostgreSQL","Docker"] and sub["job"]["description"]==JOB
    assert sub["ats"]==app["match_score"] and sub["algorithm"] and sub["analysis"]["requirements"] and before[1]["basis"]=="submitted"
    assert datetime.fromisoformat(sub["submitted"]).astimezone(timezone.utc).replace(tzinfo=None)==datetime.fromisoformat(app["created_at"]) and abs((datetime.fromisoformat(sub["submitted"])-datetime.now(timezone.utc)).total_seconds())<300
    # Everything the candidate and the employer can change afterwards.
    world.upload(i,"Someone else\nSkills\nCooking","other.txt")
    c = world.req("GET",f"versions/{v['id']}",i=i)["content"]
    c["contact"]["name"] = "Edited Later"
    world.req("PUT",f"versions/{v['id']}",dict(content=c,current=1),i)
    sql("update jobs set description='Changed', title='Changed', skills='[\"COBOL\"]' where id=2")
    assert [world.req("GET",p,i=i) for p in paths]==before
    company = [world.req("GET",p,i=2) for p in paths]
    assert company==before
    for other in (1,4):
        for p in paths:
            world.req("GET",p,i=other,status=403)
    for x in world.versions(i):
        world.req("DELETE",f"versions/{x['id']}",i=i,status=204)
    assert [world.req("GET",p,i=i) for p in paths]==before
    assert sql("select revision from application_snapshots where application=:a",a=app["id"])[0][0] is None
    assert "Cooking" not in str(before) and world.req("GET",f"/applications/{app['id']}",i=i)["match_score"]==app["match_score"]
    # Ranking and verification for the employer read the submitted copy too.
    from app.database import SessionLocal
    from app import models as m
    from app.routes.job_ranking import application_resume
    with SessionLocal() as db:
        texts = dict(db.query(m.Application.id,application_resume(db)).all())
    assert texts[app["id"]]==RESUME and texts[world.legacy["id"]].startswith("OLDER")
    print("RESUMES submitted applications stay unchanged")


def test_applying(world):
    i = 10
    none = world.req("POST","/applications",dict(job_id=3),i,201)
    view = world.req("GET",f"/applications/{none['id']}/submission",i=i)
    assert none["match_score"] is None and view["recorded"] and view["resume"] is None and view["analysis"] is None
    world.upload(i)         # A later upload must not appear in the earlier application.
    for p in ("skill-gap","semantic-match","retrieved-chunks","career-recommendations"):
        world.req("GET",f"/applications/{none['id']}/{p}",i=i,status=404)
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda _:world.client.post("/applications",json=dict(job_id=4),headers=world.headers[i]).status_code,range(4)))
    assert sorted(codes)==[201,409,409,409] and sql("select count(*) from application_snapshots s join applications a on a.id=s.application where a.user_id=:u",u=world.ids[i])[0][0]==2
    assert world.versions(i)[0]["applications"]==1


def test_ai_needs_consent(world, monkeypatch):
    from app.services import llm_client
    calls = []
    def fake(prompt, **k):
        calls.append(prompt)
        raise llm_client.LLMError("off")
    monkeypatch.setattr(llm_client,"generate_json",fake)
    app = next(a for a in world.req("GET","/applications",i=5))["id"]
    path = f"/applications/{app}/career-recommendations"
    assert "only when the candidate allows it" in world.req("GET",path,i=5)["notice"] and not calls
    world.req("GET",path+"?allow_ai=true",i=2)
    assert not calls                # An employer cannot allow it for the candidate.
    world.req("GET",path+"?allow_ai=true",i=5)
    assert len(calls)==1


def finished_project(world, i):
    """A completed project with attributed code evidence, stored the way the analyzer stores it."""
    from app.database import SessionLocal
    from app.services import project_report
    from sqlalchemy import insert
    from app.models import project_tables as P
    spec = dict(problem="Support staff cannot see stock levels.",level="Beginner",hours=5,family="backend",stack=["FastAPI"],datasets=[],extensions=[],interview="",functional=[],technical=[],architecture="",skills=[])
    with SessionLocal.begin() as db:
        return db.execute(insert(P["projects"]).values(user_id=world.ids[i],title="Stock Service",origin="custom",status="completed",spec=spec,finished=datetime(2025,3,1,tzinfo=timezone.utc)).returning(P["projects"].c.id)).scalar()


def test_tailoring(world, monkeypatch):
    from app.services import resume_evidence
    i = 11
    world.upload(i)
    v, = world.versions(i)
    pid = finished_project(world,i)
    real = resume_evidence.project_report.portfolio
    def portfolio(db, uid, p):
        out = real(db,uid,p)
        out["sections"] = [dict(key="bullets",label="Bullets",items=[dict(text="Built validated backend endpoints in Python for Stock Service.",status="evidenced",evidence="me/stock/api.py, lines 1 to 20, commit abc"),
            dict(text="The repository contains automated tests for the project. State your own part before using this.",status="reported",evidence="me/stock/test.py")]),
            dict(key="stack",label="Stack",items=[dict(text="Used in code: Docker.",status="evidenced",evidence="Dockerfile")])]
        return out
    monkeypatch.setattr(resume_evidence.project_report,"portfolio",portfolio)
    t = world.req("POST","targets",dict(job=1),i,201)
    s = world.req("POST","tailorings",dict(version=v["id"],target=t["id"],allow_ai=True),i,201)
    assert "not available" in s["notes"]["ai"] and all(x["evidence"] and x["decision"]=="pending" for x in s["suggestions"])
    kinds = {x["kind"] for x in s["suggestions"]}
    assert {"bullet","remove_repeat","add_project","spelling","summary"}<=kinds
    assert "Kubernetes" in {g["requirement"] for g in s["notes"]["gaps"]} and "Kubernetes" not in "".join(x["after"] for x in s["suggestions"])
    world.req("POST",f"tailorings/{s['id']}/apply",dict(name="x"),i,422)
    path = f"tailorings/{s['id']}/suggestions/"
    pick = lambda k: next(x for x in s["suggestions"] if x["kind"]==k)
    world.req("PUT",path+str(pick("bullet")["id"]),dict(decision="accepted"),i)
    world.req("PUT",path+str(pick("remove_repeat")["id"]),dict(decision="rejected"),i)
    out = world.req("PUT",path+str(pick("summary")["id"]),dict(decision="accepted",edited="Backend developer who led 12 people."),i)
    warned = next(x for x in out["suggestions"] if x["kind"]=="summary")["warnings"]
    assert any("12" in w for w in warned) and any("leadership" in w for w in warned)
    world.req("PUT",path+str(pick("remove_repeat")["id"]),dict(decision="accepted",edited="x"),i,422)
    world.req("PUT",path+str(pick("summary")["id"]),dict(decision="accepted"),i)
    sim = world.req("POST",f"tailorings/{s['id']}/simulate",i=i)
    assert sim["after"]["evidenced"]==sim["before"]["evidenced"] and "do not add a skill" in sim["explanation"] and "Docker" in sim["gaps"]
    world.req("PUT",path+str(pick("add_project")["id"]),dict(decision="accepted"),i)
    more = world.req("POST",f"tailorings/{s['id']}/simulate",i=i)
    assert more["after"]["evidenced"]>sim["after"]["evidenced"] and any(m["text"]=="Docker" and m["after"]=="demonstrated" for m in more["moves"])
    new = world.req("POST",f"tailorings/{s['id']}/apply",dict(name="Tailored"),i,201)
    from app.services import resume_structure as structure
    text = structure.text(new["content"])
    assert "Tested the order service with pytest." in text and "Stock Service" in text and text.count("Built REST endpoints")==2 and "Kubernetes" not in text
    assert new["origin"]=="tailored" and new["parent"]==v["id"] and not new["default"] and "State your own part" not in text
    old = world.req("GET",f"versions/{v['id']}",i=i)
    assert old["current"]==1 and "Responsible for testing" in structure.text(old["content"])
    world.req("PUT",path+str(pick("bullet")["id"]),dict(decision="rejected"),i,409)
    assert world.req("GET",f"tailorings/{s['id']}",i=i)["result"]==new["id"] and [x["status"] for x in world.req("GET","tailorings",i=i)]==["applied"]

    b = world.req("POST","bullets",dict(format="xyz",project=pid,statements=[0,1],result="cut lookups to 2 s",measure="a timer",remember=True,allow_ai=True),i)
    assert [d["text"] for d in b["drafts"]]==["Cut lookups to 2 s, as measured by a timer, by building validated backend endpoints in Python."] and b["notice"] and b["drafts"][0]["evidence"][0]["source"]=="Checked project"
    assert "Authorship" in world.req("POST","bullets",dict(project=pid,statements=[1]),i,422)["detail"]
    e = world.req("GET","evidence",i=i)
    assert e["facts"][0]["text"]=="cut lookups to 2 s" and e["projects"][0]["statements"][1]["state"]=="unconfirmed"
    built = world.req("POST","versions",dict(name="With project",projects=[pid]),i,201)
    entry = next(s for s in built["content"]["sections"] if s["kind"]=="projects")["items"][0]
    assert entry["bullets"]==["Built validated backend endpoints in Python.","cut lookups to 2 s"] and entry["end"]=="Mar 2025"
    print("RESUMES tailoring, simulator, bullets and builder import passed")


def test_coach(world):
    i = 12
    world.upload(i)
    v, = world.versions(i)
    ask = lambda text,**k: world.req("POST","/chat",dict(message=text,**k),i)
    first = ask("Which resume version should I use for this job?")
    assert "I need a job" in first["message"]["content"]
    app = world.req("POST","/applications",dict(job_id=1),i,201)["id"]
    for text,word in (("Why is my resume unsuitable for this job?","mandatory requirements"),("Which mandatory requirements are missing?","Docker is missing"),("Which project should I highlight?","Order Reports"),
                      ("What should I learn before applying for this role?","Docker (mandatory)"),("How can I improve my professional summary?","Your summary now"),("Which resume version should I use?","I compared 1 version")):
        r = ask(text,application_id=app)
        content = r["message"]["content"]
        assert word in content and content.startswith("From your resume"),(text,content[:300])
        cited = {int(n) for n in re.findall(r"\[(\d+)\]",content)}
        assert cited=={s["chunk_index"] for s in r["sources"]} and r["generated_by"]=="fallback",text
    assert world.client.post("/chat",json=dict(message="How should I prepare for interviews?"),headers=world.headers[i]).status_code==503        # Other questions behave as before.
    print("RESUMES coach answers and citations passed")


def test_account_closure(world, monkeypatch):
    """Through the real endpoint. Only the password and two-factor check is replaced."""
    from app.routes import account_security
    monkeypatch.setattr(account_security,"recheck",lambda *a:dict(secret="x"))
    monkeypatch.setattr(account_security,"consume",lambda *a:None)
    i = 12
    u = world.ids[i]
    app = sql("select id from applications where user_id=:u",u=u)[0][0]
    assert sql("select resume_text from application_snapshots where user_id=:u",u=u)[0][0]
    world.req("POST","/settings/delete-account",dict(confirmation="DELETE",password="synthetic",code="123456"),i)
    for name in ("versions","targets","tailorings","facts"):
        assert not sql(f"select 1 from resume_{name} where user_id=:u",u=u),name
    row, = sql("select resume_text,content,analysis,job_title from application_snapshots where user_id=:u",u=u)
    assert row[0] is None and row[1] is None and row[2] is None and row[3]
    assert world.versions(6)            # Other candidates keep theirs.
    seen = world.client.get(f"/applications/{app}/submission",headers=world.headers[2])
    assert seen.status_code in (403,404) or seen.json()["resume"] is None


@pytest.mark.skipif(os.getenv("RESUMES_BROWSER")!="1",reason="needs Edge, Playwright and a production build")
def test_browser(world, tmp_path):
    """The whole workflow in the built frontend against a real API process. No outside service can be reached."""
    from http.server import ThreadingHTTPServer
    from threading import Thread
    import secrets
    from similarity_browser import Assets, check_browser
    from test_adaptive_learning import CONTRAST
    from test_skill_load import instance
    from app import models as m
    from app.database import SessionLocal
    from app.services import resume_structure as structure
    from app.services.resume_parser import extract_text_from_bytes
    from app.utils import hash_password
    password = secrets.token_urlsafe(22)
    sql("update jobs set description=:d, title='Backend Engineer 1', skills='[\"Python\",\"PostgreSQL\",\"Docker\"]' where id=2",d=JOB)
    with SessionLocal.begin() as db:
        user = m.User(name="Synthetic",email="user41@recruito.com",role="user",password=hash_password(password),skills=["Python"])
        db.add(user)
        db.flush()
        uid = user.id
    shots = Path(os.environ["RESUMES_SHOTS"]) if os.getenv("RESUMES_SHOTS") else None
    cv, store = tmp_path/"asha.txt", tmp_path/"uploads"
    cv.write_text(RESUME,encoding="utf8")
    store.mkdir()

    def verify(login, origin, api):
        page = login(41)
        page.set_default_timeout(15000)
        problems = []
        page.on("pageerror",lambda e:problems.append("script error "+str(e)[:200]))
        page.on("dialog",lambda d:d.accept())
        button = lambda name,**k: page.get_by_role("button",name=name,exact=True,**k)
        shown = lambda text: page.get_by_text(text).first.wait_for()
        def tab(name, nav="Resume sections"):
            page.get_by_label(nav).get_by_role("button",name=name,exact=True).click()
        def shoot(name):
            for dark in (False,True):
                page.evaluate("dark=>document.documentElement.classList.toggle('dark',dark)",dark)
                page.mouse.move(0,0)
                page.wait_for_timeout(300)
                problems.extend(f"{name} shows {w}" for w in ("null","undefined","NaN","[object") if w in page.locator("dialog[open], .max-w-5xl").first.inner_text())
                problems.extend(name+(" dark " if dark else " light ")+x for x in page.evaluate(CONTRAST))
                if shots:
                    page.screenshot(path=str(shots/f"{name}-{'dark' if dark else 'light'}.png"),full_page=True)
        page.get_by_role("link",name="Resume",exact=True).click()
        shown("You have no resume yet")
        page.locator("input[type=file]").set_input_files(str(cv))
        button("Open asha").click()
        preview = page.get_by_label("Resume preview")
        preview.get_by_text("ASHA TEST").wait_for()
        page.get_by_label("Headline").fill("Platform Developer")
        preview.get_by_text("Platform Developer").wait_for()
        page.get_by_role("button",name="Move Projects up").click()
        shown("You have unsaved changes.")
        shoot("builder")
        button("Save changes").click()
        shown("All changes are saved.")
        page.get_by_label("Template").select_option("modern")
        page.wait_for_timeout(500)
        for kind in ("PDF","DOCX"):
            with page.expect_download() as d:
                button("Download "+kind).click()
            text = extract_text_from_bytes(Path(d.value.path()).read_bytes(),kind.lower())
            assert "Platform Developer" in text and "pytest" in text and d.value.suggested_filename=="asha."+kind.lower()
        tab("Analysis","Resume workspace")
        shown("General resume quality")
        page.get_by_text("to improve").first.click()
        shoot("analysis")
        tab("History","Resume workspace")
        button("View edit 1").click()
        page.get_by_label("Resume preview").get_by_text("Backend Developer",exact=True).wait_for()
        button("Restore edit 1").click()
        shown("Edit 1 is restored.")
        shoot("history")
        print("RESUMES browser upload, builder, preview, exports, analysis and history passed")

        tab("Job match")
        page.get_by_role("combobox",name="Job",exact=True).select_option("paste")
        page.locator("[name=role]").fill("Backend Engineer")
        page.locator("textarea[name=description]").fill(JOB)
        button("Check match").click()
        shown("Genuine gaps")
        assert "Kubernetes" in page.locator("body").inner_text()
        page.get_by_text("Why",exact=True).first.click()
        shoot("match")
        button("Tailor this resume").click()
        button("Suggest changes for the checked job").click()
        row = page.locator("li",has=page.get_by_role("heading",name="Bullet wording")).first
        row.get_by_text("Tested the order service with pytest.").first.wait_for()
        row.get_by_role("button",name="Edit",exact=True).click()
        row.get_by_label("Edit suggestion").fill("Tested the order service with pytest for 900 users.")
        row.get_by_role("button",name="Accept edited text").click()
        shown("Your edit says more than your evidence")
        shoot("tailor")
        row.get_by_role("button",name="Edit",exact=True).click()
        row.get_by_label("Edit suggestion").fill("Tested the order service with pytest.")
        row.get_by_role("button",name="Accept edited text").click()
        page.get_by_text("Your edit says more than your evidence").wait_for(state="detached")
        button("Show before and after").click()
        shown("They do not add a skill.")
        shoot("simulator")
        page.locator("[name=version]").fill("For backend jobs")
        button("Create new version").click()
        page.get_by_role("heading",name="For backend jobs").wait_for()
        page.get_by_label("Resume preview").get_by_text("Tested the order service with pytest.").wait_for()
        print("RESUMES browser job match, tailoring, warnings and simulator passed")

        tab("Bullet generator")
        page.get_by_label("Resume version").select_option(label="For backend jobs")
        page.get_by_label("Resume entry").select_option(label="Order Reports")
        page.get_by_label("Wrote SQL reports for weekly orders.").check()
        page.get_by_label("Format").select_option("xyz")
        page.locator("[name=result]").fill("cut report time to 2 minutes")
        page.locator("[name=measure]").fill("the job log")
        button("Create drafts").click()
        draft = page.get_by_label("Draft 1")
        draft.wait_for()
        assert draft.input_value()=="Cut report time to 2 minutes, as measured by the job log, by writing SQL reports for weekly orders."
        shoot("bullets")
        button("Replace the original bullet").click()
        shown("Saved in For backend jobs")
        tab("My resumes")
        shoot("versions")

        page.get_by_role("link",name="Browse Jobs").or_(page.get_by_role("link",name="Jobs",exact=True)).first.click()
        page.get_by_role("heading",name="Backend Engineer 1").locator("xpath=ancestor::article").get_by_role("button",name="Apply Now").click()
        page.get_by_label("Resume to send").select_option(label="For backend jobs")
        button("Check match first").click()
        shown("Mandatory requirements")
        shoot("apply")
        button("Submit application").click()
        shown("Application submitted!")
        page.get_by_role("link",name="Applications").first.click()
        button("Details and next steps").click()
        button("What you submitted").click()
        page.get_by_text("Resume: For backend jobs").click()
        shown("Cut report time to 2 minutes, as measured by the job log")
        button("Get recommendations").click()
        shown("Built-in rules")
        assert sql("select count(*) from application_snapshots where user_id=:u",u=uid)[0][0]==1
        print("RESUMES browser bullets, apply with a chosen resume and submission record passed")

        page.goto(origin+"/dashboard/resume")
        shown("used in 1 application")
        page.set_viewport_size(dict(width=390,height=844))
        def fits(name):
            page.wait_for_timeout(700)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),name
            if shots:
                page.screenshot(path=str(shots/f"mobile-{name.replace(' ','-')}.png"))
        for name in ("My resumes","Job match","Tailor","Bullet generator"):
            tab(name)
            fits(name)
        tab("My resumes")
        button("Open For backend jobs").click()
        for name in ("Edit","Analysis","History"):
            tab(name,"Resume workspace")
            fits(name)
        page.set_viewport_size(dict(width=1280,height=800))
        page.route("**/resume-workspace",lambda r:r.abort())
        page.goto(origin+"/dashboard/resume")
        page.get_by_role("alert").get_by_text("Retry").wait_for()
        page.unroute("**/resume-workspace")
        page.get_by_role("alert").get_by_text("Retry").click()
        button("Open For backend jobs").wait_for()
        page.get_by_role("link",name="Ask the resume coach").click()
        button("Which mandatory requirements are missing?").click()
        page.get_by_text("From your resume").or_(page.get_by_text("I need a job")).first.wait_for()
        print("RESUMES browser mobile, retry and coach passed")
        assert not problems,problems[:12]

    with ThreadingHTTPServer(("127.0.0.1",0),Assets) as web:
        os.environ["CORS_ORIGINS"] = f"http://127.0.0.1:{web.server_port}"
        setup = f"""
from app.routes import profile, resume_workspace
from app.services import job_requirements, llm_client, rag_chat, resume_bullets, resume_tailor
profile.UPLOAD_DIR = resume_workspace.UPLOAD_DIR = {str(store)!r}
def closed(*a, **k):
    raise llm_client.LLMError("off in tests")
def quiet(*a, **k):
    raise rag_chat.ChatUnavailable("off in tests")
for x in (job_requirements,resume_bullets,resume_tailor):
    x.build_company_provider = closed
llm_client.generate_json, rag_chat._gemini_reply = closed, quiet
"""
        with instance(tmp_path,1,setup=setup) as server:
            web.api = str(server.base_url).rstrip("/")
            Thread(target=web.serve_forever,daemon=True).start()
            try:
                check_browser(server,password,None,None,None,None,live=verify)
            except Exception as exc:
                import traceback
                print("RESUMES browser failure",str(exc).replace("\n"," ")[:600],[f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename==__file__])
                raise
            finally:
                web.shutdown()
