"""Load measurements for code execution. Synthetic people, a disposable cluster and real Docker grading.

    python -B qa_recruitment_data.py --execution-bench                   everything
    BENCH_PARTS=sync,local  BENCH_USERS=5,10,25,50                       a selection

Load rises step by step. A step is skipped once errors pass 5% or free memory falls under BENCH_FREE_MB.
"""
import asyncio
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import statistics
import subprocess
import sys
from threading import Event, Thread
import time

import httpx
import psutil

ROOT = Path(__file__).resolve().parent.parent
USERS = [int(x) for x in os.getenv("BENCH_USERS","5,10,25,50").split(",")]
FREE_MB = int(os.getenv("BENCH_FREE_MB","1500"))
CASES = [dict(input=f"{a} {b}\n",expected=f"{a+b}\n") for a,b in ((1,2),(40,2),(-5,5))]
CODE = dict(python="a,b=map(int,input().split())\nprint(a+b)\n",
    java="import java.util.Scanner;\npublic class Main{public static void main(String[] a){Scanner s=new Scanner(System.in);System.out.println(s.nextInt()+s.nextInt());}}\n",
    cpp="#include <iostream>\nint main(){int a,b;std::cin>>a>>b;std::cout<<a+b<<\"\\n\";}\n")
STREAM = os.getenv("BENCH_STREAM","1")=="1"
DONE = ("succeeded","failed","timed_out","cancelled","dead_lettered")


def pct(values, q):
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s)-1,max(0,round(q*len(s)+.4999)-1))]


def spread(values):
    return dict(n=len(values),p50=round(pct(values,.5),1),p95=round(pct(values,.95),1),p99=round(pct(values,.99),1),max=round(max(values),1)) if values else dict(n=0)


def seed(n):
    """n candidates, each inside a running company assessment and a running practice test."""
    from sqlalchemy import text
    from app import models as m
    from app.auth import create_access_token
    from app.database import SessionLocal, engine
    from app.services.assessment_snapshot import build_paper_snapshot
    from app.services.notifications import create_notification  # noqa: F401
    assert (engine.url.host,engine.url.username)==("127.0.0.1","testonly")
    with engine.begin() as c:
        c.execute(text("create extension if not exists vector"))
        m.Base.metadata.create_all(c)
        c.execute(text("create table if not exists alembic_version(version_num varchar(64) primary key)"))
        from app.bootstrap import heads
        c.execute(text("insert into alembic_version values(:v) on conflict do nothing"),dict(v=next(iter(heads()))))
    with SessionLocal.begin() as db:
        boss = m.User(name="Bench Company",email="bench-company@example.com",password="x",role="company",skills=[])
        admin = m.User(name="Bench Admin",email="bench-admin@example.com",password="x",role="admin",skills=[])
        db.add_all([boss,admin]); db.flush()
        firm = m.Company(user_id=boss.id,name="Bench",approved=True); db.add(firm); db.flush()
        job = m.Job(company_id=firm.id,title="Bench Engineer",description="Synthetic",skills=["Python"],status="open"); db.add(job); db.flush()
        exam = m.Assessment(company_id=firm.id,title="Bench exam",status="published",duration_minutes=600); db.add(exam); db.flush()
        part = m.AssessmentSection(assessment_id=exam.id,title="Coding",section_type="coding",section_order=1); db.add(part); db.flush()
        q = m.AssessmentQuestion(section_id=part.id,question_order=1,question_type="coding",question_text="Add two numbers.",title="Sum",marks=10,
            sample_cases=CASES[:1],hidden_cases=CASES,supported_languages=list(CODE),time_limit_seconds=5); db.add(q); db.flush()
        paper = build_paper_snapshot(db,exam)
        people = [m.User(name=f"Bench {i}",email=f"bench-{i}@example.com",password="x",role="user",skills=["Python"]) for i in range(n)]
        db.add_all(people); db.flush()
        out = []
        for u in people:
            a = m.Application(job_id=job.id,user_id=u.id); s = m.AssessmentAssignment(assessment_id=exam.id,candidate_id=u.id,status="in_progress",started_at=m.utc_now_naive(),paper_snapshot=paper,paper_version=1)
            db.add_all([a,s]); db.flush()
            t = m.CodingTest(user_id=u.id,application_id=a.id,total_problems=1,pass_percentage=60); db.add(t); db.flush()
            db.add(m.CodingProblem(coding_test_id=t.id,problem_index=0,title="Sum",category="math",difficulty="easy",description="Add.",input_format="two",output_format="one",constraints="",
                sample_cases=CASES[:1],hidden_cases=CASES,supported_languages=list(CODE),time_limit_seconds=5))
            out.append(dict(token=create_access_token(dict(id=u.id,sub=u.email)),exam=exam.id,question=q.id,test=t.id,assignment=s.id))
        return dict(people=out,admin=create_access_token(dict(id=admin.id,sub=admin.email)),company=create_access_token(dict(id=boss.id,sub=boss.email)),exam=exam.id)


