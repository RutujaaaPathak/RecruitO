"""Synchronized HTTP races across independent workers. Never use the live DB."""
import os
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime,timedelta,timezone
from threading import Barrier
from time import perf_counter

import pytest
from sqlalchemy import text
from app import models as m
from test_skill_load import instance

PREFIX="/interview-scheduling"
CLUSTER=os.getenv("SCHEDULE_CLUSTER")=="1"
N,WIDTH,NODES=(1000,8,3) if CLUSTER else (100,2,2)
WORKERS=100


@pytest.mark.skipif(os.getenv("SCHEDULE_TEMP_PG")!="isolated", reason="disposable cluster only")
def test_scheduling_load(tmp_path):
    from app.database import engine,SessionLocal
    from app.auth import create_access_token
    assert engine.url.host=="127.0.0.1" and engine.url.database=="postgres"
    assert engine.url.username=="testonly" and not os.environ["EMAIL_PASSWORD"]
    assert os.environ["RECRUITO_ML_EMAIL"]=="off"
    with engine.begin() as db:
        assert db.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'"))==0
        db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    m.Base.metadata.create_all(engine)
    headers={}
    with SessionLocal.begin() as db:
        for uid in range(1,N+3):
            user=m.User(id=uid,name=f"Demo {uid}",email=f"demo{uid}@example.org",
                        role="company" if uid<=2 else "user",password="disabled")
            db.add(user)
            headers[uid]={"Authorization":"Bearer "+create_access_token(dict(id=uid,sub=user.email))}
        db.flush()
        for owner in (1,2):
            db.add(m.Company(id=owner,user_id=owner,approved=True,name=f"Team {owner}"))
        db.flush()
        for owner in (1,2):
            db.add(m.Job(id=owner,company_id=owner,title="QA role"))
        db.flush()
        for i in range(N):
            for owner in (1,2):
                db.add(m.Application(id=2*i+owner,user_id=3+i,job_id=owner))

    with ExitStack() as stack:
        clients=[stack.enter_context(instance(tmp_path,i,keepalive=100)) for i in range(NODES)]
        pool=stack.enter_context(ThreadPoolExecutor(WORKERS))
        totals=Counter()
        elapsed_total=0
        nodes=Counter()
        print("SCHED candidates",N,"workers",WORKERS,"panel",WIDTH,"nodes",NODES)
        def call(node,uid,route,body):
            method="PUT" if route=="/calendars" else "POST"
            return clients[node].request(method,PREFIX+route,headers=headers[uid],json=body)
        def wave(name,jobs,expected):
            assert len(jobs)==N
            nonlocal elapsed_total
            barrier=Barrier(WORKERS+1,timeout=45)
            def run(i):
                if i<WORKERS:
                    barrier.wait()
                t=perf_counter()
                r=call(i%NODES,*jobs[i])
                return r,perf_counter()-t
            tasks=[pool.submit(run,i) for i in range(N)]
            start=perf_counter()
            barrier.wait()
            runs=[f.result() for f in tasks]
            elapsed=perf_counter()-start
            counts=Counter(r.status_code for r,_ in runs)
            totals.update(counts)
            elapsed_total+=elapsed
            nodes.update(i%NODES for i in range(N))
            ms=sorted(round(dt*1000) for _,dt in runs)
            print("SCHED",name,dict(counts),"seconds",round(elapsed,3),"ms p50/p95/p99/max",*[ms[i] for i in (N//2-1,N*95//100-1,N*99//100-1,N-1)])
            assert counts==expected
            return [r for r,_ in runs]

        hours=dict(zone="UTC",windows=[dict(day=d,start="06:00",end="21:00") for d in range(7)])
        ok={200:N}
        wave("availability",[(3+i,"/calendars",hours) for i in range(N)],ok)
        panels={}
        for owner in (1,2):
            ids=[]
            for j in range(10*WIDTH):
                r=call(owner-1,owner,"/calendars",dict(hours,label=f"Interviewer {j}"))
                assert r.status_code==200
                ids.append(r.json()["id"])
            panels[owner]=[ids[i:i+WIDTH] for i in range(0,len(ids),WIDTH)]

        day=(datetime.now(timezone.utc)+timedelta(days=2)).replace(hour=8,minute=0,second=0,microsecond=0)
        def plan(i,owner,start,panel=None):
            return dict(application_id=2*i+owner,round_number=1,duration=30,buffer=10,
                        panel=panel or panels[owner][i%10],after=start.isoformat(),
                        before=(start+timedelta(minutes=30)).isoformat())
        shared=panels[1][0][0]
        broad=wave("14-day-search",[(1,"/suggest",dict(plan(i,1,day),
                         before=(day+timedelta(days=14)).isoformat())) for i in range(N)],ok)
        assert all(r.json()["total"]>500 and len(r.json()["slots"])==30 for r in broad)
        clash=[(1,"/confirm",dict(plan(i,1,day,[shared,*panels[1][i%10][1:]]),
                   start=day.isoformat(),key=f"shared-slot-{i}")) for i in range(N)]
        race=wave("one-interviewer",clash,{200:1,409:N-1})
        winner=next(r.json() for r in race if r.status_code==200)
        assert all("busy" in r.json()["detail"] for r in race if r.status_code==409)
        assert call(1,1,f"/{winner['id']}/response",dict(action="cancel",version=1,key="cancel-shared-slot")).status_code==200
        def moment(i):
            return day+timedelta(hours=(i//10)%10,days=i//100 if CLUSTER else i//10)
        plans=[plan(i,1,moment(i)) for i in range(N)]
        ranked=wave("suggest",[(1,"/suggest",p) for p in plans],ok)
        assert all(r.json()["total"]==1 for r in ranked)
        winners={}
        for offset in (0,N//2):
            requests=[]
            for i in range(offset,offset+N//2):
                for owner in (1,2):
                    p=plan(i,owner,moment(i))
                    requests.append((owner,"/confirm",dict(p,start=ranked[i].json()["slots"][0]["start"],key=f"candidate-{i:03}-{owner}")))
            responses=wave("candidate-race",requests,{200:N//2,409:N//2})
            for j,r in enumerate(responses):
                i=offset+j//2
                if r.status_code==200:
                    assert i not in winners and r.json()["user_id"]==3+i
                    winners[i]=(requests[j],r.json())
                else:
                    assert "busy" in r.json()["detail"]
        # Replays must be harmless. Losing employers cannot book in the buffer alone.
        # Distribute retries by candidate instead of employer.
        retry_jobs=[(i,winners[i][0]) for i in range(N)]
        retries=wave("idempotent-retry",[job for _,job in retry_jobs],ok)
        assert all(r.json()["id"]==winners[i][1]["id"] for i,r in enumerate(retries))
        blocked=[]
        for i in range(N):
            owner=3-winners[i][0][0]
            start=moment(i)+timedelta(minutes=45)
            blocked.append((owner,"/confirm",dict(plan(i,owner,start),start=start.isoformat(),key=f"buffer-only-{i}")))
        conflicts=wave("buffer",blocked,{409:N})
        assert all("busy" in r.json()["detail"] for r in conflicts)
        accepts=[(3+i,f"/{winners[i][1]['id']}/response",dict(action="accept",version=1,key=f"accept-candidate-{i}")) for i in range(N)]
        responses=wave("accept",accepts,ok)
        assert all(r.json()["response"]=="accepted" and set(r.json()["interview_preferences"])=={"duration"} for r in responses)
        wave("accept-retry",accepts[::-1],ok)
        if CLUSTER:
            # A winner already has this round booked. Search from the other
            # employer, so the candidate's existing booking must still block it.
            searches=[]
            for i in range(N):
                owner=3-winners[i][0][0]
                searches.append((owner,"/suggest",dict(plan(i,owner,day),
                                before=(day+timedelta(days=14)).isoformat())))
            loaded=wave("populated-search",searches,ok)
            for i,r in enumerate(loaded):
                assert 0<r.json()["total"]<broad[i].json()["total"]
                assert len(r.json()["slots"])==30
                assert all(abs(datetime.fromisoformat(slot["start"])-moment(i))>=timedelta(minutes=50)
                           for slot in r.json()["slots"])
        print("SCHED timed",dict(totals),"per node",dict(nodes),"seconds",round(elapsed_total,2),
              "req/s",round(sum(totals.values())/elapsed_total,1))
        with SessionLocal() as db:
            active=db.query(m.Interview).filter_by(status="scheduled").all()
            assert len(active)==N and db.query(m.Interview).filter_by(status="cancelled").count()==1
            assert db.query(m.Notification).count()==2*N+2
            events=Counter(a for (a,) in db.query(m.InterviewEvent.action))
            assert events==dict(availability=N+20*WIDTH,scheduled=N+1,cancel=1,accept=N)
            intervals=defaultdict(list)
            for row in active:
                p=row.interview_preferences
                assert p["response"]=="accepted" and len(p["panel"])==WIDTH
                assert row.id==winners[row.user_id-3][1]["id"]
                for resource in [("candidate",row.user_id)]+[("panel",x) for x in p["panel"]]:
                    intervals[resource].append((row.scheduled_at-timedelta(minutes=p["buffer"]),
                        row.scheduled_at+timedelta(minutes=p["duration"]+p["buffer"])))
            assert len({r.user_id for r in active})==N
            for slots in intervals.values():
                slots.sort()
                assert all(left[1]<=right[0] for left,right in zip(slots,slots[1:]))
            print("SCHED verified",len(active),"accepted, calendars used",len(intervals)-N,"overlaps 0, events",sum(events.values()),"notifications",2*N+2)
