"""Synthetic only. Run qa_recruitment_data.py --roadmap."""
from datetime import date,timedelta
import os
import pytest
from app.services.roadmap_schedule import schedule,order_topics
from app.services.roadmap_analysis import key
from app.services import roadmap_coach as coach
from app.roadmap_catalog_v1 import records


def test_learning_sources(monkeypatch):
    from app.services import learning_sources as src
    class Fake:
        def __init__(self, **kwargs):
            assert kwargs["headers"]["X-Goog-Api-Key"]=="synthetic"
        def __enter__(self):
            return self
        def __exit__(self,*args):
            pass
        def get(self,path,params):
            if path=="search":
                assert params["relevanceLanguage"]=="hi"
                items=[{"id":{"videoId":v}} for v in ("A"*11,"B"*11,"./bad")]
                items.append({"id":{"playlistId":"PL"+"p"*22}})
            else:
                assert "./bad" not in params["id"]
                items=[dict(id=v,status={"privacyStatus":"private" if v.startswith("B") else "public"},
                            snippet={"title":"Demo","defaultAudioLanguage":"hi-IN"})
                       for v in params["id"].split(",")]
            return src.httpx.Response(200,json=dict(items=items),request=src.httpx.Request("GET","https://example.invalid"))
    monkeypatch.setenv("YOUTUBE_API_KEY","synthetic")
    monkeypatch.setattr(src.httpx,"Client",Fake)
    assert not src.youtube("PRIVATE","hi")
    hits=src.youtube("SQL","hi")
    assert [h["kind"] for h in hits]==["Video","Playlist"]
    assert all(h["language"]=="Hindi" for h in hits)


def test_learning_explanations(monkeypatch):
    from app.services import learning_sources as src
    class Provider:
        def generate_json(self,messages,**kwargs):
            assert "PRIVATE" not in str(messages)
            return dict(reasons=["Practice SELECT statements."])
        def close(self):
            pass
    monkeypatch.setattr(src,"build_company_provider",Provider)
    monkeypatch.setattr(src,"cached",lambda db,name,fetch,hours:fetch())
    rows=[dict(key="a",source="Curated",kind="Tutorial",title="SQL tutorial",level="Beginner",language="English")]
    settings=goal(ai=True,objective="PRIVATE",language="PRIVATE")
    assert src.explain(None,"SQL",settings,rows)["a"].startswith("Practice")
    assert not src.explain(None,"PRIVATE",settings,rows)


def test_learning_rank(monkeypatch):
    from app.services import learning as lib
    monkeypatch.setattr(lib,"vectors",lambda texts:[[2,0],[0,1]])
    monkeypatch.setattr(lib.rag,"get_model",lambda:object())
    monkeypatch.setattr(lib.rag,"embed_texts",lambda model,texts:[[4,0]])
    rows=[dict(key=str(i),source="Curated",title="SQL basics",kind="Video",language="Hindi",
               level="Beginner",quality=.85,minutes=20,cost="Free") for i in range(2)]
    assert lib.rank(rows,goal(language="Hindi",format="Video"),"SQL",25,"Practice SQL")
    assert rows[0]["score"]-rows[1]["score"]==pytest.approx(.21)
    rows[0].update(language="French",minutes=60,kind="Article",level="Experienced")
    lib.rank(rows,goal(language="Hindi",format="Video"),"SQL",25,"Practice SQL")
    assert rows[0]["key"]=="1"


def test_knowledge_bank():
    from app.services import knowledge_bank as bank
    assert set(bank.BANK)==set(bank.OBJECTIVES)
    for name in [*bank.BANK,"Rust"]:
        for difficulty in bank.LEVELS:
            items=bank.fallback(name,difficulty,1)
            assert len(items)==4
            for row in items:
                if "problem" in row:
                    assert row["problem"]["hidden_cases"]
                elif row.get("options"):
                    assert len(set(row["options"]))==4 and 0<=row["key"]<4
                else:
                    assert type(row["key"]) is int