@contextmanager
def server(**env):
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1",0)); port = s.getsockname()[1]
    log = open(Path(os.environ["BENCH_DIR"])/f"api-{port}.log","w")
    p = subprocess.Popen([sys.executable,"-B","-m","uvicorn","app.main:app","--host","127.0.0.1","--port",str(port),"--no-access-log"],
        env=dict(os.environ,**{k:str(v) for k,v in env.items()}),cwd=ROOT,stdout=log,stderr=log)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(300):
            assert p.poll() is None,"API did not start"
            try:
                httpx.get(base+"/",timeout=1); break
            except httpx.HTTPError:
                time.sleep(.1)
        yield base,p
    finally:
        p.terminate(); p.wait(20); log.close()


class Meter:
    """Whole machine, because the containers run in the Docker virtual machine."""
    def __enter__(self):
        self.cpu, self.free, self.stop = [], [], Event()
        def watch():
            psutil.cpu_percent()
            while not self.stop.wait(.5):
                self.cpu.append(psutil.cpu_percent()); self.free.append(psutil.virtual_memory().available/2**20)
        self.t = Thread(target=watch,daemon=True); self.t.start(); self.start = psutil.virtual_memory().available/2**20
        return self

    def __exit__(self, *a):
        self.stop.set(); self.t.join()

    def out(self):
        return dict(cpu_mean=round(statistics.mean(self.cpu or [0])),cpu_max=round(max(self.cpu or [0])),free_mb_min=round(min(self.free or [0])),memory_used_mb=round(self.start-min(self.free or [self.start])))


def body(person, kind, i, language="python"):
    code = CODE[language]+(f"# {i}\n" if language=="python" else f"// {i}\n")
    if kind=="official":
        return f"/me/assessments/{person['exam']}/answers",dict(question_id=person["question"],language=language,code=code)
    return f"/coding-tests/{person['test']}/{'run' if kind=='run' else 'submit'}",dict(problem_index=0,language=language,code=code)


async def burst(base, people, kind="official", mode="sync", language="python", limit=float(os.getenv("BENCH_LIMIT","180"))):
    """Everybody submits at the same moment. Another candidate keeps reading pages meanwhile."""
    accepted, complete, errors, probe, marks = [], [], [], [], secrets.token_hex(3)
    limits = httpx.Limits(max_connections=200,max_keepalive_connections=200)
    async with httpx.AsyncClient(base_url=base,timeout=limit,limits=limits) as c:
        async def one(k, p):
            h = dict(Authorization="Bearer "+p["token"])
            if mode!="sync":
                h.update({"Prefer":"respond-async","Idempotency-Key":f"{marks}-{k}-{secrets.token_hex(4)}"})
            path,data = body(p,kind,f"{marks}{k}",language)
            t = time.perf_counter()
            try:
                r = await c.post(path,json=data,headers=h)
                first = (time.perf_counter()-t)*1000
                if r.status_code not in (200,202):
                    errors.append(r.status_code); return
                accepted.append(first)
                if r.status_code==202:
                    uid = r.json()["id"]
                    if STREAM:          # Like the page: one open stream, and a question only if it breaks.
                        try:
                            async with c.stream("GET","/executions/stream",headers=h,timeout=limit) as live:
                                async for line in live.aiter_lines():
                                    if line.startswith("data: ") and '"finished": true' in line and uid in line:
                                        break
                        except httpx.HTTPError:
                            pass
                    while True:
                        v = (await c.get("/executions/"+uid,headers=h)).json()
                        if v["status"] in DONE:
                            break
                        if time.perf_counter()-t>limit:
                            errors.append("unfinished"); return
                        await asyncio.sleep(.25)
                    if v["status"]!="succeeded":
                        errors.append(v["status"]); return
                complete.append((time.perf_counter()-t)*1000)
            except httpx.HTTPError as exc:
                errors.append(type(exc).__name__)
        end = asyncio.Event()
        async def reader():
            h = dict(Authorization="Bearer "+people[0]["token"])
            while not end.is_set():
                t = time.perf_counter()
                try:
                    r = await c.get("/coding-tests",headers=h); probe.append((time.perf_counter()-t)*1000) if r.status_code==200 else errors.append(f"probe {r.status_code}")
                except httpx.HTTPError as exc:
                    errors.append("probe "+type(exc).__name__)
                await asyncio.sleep(.1)
        watch = asyncio.create_task(reader())
        t = time.perf_counter()
        await asyncio.gather(*(one(k,p) for k,p in enumerate(people)))
        seconds = time.perf_counter()-t
        end.set(); await watch
    return dict(kind=kind,mode=mode,language=language,users=len(people),seconds=round(seconds,1),graded=len(complete),per_minute=round(60*len(complete)/seconds),
        accept_ms=spread(accepted),complete_ms=spread(complete),reader_ms=spread(probe),errors={str(e):errors.count(e) for e in set(errors)})


