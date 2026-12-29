"""Prometheus metrics. Requests are counted here, jobs are read from PostgreSQL, where every worker writes them.

Labels are route patterns, job kinds and states. Never people, jobs or addresses.
"""
import time

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from prometheus_client.core import GaugeMetricFamily
from sqlalchemy import func, select, text

from app.database import SessionLocal, engine
from app.execution import cache, jobs, runtime

registry = CollectorRegistry()
REQUESTS = Counter("recruito_http_requests_total","API requests",("method","route","status"),registry=registry)
LATENCY = Histogram("recruito_http_request_seconds","API latency",("method","route"),registry=registry,buckets=(.005,.01,.025,.05,.1,.25,.5,1,2.5,5,10,30))
ACTIVE = Gauge("recruito_http_active","Requests in progress",registry=registry)
J, W = jobs.J, jobs.W


class Middleware:
    """Correlation number, arrival time and measurements for every request. Plain ASGI, so streams pass through."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"]!="http":
            return await self.app(scope,receive,send)
        from app.execution import observe
        given = next((v.decode("latin1") for k,v in scope["headers"] if k==b"x-request-id"),None)
        number = observe.clean(given)
        token = observe.correlation.set(number)
        state = scope.setdefault("state",{})
        began, status = time.perf_counter(),[500]

        async def arrive():
            message = await receive()
            if message["type"]=="http.request" and not message.get("more_body"):
                state.setdefault("received",jobs.now())          # The whole body is here. Later waits are ours.
            return message

        async def answer(message):
            if message["type"]=="http.response.start":
                status[0] = message["status"]
                message = dict(message,headers=[*message.get("headers",()),(b"x-request-id",number.encode())])
            await send(message)
        ACTIVE.inc()
        try:
            await self.app(scope,arrive,answer)
        finally:
            ACTIVE.dec()
            route = getattr(scope.get("route"),"path",None) or "other"
            REQUESTS.labels(scope["method"],route,str(status[0])).inc()
            if not route.endswith("/stream"):
                LATENCY.labels(scope["method"],route).observe(time.perf_counter()-began)
            observe.correlation.reset(token)


SUMMARY = text("""
select j.klass, count(*) filter (where j.status='succeeded') good, count(*) filter (where j.status in ('failed','timed_out','dead_lettered')) bad,
  count(*) filter (where j.outcome='compile_error') compile, coalesce(sum(greatest(j.attempts-1,0)),0) retries,
  percentile_cont(array[.5,.95,.99]) within group (order by j.run_ms) run,
  percentile_cont(array[.5,.95,.99]) within group (order by extract(epoch from j.started-j.accepted)*1000) wait,
  percentile_cont(array[.5,.95,.99]) within group (order by extract(epoch from j.finished-j.accepted)*1000) total, avg(j.run_ms) mean
from execution_jobs j where j.finished>now()-make_interval(mins => :minutes) and j.status<>'cancelled' group by j.klass""")


def summary(minutes=60):
    """Counts and percentiles of finished jobs. Shared for a few seconds, because several pages and scrapers ask."""
    def make():
        with SessionLocal() as db:
            if not jobs.ready(db):
                return None
            trio = lambda v:dict(zip(("p50","p95","p99"),[None if x is None else round(x) for x in (v or [None]*3)]))
            return {r.klass:dict(graded=r.good,unresolved=r.bad,compile_errors=r.compile,retries=int(r.retries),mean_run_ms=round(r.mean) if r.mean is not None else None,run_ms=trio(r.run),wait_ms=trio(r.wait),total_ms=trio(r.total)) for r in db.execute(SUMMARY,dict(minutes=minutes))}
    return cache.store.get("execution-summary","1",str(minutes),5,make) or {}


def states():
    with SessionLocal() as db:
        if not jobs.ready(db):
            return {},[]
        rows = db.execute(select(J.c.klass,J.c.status,func.count()).where(J.c.status.in_((*jobs.OPEN,*jobs.UNRESOLVED)),J.c.resolution.is_(None)).group_by(J.c.klass,J.c.status)).all()
        return {(k,s):n for k,s,n in rows},jobs.alive(db)


class Execution:
    def describe(self):
        return []

    def collect(self):
        def family(name, text_, labels, rows):
            f = GaugeMetricFamily("recruito_"+name,text_,labels=labels)
            for key,value in rows:
                if value is not None:
                    f.add_metric([str(k) for k in key],value)
            return f
        try:
            found, workers = states()
            done = summary(15)
        except Exception:
            yield family("database_up","PostgreSQL answers",[],[((),0)])
            return
        yield family("database_up","PostgreSQL answers",[],[((),1)])
        yield family("jobs","Open and unresolved jobs",["klass","status"],[((k,x),found.get((k,x),0)) for k in ("official","practice","background") for x in (*jobs.OPEN,*jobs.UNRESOLVED)])
        yield family("workers","Workers that report",["kind","docker"],[((k,d),sum(w.kind==k and str(w.docker).lower()==d for w in workers)) for k in ("local","celery","background") for d in ("true","false")])
        slots = sum(w.slots for w in workers if "practice" in w.classes or "official" in w.classes)
        yield family("worker_slots","Code slots of live workers",[],[((),slots)])
        yield family("worker_utilization","Share of code slots in use",[],[((),sum(n for (k,s),n in found.items() if s=="running" and k!="background")/slots if slots else None)])
        for part,label in (("run_ms","Execution time"),("wait_ms","Queue wait"),("total_ms","Accepted to graded")):
            yield family("job_"+part,label+" of the last 15 minutes",["klass","quantile"],[((k,q),v) for k,r in done.items() for q,v in r[part].items()])
        for part in ("graded","unresolved","compile_errors","retries"):
            yield family("jobs_"+part,part.replace("_"," ")+" in the last 15 minutes",["klass"],[((k,),r[part]) for k,r in done.items()])
        yield family("database_pool","Connections of this process",["state"],[(("used",),engine.pool.checkedout()),(("size",),engine.pool.size()),(("overflow",),max(0,engine.pool.overflow()))])
        broker = runtime.state["broker"]
        yield family("redis_up","Redis answers",[],[((),int(bool(broker.ping())))] if broker else [])
        yield family("cache","Cache lookups of this process",["space","result"],cache.counts.items())


registry.register(Execution())


def page():
    return generate_latest(registry)
