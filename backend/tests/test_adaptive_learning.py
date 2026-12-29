"""Synthetic only. Run qa_recruitment_data.py --learning.

One disposable cluster, one story. The clock is app.services.roadmap.now, so days
can pass without waiting and every calendar rule is exercised through the API.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import os
import pytest

pytestmark = pytest.mark.skipif(os.getenv("LEARNING_TEST")!="isolated",reason="temporary cluster only")


class Clock:
    def __init__(self):
        self.offset = timedelta()

    def __call__(self):
        return datetime.now(timezone.utc)+self.offset

    def advance(self, **kw):
        self.offset += timedelta(**kw)


class World:
    """HTTP helpers for a few synthetic accounts."""
    def __init__(self, client, headers, ids, clock):
        self.client, self.headers, self.ids, self.clock = client, headers, ids, clock

    def req(self, method, path, body=None, i=0, status=200):
        r = self.client.request(method,"/career/"+path,json=body,headers=self.headers[i])
        assert r.status_code==status,(method,path,r.status_code,r.text[:300])
        assert "PRIVATEPERSON" not in r.text
        return r.json()

    def keys(self, sid):
        from app.database import SessionLocal
        from app.models import adaptive_tables as t
        from sqlalchemy import select
        q = t["questions"]
        with SessionLocal() as db:
            return {r.position:r.item for r in db.execute(select(q.c.position,q.c.item).where(q.c.session==sid))}

    def play(self, gid, topic, right, i=0, concept=None, purpose="adaptive", **options):
        """Finish one session. right(position, question) says whether to answer correctly, or None to skip."""
        s = self.req("POST",f"goals/{gid}/practice",dict(topic=topic,concept=concept,purpose=purpose,**options),i)
        while s["question"]:
            q = s["question"]
            assert not {"key","explanation","expected"}&set(q)
            item = self.keys(s["id"])[q["position"]]
            wanted = right(q["position"],q)
            value = None if wanted is None else item["key"] if wanted else (item["key"]+1)%4 if item["options"] else item["key"]+1
            s = self.req("POST",f"practice/{s['id']}/answer",dict(position=q["position"],answer=value),i)
        return s


def goal(**kw):
    return dict(dict(role="Data Analyst",level="Beginner",format="Mixed",cost="Free",language="English",
        objective="Build a portfolio PRIVATE",days=7,hours=2,target=str(date.today()+timedelta(days=200))),**kw)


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
    from app.routes import adaptive_learning, roadmap as routes
    from app.services import evidence, knowledge_bank, revision, roadmap as svc
    assert (engine.url.host,engine.url.username,engine.url.database)==("127.0.0.1","testonly","postgres")
    new = tuple(m.adaptive_tables.values())+tuple(m.resource_tables.values())+tuple(m.project_tables.values())+tuple(m.resume_tables.values())+tuple(m.discovery_tables.values())+tuple(t for x in (m.team_tables,m.talent_tables,m.workflow_tables,m.offer_tables) for t in x.values())
    old = m.career_tables+m.learning_tables+(m.knowledge_attempts,)
    with engine.begin() as c:
        assert c.scalar(text("select count(*) from pg_tables where schemaname='public'"))==0
        c.execute(text("create extension vector"))
        m.Base.metadata.create_all(c,tables=[t for t in m.Base.metadata.sorted_tables if t not in old+new])
    cfg = Config("alembic.ini")
    command.stamp(cfg,"0030_code_review")
    command.upgrade(cfg,"0033_knowledge_attempts")
    with engine.begin() as c:
        seed(c,m.career_tables)
    headers, ids = [], []
    with SessionLocal.begin() as db:
        for i,role in enumerate(["user","user","company","admin"]+["user"]*8):
            u = m.User(name="Test",email=f"learner{i}@example.invalid",password="disabled",role=role,skills=[])
            db.add(u)
            db.flush()
            ids.append(u.id)
            headers.append({"Authorization":"Bearer "+create_access_token(dict(id=u.id,sub=u.email))})
    app = FastAPI()
    app.include_router(routes.router)
    app.include_router(adaptive_learning.router)
    patch = pytest.MonkeyPatch()
    clock = Clock()
    patch.setattr(svc,"now",clock)
    patch.setattr(knowledge_bank,"build_company_provider",lambda:None)      # Never reach a local or paid model.
    w = World(TestClient(app),headers,ids,clock)

    # History written by the previous release, before any adaptive table exists.
    w.legacy = w.req("POST","goals",goal(),4)["id"]
    w.plan = None
    with pytest.MonkeyPatch.context() as before:
        before.setattr(revision,"today",lambda db,uid:clock().date())
        before.setattr(evidence,"record",lambda *a,**k:None)
        before.setattr(revision,"absorb",lambda *a,**k:None)
        w.plan = w.req("POST",f"goals/{w.legacy}/plans",dict(revision=1),4)["id"]
        for _ in range(2):
            quiz = w.req("POST",f"goals/{w.legacy}/plans/{w.plan}/knowledge",dict(topic="SQL",difficulty="Beginner"),4)
            w.req("POST",f"knowledge/{quiz['id']}/submit",dict(answers=[0]*4),4)
            clock.advance(hours=1)
    names = [t.name for t in m.Base.metadata.sorted_tables if t not in new]
    def counts():
        with engine.connect() as c:
            return {n:c.scalar(text(f'select count(*) from "{n}"')) for n in names}
    w.before = counts()
    command.upgrade(cfg,"0034_adaptive_learning")
    w.after = counts()
    # Resource progress saved by the previous release must survive the next revision.
    w.library = keep_progress(engine,ids[8],w.plan)
    command.upgrade(cfg,"0035_resource_details")
    w.cfg = cfg
    yield w
    patch.undo()


def keep_progress(engine, uid, plan):
    """Bookmark, complete and rate one old entry, and store one that live search found earlier."""
    from sqlalchemy import text
    from app.learning_catalog_v1 import key
    url = "https://www.youtube.com/watch?v=daefaLgNkw0"
    with engine.begin() as c:
        c.execute(text("insert into learning_resources values (:k,'Stale title',:u,'Video','Unknown','Unrated',15,'Free','YouTube',.6)"),dict(k=key(url),u=url))
        for k in (key("https://docs.python.org/3/tutorial/"),key(url)):
            pick = c.scalar(text("insert into learning_recommendations (milestone,resource,score,reason) select min(id),:k,1,'Old reason' "
                                 "from career_milestones where plan_id=:p and skill='Python' returning id"),dict(k=k,p=plan))
            c.execute(text("insert into learning_feedback values (:u,'Python',:k,:r,true,true,4)"),dict(u=uid,k=k,r=pick))
        rows = lambda: [tuple(r) for r in c.execute(text("select * from learning_feedback order by resource"))]
        return dict(before=rows(),total=c.scalar(text("select count(*) from learning_resources")))


def plan_for(w, i, **settings):
    gid = w.req("POST","goals",goal(**settings),i)["id"]
    pid = w.req("POST",f"goals/{gid}/plans",dict(revision=1),i)["id"]
    return gid,pid


def table(name):
    from app.models import adaptive_tables
    return adaptive_tables[name]


def rows(name, uid):
    from app.database import SessionLocal
    from sqlalchemy import select
    t = table(name)
    with SessionLocal() as db:
        return [dict(r) for r in db.execute(select(t).where(t.c.user_id==uid)).mappings()]


def check_projection(uid):
    """Stored states must equal a fresh replay of the immutable evidence."""
    from app.database import SessionLocal
    from app.services import evidence
    with SessionLocal() as db:
        grouped = evidence.fetch(db,uid)
    states = {s["concept"]:s for s in rows("states",uid)}
    assert set(states)==set(grouped)
    for concept,items in grouped.items():
        p,steps,_ = evidence.trace(items)
        assert states[concept]["probability"]==pytest.approx(p,abs=1e-12) and states[concept]["answers"]==len(steps)


def test_migration(world):
    from alembic import command
    from alembic.script import ScriptDirectory
    from app.concept_catalog_v1 import BY_KEY
    from app.database import engine
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    assert world.before==world.after and world.before["career_knowledge_attempts"]==2
    assert ScriptDirectory.from_config(world.cfg).get_heads()==["0045_practice_interviews"]
    with engine.connect() as c:
        assert c.scalar(text("select count(*) from skill_concepts"))==len(BY_KEY)
        assert c.scalar(text("select version_num from alembic_version"))=="0035_resource_details"
    for sql in ("insert into concept_prerequisites values ('sql.group-by','sql.group-by')",
                "insert into knowledge_states values (999999,'sql.group-by',.5,1,1,'x',now(),now())",
                f"insert into knowledge_states values ({world.ids[0]},'sql.group-by',1.5,1,1,'x',now(),now())"):
        with pytest.raises(IntegrityError),engine.begin() as c:
            c.execute(text(sql))
    with pytest.raises(RuntimeError):
        command.downgrade(world.cfg,"0033_knowledge_attempts")
    command.upgrade(world.cfg,"0035_resource_details")       # Nothing left to do.
    print("LEARNING migration, seed, constraints and row preservation passed")


def test_backfill_is_repeatable(world):
    uid = world.ids[4]
    base = f"goals/{world.legacy}"
    assert world.req("GET",base+"/insights",i=4)["backfill"]>0
    assert not rows("evidence",uid)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _:world.req("POST","learning/replay",i=4),range(4)))
    first = max(r["added"] for r in results)
    assert first>0 and sorted(r["added"] for r in results)==[0,0,0,first]
    assert results[0]["attempts"]==2 and first==results[0]["eligible"]==len(rows("evidence",uid))
    check_projection(uid)
    assert world.req("GET",base+"/insights",i=4)["backfill"]==0
    # Schedules start tomorrow. No review grade is invented for old work.
    queue = world.req("GET",base+"/revision",i=4)
    assert queue["upcoming"] and not queue["due"] and not queue["completed"]
    assert not rows("reviews",uid)
    from app.database import engine
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    for sql in ("update learning_evidence set correct=not correct","delete from learning_evidence"):
        with pytest.raises(DBAPIError,match="append-only"),engine.begin() as c:
            c.execute(text(sql))
    print("LEARNING backfill, replay and append-only evidence passed")


def test_quiz_feeds_the_model(world):
    gid,pid = plan_for(world,0)
    uid, url = world.ids[0], f"goals/{gid}/plans/{pid}/knowledge"
    quiz = world.req("POST",url,dict(topic="SQL",difficulty="Beginner"))
    assert not rows("evidence",uid)
    body = dict(answers=[0,1,None,None])
    with ThreadPoolExecutor(4) as pool:
        reports = list(pool.map(lambda _:world.req("POST",f"knowledge/{quiz['id']}/submit",body),range(4)))
    assert all(r==reports[0] for r in reports)
    evidence = rows("evidence",uid)
    assert 0<len(evidence)<=2 and len({(e["source_id"],e["item"]) for e in evidence})==len(evidence)
    reviews = rows("reviews",uid)
    assert len(reviews)==len({r["concept"] for r in reviews})==len({e["concept"] for e in evidence})
    check_projection(uid)


def test_access_control(world):
    gid,pid = plan_for(world,1)
    s = world.req("POST",f"goals/{gid}/practice",dict(topic="SQL"),1)
    base = f"goals/{gid}"
    calls = [("GET",base+"/practice",None),("POST",base+"/practice",dict(topic="SQL")),("GET",f"practice/{s['id']}",None),
        ("POST",f"practice/{s['id']}/answer",dict(position=0,answer=0)),("POST",f"practice/{s['id']}/end",None),
        ("GET",base+"/revision",None),("POST",base+"/today",{}),("PATCH",base+"/today/mistakes",dict(done=True)),
        ("GET",base+"/mistakes",None),("GET",base+"/insights",None),("GET",base+"/changes",None),("POST",base+"/changes",None),
        ("POST",base+"/changes/1",dict(accept=True)),("POST",base+"/coach",dict(question="What should I study today?"))]
    for method,path,body in calls:
        assert world.client.request(method,"/career/"+path,json=body).status_code==401
        world.req(method,path,body,0,404)
        for role in (2,3):
            world.req(method,path,body,role,403)
    for method,path,body in (("PUT","learning/timezone",dict(timezone="UTC")),("POST","learning/replay",None),
            ("POST","revision/review",dict(concept="sql.group-by",version=1,quality=4)),("GET","concepts",None)):
        assert world.client.request(method,"/career/"+path,json=body).status_code==401
        world.req(method,path,body,2,403)
    # Someone else's schedule is invisible, not merely refused.
    concept = rows("schedules",world.ids[0])[0]["concept"]
    assert not any(r["concept"]==concept for r in rows("schedules",world.ids[1]))
    world.req("POST","revision/review",dict(concept=concept,version=1,quality=4),1,404)
    assert world.req("GET",f"practice/{s['id']}",i=1)["question"]==s["question"]     # Nothing above touched it.
    world.req("POST",f"practice/{s['id']}/end",i=1)
    print("LEARNING authorization and isolation passed")


def test_adaptive_session(world):
    gid,pid = plan_for(world,5)
    uid = world.ids[5]
    start = f"goals/{gid}/practice"
    world.req("POST",start,dict(topic="Rust"),5,422)
    world.req("POST",start,dict(topic="SQL",concept="joins.left-join"),5,422)
    world.req("POST",start,dict(topic="SQL",purpose="revision"),5,422)
    world.req("POST",start,dict(topic="SQL",questions=50),5,422)
    with ThreadPoolExecutor(4) as pool:
        opened = list(pool.map(lambda _:world.client.post("/career/"+start,json=dict(topic="SQL"),headers=world.headers[5]),range(4)))
    assert {r.status_code for r in opened}<={200,409} and any(r.status_code==200 for r in opened)
    s = world.req("POST",start,dict(topic="SQL"),5)
    assert len(world.req("GET",start,i=5))==1
    world.req("POST",start,dict(topic="SQL",concept="sql.group-by"),5,409)
    q = s["question"]
    assert set(q)=={"position","prompt","options","kind","level","concept","reason","ai"} and not s["answers"]
    path = f"practice/{s['id']}/answer"
    if q["options"]:
        world.req("POST",path,dict(position=0,answer=9),5,422)
    world.req("POST",path,dict(position=3,answer=0),5,409)
    world.req("POST",path,dict(position=0,answer=True),5,422)
    key = world.keys(s["id"])[0]["key"]
    # Eight simultaneous submissions, half of them different answers, produce one graded row.
    with ThreadPoolExecutor(8) as pool:
        sent = list(pool.map(lambda n:world.req("POST",path,dict(position=0,answer=key if n%2 else 0),5),range(8)))
    assert len({str(r["answers"][0]) for r in sent})==1
    assert len(rows("evidence",uid))==1 and len(world.keys(s["id"]))==2
    s = world.play(gid,"SQL",lambda *_:True,5)
    assert s["finished"] and s["stop"] and 5<=len(s["answers"])<=10 and s["report"]["skipped"]==0
    levels = [["Beginner","Intermediate","Advanced"].index(a["level"]) for a in s["answers"]]
    assert all(abs(a-b)<=1 for a,b in zip(levels,levels[1:])) and max(levels)>levels[0]
    assert len({a["prompt"] for a in s["answers"]})==len(s["answers"])
    done = rows("evidence",uid)
    world.req("POST",path,dict(position=0,answer=key),5)
    world.req("POST",f"practice/{s['id']}/end",i=5)
    assert rows("evidence",uid)==done
    check_projection(uid)
    assert any(c["after"]>c["before"] for c in s["report"]["concepts"])

    # A second sitting avoids what was just seen. A skip lowers the grade but is not evidence.
    again = world.play(gid,"SQL",lambda n,_:None if n==0 else True,5)
    assert again["answers"][0]["correct"] is False and again["report"]["skipped"]==1
    assert len(rows("evidence",uid))==len(done)+again["report"]["answered"]
    assert not {a["prompt"] for a in s["answers"]}&{a["prompt"] for a in again["answers"] if not a["repeat"]}

    # Time runs out on the server, whatever the browser shows.
    late = world.req("POST",start,dict(topic="Python",minutes=5),5)
    world.clock.advance(minutes=6)
    late = world.req("POST",f"practice/{late['id']}/answer",dict(position=0,answer=0),5)
    assert late["stop"]=="Time limit reached" and not late["answers"] and late["report"]["score"] is None
    check_projection(uid)
    print("LEARNING adaptive sessions, privacy, concurrency and time limit passed")


def test_ai_items_are_mapped_or_dropped(world, monkeypatch):
    from app.services import knowledge_bank as bank
    class Provider:
        def generate_json(self, messages, **kw):
            assert "PRIVATE" not in str(messages) and "GROUP BY" in str(messages)
            row = lambda text,concept: dict(question_text=text,options=["HAVING","WHERE","FROM","JOIN"],correct_index=0,
                explanation="HAVING applies conditions to grouped rows.",concept=concept)
            return dict(items=[row("Which SQL clause filters rows after grouping has finished?","GROUP BY"),
                               row("Which SQL clause is described by this cooking recipe text?","Cooking"),{}])
        def close(self):
            pass
    monkeypatch.setattr(bank,"build_company_provider",Provider)
    monkeypatch.setattr(bank.learning,"rank",lambda *a:True)
    gid,_ = plan_for(world,6,ai=True)
    s = world.req("POST",f"goals/{gid}/practice",dict(topic="SQL"),6)
    assert s["ai"]<=1
    world.req("POST",f"practice/{s['id']}/end",i=6)
    class Down(Provider):
        def generate_json(self, messages, **kw):
            raise TimeoutError
    monkeypatch.setattr(bank,"build_company_provider",Down)
    s = world.req("POST",f"goals/{gid}/practice",dict(topic="Statistics"),6)
    assert s["question"] and s["ai"]==0
    world.req("POST",f"practice/{s['id']}/end",i=6)
    print("LEARNING AI items",s["ai"],"and provider outage passed")


def test_revision(world):
    gid,_ = plan_for(world,1)
    uid, base = world.ids[1], f"goals/{gid}/revision"
    one = lambda group,concept="sql.group-by": next((r for r in world.req("GET",base,i=1)[group] if r["concept"]==concept),None)
    for _ in range(1):
        s = world.play(gid,"SQL",lambda *_:True,1,"sql.group-by")
    r = one("upcoming")
    assert r["interval"]==1 and r["successes"]==1 and r["streak"]==1
    # Early success does not lengthen the interval, and an early self-rating is refused.
    world.play(gid,"SQL",lambda *_:True,1,"sql.group-by")
    assert one("upcoming")["due"]==r["due"] and one("upcoming")["version"]==r["version"]
    world.req("POST","revision/review",dict(concept="sql.group-by",version=r["version"],quality=5),1,409)

    world.clock.advance(days=1)
    due = one("due")
    assert due and not due["overdue"]
    review = dict(concept="sql.group-by",version=due["version"],quality=4)
    world.req("POST","revision/review",dict(review,quality=2),1,422)
    evidence = rows("evidence",uid)
    with ThreadPoolExecutor(4) as pool:
        sent = list(pool.map(lambda _:world.client.post("/career/revision/review",json=review,headers=world.headers[1]).status_code,range(4)))
    assert Counter(sent)=={200:1,409:3}
    assert rows("evidence",uid)==evidence       # A self-rating is not knowledge evidence.
    r = one("upcoming")
    assert r["interval"]==6 and r["streak"]==2

    # Missed days stay visible. Nothing is dropped or marked done.
    world.clock.advance(days=9)
    late = one("overdue")
    assert late["overdue"]==3
    moved = world.req("POST","revision/postpone",dict(concept="sql.group-by",version=late["version"],days=2),1)
    today = date.fromisoformat(world.req("GET",base,i=1)["today"])
    assert moved["due"]==str(today+timedelta(days=2)) and moved["interval"]==6
    world.req("POST","revision/postpone",dict(concept="sql.group-by",version=late["version"],days=2),1,409)
    world.req("POST","revision/postpone",dict(concept="sql.group-by",version=late["version"]+1,days=99),1,422)

    # A failed quiz returns the concept to the first interval and counts a lapse.
    world.clock.advance(days=3)
    s = world.play(gid,"SQL",lambda *_:False,1,"sql.group-by","revision")
    r = one("upcoming")
    assert s["purpose"]=="revision" and (r["interval"],r["streak"],r["lapses"])==(1,0,1)
    done = world.req("GET",base,i=1)["completed"]
    assert {d["kind"] for d in done}=={"assessed","manual","postponed"}
    stats = world.req("GET",f"goals/{gid}/insights",i=1)["compliance"]
    assert stats["postponed"]==1 and stats["percent"] is not None
    print("LEARNING revision intervals, failure, overdue, postponement and races passed")


def test_time_zones(world):
    gid,_ = plan_for(world,1)
    world.req("PUT","learning/timezone",dict(timezone="Mars/Base"),1,422)
    seen = {}
    for zone in ("Pacific/Kiritimati","Pacific/Pago_Pago"):     # UTC+14 and UTC-11. Always different days.
        world.req("PUT","learning/timezone",dict(timezone=zone),1)
        queue = world.req("GET",f"goals/{gid}/revision",i=1)
        plan = world.req("POST",f"goals/{gid}/today",{},1)
        assert queue["timezone"]==zone and plan["day"]==queue["today"]
        seen[zone] = queue
    ahead, behind = (date.fromisoformat(q["today"]) for q in seen.values())
    assert (ahead-behind).days in (1,2)
    world.req("PUT","learning/timezone",dict(timezone="UTC"),1)
    print("LEARNING time zones passed")


def complete(w, gid, pid, i, count):
    plan = w.req("GET",f"goals/{gid}/plans/{pid}",i=i)
    tasks = [t for topic in plan["topics"] for t in topic["tasks"] if t["status"]=="pending"][:count]
    for t in tasks:
        w.req("PATCH",f"goals/{gid}/plans/{pid}/tasks/{t['id']}",dict(status="completed"),i)
    return tasks


def test_today(world):
    gid,pid = plan_for(world,6)
    path = f"goals/{gid}/today"
    first = world.req("POST",path,{},6)
    assert first["minutes"]==120 and first["planned"]<=120 and not first["finished"] and not first["rest"]
    assert all(i["reason"] for i in first["items"]) and first==world.req("POST",path,{},6)
    task = next(i for i in first["items"] if "task" in i)
    world.req("PATCH",f"goals/{gid}/plans/{pid}/tasks/{task['task']}",dict(status="completed"),6)
    after = world.req("POST",path,{},6)
    assert [i["key"] for i in after["items"]]==[i["key"] for i in first["items"]]
    assert next(i for i in after["items"] if i["key"]==task["key"])["done"] and after["finished"]==task["minutes"]
    with ThreadPoolExecutor(4) as pool:
        plans = list(pool.map(lambda _:world.req("POST",path,dict(minutes=90,rebuild=True),6),range(4)))
    assert all(p==plans[0] for p in plans)
    assert plans[0]["planned"]<=max(90,task["minutes"]) and any(i["key"]==task["key"] and i["done"] for i in plans[0]["items"])
    world.req("POST",path,dict(minutes=5),6,422)
    world.req("PATCH",path+"/mistakes",dict(done=True),6,404)
    # Wrong answers create a mistake review, and only that item is marked by hand.
    world.play(gid,"SQL",lambda *_:False,6)
    listed = world.req("GET",f"goals/{gid}/mistakes",i=6)
    assert listed and all(m["given"]!=m["expected"] for m in listed)
    again = world.req("POST",path,dict(minutes=180,rebuild=True),6)
    assert any(i["kind"]=="mistakes" for i in again["items"])
    done = world.req("PATCH",path+"/mistakes",dict(done=True),6)
    assert next(i for i in done["items"] if i["kind"]=="mistakes")["done"]
    # The next day starts fresh, with yesterday's misses due for revision.
    world.clock.advance(days=1)
    tomorrow = world.req("POST",path,{},6)
    assert tomorrow["day"]>first["day"] and tomorrow["items"][0]["kind"]=="revision" and not tomorrow["finished"]
    print("LEARNING daily plan, persistence, rebuild and rollover passed")


def test_replan(world):
    gid,pid = plan_for(world,7,hours=1)
    base = f"goals/{gid}/changes"
    world.req("POST",base,i=7,status=409)      # Nothing to change yet.
    kept = complete(world,gid,pid,7,2)
    complete_before = world.req("GET",f"goals/{gid}/plans/{pid}",i=7)
    world.clock.advance(days=6)
    status = world.req("GET",base,i=7)
    assert status["recommended"] and "missed" in {s["kind"] for s in status["signals"]}
    proposal = world.req("POST",base,i=7)
    assert proposal["status"]=="proposed" and proposal["summary"]["completed"]==sum(t["minutes"] for t in kept)
    assert world.req("GET",f"goals/{gid}/plans/{pid}",i=7)==complete_before     # A preview changes nothing.
    assert world.req("GET",base,i=7)["proposal"]["id"]==proposal["id"]
    # Rejection is recorded and stays quiet.
    assert world.req("POST",f"{base}/{proposal['id']}",dict(accept=False),7)["status"]=="rejected"
    world.req("POST",f"{base}/{proposal['id']}",dict(accept=True),7,409)
    status = world.req("GET",base,i=7)
    assert status["dismissed"] and not status["recommended"] and len(status["history"])==1
    # Progress after a preview makes it stale.
    stale = world.req("POST",base,i=7)
    kept += complete(world,gid,pid,7,1)
    world.req("POST",f"{base}/{stale['id']}",dict(accept=True),7,409)
    fresh = world.req("POST",base,i=7)
    with ThreadPoolExecutor(4) as pool:
        sent = list(pool.map(lambda _:world.client.post(f"/career/{base}/{fresh['id']}",json=dict(accept=True),
                                                        headers=world.headers[7]),range(4)))
    assert {r.status_code for r in sent}<={200,409}
    applied = {r.json()["plan"] for r in sent if r.status_code==200}
    assert len(applied)==1
    new = applied.pop()
    plans = world.req("GET",f"goals/{gid}/plans",i=7)
    assert [p["version"] for p in plans]==[2,1]
    after, before = world.req("GET",f"goals/{gid}/plans/{new}",i=7), world.req("GET",f"goals/{gid}/plans/{pid}",i=7)
    assert before["progress"]["completed"]==after["progress"]["completed"]==sum(t["minutes"] for t in kept)
    carried = [t for topic in after["topics"] for t in topic["tasks"] if t["carried"]]
    assert sorted((t["day"],t["minutes"]) for t in carried)==sorted((t["day"],t["minutes"]) for t in kept)
    assert all(t["status"]=="completed" for t in carried)
    today = world.req("GET",f"goals/{gid}/revision",i=7)["today"]
    opened = [t for topic in after["topics"] for t in topic["tasks"] if not t["carried"]]
    assert min(t["day"] for t in opened)>=today
    load = Counter()
    for t in opened:
        load[t["day"]] += t["minutes"]
    assert max(load.values())<=60
    seen = set()
    for t in after["topics"]:
        assert set(t["prerequisites"])<=seen
        seen.add(t["name"])
    world.req("PATCH",f"goals/{gid}/plans/{pid}/tasks/{kept[0]['id']}",dict(status="pending"),7,409)
    assert not any(s["kind"]=="missed" for s in world.req("GET",base,i=7)["signals"])
    assert world.req("GET",base,i=7)["history"][0]["applied"]==new
    # Study time is counted once although completed sessions are copied between versions.
    weeks = world.req("GET",f"goals/{gid}/insights",i=7)["weeks"]
    assert sum(w["minutes"] for w in weeks)==sum(t["minutes"] for t in kept)
    # Weak evidence adds practice, and a changed schedule is previewed too.
    for _ in range(2):
        world.play(gid,"SQL",lambda *_:False,7,questions=12,minutes=30)
    world.req("PUT",f"goals/{gid}",goal(revision=1,hours=.5,days=3,target=str(world.clock().date()+timedelta(days=5))),7)
    result = world.req("POST",base,i=7)
    kinds = {s["kind"] for s in result["signals"]}
    assert {"hours","days","target"}<=kinds and kinds&{"weak","prerequisite"}
    sql = next(c for c in result["summary"]["changes"] if c["topic"]=="SQL")
    assert sql["after"]>sql["before"] and sql["reasons"] and result["summary"]["feasibility"]["shortfall"]>0
    v3 = world.req("POST",f"{base}/{result['id']}",dict(accept=True),7)["plan"]
    assert world.req("GET",f"goals/{gid}/plans/{v3}",i=7)["progress"]["completed"]==sum(t["minutes"] for t in kept)
    world.req("PUT",f"goals/{gid}",goal(revision=2,role="AI Engineer"),7)
    world.req("POST",base,i=7,status=409)
    print("LEARNING roadmap preview, acceptance, rejection, staleness and history passed")


def test_insights_and_coach(world, monkeypatch):
    from app import models as m
    from app.database import SessionLocal
    from app.services import learning, learning_coach
    from app.services.ai.provider import AIQuotaError
    monkeypatch.setattr(learning.rag,"get_model",lambda:None)
    gid,pid = plan_for(world,4,ai=True)
    report = world.req("GET",f"goals/{gid}/insights",i=4)
    m1 = report["measures"]
    assert m1["tasks"]==0 and m1["code_attempts"]==0 and report["forecast"]["finish"] is None
    for _ in range(2):
        world.play(gid,"SQL",lambda *_:False,4,questions=12,minutes=30)
        world.clock.advance(days=1)
    report = world.req("GET",f"goals/{gid}/insights",i=4)
    assert report["measures"]["judged"] and report["measures"]["tasks"]==0      # Quizzes do not complete tasks.
    assert report["weakest"] and report["weeks"] and report["model"]["source"]=="heuristic"
    ask = lambda q,**k:world.req("POST",f"goals/{gid}/coach",dict(question=q,**k),4)
    for question,intent in (("Why am I struggling with SQL?","struggling"),("What should I study today?","today"),
            ("Which topics should I revise?","revise"),("Am I improving in SQL?","improving"),
            ("Can I complete my roadmap before my deadline?","deadline"),("Hello there","overview")):
        reply = ask(question)
        assert reply["intent"]==intent and reply["facts"] and not reply["ai"]

    assert "answers correct" in ask("Why am I struggling with SQL?")["facts"][0]
    assert "not enough evidence" in ask("Why am I struggling with Python?")["facts"][0].lower()
    seen = []
    class Provider:
        def generate_json(self, messages, **kw):
            seen.append(str(messages))
            if self.mode=="quota":
                raise AIQuotaError("429")
            return dict(explanation="You reached 99.7% mastery in SQL." if self.mode=="lie" else "Go back to grouping and redo one exercise by hand.")
        def close(self):
            pass
    monkeypatch.setattr(learning_coach,"build_company_provider",Provider)
    for mode in ("quota","lie","ok"):
        Provider.mode = mode
        reply = ask("Why am I struggling with SQL? My name is PRIVATEPERSON",explain=True)
        assert reply["ai"]==(mode=="ok") and bool(reply["notice"])==(mode!="ok") and reply["facts"]
    assert len(seen)==3 and all("PRIVATEPERSON" not in s and "Recent miss" not in s for s in seen)
    # The existing career chat reuses the same facts.
    with SessionLocal() as db:
        user = db.get(m.User,world.ids[4])
        assert "answers correct" in learning_coach.for_chat(db,user,"Why am I struggling with SQL?")
        assert learning_coach.for_chat(db,user,"Improve my resume") is None
        assert learning_coach.for_chat(db,db.get(m.User,world.ids[3]),"What should I study today?") is None
    for uid in world.ids:
        check_projection(uid)
    print("LEARNING analytics, coach, AI failures and chat reuse passed")


def test_resource_migration(world):
    from app.database import engine
    from app.learning_catalog_v1 import key
    from app.resource_catalog_v1 import RESOURCES
    from sqlalchemy import text
    with engine.connect() as c:
        assert [tuple(r) for r in c.execute(text("select * from learning_feedback order by resource"))][:2]==world.library["before"]
        assert c.scalar(text("select count(*) from learning_resources where url is not null"))==len(RESOURCES)
        assert c.scalar(text("select count(*) from learning_resource_details"))==len(RESOURCES)
        assert not c.scalar(text("select count(*) from skill_concepts where key not in (select concept from learning_resource_concepts)"))
        # Every tag belongs to a topic the resource is listed under.
        assert not c.scalar(text("select count(*) from learning_resource_concepts t join skill_concepts s on s.key=t.concept "
                                 "where not exists (select 1 from learning_topics l where l.resource=t.resource and l.topic=s.skill)"))
        old = c.execute(text("select title,source from learning_resources where key=:k"),dict(k=key("https://www.youtube.com/watch?v=daefaLgNkw0"))).one()
        assert "Dictionaries" in old.title and old.source=="Curated"
    saved = world.req("GET","resources/saved",i=4)
    assert saved==[]        # Another candidate's bookmarks never leak.
    print("LEARNING resource migration kept bookmarks, ratings and completions")


def grade(uid, concept, results, clock):
    """Append graded answers for a synthetic candidate through the real evidence service."""
    from app.database import SessionLocal
    from app.services import evidence, revision
    from sqlalchemy import func, select
    t = table("evidence")
    with SessionLocal() as db:
        base = 900000+(db.scalar(select(func.count()).select_from(t)) or 0)
        added = evidence.record(db,uid,[dict(user_id=uid,concept=concept,source="quiz",source_id=base+i,item=0,correct=ok,kind="choice",
            level="Beginner",question=f"{concept}-{base+i}",observed=clock()) for i,ok in enumerate(results)])
        revision.enrol(db,uid,set(added))
        db.commit()


def test_resources_follow_weaknesses(world, monkeypatch):
    """Two candidates with opposite weaknesses on every topic of their plan."""
    from app.concept_catalog_v1 import BY_KEY, SKILLS
    from app.services import learning
    monkeypatch.setattr(learning.rag,"get_model",lambda:None)
    monkeypatch.setattr(learning.sources,"token",lambda:None)
    tagged = {}
    from app.resource_catalog_v1 import RESOURCES
    for r in RESOURCES:
        tagged[r[0]] = set(r[9].split(","))
    plans = {i:plan_for(world,i) for i in (9,10)}
    topics = [t["name"] for t in world.req("GET","goals/{}/plans/{}".format(*plans[9]),i=9)["topics"] if t["name"] in SKILLS]
    assert len(topics)>=6
    checked = 0
    for topic in topics:
        concepts = [c["key"] for c in SKILLS[topic]]
        seen = []
        for i,c in ((9,concepts[0]),(10,concepts[1])):
            grade(world.ids[i],c,[False,False,True,False],world.clock)
            url = "goals/{}/plans/{}/resources".format(*plans[i])
            reply = world.req("POST",url,dict(topic=topic),i)
            top = reply["items"][0]
            assert reply["focus"]==BY_KEY[c]["name"]==top["concept"] and c in tagged[top["url"]],(topic,c,top["title"])
            assert "You answered 1 of 4 graded questions on it correctly." in top["reason"] and "3 incorrect answers in the last 30 days" in top["reason"]
            assert top["origin"]=="curated" and top["provider"] and top["checked"] and reply["discovery"] is False
            assert (top["seconds"] is None)==(top["kind"]!="Video")
            seen.append([r["title"] for r in reply["items"]])
            checked += 1
        assert seen[0]!=seen[1],topic
    # The same candidate asking about another concept gets that concept instead.
    url = "goals/{}/plans/{}/resources".format(*plans[9])
    other = world.req("POST",url,dict(topic="Python",concept="python.loops-and-iteration"),9)
    assert "the concept you opened" in other["items"][0]["reason"] and "no graded answers" in other["items"][0]["reason"]
    print(f"LEARNING resources matched {checked} weakness profiles across {len(topics)} topics")


def test_resource_filters_and_persistence(world, monkeypatch):
    from app.services import learning, learning_sources as sources
    from app.services.resource_match import KINDS
    monkeypatch.setattr(learning.rag,"get_model",lambda:None)
    monkeypatch.setattr(sources,"token",lambda:None)
    gid,pid = plan_for(world,11,ai=True)
    grade(world.ids[11],"python.sets-and-dictionaries",[False,True,False,False,False],world.clock)
    url = f"goals/{gid}/plans/{pid}/resources"
    ask = lambda **k: world.req("POST",url,dict(topic="Python",**k),11)
    everything = ask()
    assert everything["ai"] and all(r["concept"]=="Sets and dictionaries" for r in everything["items"])
    for kind,allowed in KINDS.items():
        reply = ask(kind=kind)
        assert reply["items"] and all(r["kind"] in allowed for r in reply["items"]) and reply["counts"]==everything["counts"]
    assert "Sets and dictionaries (Python)" in next(r for r in ask(kind="exercises",page=1)["items"] if r["exercise"])["exercise"]
    world.req("POST",url,dict(topic="Python",kind="podcasts"),11,422)
    # Walk the list while completing items. Nothing repeats and nothing is skipped.
    shown, reply = [], ask(kind="videos")
    while True:
        shown += reply["items"]
        world.req("PATCH",f"resources/{reply['items'][0]['id']}",dict(completed=True),11)
        if not reply["more"]:
            break
        reply = ask(kind="videos",seen=[r["id"] for r in shown])
    assert len({r["id"] for r in shown})==len(shown)==everything["counts"]["videos"]
    item = everything["items"][0]
    world.req("PATCH",f"resources/{item['id']}",dict(bookmarked=True,rating=5),11)
    world.req("PATCH",f"resources/{item['id']}",dict(bookmarked=True),4,404)
    kept = world.req("GET","resources/saved",i=11)[0]
    for f in ("title","provider","part","seconds","minutes","origin","facts","concept","url"):
        assert kept[f]==item[f],f
    assert kept["rating"]==5
    # AI wording runs only when asked, sees figures but no identity, and stays until the evidence changes.
    sent = []
    class Provider:
        def generate_json(self, messages, **kw):
            sent.append(str(messages))
            if self.down:
                raise TimeoutError
            return dict(reasons=["You answered 1 of 5 correctly, so rebuild one example by hand."])
        def close(self):
            pass
    monkeypatch.setattr(sources,"build_company_provider",Provider)
    Provider.down = True
    ask()
    assert not sent
    failed = ask(explain=[item["id"]])
    assert failed["explained"]==0 and [r["id"] for r in failed["items"]]==[item["id"]] and failed["items"][0]["facts"]==item["facts"]
    Provider.down = False
    from app.database import engine
    from sqlalchemy import text
    with engine.begin() as c:
        c.execute(text("update learning_cache set expires=now() where key like 'why:%'"))     # The 15 minute pause after a failure.
    done = ask(explain=[item["id"]])
    assert done["explained"]==1 and "rebuild one example" in done["items"][0]["tip"]
    assert next(r for r in ask()["items"] if r["id"]==item["id"])["tip"]==done["items"][0]["tip"]
    assert all("PRIVATE" not in s and "learner11" not in s and "1 of 5" in s for s in sent)
    grade(world.ids[11],"python.sets-and-dictionaries",[False],world.clock)
    assert ask(explain=[])["items"][0]["tip"] is None
    # An item another candidate was shown cannot be explained or skipped.
    other = plan_for(world,10)
    assert world.req("POST","goals/{}/plans/{}/resources".format(*other),dict(topic="Python",explain=[item["id"]]),10)["items"]==[]
    print("LEARNING resource filters, paging, privacy, wording and persistence passed")


def test_shared_measures(world):
    """Goals of one candidate share evidence. Each roadmap still reports only its own topics."""
    from app.concept_catalog_v1 import SKILLS
    i = 11
    first,pid = plan_for(world,i)
    second,_ = plan_for(world,i,role="Frontend Developer")
    third,_ = plan_for(world,i)
    report = lambda gid: world.req("GET",f"goals/{gid}/insights",i=i)
    names = lambda gid: {s["skill"] for s in report(gid)["skills"]}
    only = sorted(names(second)-names(first))
    assert only and "SQL" in names(first), "the two roles must differ for this test"
    # Practice on a topic outside the first roadmap is not part of its score.
    world.play(second,only[0],lambda *_:True,i)
    assert report(second)["measures"]["assessments"]==1 and report(second)["measures"]["score"]==100
    assert report(first)["measures"]["assessments"]==0 and report(first)["measures"]["score"] is None
    # Nor does its review count toward the first roadmap's compliance.
    world.clock.advance(days=1)
    world.play(second,only[0],lambda *_:True,i,concept=SKILLS[only[0]][0]["key"],purpose="revision")
    assert report(second)["compliance"]["on_time"]==1
    assert report(first)["compliance"]["on_time"]==0 and report(first)["compliance"]["percent"] is None
    # A quiz counts in every roadmap that has its topic, as its evidence already does.
    quiz = world.req("POST",f"goals/{first}/plans/{pid}/knowledge",dict(topic="SQL",difficulty="Beginner"),i)
    world.req("POST",f"knowledge/{quiz['id']}/submit",dict(answers=[0]*4),i)
    assert report(first)["measures"]["assessments"]==report(third)["measures"]["assessments"]==1
    assert report(first)["measures"]["score"]==report(third)["measures"]["score"]
    # The number of recent mistakes is the real number, not the length of the short list.
    for _ in range(2):
        world.play(first,"SQL",lambda *_:False,i,questions=12,minutes=30)
    wrong = sum(not r["correct"] for r in rows("evidence",world.ids[i]))
    day = world.req("POST",f"goals/{first}/today",dict(minutes=300,rebuild=True),i)
    item = next(x for x in day["items"] if x["kind"]=="mistakes")
    assert len(world.req("GET",f"goals/{first}/mistakes",i=i))==10 and wrong>10
    assert item["reason"].startswith(f"{wrong} incorrect answers"), item["reason"]
    print("LEARNING shared measures passed")


def test_timeout_reason(world):
    """The page ends a session itself when its timer reaches zero."""
    gid,_ = plan_for(world,11)
    for wait,reason in ((5,"Time limit reached"),(0,"Ended by you")):
        s = world.req("POST",f"goals/{gid}/practice",dict(topic="Python",minutes=5),11)
        world.clock.advance(minutes=wait)
        assert world.req("POST",f"practice/{s['id']}/end",i=11)["stop"]==reason
    print("LEARNING timeout reason passed")


def test_repeated_completion(world):
    """Completing a session again, as from a second tab, must not move its study time to a later day."""
    gid,pid = plan_for(world,11)
    task = complete(world,gid,pid,11,1)[0]
    study = lambda: [w for w in world.req("GET",f"goals/{gid}/insights",i=11)["weeks"] if w["minutes"]]
    world.clock.advance(days=8)
    before = study()
    world.req("PATCH",f"goals/{gid}/plans/{pid}/tasks/{task['id']}",dict(status="completed"),11)
    assert len(before)==1 and study()==before
    print("LEARNING repeated completion passed")


# Contrast of every visible text in the page or the open dialog. Returns the unreadable ones.
CONTRAST = """() => {
  const ctx=document.createElement('canvas').getContext('2d',{willReadFrequently:true});
  const rgba=c=>{ctx.clearRect(0,0,1,1);ctx.fillStyle=c;ctx.fillRect(0,0,1,1);const d=ctx.getImageData(0,0,1,1).data;return [d[0],d[1],d[2],d[3]/255]};
  const over=(a,b)=>[0,1,2].map(i=>a[i]*a[3]+b[i]*(1-a[3])).concat(1);
  const light=c=>{const [r,g,b]=c.map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4});return .2126*r+.7152*g+.0722*b};
  const root=document.querySelector('dialog[open]')??document.querySelector('.max-w-5xl');
  const bad=[];
  for(const e of root.querySelectorAll('*')) {
    const field=e.matches('input,select,textarea');
    const text=field?(e.value||e.placeholder||''):[...e.childNodes].filter(n=>n.nodeType===3).map(n=>n.data).join('').trim();
    if(!text || e.matches('option,style,script') || e.closest(':disabled,.sr-only,svg') || !e.checkVisibility({visibilityProperty:true,opacityProperty:true}) || !e.getBoundingClientRect().width) continue;
    let layers=[],paint=false;
    for(let n=e;n;n=n.parentElement) {
      const style=getComputedStyle(n);
      if(style.backgroundImage!=='none') {paint=true;break}
      const c=rgba(style.backgroundColor);layers.push(c);
      if(c[3]===1) break;
    }
    if(paint) continue;
    const back=layers.reverse().reduce((b,c)=>over(c,b),[255,255,255,1]);
    const front=over(rgba(getComputedStyle(e).color),back);
    const [x,y]=[light(front.slice(0,3)),light(back.slice(0,3))].sort((a,b)=>b-a);
    const size=parseFloat(getComputedStyle(e).fontSize),big=size>=24||size>=18.66&&+getComputedStyle(e).fontWeight>=700;
    const ratio=(x+.05)/(y+.05);
    if(ratio<(big?3:4.5)) bad.push(e.tagName+' '+ratio.toFixed(2)+' '+text.slice(0,40));
  }
  return [...new Set(bad)];
}"""


@pytest.mark.skipif(os.getenv("LEARNING_BROWSER")!="1",reason="needs Edge, Playwright and a production build")
def test_browser(world, tmp_path):
    """Built frontend against a real API process on the disposable cluster."""
    from http.server import ThreadingHTTPServer
    from pathlib import Path
    from threading import Thread
    import re
    import secrets
    from sqlalchemy import update
    from similarity_browser import Assets, check_browser
    from test_skill_load import instance
    from app import models as m
    from app.database import SessionLocal
    from app.utils import hash_password
    password = secrets.token_urlsafe(22)
    with SessionLocal.begin() as db:
        user = m.User(name="Synthetic",email="user40@recruito.com",role="user",password=hash_password(password))
        db.add(user)
        db.flush()
        uid = user.id
    shots = Path(os.environ["LEARNING_SHOTS"]) if os.getenv("LEARNING_SHOTS") else None

    def verify(login, origin, api):
        page = login(40)
        page.set_default_timeout(15000)
        button = lambda name,**k: page.get_by_role("button",name=name,exact=True,**k)
        nav = page.get_by_label("Career roadmap sections")
        tab = lambda name: nav.get_by_role("button",name=name,exact=True).click()
        unreadable, calls = [], []
        page.on("request",lambda r:calls.append((r.method,r.url.split("/career/")[1])) if "/career/" in r.url and r.method!="OPTIONS" else None)
        page.on("pageerror",lambda e:unreadable.append("script error "+str(e)[:200]))
        theme = lambda dark: page.evaluate("dark=>document.documentElement.classList.toggle('dark',dark)",dark)
        def check(name, full=False):
            page.mouse.move(0,0)      # Measure resting styles, not the button just clicked.
            page.wait_for_timeout(300)
            unreadable.extend(name+" "+x for x in page.evaluate(CONTRAST))
            if shots:
                page.screenshot(path=str(shots/(name+".png")),full_page=full)
        def shoot(name):
            """Both themes of one section."""
            for dark in (False,True):
                theme(dark)
                check(name+("-dark" if dark else "-light"),True)
        def play(right):
            """Answer through the page. Keys come from the test database, never from the browser."""
            while True:
                page.get_by_text(re.compile("Question \\d+ of up to|Back to practice")).first.wait_for()
                if button("Back to practice").count():
                    return
                number = int(re.search(r"\d+",page.get_by_text(re.compile("Question \\d+ of up to")).inner_text()).group())
                with SessionLocal() as db:
                    sid = db.query(m.adaptive_tables["sessions"].c.id).filter_by(user_id=uid).order_by(m.adaptive_tables["sessions"].c.id.desc()).first()[0]
                item = world.keys(sid)[number-1]
                assert item["explanation"] not in page.locator("form").inner_text()
                value = item["key"] if right(number) else (item["key"]+1)%4 if item["options"] else item["key"]+1
                if item["options"]:
                    page.get_by_role("radio").nth(value).check()
                else:
                    page.get_by_label("Whole number answer").fill(str(value))
                button("Submit answer").click()
                page.get_by_text(re.compile(f"Question {number+1} of up to|Back to practice")).first.wait_for()
        page.get_by_role("link",name="Career Roadmap").click()
        button("New goal").click()
        page.locator("form select").first.select_option("Data Analyst")
        page.locator("[name=target]").fill(str(date.today()+timedelta(days=20)))
        page.locator("[name=objective]").fill("Produce a sales dashboard")
        page.locator("[name=days]").fill("7")
        button("Save goal").click()
        assert not nav.count()
        button("Generate roadmap").click()
        page.get_by_text("Weekly plan",exact=True).wait_for()
        page.get_by_text("Your roadmap matches your progress",exact=False).wait_for()
        tab("Overview")
        page.get_by_text("Estimated knowledge",exact=True).wait_for()
        page.get_by_text("No data").first.wait_for()
        tab("Learning Analytics")
        page.get_by_text("No eligible answers yet",exact=False).wait_for()
        tab("Revision Center")
        page.get_by_text("No revisions yet",exact=False).wait_for()
        print("LEARNING browser empty states passed")

        # Quiz dialog. It takes its theme from the page when it opens.
        tab("My Roadmap")
        dialog = page.get_by_role("dialog")
        docker = os.getenv("LEARNING_DOCKER")=="1"
        topic = page.locator("details").filter(has=page.get_by_text("Python",exact=True)).last
        topic.locator("summary").click()
        for dark in (False,True):
            theme(dark)
            topic.get_by_role("button",name="Test Your Knowledge").click()
            dialog.get_by_text("No submitted attempts yet",exact=False).wait_for()
            check("quiz-start"+("-dark" if dark else "-light"))
            dialog.get_by_role("button",name=re.compile("Start quiz|Resume quiz")).click()
            dialog.get_by_role("radio").first.wait_for()
            dialog.get_by_label("Program").fill("print(1)")
            check("quiz-questions"+("-dark" if dark else "-light"))
            page.once("dialog",lambda d:d.accept())
            dialog.get_by_role("button",name="Close").click()
        topic.get_by_role("button",name="Test Your Knowledge").click()
        dialog.get_by_role("button",name="Resume quiz").click()
        with SessionLocal() as db:
            paper = db.query(m.knowledge_attempts.c.paper).order_by(m.knowledge_attempts.c.id.desc()).first()[0]
        for n,q in enumerate(paper["items"]):
            if q.get("options"):
                dialog.locator("fieldset").nth(n).get_by_role("radio").nth((q["key"]+1)%len(q["options"])).check()
            elif "key" in q:
                dialog.locator("fieldset").nth(n).get_by_role("textbox").fill(str(q["key"]+1))
        if docker:
            dialog.get_by_label("Program").fill(paper["items"][-1]["problem"]["reference"])
            page.set_default_timeout(60000)
            dialog.get_by_role("button",name="Run samples").click()
            dialog.get_by_text("Sample 1 / passed",exact=False).wait_for()
        calls.clear()
        dialog.get_by_role("button",name=re.compile("^Submit quiz")).click()
        dialog.get_by_text("Python score "+("25" if docker else "0")+"%",exact=False).wait_for()
        page.set_default_timeout(15000)
        assert any(c[1].endswith("/changes") for c in calls), "a graded quiz must refresh the roadmap suggestions"
        check("quiz-report-dark")
        dialog.get_by_role("button",name="Close").click()
        tab("Overview")
        page.get_by_text("Average of 1 graded",exact=False).wait_for()
        page.get_by_text("1 of 1" if docker else "Verified code",exact=True).wait_for()
        tab("Revision Center")
        page.get_by_text(re.compile("Upcoming · [1-9]")).wait_for()
        print("LEARNING browser quiz, themes and evidence passed",f"docker={docker}")

        tab("Today's Plan")
        page.get_by_text("Today's study plan",exact=True).wait_for()
        button("Mark session complete").first.click()
        page.get_by_text(re.compile(r"[1-9]\d* minutes done")).wait_for()
        page.reload()
        page.get_by_text(re.compile(r"[1-9]\d* minutes done")).wait_for()     # Section and progress survive a refresh.
        page.get_by_label("Minutes available today").fill("150")
        button("Rebuild plan").click()
        page.get_by_text("of 150 minutes planned",exact=False).wait_for()
        shoot("today")
        print("LEARNING browser daily plan and persistence passed")

        tab("Adaptive Practice")
        page.locator("form select").nth(0).select_option("SQL")
        button("Start adaptive practice").click()
        page.get_by_text("Question 1 of up to",exact=False).wait_for()
        shoot("question")
        page.reload()
        button("Resume").click()
        play(lambda n:n<=3)
        page.get_by_text("Estimate before",exact=True).wait_for()
        shoot("report")
        button("Back to practice").click()
        for concept in ("GROUP BY",)*2:
            page.locator("form select").nth(0).select_option("SQL")
            page.locator("form select").nth(1).select_option(label=concept)
            button("Start adaptive practice").click()
            play(lambda n:False)
            button("Back to practice").click()
        page.get_by_text("View report",exact=True).first.wait_for()
        print("LEARNING browser adaptive practice, resume and report passed")

        tab("Revision Center")
        page.get_by_text(re.compile("Upcoming · [1-9]")).wait_for()
        table = m.adaptive_tables["schedules"]
        with SessionLocal.begin() as db:      # Make every review overdue instead of waiting.
            db.execute(update(table).where(table.c.user_id==uid).values(due=date.today()-timedelta(days=3)))
        page.reload()
        page.get_by_text(re.compile("Overdue · [1-9]")).wait_for()
        shoot("revision")
        button("Good").first.click()
        page.get_by_text("is next due on",exact=False).wait_for()
        page.get_by_label("Postpone").first.select_option("2")
        page.get_by_text("Completed and postponed · ",exact=False).wait_for()
        button("Take a short quiz").first.click()
        page.get_by_text("Question 1 of up to",exact=False).wait_for()
        play(lambda n:True)
        button("Back to practice").click()
        print("LEARNING browser revision, postpone and revision quiz passed")

        tab("My Roadmap")
        button("Preview changes").click()
        page.get_by_text("Preview · Not applied yet",exact=True).wait_for()
        shoot("changes")
        button("Keep current roadmap").click()
        page.get_by_text("You declined these suggestions",exact=False).wait_for()
        button("Preview changes").click()
        button("Accept changes").click()
        page.get_by_text("Roadmap · Version 2",exact=True).wait_for()
        page.get_by_text("1 h completed",exact=True).wait_for()
        page.reload()
        page.get_by_text("Roadmap · Version 2",exact=True).wait_for()
        print("LEARNING browser roadmap preview, rejection and acceptance passed")

        tab("Overview")
        page.get_by_text("Strengths and weaknesses",exact=True).wait_for()
        page.get_by_text("Weak",exact=True).first.wait_for()
        button("Why am I struggling?").click()
        page.get_by_text("answers correct",exact=False).first.wait_for()
        page.get_by_text("<1%",exact=True).wait_for()      # One hour of a long plan is not nothing.
        shoot("overview")

        page.set_default_timeout(60000)
        button("Learning resources").first.click()
        cards = dialog.get_by_role("article")
        cards.first.wait_for()
        assert "nearr" not in dialog.inner_text() and cards.count()==3
        dialog.get_by_text(re.compile(r"You answered \d+ of \d+ graded questions on it correctly")).first.wait_for()
        for link in dialog.locator("h3 a").all():
            assert link.get_attribute("href").startswith("https://") and link.locator("svg").count()==1
        shoot_dialog = check
        shoot_dialog("resources")
        first = cards.first.get_by_role("heading",level=3).inner_text()
        cards.first.get_by_role("button",name="Bookmark",exact=True).click()
        cards.first.get_by_role("button",name="Mark completed").click()
        cards.first.get_by_role("button",name="Rate 4 out of 5").click()
        cards.first.locator('[aria-label="Rate 4 out of 5"][aria-pressed="true"]').wait_for()
        dialog.get_by_role("button",name="Show alternatives").click()
        dialog.get_by_role("button",name="Previous").wait_for()
        assert first not in [h.inner_text() for h in dialog.locator("h3").all()]
        dialog.get_by_role("button",name=re.compile("^Videos")).click()
        dialog.get_by_text("Video length").first.wait_for()
        assert cards.count()==dialog.get_by_text(re.compile("^(Video|Playlist)$")).count()
        shoot_dialog("resources-videos")
        dialog.get_by_role("button",name="Close").click()
        page.evaluate("document.documentElement.classList.toggle('dark')")
        button("Learning resources").first.click()
        cards.first.wait_for()
        shoot_dialog("resources-theme")
        dialog.get_by_role("button",name="Close").click()
        page.evaluate("document.documentElement.classList.toggle('dark')")
        button("Learning resources").first.click()
        dialog.get_by_role("button",name=re.compile("^Practice exercises")).click()
        dialog.get_by_text("Exercise",exact=True).first.wait_for()
        page.set_viewport_size(dict(width=390,height=844))
        page.wait_for_timeout(300)
        assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")
        shoot_dialog("resources-mobile")
        page.set_viewport_size(dict(width=1280,height=900))
        dialog.get_by_role("button",name="Close").click()
        shoot("overview-coach")
        tab("Learning Analytics")
        page.get_by_text("All assessed concepts",exact=True).wait_for()
        page.wait_for_timeout(400)
        shoot("analytics")
        tab("Adaptive Practice")
        page.get_by_text("Practice history",exact=True).wait_for()
        shoot("practice")
        tab("My Roadmap")
        page.get_by_text("Weekly plan",exact=True).wait_for()
        shoot("roadmap")
        page.reload()
        tab("My Roadmap")
        page.get_by_text("Saved resources",exact=True).click()
        dialog.get_by_text("Completed",exact=True).wait_for()
        dialog.locator('[aria-label="Rate 4 out of 5"][aria-pressed="true"]').wait_for()
        assert dialog.locator("h3").inner_text()==first
        shoot_dialog("resources-saved")
        dialog.get_by_role("button",name="Close").click()

        # The page of its own: same matches and saved items, one topic at a time.
        page.get_by_role("link",name="Learning Resources",exact=True).click()
        page.get_by_role("heading",name="Learning Resources",exact=True).wait_for()
        listed = page.get_by_role("article")
        listed.first.wait_for()
        assert listed.count()==3 and page.get_by_text("Start here",exact=True).count()<=1
        skills = page.get_by_role("list").filter(has=page.get_by_role("button",name=re.compile("Python"))).last
        skills.get_by_role("button",name=re.compile("Python")).click()
        page.get_by_role("heading",name="Python",exact=True).wait_for()
        listed.first.wait_for()
        assert "topic=Python" in page.url
        shoot("resources-page")
        page.get_by_label("Learning resource sections").get_by_role("button",name="Saved").click()
        page.get_by_role("heading",name=first,exact=False).wait_for()
        assert listed.count()==1
        page.reload()
        page.get_by_role("heading",name=first,exact=False).wait_for()
        shoot("resources-page-saved")
        page.set_viewport_size(dict(width=390,height=844))
        page.get_by_label("Learning resource sections").get_by_role("button",name="For your roadmap").click()
        page.get_by_label("Skill",exact=True).select_option("Python")
        listed.first.wait_for()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.set_viewport_size(dict(width=1280,height=900))
        page.get_by_role("link",name="Career Roadmap",exact=True).click()
        page.get_by_text("Weekly plan",exact=True).wait_for()
        print("LEARNING browser resources page passed")

        for problem in sorted(set(unreadable)):
            print("LEARNING unreadable",problem)
        page.set_default_timeout(15000)
        # The open goal and section survive a refresh, also when it is not the newest goal.
        picker = page.get_by_label("Career goal",exact=True)
        assert not picker.count(), "one goal needs no picker"
        first_goal = re.search(r"goal=(\d+)",page.url).group(1)
        button("New goal").click()
        theme(True)
        page.locator("form select").first.select_option("Frontend Developer")
        page.locator("[name=target]").fill(str(date.today()+timedelta(days=60)))
        page.locator("[name=objective]").fill("Build an interface")
        shoot("goal-form")
        button("Save goal").click()
        button("Generate roadmap").wait_for()
        assert picker.input_value()!=first_goal
        # A failed request says why, readably, and can be retried.
        page.route("**/analysis",lambda r:r.abort())
        button("Edit").click()
        button("Save goal").click()
        page.get_by_role("alert").wait_for()
        shoot("error")
        page.unroute("**/analysis")
        button("Refresh").click()
        page.get_by_role("alert").wait_for(state="detached")
        picker.select_option(first_goal)
        page.get_by_text("Weekly plan",exact=True).wait_for()
        tab("Overview")
        page.get_by_text("Strengths and weaknesses",exact=True).wait_for()
        calls.clear()
        page.reload()
        page.get_by_text("Strengths and weaknesses",exact=True).wait_for()
        assert picker.input_value()==first_goal
        page.wait_for_timeout(500)
        repeated = {c for c in calls if calls.count(c)>1}
        print("LEARNING browser requests on refresh",len(calls),sorted(repeated))
        assert not repeated
        for name in ("Today's Plan","Adaptive Practice","Revision Center","Learning Analytics","My Roadmap"):
            calls.clear()
            tab(name)
            page.wait_for_timeout(700)
            print("LEARNING browser requests",name,[c[0]+" "+re.sub(r"\d+","#",c[1]) for c in calls])
            assert len(calls)==len(set(calls))<=2
        assert not unreadable
        print("LEARNING browser resource evidence, filters, themes and persistence passed")
        tab("Learning Analytics")
        page.locator(".recharts-surface").first.wait_for()
        shoot("analytics")
        page.evaluate("document.documentElement.classList.toggle('dark')")
        shoot("analytics-theme")
        page.evaluate("document.documentElement.classList.toggle('dark')")
        page.set_viewport_size(dict(width=390,height=844))
        for name in ("Overview","My Roadmap","Today's Plan","Adaptive Practice","Revision Center","Learning Analytics"):
            tab(name)
            page.wait_for_timeout(500)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),name
        shoot("mobile")
        # A failed request shows a retry instead of a blank page.
        page.route("**/revision",lambda r:r.abort())
        tab("Revision Center")
        page.get_by_role("alert").get_by_text("Retry").wait_for()
        page.unroute("**/revision")
        page.get_by_role("alert").get_by_text("Retry").click()
        page.get_by_text(re.compile("Upcoming · ")).wait_for()
        print("LEARNING browser coach, analytics, mobile and retry passed")

    with ThreadingHTTPServer(("127.0.0.1",0),Assets) as web:
        os.environ["CORS_ORIGINS"] = f"http://127.0.0.1:{web.server_port}"
        with instance(tmp_path,1) as server:
            web.api = str(server.base_url).rstrip("/")
            Thread(target=web.serve_forever,daemon=True).start()
            try:
                check_browser(server,password,None,None,None,None,live=verify)
            except Exception as exc:
                import traceback
                print("LEARNING browser failure",str(exc).replace("\n"," ")[:140],
                    [f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename==__file__])
                raise
            finally:
                web.shutdown()