def report(name, row):
    print("EXEC "+json.dumps(dict(case=name,**row)),flush=True)
    with open(Path(os.environ["BENCH_DIR"]).parent/"execution_bench.jsonl" if not os.getenv("BENCH_OUT") else os.environ["BENCH_OUT"],"a",encoding="utf8") as f:
        f.write(json.dumps(dict(case=name,**row))+"\n")


def ladder(name, base, people, kinds=("official",), mode="sync"):
    for kind in kinds:
        for n in USERS:
            if psutil.virtual_memory().available/2**20<FREE_MB:
                report(name,dict(kind=kind,users=n,skipped="little free memory")); break
            with Meter() as meter:
                row = asyncio.run(burst(base,people[:n],kind,mode))
            report(name,dict(row,**meter.out()))
            if sum(row["errors"].values())>.05*n:
                report(name,dict(kind=kind,skipped=f"higher load, errors at {n} users")); break


def sync(world):
    from app.services.code_executor import prepare_code_runner
    prepare_code_runner()
    with server(RATE_LIMIT_ENABLED="false") as (base,_):
        asyncio.run(burst(base,world["people"][:1]))                       # Warm-up, not counted.
        for language in CODE:
            for kind in ("official",):
                rows = [asyncio.run(burst(base,world["people"][:1],kind,"sync",language))["complete_ms"]["p50"] for _ in range(3)]
                report("sync-single",dict(language=language,complete_ms=sorted(rows)))
        ladder("sync",base,world["people"],("official","practice"))


PROJECT = "recruito-bench"          # Never the project of infra/start.ps1.
COMPOSE = ROOT.parent/"infra"/"compose.yml"
SECRETS = dict(COMPOSE_PROJECT_NAME=PROJECT,REDIS_PASSWORD=secrets.token_hex(12),REDIS_PORT="6391",GRAFANA_PASSWORD="unused",RECRUITO_METRICS_TOKEN="unused")
REDIS = f"redis://:{SECRETS['REDIS_PASSWORD']}@127.0.0.1:6391/0"


def compose(*args, **env):
    url = os.environ["DATABASE_URL"].replace("@127.0.0.1:","@host.docker.internal:")
    r = subprocess.run(["docker","compose","-f",str(COMPOSE),"--profile","performance",*args],env=dict(os.environ,**SECRETS,WORKER_DATABASE_URL=url,**env),capture_output=True,text=True)
    assert r.returncode==0,r.stderr[-1500:]
    return r.stdout


@contextmanager
def stack(workers=1, slots=2, lease=30, **env):
    """Redis and worker containers of the benchmark project, and an API that uses them."""
    try:
        compose("up","-d","--wait","--wait-timeout","90","--scale",f"worker={workers}",WORKER_SLOTS=str(slots),RECRUITO_LEASE_SECONDS=str(lease))
        with server(RATE_LIMIT_ENABLED="false",RECRUITO_EXECUTION="distributed",REDIS_URL=REDIS,RECRUITO_BACKGROUND="external",RECRUITO_LEASE_SECONDS=lease,**env) as (base,p):
            yield base,p
    finally:
        if os.getenv("BENCH_LOGS"):
            print(compose("logs","--no-log-prefix","worker")[-3000:])
        compose("stop","--timeout","20","worker")
        # A killed worker leaves its sandbox behind. Real workers remove it after 15 minutes, this project ends now.
        left = subprocess.run(["docker","ps","-aq","--filter","label=recruito.sandbox=recruito-bench"],capture_output=True,text=True).stdout.split()
        if left:
            subprocess.run(["docker","rm","-f",*left],capture_output=True)
        compose("down","-v","--timeout","20")


