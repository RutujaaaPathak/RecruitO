"""100 synchronized candidate sessions on one isolated HTTP server."""
from contextlib import ExitStack
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from math import ceil
import os
from threading import Barrier
from time import perf_counter

import pytest
from sqlalchemy import text

from app import models as m
from test_assessment_paper_snapshots import _company, _company_user, _mcq, _section, _user
from test_skill_load import instance

TOPICS = {"aptitude": ["logic","ratios","arithmetic"], "technical": ["sql","python","networks"]}


@pytest.mark.skipif(os.getenv("IRT_TEMP_PG")!="isolated",reason="disposable PostgreSQL only")
def test_adaptive_load(tmp_path):
    from app.database import engine, SessionLocal
    from app.auth import create_access_token
    assert engine.url.host=="127.0.0.1" and engine.url.database=="postgres"
    assert engine.url.username=="testonly" and os.environ["RECRUITO_ML_EMAIL"]=="off"
    with engine.begin() as db:
        assert db.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'"))==0
        db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    m.Base.metadata.create_all(engine)
    batches = int(os.getenv("IRT_BATCHES","0"))
    size = 100 * max(batches,1)
    nodes,bank = (3,900) if batches else (1,90)
    headers, papers, keys = {}, {}, {}
    with SessionLocal.begin() as db:
        owner = _company_user(db,1)
        company = _company(db,owner)
        for uid in range(2,2+size):
            _user(db,uid)
        for u in db.query(m.User):
            headers[u.id]={"Authorization":"Bearer "+create_access_token(dict(id=u.id,sub=u.email))}
        for kind,topics in TOPICS.items():
            a=m.Assessment(company_id=company.id,title="Synthetic "+kind,status="published",duration_minutes=30)
            db.add(a)
            db.flush()
            s=_section(db,a,1,m.AssessmentSectionTypeEnum(kind))
            s.settings={"adaptive_v1":dict(length=12,topics=topics)}
            papers[kind]=a.id
            for i in range(bank):
                q=_mcq(db,s,i+1,f"{kind} prompt {i}",i%4)
                q.category=topics[i//(bank//3)]
                q.difficulty=("easy","medium","hard")[i%3]
                keys[q.id]=i%4

    with ExitStack() as stack:
        clients=[stack.enter_context(instance(tmp_path,i,keepalive=100)) for i in range(nodes)]
        client=clients[0]
        print("IRT servers",nodes,"items per bank",bank,"sessions",size)
        jobs=[]
        for index,kind in enumerate(TOPICS):
            ids=list(range(2+index,2+size,2))
            for start_id in range(0,len(ids),25):
                batch=ids[start_id:start_id+25]
                r=client.post(f"/assessments/{papers[kind]}/assignments",headers=headers[1],json={"candidate_ids":batch})
                assert r.status_code==201 and len(r.json())==len(batch)
            jobs.extend((uid,kind) for uid in ids)
        jobs.sort()
        barrier=Barrier(101,timeout=45)

        def session(job):
            uid,kind=job
            base=f"/me/assessments/{papers[kind]}/"
            timings=[]
            def call(action,payload=None):
                t=perf_counter()
                method="GET" if action in ("attempt","feedback") else "POST"
                node=(uid+len(timings))%nodes
                r=clients[node].request(method,base+action,headers=headers[uid],json=payload)
                timings.append((action,perf_counter()-t))
                assert r.status_code==200,(action,r.status_code)
                return r.json()
            if uid<102:
                barrier.wait()
            t=perf_counter()
            doc=call("start")
            seen=set()
            correct=0
            for n in range(12):
                assert doc["adaptive"]==dict(position=n+1,limit=12)
                q,=doc["sections"][0]["questions"]
                assert q["id"] not in seen and "correct_index" not in q and q["difficulty"] is None
                seen.add(q["id"])
                if n==4:
                    assert call("attempt")["sections"]==doc["sections"]
                hit=(n*7+uid)%12 < (uid//2)%13
                correct+=int(hit)
                saved=call("answers",dict(question_id=q["id"],selected_option=(keys[q["id"]]+int(not hit))%4))
                assert "is_correct" not in saved
                doc=call("attempt")
            assert doc["status"]=="submitted" and not doc["sections"][0]["questions"]
            report=call("feedback")["adaptive"]
            assert report["stop"]=="question limit" and report["missing"]==0
            assert {v["topic"]:v["answered"] for v in report["skills"]}==dict.fromkeys(TOPICS[kind],4)
            assert len(report["progression"])==12
            if correct in (0,12):
                assert report["progression"][1]==("hard" if correct else "easy")
            return doc["attempt_id"],uid,kind,correct,timings,perf_counter()-t

        with ThreadPoolExecutor(100) as pool:
            futures=[pool.submit(session,j) for j in jobs]
            start=perf_counter()
            barrier.wait()
            results=[f.result() for f in futures]
            elapsed=perf_counter()-start
        for i,c in enumerate(clients):
            assert not c.is_closed
        durations=defaultdict(list)
        counts=Counter()
        for attempt,uid,kind,correct,timings,wall in results:
            counts[kind]+=1
            durations[kind].append(wall)
            for action,duration in timings:
                durations[action].append(duration)
                durations["requests"].append(duration)
        print("IRT completed",dict(counts),"seconds",round(elapsed,2),"req/s",round(len(durations["requests"])/elapsed,1))
        for name,values in durations.items():
            values.sort()
            print("IRT",name,len(values),"ms p50/p95/p99/max",[round(values[ceil(p*len(values))-1]*1000) for p in (.5,.95,.99,1)])
        print("IRT per server", [sum((u+j)%nodes==i for _,u,_,_,ts,_ in results for j in range(len(ts))) for i in range(nodes)])
        with SessionLocal() as db:
            assert db.query(m.AssessmentAssignment).count()==size
            assert db.query(m.AssessmentAnswer).count()==12*size
            assert db.query(m.Notification).filter_by(user_id=1).count()==size
            for row in db.query(m.AssessmentAssignment).yield_per(16):
                d=row.paper_snapshot["delivery_v1"]
                assert len(set(d["exposures"]))==len(set(d["ids"]))==12
        for kind,aid in papers.items():
            check_start=perf_counter()
            r=client.get(f"/assessments/{aid}/results",headers=headers[1])
            print("IRT results",kind,"ms",round((perf_counter()-check_start)*1000))
            assert r.status_code==200
            actual={(a["assignment_id"],a["candidate_id"],a["total_score"],a["maximum_score"]) for a in r.json()}
            assert actual=={(i,u,c*5,60) for i,u,k,c,_,_ in results if k==kind}
        print("IRT verified scores, distinct responses, company notifications",size,12*size,size)