def test_knowledge_grounding(monkeypatch):
    from app.services import knowledge_bank as bank
    from types import SimpleNamespace as Obj
    class DB:
        def execute(self,*args):
            return self
        def mappings(self):
            return [dict(key="lab",title="SQL lab")]
    called=[]
    class Provider:
        def generate_json(self,messages,**kwargs):
            called.append(str(messages))
            return {"items":[dict(question_text="Which SQL clause filters groups after aggregation?",
                         options=["HAVING","WHERE","FROM","JOIN"],correct_index=0,
                         explanation="HAVING applies conditions to grouped rows."),{},None]}
        def close(self):
            pass
    monkeypatch.setattr(bank.learning,"rank",lambda *args:True)
    monkeypatch.setattr(bank,"build_company_provider",Provider)
    plan=Obj(snapshot={"goal":goal(ai=True,objective="PRIVATE")})
    create=lambda prior: bank.create(DB(),Obj(skill="SQL"),plan,None,"Beginner",prior)
    paper=create([])
    assert called and "PRIVATE" not in called[0] and "SQL lab" in called[0]
    assert paper["generated"]==1 and len(paper["items"])==4
    assert create([Obj(paper=paper)])["generated"]==0
    monkeypatch.setattr(bank,"build_company_provider",lambda:None)
    assert create([])["generated"]==0


def test_knowledge_coding():
    from app.services.knowledge_bank import challenge, LEVELS
    for difficulty in LEVELS:
        p=challenge(difficulty,1)
        if os.getenv("ROADMAP_DOCKER")=="1":
            from app.services.knowledge import run
            score,_=run({"problem":p},"python",p["reference"],False)
            assert score==100
        for case in p["sample_cases"]+p["hidden_cases"]:
            xs=list(map(int,case["input"].split()))
            best=max([0]+[j-i for i in range(len(xs)) for j in range(i+1,len(xs)+1) if sum(xs[i:j])==3])
            expected={"Beginner":sum(x for x in xs if x>=3),
                      "Intermediate":len({x for x in xs if x>=3}),"Advanced":best}
            assert int(case["expected"])==expected[difficulty]


def goal(**kw):
    return dict(dict(role="Data Analyst",level="Beginner",format="Mixed",cost="Free",language="English",
        objective="Build a portfolio",days=3,hours=1.5,target=str(date.today()+timedelta(days=2))),**kw)


def item(n,deps=(),weight=5):
    return dict(name=n,category="Engineering",gap="Missing",importance=weight,hours=6,
                fraction=0,prerequisites=list(deps),reason="Evidence",objective="Apply a skill")


def test_graph():
    from collections import Counter
    data={"B":item("B",["A"]),"A":item("A",[],4),"C":item("C",[],1)}
    seq=order_topics(data,goal())
    assert [t["name"] for t in seq]==["A","B","C"]
    info,steps=schedule(seq,goal(),date.today(),{})
    assert info["capacity"]==270 and info["shortfall"]==info["total"]-270
    assert info["finish"]>goal()["target"]
    daily=Counter()
    for group in steps:
        for task in group:
            daily[task["day"]]+=task["minutes"]
    assert max(daily.values())<=90 and sum(daily.values())==info["total"]
    assert all((d-date.today()).days%7<3 for d in daily)


@pytest.mark.parametrize("dep",["unknown","loop"])
def test_bad_graph(dep):
    with pytest.raises(ValueError):
        order_topics({"loop":item("loop",[dep])},goal())


@pytest.mark.parametrize("daily,expected",[(.5,[30,30,30]),(2,[60,30])])
def test_resume_started_sessions(daily,expected):
    prior={"SQL":(60,[60,30])}
    timing,batches=schedule([{"name":"SQL","minutes":210}],goal(hours=daily),date.today(),prior)
    assert timing["remaining"]==150
    assert [x["minutes"] for x in batches[0] if x["status"]=="in_progress"]==expected
    assert sum(x["minutes"] for x in batches[0] if x["status"]=="pending")==60
    assert prior=={"SQL":(60,[60,30])}


def test_curricula():
    roles,skills,edges,links=records()
    assert len(roles)==14 and key(" K8S ")=="kubernetes" and key("NodeJS")=="node.js"
    for role in roles:
        topics={x["skill"]:item(x["skill"],[e["requires"] for e in edges if e["skill"]==x["skill"]])
                for x in links if x["role"]==role["name"]}
        assert order_topics(topics,goal())[-1]["name"]=="Interview preparation"


@pytest.mark.parametrize("mode",["bad","quota","timeout","ok"])
def test_coach(mode,monkeypatch):
    class Provider:
        def generate_json(self,messages,**kw):
            assert "PRIVATE" not in str(messages)
            if mode=="timeout":
                raise TimeoutError()
            if mode=="quota":
                from app.services.ai.provider import AIQuotaError
                raise AIQuotaError("429")
            return {k:"A measurable outcome" for k in coach.Coaching.model_fields} if mode=="ok" else {"bad":1}
        def close(self):
            pass
    monkeypatch.setattr(coach,"build_company_provider",Provider)
    assert coach.enrich(goal(ai=True,objective="PRIVATE"),[item("SQL")])["ai"]==(mode=="ok")