def containers(service):
    return compose("ps","-aq",service).split()


def query(statement, **kw):
    from sqlalchemy import text
    from app.database import engine
    with engine.begin() as c:
        r = c.execute(text(statement),kw); return [tuple(x) for x in r] if r.returns_rows else r.rowcount


def facts(since):
    """What the database says about the jobs of a run: nothing lost, nothing counted twice."""
    status = dict(query("select status,count(*) from execution_jobs where accepted>=:s group by status",s=since))
    twice = query("select count(*) from (select job from execution_attempts a join execution_jobs j on j.id=a.job where j.accepted>=:s and a.outcome in ('passed','failed','compile_error') group by job having count(*)>1) x",s=since)[0][0]
    tries = query("select count(*),count(distinct a.job) from execution_attempts a join execution_jobs j on j.id=a.job where j.accepted>=:s",s=since)[0]
    open_ = query("select count(*) from assessment_answers where status='pending'")[0][0]
    odd = query("select a.error,a.outcome,round(extract(epoch from a.finished-a.started)::numeric,1)::float,round(extract(epoch from a.started-j.accepted)::numeric,1)::float from execution_attempts a join execution_jobs j on j.id=a.job where j.accepted>=:s and (a.error is not null or a.finished-a.started>interval '10 seconds') order by a.started limit 20",s=since)
    return dict(repeated_or_slow=[dict(error=e,outcome=o,ran_s=r,started_after_s=w) for e,o,r,w in odd],jobs=status,attempts=tries[0],jobs_with_attempts=tries[1],graded_twice=twice,answers_still_pending=open_)


def clock():
    return query("select clock_timestamp()")[0][0]


def warm(base, world, n=1):
    asyncio.run(burst(base,world["people"][:n],"official","async"))


def local(world):
    for slots in [int(x) for x in os.getenv("BENCH_SLOTS","4,8").split(",")]:
        with server(RATE_LIMIT_ENABLED="false",RECRUITO_EXECUTION="local",RECRUITO_LOCAL_SLOTS=slots,RECRUITO_BACKGROUND="external") as (base,_):
            warm(base,world); ladder(f"local-{slots}-slots",base,world["people"],tuple(os.getenv("BENCH_KINDS","official,practice").split(",")),"async")


def distributed(world):
    for shape in os.getenv("BENCH_SHAPES","1x2,2x2,2x4").split(","):
        w,k = map(int,shape.split("x"))
        with stack(w,k) as (base,_):
            warm(base,world,w*k); t = clock()
            ladder(f"distributed-{shape}",base,world["people"],tuple(os.getenv("BENCH_KINDS","official").split(",")),"async")
            stats = subprocess.run(["docker","stats","--no-stream","--format","{{.Name}} {{.CPUPerc}} {{.MemUsage}}",*containers("worker"),*containers("redis")],capture_output=True,text=True).stdout.splitlines()
            report(f"distributed-{shape}-facts",dict(facts(t),containers=stats))


def during(base, people, action, kind="official", after=4, mode="async"):
    """Run a burst and do something to the infrastructure in the middle of it."""
    out = {}
    def act():
        time.sleep(after); t = time.time(); out["done"] = action(); out["action_seconds"] = round(time.time()-t,1)
    th = Thread(target=act); th.start(); row = asyncio.run(burst(base,people,kind,mode)); th.join()
    return dict(row,**out)


def killed(world):
    """A worker container is killed with SIGKILL in the middle of a burst."""
    with stack(2,2,lease=10) as (base,_):
        warm(base,world,4); t = clock()
        def kill():
            subprocess.run(["docker","kill",containers("worker")[0]],capture_output=True); return "one of two workers killed"
        report("worker-killed",dict(during(base,world["people"][:12],kill),**facts(t)))
        errors = query("select error,count(*) from execution_attempts where error is not null and started>=:s group by error",s=t); report("worker-killed-errors",dict(errors=dict(errors)))


