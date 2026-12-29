"""Opt-in loopback test, called only after the disposable roadmap migration."""
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date,timedelta
from statistics import median
from threading import Barrier
from time import perf_counter

from app import models as m
from app.auth import create_access_token
from app.database import engine,SessionLocal
from app.roadmap_catalog_v1 import ROLES
from test_skill_load import instance

N=100


def verify(plan, i, form, credit):
    assert all(plan["goal"][k]==v for k,v in form.items())
    evidence=plan["profile"]
    assert evidence["resume"]==(i%2==0)
    assert ("python" in evidence["skills"])==(i%2==0)
    assert {s for s in evidence["skills"] if s.startswith("case-")}=={f"case-{i}"}
    assert "Self-reported" in evidence["skills"]["sql"]["claims"]
    assert "Profile" in evidence["skills"]["git"]["claims"]
    assert evidence["practice"]["Aptitude"]["average"]==(40 if i%3==0 else 85)
    topics=plan["topics"]
    assert topics[-1]["name"]=="Interview preparation"
    seen=set()
    times=Counter()
    t=plan["timing"]
    start=date.fromisoformat(t["start"])
    minutes=done=0
    prior=0
    for topic in topics:
        assert set(topic["prerequisites"])<=seen and topic["name"] not in seen
        seen.add(topic["name"])
        assert sum(x["minutes"] for x in topic["tasks"])==topic["minutes"]
        for x in topic["tasks"]:
            assert 0<x["minutes"]<=60
            minutes+=x["minutes"]
            if x["status"]=="completed":
                done+=x["minutes"]
            if x["carried"]:
                assert x["status"]=="completed"
                continue
            offset=(date.fromisoformat(x["day"])-start).days
            assert offset>=prior and offset%7<form["days"]
            times[offset]+=x["minutes"]
            prior=offset
    assert ("Quantitative reasoning" in seen)==(i%3==0)
    assert form["technologies"][0] in seen
    assert minutes==t["total"] and done==credit==plan["progress"]["completed"]
    assert plan["progress"]["percent"]==100*credit//minutes
    daily=int(60*form["hours"])
    assert max(times.values())<=daily and sum(times.values())==t["remaining"]
    days=(date.fromisoformat(form["target"])-start).days+1
    capacity=sum(daily for d in range(days) if d%7<form["days"])
    assert capacity==t["capacity"] and t["shortfall"]==max(0,t["remaining"]-capacity)
    assert t["finish"]==str(start+timedelta(days=max(times)))
    assert bool(t["shortfall"])==(i%2==0)