@pytest.mark.skipif(os.getenv("ROADMAP_TEST")!="isolated",reason="temporary cluster only")
def test_workflow(tmp_path,monkeypatch):
    from app.database import engine,SessionLocal
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    from app import models as m
    from alembic import command
    from alembic.config import Config
    from app.auth import create_access_token
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routes.roadmap import router
    from app.roadmap_catalog_v1 import seed
    assert (engine.url.host,engine.url.username,engine.url.database)==("127.0.0.1","testonly","postgres")
    with engine.begin() as c:
        assert c.scalar(text("select count(*) from pg_tables where schemaname='public'"))==0
        c.execute(text("create extension vector"))
        m.Base.metadata.create_all(c,tables=[t for t in m.Base.metadata.sorted_tables if t not in m.career_tables + m.learning_tables + (m.knowledge_attempts,) + tuple(m.adaptive_tables.values()) + tuple(m.resource_tables.values()) + tuple(m.project_tables.values())+tuple(m.resume_tables.values())+tuple(m.discovery_tables.values())+tuple(t for x in (m.team_tables,m.talent_tables,m.workflow_tables,m.offer_tables) for t in x.values())])
    cfg=Config("alembic.ini")
    command.stamp(cfg,"0030_code_review")
    command.upgrade(cfg,"0035_resource_details")
    with engine.begin() as c:
        seed(c,m.career_tables)
        assert not c.scalar(text("select count(*) from career_skills where name not in (select topic from learning_topics)"))
        assert c.scalar(text("select count(*) from career_roles"))==14
    with pytest.raises(IntegrityError),engine.begin() as c:
        c.execute(text("insert into career_prerequisites values ('SQL','SQL')"))
    app=FastAPI()
    app.include_router(router)
    client=TestClient(app)
    headers=[]
    with SessionLocal.begin() as db:
        for i,role in enumerate(["user","user","company","admin"]):
            u=m.User(name="Test",email=f"case{i}@example.invalid",password="disabled",role=role,
                     skills=["Postgres"] if i==0 else [])
            db.add(u)
            db.flush()
            headers.append({"Authorization":"Bearer "+create_access_token(dict(id=u.id,sub=u.email))})
            if i==0:
                db.add(m.Resume(user_id=u.id,parsed_text="SQL and Python PRIVATE",stored_path="x",original_filename="x"))
            if i==2:
                co=m.Company(user_id=u.id,name="Synthetic",approved=True)
                db.add(co)
                db.flush()
                for _ in range(3):
                    db.add(m.Job(title="Senior Data Analyst",company_id=co.id,skills=["Docker","SQL"]))
    def req(method,path,body=None,i=0,status=200):
        r=client.request(method,"/career/"+path,json=body,headers=headers[i])
        assert r.status_code==status,(path,r.status_code)
        assert "PRIVATE" not in r.text
        return r.json()
    assert client.get("/career/goals").status_code==401
    for i in [2,3]:
        req("GET","goals",i=i,status=403)
    assert "sql" in req("GET","profile")["skills"]
    assert not req("GET","profile",i=1)["skills"]
    req("POST","goals",goal(hours=0),status=422)
    gid=req("POST","goals",goal(excluded=["Python"]))["id"]
    req("POST","goals",goal(role="Custom engineer",technologies=["Rust"]))
    assert len(req("GET","goals"))==2
    assert not req("GET","goals",i=1)
    path=f"goals/{gid}"
    req("GET",path+"/analysis",i=1,status=404)
    a=req("GET",path+"/analysis")
    assert "python" not in a["profile"]["skills"]
    assert a["postings"]==3 and any(t["name"]=="Docker" for t in a["topics"])
    assert next(t for t in a["topics"] if t["name"]=="SQL")["gap"]=="Verify"
    base=path+"/plans"
    pid=req("POST",base,dict(revision=1))["id"]
    assert req("POST",base,dict(revision=1))["id"]==pid
    url=base+f"/{pid}"
    plan=req("GET",url)
    endpoint=url+"/knowledge"
    query=dict(topic="SQL",difficulty="Beginner")
    req("POST",endpoint,query,i=1,status=404)
    for role in (2,3):
        req("POST",endpoint,query,i=role,status=403)
    req("POST",endpoint,dict(query,task=999999),status=404)
    req("POST",endpoint,dict(query,difficulty="Expert"),status=422)
    quiz=req("POST",endpoint,query)
    assert quiz==req("POST",endpoint,query)
    assert all("key" not in r and "explanation" not in r for r in quiz["items"])
    with SessionLocal.begin() as session:
        from sqlalchemy import select
        table=m.knowledge_attempts
        paper=session.scalar(select(table.c.paper).where(table.c.id==quiz["id"]))
    answers=dict(answers=[q["key"] for q in paper["items"]])
    action=f'knowledge/{quiz["id"]}/submit'
    req("POST",action,answers,i=1,status=404)
    req("POST",action,dict(answers=[True,0,0,0]),status=422)
    report=req("POST",action,answers)
    assert report["score"]==100 and not report["weak"]
    assert req("POST",action,dict(answers=[None]*4))==report
    history=endpoint+"?topic=SQL"
    req("GET",history,i=1,status=404)
    assert req("GET",history)["mastery"]==70
    retry=req("POST",endpoint,dict(query,difficulty="Advanced"))
    assert retry["items"][2]!=quiz["items"][2]
    req("POST",f'knowledge/{retry["id"]}/submit',dict(answers=[None]*4))
    assert req("GET",history)["history"][0]["change"]==-100
    assert req("GET",url)["progress"]==plan["progress"]
    assert any(t["name"]=="Python" for t in plan["topics"])
    coding=req("POST",endpoint,dict(query,topic="Python"))
    assert "hidden_cases" not in str(coding) and "reference" not in str(coding)
    path_code=f'knowledge/{coding["id"]}'
    code=dict(language="python",code="print(sum(x for x in map(int,input().split()) if x>=2))")
    req("POST",path_code+"/sample",code,i=1,status=404)
    with monkeypatch.context() as patch:
        from app.services import code_executor
        patch.setattr(code_executor,"execute_code",lambda *args:code_executor.ExecutionResult(error="down"))
        req("POST",path_code+"/submit",dict(code,answers=[None]*4),status=503)
    if os.getenv("ROADMAP_DOCKER")=="1":
        samples=req("POST",path_code+"/sample",code)
        assert len(samples["cases"])==2 and all(c["status"]=="passed" for c in samples["cases"])
        graded=req("POST",path_code+"/submit",dict(code,answers=[None]*4))
        assert graded["score"]==25 and "hidden_cases" not in str(graded)
        assert "Python reference" in graded["review"][-1]["correct"]
        print("ROADMAP Docker samples and hidden grading passed")
    print("ROADMAP private quizzes, mastery, retries, idempotency and outage passed")

    assert plan["timing"]["shortfall"]>0
    from app.services import learning as lib
    with monkeypatch.context() as patch:
        searches=[]
        from app.services.learning_sources import cached
        with SessionLocal.begin() as session:
            def unavailable():
                searches.append("timeout")
                raise TimeoutError
            for _ in range(2):
                assert cached(session,"offline",unavailable,24)==[]
            assert searches==["timeout"]
            searches.clear()
        patch.setattr(lib.sources,"youtube",lambda *args: searches.append(args) or [])
        patch.setattr(lib.rag,"get_model",lambda:None)
        endpoint=url+"/resources"
        topic=next(t for t in plan["topics"] if t["name"]=="SQL")
        query=dict(topic="SQL",task=topic["tasks"][0]["id"])
        req("POST",endpoint,query,i=1,status=404)
        for role in (2,3):
            req("POST",endpoint,query,i=role,status=403)
        req("POST",endpoint,dict(query,task=999999),status=404)
        first=req("POST",endpoint,query)
        assert not first["semantic"] and len(first["items"])==3
        assert first==req("POST",endpoint,query)
        other=req("POST",endpoint,dict(query,page=1))
        assert not {r["title"] for r in first["items"]}&{r["title"] for r in other["items"]}
        assert len(searches)==1
        assert "Practice these concepts" in req("POST",endpoint,dict(topic="SQL",attempt=retry["id"]))["activity"]
        req("POST",endpoint,dict(topic="SQL",attempt=coding["id"]),status=404)
        item=first["items"][0]
        edit="resources/"+str(item["id"])
        req("PATCH",edit,dict(bookmarked=True),i=1,status=404)
        req("PATCH",edit,dict(rating=6),status=422)
        req("PATCH",edit,dict(bookmarked=True))
        req("PATCH",edit,dict(completed=True,rating=5))
        assert not req("GET","resources/saved",i=1)
        saved=req("GET","resources/saved")[0]
        assert saved["completed"] and saved["rating"]==5
        assert {k:v for k,v in saved.items() if k not in ("reason","facts")}=={k:v for k,v in dict(item,bookmarked=True,completed=True,rating=5).items() if k not in ("reason","facts")}
        # A completed item stays available but no longer comes first.
        assert item["id"] not in [r["id"] for r in req("POST",endpoint,query)["items"]]
        for page_number in range(20):
            section=req("POST",endpoint,dict(topic="SQL",page=page_number))
            if any(r["bookmarked"] and r["title"]==item["title"] for r in section["items"]):
                break
            assert section["more"]
        req("PATCH",edit,dict(bookmarked=False))
        assert not req("GET","resources/saved")
        lib._retry=0
        print("ROADMAP learning access, alternatives, fallback, caching and feedback passed")
    task=url+"/tasks/"+str(plan["topics"][0]["tasks"][0]["id"])
    req("PATCH",task,dict(status="completed"),i=1,status=404)
    req("PATCH",task,dict(status="completed"))
    assert req("GET",url)["progress"]["completed"]>0
    req("PUT",path,goal(revision=1,hours=2))
    req("POST",base,dict(revision=2),status=409)
    again=dict(previous=pid,revision=2)
    new=req("POST",base,again)["id"]
    assert req("POST",base,again)["id"]==new and new!=pid
    assert req("GET",base+f"/{new}")["progress"]["completed"]>0
    assert len(req("GET",base))==2
    req("PATCH",task,dict(status="pending"),status=409)
    req("POST",path+"/archive")
    req("PUT",path,goal(revision=2),status=409)
    other=req("POST","goals",goal(role="Research",technologies=["Rust"],current=["Rust"]),i=1)["id"]
    custom=req("GET",f"goals/{other}/analysis",i=1)
    assert not custom["profile"]["practice"]
    assert any(t["name"]=="Rust" and t["gap"]=="Verify" for t in custom["topics"])
    req("POST",f"goals/{other}/plans",dict(revision=1),i=1)
    print("ROADMAP isolated migration, seed, privacy, history and custom goals passed")

    from app.services.roadmap import now
    from concurrent.futures import ThreadPoolExecutor
    with SessionLocal.begin() as db:
        owner=db.query(m.User).filter_by(email="case0@example.invalid").one()
        app_row=m.Application(user_id=owner.id,job_id=db.query(m.Job).first().id)
        db.add(app_row)
        db.flush()
        props=dict(user_id=owner.id,application_id=app_row.id,status="completed",
                   completed_at=now().replace(tzinfo=None))
        db.add(m.AptitudeTest(**props,percentage=40,practice_type="aptitude"))
        db.add(m.MockInterview(**props,overall_score=4))
        for number in range(2):
            test=m.McqAssessment(**props,percentage=100)
            db.add(test)
            db.flush()
            for j in range(3):
                q=m.McqQuestion(assessment_id=test.id,question_index=j,
                    category="technical",question_text=f"SQL query {number} {j} PRIVATE",
                    options=["a","b","c","d"],correct_option_index=0)
                db.add(q)
                db.flush()
                db.add(m.McqAnswer(assessment_id=test.id,question_id=q.id,is_correct=True,selected_option=0))
    extra=req("POST","goals",goal())["id"]
    evidence=req("GET",f"goals/{extra}/analysis")
    labels={t["name"]:t["gap"] for t in evidence["topics"]}
    assert labels["SQL"]=="Demonstrated" and labels["Quantitative reasoning"]=="Improve"
    assert labels["Interview preparation"]=="Improve"
    assert evidence["profile"]["practice"]["MCQ"]["count"]==2
    assert not req("GET","profile",i=1)["practice"]
    endpoint=f"/career/goals/{extra}/plans"
    with ThreadPoolExecutor(4) as pool:
        calls=list(pool.map(lambda _: client.post(endpoint,headers=headers[0],json={"revision":1}),range(4)))
    assert any(r.status_code==200 for r in calls)
    assert all(r.status_code in (200,409) for r in calls)
    assert len(req("GET",f"goals/{extra}/plans"))==1

    if os.getenv("ROADMAP_LOAD")=="100":
        from roadmap_load import run
        run(tmp_path)

    if os.getenv("ROADMAP_BROWSER")=="1":
        from http.server import ThreadingHTTPServer
        from threading import Thread
        from similarity_browser import Assets,check_browser
        from test_skill_load import instance
        from app.utils import hash_password
        import secrets
        pw=secrets.token_urlsafe(22)
        with SessionLocal.begin() as db:
            db.add(m.User(name="Synthetic",email="user40@recruito.com",role="user",
                          password=hash_password(pw)))
        def verify(login,origin,api):
            page=login(40)
            page.set_default_timeout(12000)
            page.get_by_role("link",name="Career Roadmap").click()
            page.get_by_role("button",name="New goal").click()
            page.locator('form select').first.select_option("Data Analyst")
            page.locator('[name=target]').fill(str(date.today()+timedelta(days=45)))
            page.locator('[name=objective]').fill("Produce a sales dashboard")
            page.locator('[name=current]').fill("SQL, Python")
            page.get_by_role("button",name="Save goal").click()
            page.get_by_role("button",name="Generate roadmap",exact=True).click()
            page.get_by_text("Weekly plan",exact=True).wait_for()
            print("ROADMAP browser created")
            page.set_default_timeout(120000)
            page.get_by_role("button",name="Learning resources",exact=True).first.click()
            panel=page.get_by_role("dialog")
            panel.get_by_role("button",name="Bookmark",exact=True).first.click()
            panel.get_by_text("Remove bookmark",exact=True).wait_for()
            panel.get_by_role("button",name="Mark completed").first.click()
            panel.get_by_text("Completed",exact=True).wait_for()
            panel.get_by_role("button",name="Rate 5 out of 5").first.click()
            panel.locator('[aria-label="Rate 5 out of 5"][aria-pressed="true"]').wait_for()
            panel.get_by_text("Show alternatives").click()
            panel.get_by_text("Previous",exact=True).wait_for()
            panel.get_by_text("Close",exact=True).click()
            page.reload()
            page.get_by_text("Saved resources",exact=True).click()
            panel.get_by_text("Completed",exact=True).wait_for()
            panel.get_by_text("Close",exact=True).click()
            print("ROADMAP browser resources, bookmark, rating, completion, alternatives and reload passed")
            page.get_by_role("button",name="Test Your Knowledge",exact=True).first.click()
            panel.get_by_text("Start quiz",exact=True).click()
            panel.get_by_role("radio").first.check()
            panel.get_by_label("Output answer").fill("8")
            panel.get_by_role("button",name="Submit quiz").click()
            panel.get_by_text("Revision resources",exact=True).click()
            panel.get_by_text("Show alternatives",exact=True).wait_for()
            panel.get_by_text("Close",exact=True).click()
            page.reload()
            page.get_by_role("button",name="Test Your Knowledge",exact=True).first.click()
            panel.get_by_text("Try again",exact=True).wait_for()
            panel.get_by_text("Close",exact=True).click()
            print("ROADMAP browser quiz, report, revision and retry passed")
            page.set_default_timeout(12000)
            task=page.locator("article").first.get_by_role("button",name="Done: ",exact=False)
            task.click()
            page.locator('article [aria-pressed="true"]').wait_for()
            page.get_by_text("1 h completed",exact=True).wait_for()
            page.reload()
            page.get_by_text("1 h completed",exact=True).wait_for()
            page.set_viewport_size({"width":390,"height":844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.once("dialog",lambda d:d.accept())
            page.get_by_role("button",name="Regenerate roadmap").click()
            page.get_by_text("Roadmap · Version 2",exact=True).wait_for()
            page.get_by_text("1 h completed",exact=True).wait_for()
            page.get_by_label("Roadmap history").select_option(index=1)
            page.get_by_text("Read-only history",exact=True).wait_for()
            assert task.is_disabled()
            print("ROADMAP browser progress, mobile, regeneration and history passed")
        with ThreadingHTTPServer(("127.0.0.1",0),Assets) as web:
            os.environ["CORS_ORIGINS"]=f"http://127.0.0.1:{web.server_port}"
            with instance(tmp_path,1) as server:
                web.api=str(server.base_url).rstrip("/")
                Thread(target=web.serve_forever,daemon=True).start()
                try:
                    check_browser(server,pw,None,None,None,None,live=verify)
                except Exception as exc:
                    import traceback
                    print("ROADMAP browser failure",type(exc).__name__,
                        [(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__)
                         if f.filename.endswith("test_roadmap.py")])
                    raise
                finally:
                    web.shutdown()