def broker(world, wait=8):
    """Redis is killed with waiting work, loses all its data, and returns."""
    with stack(2,2) as (base,_):
        warm(base,world,4); t = clock()
        def cut():
            c = containers("redis")[0]; subprocess.run(["docker","kill",c],capture_output=True); time.sleep(wait)
            ok = httpx.get(base+"/health/ready",timeout=10).json(); subprocess.run(["docker","start",c],capture_output=True); return dict(health=ok["status"],redis=ok["redis"])
        report("redis-lost",dict(during(base,world["people"][:12],cut,after=2),**facts(t)))


def nobroker(world):
    """Redis goes away and does not come back. Accepting, grading and pages go on."""
    with stack(2,2) as (base,_):
        warm(base,world,4); subprocess.run(["docker","kill",containers("redis")[0]],capture_output=True); t = clock()
        report("redis-never-returns",dict(asyncio.run(burst(base,world["people"][:12],"official","async")),**facts(t)))


def database(world):
    """Every connection of the API and the workers is cut in the middle of a burst."""
    with stack(2,2) as (base,_):
        warm(base,world,4); t = clock()
        def cut():
            return query("select count(*) from (select pg_terminate_backend(pid) from pg_stat_activity where pid<>pg_backend_pid() and datname=current_database() and usename=current_user) x")[0][0]
        report("database-connections-cut",dict(during(base,world["people"][:12],cut,after=3),**facts(t)))


def shared(world):
    """Limits and cache across processes, with Redis and without it. Also what one cached embedding saves."""
    from concurrent.futures import ThreadPoolExecutor
    from app.execution.cache import Cache
    from app.rate_limit import RedisWindow
    from app.services import resume_retriever as rr
    with stack(1,1):
        a, b = RedisWindow(REDIS),RedisWindow(REDIS)          # Two API processes.
        with ThreadPoolExecutor(16) as pool:
            got = list(pool.map(lambda i:(a if i%2 else b).check("person-1",30,60)[0],range(200)))
        one, two, made = Cache(REDIS),Cache(REDIS),[]
        def make():
            made.append(1); time.sleep(.2); return [1.5]*384
        with ThreadPoolExecutor(16) as pool:
            assert all(v==[1.5]*384 for v in pool.map(lambda _:one.get("test","1","text",60,make),range(32)))
        assert two.get("test","1","text",60,make)==[1.5]*384 and len(made)==1 and two.get("test","2","text",60,make) and len(made)==2
        subprocess.run(["docker","kill",containers("redis")[0]],capture_output=True)
        late = [a.check("person-2",30,60)[0] for _ in range(40)]; t = time.perf_counter(); assert two.get("test","1","other",60,make); down = (time.perf_counter()-t)*1000
    model = rr.get_model(); texts = [f"python developer with {w} experience in cloud systems" for w in ("one","two","three","four","five","six","seven","eight","nine","ten")]*3
    if model is not None:
        rr.embed_texts(model,["warm up"]); lap = lambda t:(time.perf_counter()-t)*1000
        cold, hit = [], []
        for text_ in texts:
            t = time.perf_counter(); rr._embed(model,[text_]); cold.append(lap(t))
            rr.embed_texts(model,[text_]); t = time.perf_counter(); rr.embed_texts(model,[text_]); hit.append(lap(t))
        report("embedding-cache",dict(computed_ms=spread(cold),cached_ms={k:round(pct(hit,q),3) for k,q in (("p50",.5),("p95",.95))}))
    report("shared-limits-and-cache",dict(two_processes_200_requests_limit_30=sum(got),without_redis_40_requests_limit_30=sum(late),computed_once_for_32_callers=True,cache_call_with_redis_down_ms=round(down)))


def restart(world):
    """The API process dies directly after it accepted work. The workers finish it, and a new API shows it."""
    people = world["people"][:8]
    with stack(1,2) as (base,p):
        warm(base,world,2); t = clock()
        for k,x in enumerate(people):
            path,data = body(x,"official",f"r{k}"); r = httpx.post(base+path,json=data,headers={"Authorization":"Bearer "+x["token"],"Prefer":"respond-async"},timeout=20); assert r.status_code==202,r.text
        p.kill(); p.wait(); began = time.time()
        while time.time()-began<60 and query("select count(*) from execution_jobs where status not in ('succeeded','cancelled') and accepted>=:s",s=t)[0][0]:
            time.sleep(.5)
        report("api-killed",dict(seconds=round(time.time()-began,1),**facts(t)))