def run(tmp_path):
    assert (engine.url.host,engine.url.username,engine.url.database)==("127.0.0.1","testonly","postgres")
    assert os.environ["ROADMAP_TEST"]=="isolated" and not os.environ["GEMINI_API_KEY"]
    headers=[]
    forms=[]
    with SessionLocal.begin() as db:
        for i in range(N):
            user=m.User(name="Synthetic",email=f"road-{i}@example.invalid",password="disabled",role="user",skills=["Git"])
            db.add(user)
            db.flush()
            headers.append(dict(Authorization="Bearer "+create_access_token(dict(id=user.id,sub=user.email))))
            if i%2==0:
                db.add(m.Resume(user_id=user.id,parsed_text="Python PRIVATE",stored_path="synthetic",original_filename="synthetic"))
            db.add(m.AptitudeTest(user_id=user.id,practice_type="aptitude",status="completed",percentage=40 if i%3==0 else 85))
            role=list(ROLES)[i%len(ROLES)]
            forms.append(dict(role=role if role!="Custom" else "Systems specialist",
                objective=f"Objective {i}",current=["SQL",f"case-{i}"],
                technologies=[["React","Docker","Pandas"][i%3]],format="Mixed",cost="Free",language="English",
                hours=[.5,2,1.5,3][i%4],days=1+i%7,level=["Beginner","Intermediate","Experienced"][i%3],
                target=str(date.today()+timedelta(days=2 if i%2==0 else 1600)),ai=False))
    base="/career/goals"
    with ThreadPoolExecutor(N) as pool:
        def wave(label,method,path,body=lambda i:None,allowed=(200,),race=False):
            gate=Barrier(N,timeout=45)
            def send(j):
                i=j//2 if race else j
                gate.wait()
                start=perf_counter()
                try:
                    r=client.request(method,path(i),headers=headers[i],json=body(i),timeout=75)
                    dt=perf_counter()-start
                    return r.status_code,dt,r.json() if r.status_code==200 else None
                except Exception as exc:
                    return type(exc).__name__,perf_counter()-start,None
            rows=list(pool.map(send,range(N)))
            codes=Counter(x[0] for x in rows)
            lat=sorted(x[1] for x in rows)
            print("ROADMAP",label,dict(codes),"p50 p95 max",*[round(x,3) for x in (median(lat),lat[94],lat[-1])],flush=True)
            assert set(codes)<=set(allowed)
            return [r[2] for r in rows]

        with instance(tmp_path,1,keepalive=N) as client:
            goals=wave("create","POST",lambda i:base,lambda i:forms[i])
            urls=[base+"/"+str(g["id"])+"/plans" for g in goals]
            plans=wave("generate","POST",urls.__getitem__,lambda i:dict(revision=1))
            assert len({p["id"] for p in plans})==N
            links=[url+"/"+str(p["id"]) for url,p in zip(urls,plans)]
            assert plans==wave("replay","POST",urls.__getitem__,lambda i:dict(revision=1))
            data=wave("read","GET",links.__getitem__)
            active_paths=[[],[]]
            active_topics=[]
            active_minutes=[]
            taskpaths=[]
            credits=[]
            for i,plan in enumerate(data):
                verify(plan,i,forms[i],0)
                task=plan["topics"][0]["tasks"][0]
                taskpaths.append(links[i]+"/tasks/"+str(task["id"]))
                credits.append(task["minutes"])
                topic=max(plan["topics"][1:],key=lambda t:len(t["tasks"]))
                active_topics.append(topic["name"])
                active_minutes.append(sum(t["minutes"] for t in topic["tasks"][:2]))
                for idx in range(2):
                    active_paths[idx].append(links[i]+"/tasks/"+str(topic["tasks"][idx]["id"]))
            del data
            wave("foreign","PATCH",lambda i:taskpaths[(i+1)%N],lambda i:dict(status="completed"),(404,))
            for status in ["in_progress","completed"]:
                wave(status,"PATCH",taskpaths.__getitem__,lambda i:dict(status=status))
            wave("complete replay","PATCH",taskpaths.__getitem__,lambda i:dict(status="completed"))
            for paths in active_paths:
                wave("active","PATCH",paths.__getitem__,lambda i:dict(status="in_progress"))
            def regen(i):
                return dict(revision=1,previous=plans[i]["id"])
            races=wave("race","POST",urls.__getitem__,regen,(200,409),True)
            for i in range(0,N,2):
                assert len({r["id"] for r in races[i:i+2] if r})==1
            fresh=wave("regenerate","POST",urls.__getitem__,regen)
            assert len({p["id"] for p in fresh+plans})==2*N

        with instance(tmp_path,2,keepalive=N) as client:
            saved=wave("restart","GET",lambda i:urls[i]+"/"+str(fresh[i]["id"]))
            for i,p in enumerate(saved):
                verify(p,i,forms[i],credits[i])
                assert p["version"]==2 and p["topics"][0]["tasks"][0]["carried"]
                topic=next(t for t in p["topics"] if t["name"]==active_topics[i])
                active=[t for t in topic["tasks"] if t["status"]=="in_progress"]
                assert len(active)>=2 and sum(t["minutes"] for t in active)==active_minutes[i]
            history=wave("history","GET",urls.__getitem__)
            for i,h in enumerate(history):
                assert [x["id"] for x in h]==[fresh[i]["id"],plans[i]["id"]]
            wave("old write","PATCH",taskpaths.__getitem__,lambda i:dict(status="pending"),(409,))
        with SessionLocal() as db:
            ids=[g["id"] for g in goals]
            assert db.query(m.CareerPlan).filter(m.CareerPlan.goal_id.in_(ids)).count()==200
            tasks=db.query(m.CareerTask).join(m.CareerMilestone).join(m.CareerPlan).filter(m.CareerPlan.goal_id.in_(ids))
            assert tasks.filter(m.CareerTask.status=="completed").count()==200
            from sqlalchemy import func
            active=tasks.filter(m.CareerTask.status=="in_progress")
            assert active.count()>=400
            assert active.with_entities(func.sum(m.CareerTask.minutes)).scalar()==2*sum(active_minutes)
            print("ROADMAP verified 100 users 200 versions",tasks.count(),"tasks")
