"""Retrieval evaluation and scale measurements for the hiring tools. Synthetic data on a disposable cluster only.

    ./venv/Scripts/python.exe -B qa_recruitment_data.py --hiring --hiring-bench

Select parts with PYTEST_ADDOPTS="-k retrieval", "-k passages", "-k scale" or "-k pipeline". Measure times with nothing else running.
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import importlib
import json
import math
import os
import random
from statistics import mean, median
from time import perf_counter, process_time
from types import SimpleNamespace

import numpy as np
import pytest

import hiring_eval as data

pytestmark = pytest.mark.skipif(os.getenv("HIRING_TEST")!="isolated",reason="temporary cluster only")
say = lambda *a: print("HIRING",*a)


@pytest.fixture(scope="module")
def base():
    from sqlalchemy import event, text
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import models as m
    from app.auth import create_access_token
    from app.database import SessionLocal, engine
    from app.services import resume_retriever
    assert (engine.url.host,engine.url.username,engine.url.database)==("127.0.0.1","testonly","postgres")
    with engine.begin() as c:
        assert c.scalar(text("select count(*) from pg_tables where schemaname='public'"))==0
        c.execute(text("create extension vector"))
        m.Base.metadata.create_all(c)
    with SessionLocal.begin() as db:
        owner = m.User(name="Olivia Owner",email="owner@example.com",password="disabled",role="company",skills=[])
        db.add(owner)
        db.flush()
        firm = m.Company(user_id=owner.id,name="Bench Labs",approved=True)
        db.add(firm)
        db.flush()
        b = SimpleNamespace(owner=owner.id,company=firm.id,headers={"Authorization":"Bearer "+create_access_token(dict(id=owner.id,sub=owner.email))})
    app = FastAPI()
    for name in "hiring_company jobs interviews".split():
        app.include_router(importlib.import_module("app.routes."+name).router)
    b.client, b.engine, b.Session, b.m, b.queries = TestClient(app),engine,SessionLocal,m,[]
    event.listen(engine,"before_cursor_execute",lambda conn,cur,statement,*a: b.queries.append(statement))
    model = resume_retriever.get_model()
    if model is None:
        pytest.skip("The local embedding model is not installed")
    b.embed = lambda texts: np.array(resume_retriever.embed_texts(model,texts),np.float32)
    yield b


def context(b, db):
    from app.services.hiring import teams
    return teams.context(db,db.get(b.m.User,b.owner))


def add_people(b, split, monkeypatch, **k):
    """Profiles through the real code: shared resume, cleaning, passages, names and embeddings. Only the resume store is replaced."""
    from sqlalchemy import insert
    from app.services import resume_structure as structure, resume_terms as terms
    from app.services.hiring import talent
    m, out, store = b.m, {}, {}
    monkeypatch.setattr(talent.versions,"revision",lambda db,v,number=None: SimpleNamespace(content=store[v.user_id]))
    with b.Session.begin() as db:
        for n,p in enumerate(data.people(split,**k)):
            u = m.User(name=f"Person {split} {n}",email=f"{split.lower()}{n}@example.com",password="disabled",role="user",skills=[])
            db.add(u)
            db.flush()
            item = dict(structure.blank(),id="i1",title=random.Random(n).choice(["Engineer","Associate","Specialist","Team member"]),bullets=p["work"],tags=[])
            store[u.id] = dict(contact={},sections=[dict(id="s1",kind="experience",title="Experience",visible=True,items=[item])])
            v = db.execute(insert(m.resume_tables["versions"]).values(user_id=u.id,name="Resume",origin="builder").returning(m.resume_tables["versions"].c.id)).scalar()
            names = [next(iter(terms.names(s)),None) for s in p["technologies"]]
            db.execute(insert(m.talent_tables["profiles"]).values(user_id=u.id,audience="approved",headline=p["headline"],roles=p["roles"],technologies=[x for x in dict.fromkeys(names) if x],locations=[p["place"].lower()] if p["place"] else [],
                modes=[p["mode"]] if p["mode"] else [],resume=v,show_name=True,consented=datetime.now(timezone.utc)))
            talent.rebuild(db,u)
            out[u.id] = p
        while talent.embed(db):
            pass
    return out


def measures(ids, grades):
    """P@5, R@10, reciprocal rank and NDCG@10. Grade 2 and 1 count as relevant."""
    gains = [grades.get(i,0) for i in ids[:10]]
    dcg = sum((2**g-1)/math.log2(n+2) for n,g in enumerate(gains))
    best = sum((2**g-1)/math.log2(n+2) for n,g in enumerate(sorted(grades.values(),reverse=True)[:10]))
    good = sum(g>0 for g in grades.values())
    return dict(p5=sum(g>0 for g in gains[:5])/5,r10=sum(g>0 for g in gains)/min(10,good),mrr=next((1/(n+1) for n,g in enumerate(gains) if g),0.),ndcg=dcg/best,
        reach=sum(grades.get(i,0)>0 for i in ids)/good)


def test_retrieval(base, monkeypatch):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sqlalchemy import select
    from app.services.hiring import talent, talent_search as ts
    b = base
    for split in data.FIELDS:
        with b.Session.begin() as db:
            db.execute(b.m.talent_tables["profiles"].update().values(audience="private"))        # Each split is searched alone.
        people = add_people(b,split,monkeypatch)
        result, seen, times = defaultdict(list),defaultdict(set),defaultdict(list)
        with b.Session() as db:
            c = context(b,db)
            I = b.m.talent_tables["index"]
            docs = dict(db.execute(select(I.c.user_id,I.c.document).where(I.c.user_id.in_(people))).all())
            order = sorted(docs)
            tfidf = TfidfVectorizer(sublinear_tf=True,ngram_range=(1,2),stop_words="english")
            matrix = tfidf.fit_transform([docs[i] for i in order])
            ts.vector("warm up")
            for field,query in data.searches(split):
                f = ts.tidy(ts.parse(query)[0])
                say(f"  read: {query} -> role {f['role']!r}, {f['required']}, {f['preferred']}, {f['about'] or ''}") if split=="DEV" else None
                allowed = set(db.scalars(talent.source(b.company,ts.P.c.user_id).where(*ts.conditions(f))))
                grades = {i:data.grade(split,people[i],field) for i in allowed}
                if not any(grades.values()):
                    raise AssertionError(query)
                def by_tfidf():
                    s = (matrix@tfidf.transform([query]).T).toarray()[:,0]
                    return [order[n] for n in np.argsort(-s,kind="stable") if s[n]>0 and order[n] in allowed]
                # The three baselines read the whole sentence. The last two run exactly what the search page runs.
                stage = lambda mode,v,words: ts.retrieve(db,b.company,f if mode=="hybrid" else dict(f,role=None,required=[],preferred=[],domains=[]),v,words,mode=mode)
                for name,run in {"keyword":lambda: stage("keyword",None,query),"TF-IDF":by_tfidf,"sentence transformer":lambda: stage("semantic",ts.vector(query),""),
                        "hybrid retrieval":lambda: stage("hybrid",ts.vector(ts.spoken(f)),""),"hybrid + evidence score":lambda: [x["id"] for x in ts.search(db,c,f,size=200)["candidates"]]}.items():
                    began = perf_counter()
                    ids = run()
                    times[name].append(perf_counter()-began)
                    seen[name].update(ids[:10])
                    result[name].append(dict(measures(ids,grades),named=bool(f["required"] or f["preferred"])))
        say(f"{split}: {len(people)} people, {len(result['keyword'])} searches")
        say(f"  {'method':26}{'P@5':>7}{'R@10':>7}{'MRR':>7}{'NDCG@10':>9}{'reached':>9}{'shown':>7}{'ms':>7}   NDCG@10 with / without a named technology")
        for name,rows in result.items():
            a = lambda k,part=rows: mean(r[k] for r in part)
            with_,without = [r for r in rows if r["named"]],[r for r in rows if not r["named"]]
            say(f"  {name:26}{a('p5'):7.3f}{a('r10'):7.3f}{a('mrr'):7.3f}{a('ndcg'):9.3f}{a('reach'):9.3f}{len(seen[name])/len(people):7.0%}{median(times[name])*1000:7.1f}   {a('ndcg',with_):.3f} ({len(with_)}) / {a('ndcg',without):.3f} ({len(without)})")
        rnd = random.Random(1)
        for other in ("keyword","TF-IDF","sentence transformer","hybrid retrieval"):
            d = [x["ndcg"]-y["ndcg"] for x,y in zip(result["hybrid + evidence score"],result[other])]
            means = sorted(mean(rnd.choices(d,k=len(d))) for _ in range(2000))
            say(f"  final order minus {other}: {mean(d):+.3f} NDCG@10, 95% bootstrap {means[50]:+.3f} to {means[1949]:+.3f}")


def test_passages(base):
    """Answers from shared material: is the right passage found, and does the search stay silent when nothing fits?"""
    from sqlalchemy import insert
    from app.services.hiring import talent_search as ts
    b, T = base, base.m.talent_tables
    for split,sets in data.QUESTIONS.items():
        cases = []
        with b.Session.begin() as db:
            for n,(texts,questions) in enumerate(sets):
                u = b.m.User(name=f"Q {split} {n}",email=f"q{split}{n}@example.com",password="disabled",role="user",skills=[])
                db.add(u)
                db.flush()
                db.execute(insert(T["profiles"]).values(user_id=u.id,audience="approved",consented=datetime.now(timezone.utc)))
                db.execute(insert(T["index"]).values(user_id=u.id,digest="q",names=[],evidence={},content=dict(contact={},sections=[]),document=" ".join(texts)))
                db.execute(insert(T["passages"]),[dict(user_id=u.id,source="resume",label="Experience",text=t,embedding=v.tolist()) for t,v in zip(texts,b.embed(texts))])
                cases += [(u.id,texts,q,right) for q,right in questions]
        def run(limit):
            old, ts.SURE = ts.SURE,limit
            hits, silent, extra = [],[],[]
            with b.Session() as db:
                for uid,texts,q,right in cases:
                    got = [texts.index(p["text"]) for p in ts.passages(db,b.company,uid,q)]
                    if right is None:
                        silent.append(not got)
                    else:
                        hits.append(1/(got.index(right)+1) if right in got else 0.)
                        extra.append(not got)
            ts.SURE = old
            return dict(recall=mean(h>0 for h in hits),first=mean(h==1 for h in hits),mrr=mean(hits),silent=mean(silent),missed=mean(extra),n=(len(hits),len(silent)))
        for limit in ((.2,.24,.27,.3,.36,.42) if split=="DEV" else (ts.SURE,)):
            r = run(limit)
            say(f"passages {split} similarity {limit:.2f}{' (in use)' if limit==ts.SURE else ''}: right passage in top 5 {r['recall']:.0%}, first {r['first']:.0%}, MRR {r['mrr']:.2f}, silent without an answer {r['silent']:.0%}, wrongly silent {r['missed']:.0%} (n={r['n'][0]}+{r['n'][1]})")


def pct(values, p):
    return sorted(values)[min(len(values)-1,int(len(values)*p))]*1000


def nodes(plan):
    yield plan
    for p in plan.get("Plans",[]):
        yield from nodes(p)


def test_scale(base, monkeypatch):
    """1,000, 5,000 and 10,000 discoverable profiles."""
    from sqlalchemy import insert, select, text
    b, m, T = base, base.m, base.m.talent_tables
    from app.services.hiring import talent_search as ts
    seeds = add_people(b,"DEV",monkeypatch,each=40,seed=77)
    with b.Session() as db:
        I, P = T["index"], T["profiles"]
        models = [dict(r) for r in db.execute(select(I).where(I.c.user_id.in_(seeds))).mappings()]
        own = {r["user_id"]:dict(r) for r in db.execute(select(P).where(P.c.user_id.in_(seeds))).mappings()}
    rnd, noise = random.Random(5),np.random.default_rng(5)
    made = len(seeds)
    queries = [q for _,q in data.searches("DEV")]
    post = lambda path,body: b.client.post("/hiring/"+path,json=body,headers=b.headers)
    for size in map(int,os.getenv("BENCH_SIZES","1000,5000,10000").split(",")):
        while made<size:
            part = min(1000,size-made)
            with b.Session.begin() as db:
                ids = list(db.scalars(insert(m.User).returning(m.User.id),[dict(name=f"Load {made+n}",email=f"load{made+n}@example.com",password="disabled",role="user",skills=[]) for n in range(part)]))
                picks = [rnd.choice(models) for _ in ids]
                db.execute(insert(P),[dict({k:v for k,v in own[x["user_id"]].items() if k not in ("user_id","resume")},user_id=i,years=rnd.choice([None,1,3,6]),notice_days=rnd.choice([None,0,30,60]),locations=rnd.choice([[],["pune"],["mumbai"],["chennai"]])) for i,x in zip(ids,picks)])
                vectors = np.array([x["embedding"] for x in picks],np.float32)+noise.normal(0,.03,(part,384))
                vectors /= np.linalg.norm(vectors,axis=1,keepdims=True)
                db.execute(insert(I),[dict({k:v for k,v in x.items() if k not in ("user_id","embedding","digest")},user_id=i,digest=str(i),embedding=v.tolist()) for i,x,v in zip(ids,picks,vectors)])
            made += part
        with b.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.execute(text("vacuum analyze"))
        bodies = [dict(query=q) for q in queries]
        assert post("talent/search",bodies[0]).status_code==200
        if os.getenv("BENCH_PROFILE"):
            import cProfile, io, pstats
            pr, out = cProfile.Profile(),io.StringIO()
            from app.services.hiring import teams
            with b.Session() as db:
                c = teams.context(db,db.get(m.User,b.owner))
                pr.enable()
                for q in queries:
                    ts.search(db,c,ts.parse(q)[0])
                pr.disable()
            pstats.Stats(pr,stream=out).sort_stats("tottime").print_stats(16)
            for line in out.getvalue().splitlines():
                say(line)
            continue
        times, counts = [],[]
        for body in bodies*3:
            b.queries.clear()
            began = perf_counter()
            r = post("talent/search",body)
            times.append(perf_counter()-began)
            assert r.status_code==200,r.text[:300]
            counts.append(len(b.queries))
        # Stage 1 alone, and how much of the exact nearest neighbours the index returns.
        first, recall = [],[]
        with b.Session() as db:
            for body in bodies:
                f = ts.tidy(ts.parse(body["query"])[0])
                v = ts.vector(ts.spoken(f))
                began = perf_counter()
                ts.retrieve(db,b.company,f,v,"")
                first.append(perf_counter()-began)
                near = ts.retrieve(db,b.company,f,v,"",mode="semantic")
                db.execute(text("set local enable_indexscan=off"))
                exact = ts.retrieve(db,b.company,f,v,"",mode="semantic")
                db.rollback()
                recall.append(len(set(near)&set(exact))/len(exact))
        began, cpu = perf_counter(),process_time()
        with ThreadPoolExecutor(8) as pool:
            def one(body):
                t = perf_counter()
                assert post("talent/search",body).status_code==200
                return perf_counter()-t
            many = list(pool.map(one,(bodies*4)[:48]))
        wall, cpu = perf_counter()-began,process_time()-cpu
        with b.engine.connect() as c:
            disk = c.scalar(text("select pg_size_pretty(sum(pg_total_relation_size(x::regclass))) from unnest(array['talent_profiles','talent_index','ix_talent_vector']) x"))
        say(f"{size:>6} profiles: search median {pct(times,.5):.0f} ms, p95 {pct(times,.95):.0f} ms, retrieval alone {pct(first,.5):.0f} ms, statements {min(counts)}-{max(counts)}, HNSW recall@150 {mean(recall):.3f}")
        say(f"        8 recruiters at once: {48/wall:.1f} searches/s, median {pct(many,.5):.0f} ms, p95 {pct(many,.95):.0f} ms, Python CPU {cpu/wall:.0%} of one core, tables and indexes {disk}")
    # Plans at the largest size, with the statements that the search really runs.
    from sqlalchemy.dialects import postgresql
    with b.Session() as db:
        f = ts.tidy(ts.parse(queries[0])[0])
        v = ts.vector(ts.spoken(f))
        kept = []
        real = db.scalars
        monkeypatch.setattr(db,"scalars",lambda q,*a,**k: (kept.append(q),real(q,*a,**k))[1])
        ts.retrieve(db,b.company,f,v,"")
        for name,q in zip(("nearest vectors","skill names","full text"),kept):
            sql = q.compile(dialect=postgresql.dialect(),compile_kwargs=dict(render_postcompile=True))
            params = {k:sql._bind_processors[k](x) if k in sql._bind_processors else x for k,x in sql.params.items()}
            plan = db.connection().exec_driver_sql("explain (analyze,buffers,format json) "+str(sql),params).scalar()
            plan = (json.loads(plan) if isinstance(plan,str) else plan)[0]
            used = sorted({n["Index Name"] for n in nodes(plan["Plan"]) if "Index Name" in n})
            full = sorted({n["Relation Name"] for n in nodes(plan["Plan"]) if n["Node Type"]=="Seq Scan"})
            say(f"EXPLAIN ANALYZE {name}: {plan['Execution Time']:.1f} ms, buffers {plan['Plan'].get('Shared Hit Blocks')}, indexes {used}, full scans {full}")


def test_pipeline(base):
    """A vacancy with 5,000 applications in a workflow, and simultaneous confirmations of interviews."""
    from sqlalchemy import insert, select, text
    b, m = base, base.m
    W = m.workflow_tables
    headers = b.headers
    call = lambda method,path,body=None,status=200: (lambda r: r.json() if r.status_code==status else pytest.fail(f"{path} {r.status_code} {r.text[:300]}"))(b.client.request(method,path,json=body,headers=headers))
    job = call("POST","/jobs",dict(title="Load Role",skills=["Python"],type="Full-time",status="Open"),201)["id"]
    S = lambda name,kind,**k: dict(dict(name=name,kind=kind),**k)
    flow = call("POST","/hiring/workflows",dict(name="Load",stages=[S("Review","review",days=3),S("Talk","technical_interview",days=5),S("Decision","decision"),S("Offer","offer"),S("Joining","joining")]),201)["id"]
    call("POST",f"/hiring/workflows/{flow}/publish")
    call("PUT",f"/hiring/jobs/{job}/workflow/{flow}")
    with b.Session.begin() as db:
        version = db.scalar(select(W["jobs"].c.version).where(W["jobs"].c.job==job))
        stages = list(db.scalars(select(W["stages"].c.id).where(W["stages"].c.version==version).order_by(W["stages"].c.position)))
        ids = list(db.scalars(insert(m.User).returning(m.User.id),[dict(name=f"Applicant {n:05d}",email=f"app{n}@example.com",password="disabled",role="user",skills=[]) for n in range(5000)]))
        apps = list(db.scalars(insert(m.Application).returning(m.Application.id),[dict(user_id=i,job_id=job,status="applied") for i in ids]))
        now, rnd = datetime.now(timezone.utc),random.Random(3)
        inst = list(db.scalars(insert(W["instances"]).returning(W["instances"].c.id),[dict(application=a,version=version,stage=stages[n%2],state="active",entered=now-timedelta(hours=rnd.randrange(400)),due=now+timedelta(hours=rnd.randrange(-50,200))) for n,a in enumerate(apps)]))
        db.execute(insert(W["moves"]),[dict(instance=i,action="start",to_stage=stages[0],to_state="active") for i in inst])
    with b.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("vacuum analyze"))
    for name,path in {"first page":f"/hiring/pipeline/{job}","name filter":f"/hiring/pipeline/{job}?text=0123","overdue, by deadline":f"/hiring/pipeline/{job}?late=true&sort=due","page 100":f"/hiring/pipeline/{job}?page=100","one application":f"/hiring/applications/{apps[7]}","analytics":f"/hiring/analytics?job={job}"}.items():
        call("GET",path)
        times = []
        for _ in range(12):
            b.queries.clear()
            began = perf_counter()
            call("GET",path)
            times.append(perf_counter()-began)
        say(f"pipeline of 5,000, {name}: median {pct(times,.5):.0f} ms, worst {pct(times,1):.0f} ms, statements {len(b.queries)}")
    # The number of statements may not grow with the rows on the page.
    b.queries.clear(); call("GET",f"/hiring/pipeline/{job}?size=10"); small = len(b.queries)
    b.queries.clear(); call("GET",f"/hiring/pipeline/{job}?size=100"); assert len(b.queries)==small
    # Interviews: 40 people for the same hour of one interviewer, then 40 different hours.
    call("PUT","/hiring/mine/hours",dict(label="self",zone="UTC",windows=[dict(day=d,start="00:00",end="23:45") for d in range(7)]))
    day = (datetime.now(timezone.utc)+timedelta(days=3)).replace(hour=1,minute=0,second=0,microsecond=0)
    def book(k):
        n,start = k
        began = perf_counter()
        r = b.client.post("/hiring/rounds",headers=headers,json=dict(application=apps[2*n+1],start=start.isoformat(),minutes=30,buffer=0,panel=[b.owner],kind="technical_interview",mode="online",link="https://meet.example.com/x",timezone="UTC",key=f"bench-key-{n:05d}"))
        return r.status_code,perf_counter()-began,r.text[:200]
    for name,jobs in {"40 people, the same half hour":[(n,day) for n in range(40)],"40 people, 40 half hours":[(100+n,day+timedelta(days=1+n//20,minutes=30*(n%20))) for n in range(40)]}.items():
        began = perf_counter()
        with ThreadPoolExecutor(10) as pool:
            out = list(pool.map(book,jobs))
        wall = perf_counter()-began
        codes = defaultdict(int)
        for r in out:
            codes[r[0]] += 1
        say(f"confirmations, {name}, 10 at once: results {dict(codes)}, {40/wall:.0f}/s, median {pct([r[1] for r in out],.5):.0f} ms, p95 {pct([r[1] for r in out],.95):.0f} ms")
        assert codes[200]==(1 if "same" in name else 40) and set(codes)<={200,409},[r for r in out if r[0] not in (200,409)][:2]
    with b.engine.connect() as c:
        assert c.scalar(text("select count(*) from interviews a join interviews b on a.id<b.id and a.scheduled_at=b.scheduled_at where a.status='scheduled' and b.status='scheduled'"))==0