def duplicates(world):
    """Every wake-up message is sent five more times, and every request twice with one key."""
    with stack(2,2) as (base,_):
        warm(base,world,4); t = clock(); people = world["people"][:10]
        from app.execution.broker import Broker
        bell = Broker(REDIS)
        async def twice():
            async with httpx.AsyncClient(base_url=base,timeout=60) as c:
                async def one(k,x):
                    path,data = body(x,"official",f"d{k}"); h = {"Authorization":"Bearer "+x["token"],"Prefer":"respond-async","Idempotency-Key":f"dup-{secrets.token_hex(3)}-{k:04d}"}
                    r = await asyncio.gather(*(c.post(path,json=data,headers=h) for _ in range(4)))
                    assert {q.status_code for q in r}=={202} and len({q.json()["id"] for q in r})==1; return r[0].json()["id"]
                return await asyncio.gather(*(one(k,x) for k,x in enumerate(people)))
        ids = asyncio.run(twice())
        for _ in range(5*len(ids)):
            bell.ring("official")
        began = time.time()
        while time.time()-began<60 and query("select count(*) from execution_jobs where status not in ('succeeded','cancelled') and accepted>=:s",s=t)[0][0]:
            time.sleep(.3)
        time.sleep(2); f = facts(t); report("duplicates",dict(requests=4*len(people),extra_messages=5*len(ids),seconds=round(time.time()-began,1),**f))


def mixed(world):
    """Assessments arrive while practice has already filled the queue."""
    with stack(2,2) as (base,_):
        warm(base,world,4); half = len(world["people"][:30])//2
        async def both():
            a = asyncio.create_task(burst(base,world["people"][:half],"practice","async")); await asyncio.sleep(1.5)
            return await asyncio.gather(burst(base,world["people"][half:2*half],"official","async"),a)
        o,p = asyncio.run(both()); report("mixed-official",o); report("mixed-practice",p)


PAGES = dict(job_search=("candidate","/jobs"),applications=("candidate","/applications"),resume=("candidate","/resume-workspace"),company_results=("company","/assessments/{exam}/results"),admin_dashboard=("admin","/admin/stats"),system_health=("admin","/admin/execution/overview"))


def traffic(world):
    """Other people use other pages while 25 candidates submit. The same traffic with synchronous grading and with workers."""
    import contextlib
    async def go(base, mode):
        end, times, bad = asyncio.Event(),{k:[] for k in PAGES},[]
        async with httpx.AsyncClient(base_url=base,timeout=60) as c:
            async def visitor(k):
                who,path = PAGES[k]; token = world["people"][-1]["token"] if who=="candidate" else world[who]
                while not end.is_set():
                    t = time.perf_counter(); r = await c.get(path.format(**world),headers={"Authorization":"Bearer "+token})
                    times[k].append((time.perf_counter()-t)*1000) if r.status_code==200 else bad.append(f"{k} {r.status_code}")
                    await asyncio.sleep(.2)
            v = [asyncio.create_task(visitor(k)) for k in PAGES]; await asyncio.sleep(1)
            half = [asyncio.create_task(burst(base,world["people"][a:b],kind,mode)) for a,b,kind in ((0,13,"official"),(13,25,"practice"))]
            rows = await asyncio.gather(*half); end.set(); await asyncio.gather(*v)
        return dict(pages={k:spread(t) for k,t in times.items()},page_errors={e:bad.count(e) for e in set(bad)},grading={r["kind"]:dict(p50=r["complete_ms"]["p50"],p95=r["complete_ms"]["p95"],errors=r["errors"]) for r in rows})
    with server(RATE_LIMIT_ENABLED="false",RECRUITO_EXECUTION="off",RECRUITO_BACKGROUND="external") as (base,_):
        asyncio.run(burst(base,world["people"][:1])); report("traffic-synchronous",asyncio.run(go(base,"sync")))
    with stack(2,2) as (base,_):
        warm(base,world,4); report("traffic-distributed-2x2",asyncio.run(go(base,"async")))


def simulated(world):
    """No Docker: what the job system itself costs. The runner is a stand-in that answers at once."""
    from app.database import SessionLocal
    from app.execution import engine, jobs
    from app.services import code_executor as ex
    ex.prepare_code_runner = lambda *a,**k:None
    ex.execute_code = lambda language,code,cases,**k:ex.ExecutionResult(test_results=[ex.TestCaseResult(i,True,"passed") for i in range(len(cases))])
    n = 400
    owners, problems = dict(query("select id,user_id from coding_tests")),dict(query("select coding_test_id,id from coding_problems"))
    t = time.perf_counter()
    for k in range(n):
        test = world["people"][k%len(world["people"])]["test"]
        with SessionLocal.begin() as db:
            jobs.accept(db,"practice_submit",owners[test],scope=f"simulated:{k}",language="python",code="pass",test=test,question=problems[test])
    accept = time.perf_counter()-t
    for slots in (1,4,8):
        query("update execution_jobs set status='created',current=true,finished=null,attempts=0"); query("delete from execution_attempts")
        e = engine.Engine("local",("official","practice"),slots); e.register(); t = time.perf_counter()
        threads = [Thread(target=e.drain) for _ in range(slots)]; [x.start() for x in threads]; [x.join() for x in threads]; took = time.perf_counter()-t
        report("simulated",dict(slots=slots,jobs=n,accept_per_second=round(n/accept),processed_per_second=round(n/took),ms_per_job=round(1000*took*slots/n,1),done=query("select count(*) from execution_jobs where status='succeeded'")[0][0],attempts=query("select count(*) from execution_attempts")[0][0]))


def deadline(world):
    """Answers accepted just before the deadline are graded after it. Later ones are refused."""
    people = world["people"][:12]
    with stack(1,2) as (base,_):
        warm(base,world,2)
        query("update assessment_assignments set started_at=(now() at time zone 'utc')-make_interval(mins=>(select duration_minutes from assessments where id=assessment_id))+interval '3 seconds',paper_snapshot=paper_snapshot where id=any(:i)",i=[x["assignment"] for x in people])
        send = lambda c,k,x,tag:c.post(body(x,"official",f"{tag}{k}")[0],json=body(x,"official",f"{tag}{k}")[1],headers={"Authorization":"Bearer "+x["token"],"Prefer":"respond-async"})
        async def go():
            async with httpx.AsyncClient(base_url=base,timeout=60) as c:
                a = await asyncio.gather(*(send(c,k,x,"in") for k,x in enumerate(people))); await asyncio.sleep(4)
                return a,await asyncio.gather(*(send(c,k,x,"late") for k,x in enumerate(people)))
        a,b = asyncio.run(go()); began = time.time()
        while time.time()-began<90 and query("select count(*) from execution_closings where finalized is null")[0][0]:
            time.sleep(.5)
        states = query("select w.status,count(*) from assessment_answers w where assignment_id=any(:i) and code like '%in%' group by 1",i=[x["assignment"] for x in people])
        told = query("select count(*) from notifications where title='Assessment Auto-submitted'")[0][0]
        report("deadline",dict(in_time=[r.status_code for r in a].count(202),late_refused=[r.status_code for r in b].count(409),answers=dict(states),finalized=query("select count(*) from execution_closings where finalized is not null")[0][0],company_notifications=told,seconds=round(time.time()-began,1)))


def scripts(world):
    """infra/start.ps1, api.ps1 and stop.ps1 with monitoring, against the disposable database."""
    import re
    infra, before = ROOT.parent/"infra",subprocess.run(["docker","ps","-aq"],capture_output=True,text=True).stdout.split()
    assert not subprocess.run(["docker","ps","-aq","--filter","label=com.docker.compose.project=recruito-infra"],capture_output=True,text=True).stdout.strip(),"The infrastructure is in use"
    ps = lambda *a:subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",str(infra/a[0]),*a[1:]],capture_output=True,text=True,timeout=240)
    folder = Path(os.environ["BENCH_DIR"])/"prometheus"; folder.mkdir()
    api = None
    try:
        r = ps("start.ps1","-Workers","2","-Slots","1","-Monitoring"); assert r.returncode==0,r.stdout[-800:]+r.stderr[-1500:]
        settings = dict(x.split("=",1) for x in (infra/".env.execution").read_text().splitlines() if "=" in x)
        api = subprocess.Popen(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",str(infra/"api.ps1"),"-Port","8017"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        base = "http://127.0.0.1:8017"
        for _ in range(200):
            try:
                ready = httpx.get(base+"/health/ready",timeout=5).json(); break
            except httpx.HTTPError:
                time.sleep(.3)
        row = asyncio.run(burst(base,world["people"][:4],"official","async"))
        text_ = (infra/"prometheus/prometheus.yml").read_text().replace(":8000",":8017")          # The real port may belong to the running API.
        (folder/"prometheus.yml").write_text(text_); (folder/"rules.yml").write_text((infra/"prometheus/rules.yml").read_text())
        prom = subprocess.run(["docker","ps","-q","--filter","name=recruito-infra-prometheus"],capture_output=True,text=True).stdout.strip()
        checked = subprocess.run(["docker","exec",prom,"promtool","check","config","/etc/prometheus/prometheus.yml"],capture_output=True,text=True)
        # The same container settings, only with the other port.
        network = "recruito-infra_default"; (folder/"token").write_text(settings["RECRUITO_METRICS_TOKEN"])
        subprocess.run(["docker","run","-d","--rm","--name","recruito-bench-prom","--network",network,"--network-alias","prom-test","--add-host","host.docker.internal:host-gateway","-p","127.0.0.1:9191:9090","-v",f"{folder}:/etc/prometheus:ro","-v",f"{folder/'token'}:/run/secrets/metrics:ro","prom/prometheus:v3.5.0"],check=True,capture_output=True)
        ask = lambda q:httpx.get("http://127.0.0.1:9191/api/v1/query",params=dict(query=q),timeout=10).json()["data"]["result"]
        for _ in range(60):
            try:
                if ask("up")and ask("up")[0]["value"][1]=="1": break
            except (httpx.HTTPError,KeyError):
                pass
            time.sleep(.5)
        board = json.loads((infra/"grafana/dashboards/recruito.json").read_text()); time.sleep(12)
        empty = [p["title"] for p in board["panels"] if not any(ask(t["expr"]) for t in p["targets"])]
        g = httpx.Client(base_url="http://127.0.0.1:3001",auth=("admin",settings["GRAFANA_PASSWORD"]),timeout=20)
        found = g.get("/api/search",params=dict(query="RecruitO")).json(); source = g.get("/api/datasources/uid/prometheus/health").json()
        ports = subprocess.run(["docker","ps","--filter","label=com.docker.compose.project=recruito-infra","--format","{{.Names}} {{.Ports}} {{.Status}}"],capture_output=True,text=True).stdout.splitlines()
        assert all("0.0.0.0" not in p for p in ports),ports
        report("scripts",dict(ready=ready,graded=row["graded"],promtool=checked.stdout.count("SUCCESS"),up=ask("up")[0]["value"][1],panels_without_data=empty,dashboard=[x["title"] for x in found],source=source.get("status"),containers=ports,
            memory=subprocess.run(["docker","stats","--no-stream","--format","{{.Name}} {{.MemUsage}}"],capture_output=True,text=True).stdout.splitlines()))
    finally:
        if api:
            subprocess.run(["taskkill","/PID",str(api.pid),"/T","/F"],capture_output=True)
        subprocess.run(["docker","rm","-f","recruito-bench-prom"],capture_output=True)
        r = ps("stop.ps1","-Remove"); after = subprocess.run(["docker","ps","-aq"],capture_output=True,text=True).stdout.split()
        report("scripts-stop",dict(code=r.returncode,other_containers_untouched=sorted(before)==sorted(after),error=r.stderr[-300:] if r.returncode else ""))


def saturation(world):
    """More work than the workers can do. The queue grows, pages stay fast, and everything is graded in the end."""
    with stack(1,2) as (base,_):
        warm(base,world,2); t = clock(); people = world["people"][:50]
        row = asyncio.run(burst(base,people,"practice","async")); report("saturation-50-on-2-slots",dict(row,**facts(t)))


PARTS = dict(sync=sync,local=local,distributed=distributed,killed=killed,broker=broker,nobroker=nobroker,database=database,shared=shared,restart=restart,duplicates=duplicates,mixed=mixed,deadline=deadline,saturation=saturation,scripts=scripts,traffic=traffic,simulated=simulated)


if __name__=="__main__":
    parts = os.getenv("BENCH_PARTS","sync").split(",")
    world = seed(max(USERS))
    for part in parts:
        t = time.time(); PARTS[part](world); print(f"EXEC part {part} took {time.time()-t:.0f}s",flush=True)
