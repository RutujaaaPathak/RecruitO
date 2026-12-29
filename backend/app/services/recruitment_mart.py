"""Local single-writer recruitment mart. PostgreSQL is always read-only."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time

from sqlalchemy import text
from sqlalchemy.orm import Session
from app.services import recruitment_sources as sources

VERSION = 1
DATASETS = ("applications","assessments","candidates","interviews","jobs","reviews")
DDL = """
CREATE TABLE IF NOT EXISTS blocks(bucket INTEGER PRIMARY KEY,tag TEXT,transform TEXT,entities TEXT);
CREATE TABLE IF NOT EXISTS identity(source TEXT PRIMARY KEY, version INTEGER, salt BLOB);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, started TEXT, status TEXT,
    origin TEXT, elapsed_ms INTEGER, error TEXT, manifest TEXT, report TEXT);
CREATE TABLE IF NOT EXISTS current(dataset TEXT, entity TEXT, body TEXT NOT NULL,
    PRIMARY KEY(dataset,entity)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS changes(run INTEGER, dataset TEXT, entity TEXT, body TEXT,
    PRIMARY KEY(run,dataset,entity)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS history ON changes(dataset,entity,run);
"""


def encode(value):
    def convert(v):
        if isinstance(v, date):
            return v.isoformat()
        raise TypeError("Unexpected type")
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False,default=convert)


def origin(engine, synthetic):
    u = engine.url
    # In the production setup the database is a neighbouring container. Its name must be allowed by hand.
    allowed = {"localhost","127.0.0.1",*(h.strip() for h in os.getenv("RECRUITO_DATABASE_HOSTS","").split(",") if h.strip())}
    if u.get_backend_name() != "postgresql" or u.host not in allowed:
        raise PermissionError("Expected a local PostgreSQL source")
    if synthetic:
        if u.database != "postgres" or u.username != "testonly" or os.getenv("ML_TEMP_PG") != "isolated":
            raise PermissionError("Expected disposable test fixture")
        return "synthetic"
    if u.database != "recruito" or u.username == "testonly" or os.getenv("ML_TEMP_PG"):
        raise PermissionError("Unexpected operational source")
    return "operational"


def source_id(engine,mode):
    return hashlib.sha256(encode([mode,engine.url.host,engine.url.port,engine.url.database]).encode()).hexdigest()


def readonly(engine):
    return Session(engine.execution_options(isolation_level="REPEATABLE READ",
                                             postgresql_readonly=True), autoflush=False)


def check(db):
    # Reject broken relationships and duplicate business keys before publication.
    for dataset, field, target in [("applications","candidate","candidates"),
        ("applications","job","jobs"),("reviews","application","applications"),
        ("assessments","candidate","candidates"),("interviews","candidate","candidates")]:
        if db.execute("""SELECT 1 FROM current i LEFT JOIN current parent
            ON parent.dataset=? AND parent.entity=json_extract(i.body,?)
            WHERE i.dataset=? AND parent.entity IS NULL LIMIT 1""",
            (target,"$."+field,dataset)).fetchone():
            raise ValueError("Unresolved reference")
    if db.execute("""SELECT 1 FROM current i LEFT JOIN current a
        ON a.dataset='applications' AND a.entity=json_extract(i.body,'$.application')
        WHERE i.dataset='interviews' AND json_extract(i.body,'$.application') IS NOT NULL
        AND (json_extract(a.body,'$.candidate') IS NOT json_extract(i.body,'$.candidate')
             OR json_extract(i.body,'$.job') != json_extract(a.body,'$.job')) LIMIT 1""").fetchone():
        raise ValueError("Interview does not match application")
    for dataset,a,b in [("applications","candidate","job"),("reviews","application","revision")]:
        if db.execute("""SELECT 1 FROM current WHERE dataset=?
            GROUP BY json_extract(body,?),json_extract(body,?) HAVING count(*)>1 LIMIT 1""",
            (dataset,"$."+a,"$."+b)).fetchone():
            raise ValueError("Duplicate business key")


def fingerprint(db, table):
    if table not in ("incoming","current","replay"):
        raise ValueError("Invalid dataset")
    hashes = {name:hashlib.sha256() for name in DATASETS}
    counts = dict.fromkeys(DATASETS,0)
    for name,entity,body in db.execute(f"SELECT * FROM {table} ORDER BY dataset,entity"):
        hashes[name].update((entity+" "+body+"\n").encode())
        counts[name] += 1
    return {n:dict(rows=counts[n],sha256=hashes[n].hexdigest()) for n in DATASETS}


def analytics(db):
    def rows(name):
        for k,v in db.execute("SELECT entity,body FROM current WHERE dataset=?",(name,)):
            yield k,json.loads(v)
    candidates = {k:set(v["skills"]) for k,v in rows("candidates")}
    jobs = dict(rows("jobs"))
    demand, gaps, status, quality = Counter(), Counter(), Counter(), Counter()
    for job in jobs.values():
        if not job["skills"]:
            quality["jobs_without_recognized_skills"] += 1
        if job["status"] == "open":
            demand.update(job["skills"])
    quality["candidates_without_recognized_skills"] = sum(not v for v in candidates.values())
    for _,a in rows("applications"):
        status[a["status"]] += 1
        supplied = candidates[a["candidate"]]
        needed = jobs[a["job"]]["skills"]
        if supplied and needed:
            gaps.update(set(needed)-supplied)
        else:
            quality["unknown_skill_comparisons"] += 1
    performance = defaultdict(Counter)
    for name in ("assessments","interviews"):
        for _,r in rows(name):
            k = r["channel"]+"/"+r.get("kind","interview")
            group = performance[k]
            group["records"] += 1
            if r["status"] in ("completed","submitted"):
                group["completed"] += 1
                if r.get("score") is not None:
                    group["total"] += r["score"]
                    group["scored"] += 1
                elif r["channel"] != "scheduled":
                    quality["missing_final_scores"] += 1
    for group in performance.values():
        total = group.pop("total",0)
        group.setdefault("scored",0)
        group.setdefault("completed",0)
        group["mean_pct"] = round(total/group["scored"],3) if group["scored"] else None
    # Only observed transitions. Do not infer earlier hiring events from current status.
    durations = {}
    for stage,n,hours in db.execute("""
        WITH history AS (
         SELECT entity,run,CASE WHEN body IS NOT NULL THEN
          json_extract(body,'$.status')||'/'||coalesce(json_extract(body,'$.stage'),'default') END stage
         FROM changes WHERE dataset='applications' AND entity IN (
          SELECT entity FROM changes WHERE dataset='applications'
          GROUP BY entity HAVING count(*)>1)),
        diff AS (SELECT *,lag(stage) OVER (PARTITION BY entity ORDER BY run) prior FROM history),
        events AS (SELECT entity,stage,started,
           lead(stage) OVER w following_stage,lead(started) OVER w ended
           FROM diff JOIN runs ON runs.id=diff.run WHERE stage IS NOT prior
           WINDOW w AS (PARTITION BY entity ORDER BY run))
        SELECT stage,count(*),avg((julianday(ended)-julianday(started))*24)
        FROM events WHERE stage IS NOT NULL AND following_stage IS NOT NULL GROUP BY stage"""):
        durations[stage] = dict(transitions=n,mean_observed_hours=round(hours,6))
    total = sum(status.values())
    return dict(application_status=status, accepted_fraction=status["accepted"]/total if total else None,
        observed_stages=durations,open_jobs=sum(j["status"]=="open" for j in jobs.values()),
        open_vacancies=sum(j["vacancies"] for j in jobs.values() if j["status"]=="open"),
        open_jobs_per_skill=demand,missing_skill_pairs=gaps,performance=performance,quality=quality)


class ApplicationCache:
    """Stage changed ranges only. Track prior members to handle removals."""
    def __init__(self, db, transform):
        self.db = db
        self.transform = transform
        self.read = self.reused = 0
        self.pending = {b for b, in db.execute("SELECT bucket FROM blocks")}
        db.execute("CREATE TEMP TABLE affected(entity TEXT PRIMARY KEY) WITHOUT ROWID")

    def retire(self, bucket):
        self.db.execute("""INSERT INTO affected SELECT value FROM blocks, json_each(blocks.entities)
                           WHERE blocks.bucket=?""", (bucket,))

    def reuse(self, bucket, tag):
        if bucket in self.pending:
            self.pending.remove(bucket)
            if self.db.execute("SELECT 1 FROM blocks WHERE bucket=? AND tag=? AND transform=?",
                               (bucket, tag, self.transform)).fetchone():
                self.reused += 1
                return True
            self.retire(bucket)
        self.read += 1
        return False

    def record(self, bucket, tag, entities):
        self.db.execute("INSERT OR REPLACE INTO blocks VALUES(?,?,?,?)",
                        (bucket, tag, self.transform, encode(entities)))

    def finish(self):
        for bucket in self.pending:
            self.retire(bucket)
            self.db.execute("DELETE FROM blocks WHERE bucket=?", (bucket,))


def publish(db, cache, rid):
    cache.finish()
    # Sorting once avoids random B-tree writes for millions of pseudonymous keys.
    db.execute("""CREATE TEMP TABLE incoming(dataset TEXT,entity TEXT,body TEXT NOT NULL,
                   PRIMARY KEY(dataset,entity)) WITHOUT ROWID""")
    db.execute("INSERT INTO incoming SELECT * FROM staged ORDER BY dataset,entity")
    previous = db.execute("SELECT manifest,report FROM runs WHERE status='ok' ORDER BY id DESC LIMIT 1").fetchone()
    prior = json.loads(previous[0]) if previous else {}
    if cache.reused and fingerprint(db,"current") != prior.get("datasets"):
        raise ValueError("Previous snapshot integrity failure")
    db.execute("""INSERT INTO changes SELECT ?,i.* FROM incoming i LEFT JOIN current c
                  USING(dataset,entity) WHERE i.body IS NOT c.body ORDER BY i.dataset,i.entity""",(rid,))
    # Non-application projections are complete. For applications only previously
    # materialized members of invalidated blocks may become tombstones.
    for name in DATASETS:
        if name == "applications" and cache.reused:
            db.execute("""INSERT INTO changes SELECT ?,'applications',a.entity,NULL FROM affected a
                          LEFT JOIN incoming i ON i.dataset='applications' AND i.entity=a.entity
                          WHERE i.entity IS NULL""",(rid,))
        else:
            db.execute("""INSERT INTO changes SELECT ?,c.dataset,c.entity,NULL FROM current c
                          LEFT JOIN incoming i USING(dataset,entity)
                          WHERE c.dataset=? AND i.entity IS NULL""",(rid,name))
    changes = dict(db.execute("SELECT dataset,count(*) FROM changes WHERE run=? GROUP BY dataset",(rid,)))
    if not changes and prior.get("transform")==cache.transform:
        if hashlib.sha256(previous[1].encode()).hexdigest() != prior["report_sha256"]:
            raise ValueError("Previous report integrity failure")
        return changes,prior["datasets"],json.loads(previous[1])
    db.execute("""DELETE FROM current WHERE (dataset,entity) IN
                  (SELECT dataset,entity FROM changes WHERE run=? AND body IS NULL)""",(rid,))
    db.execute("""INSERT OR REPLACE INTO current SELECT dataset,entity,body FROM changes
                  WHERE run=? AND body IS NOT NULL""",(rid,))
    # Validate the entire prospective snapshot before committing the savepoint.
    check(db)
    return changes,fingerprint(db,"current"),analytics(db)


def run(engine, directory, *, synthetic=False):
    mode = origin(engine,synthetic)
    root = Path(directory)/mode
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    path = root/"recruitment.sqlite"
    if root.is_symlink() or path.is_symlink() or getattr(root,"is_junction",lambda:False)():
        raise PermissionError("Invalid storage path")
    if os.name != "nt" and root.stat().st_mode & 0o077:
        raise PermissionError("Private storage required")
    started = time.monotonic()
    with closing(sqlite3.connect(path, timeout=15)) as db:
        # Keep the prior committed snapshot readable during large publications.
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA cache_size=-32768")
        db.execute("PRAGMA temp.cache_size=-32768")
        db.executescript(DDL)
        db.execute("BEGIN IMMEDIATE")
        source = source_id(engine,mode)
        identity = db.execute("SELECT * FROM identity").fetchone()
        if not identity:
            db.execute("INSERT INTO identity VALUES(?,?,?)",(source,VERSION,secrets.token_bytes(32)))
            identity = db.execute("SELECT * FROM identity").fetchone()
        if identity[:2] != (source,VERSION):
            raise PermissionError("Source or schema mismatch")
        def key(kind,value):
            return hmac.new(identity[2],encode([kind,value]).encode(),"sha256").hexdigest()
        stamp = datetime.now(timezone.utc).isoformat()
        rid = db.execute("INSERT INTO runs(started,status,origin) VALUES(?,'running',?)",
                         (stamp,mode)).lastrowid
        db.execute("SAVEPOINT publish")
        try:
            db.execute("CREATE TEMP TABLE staged(dataset TEXT,entity TEXT,body TEXT NOT NULL)")
            code = hashlib.sha256(Path(__file__).read_bytes()+Path(sources.__file__).read_bytes()).hexdigest()
            cache = ApplicationCache(db,code)
            with readonly(engine) as session:
                if session.scalar(text("SHOW transaction_read_only")) != "on":
                    raise PermissionError("Read-only required")
                rev = session.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                db.executemany("INSERT INTO staged VALUES(?,?,?)",
                    ((name,k,encode(v)) for name,k,v in sources.records(session,key,cache)))
            changes,parts,report = publish(db,cache,rid)
            manifest = dict(schema=VERSION,revision=rev,source=source,transform=code,datasets=parts,
                changes=changes,application_blocks=dict(read=cache.read,reused=cache.reused),
                report_sha256=hashlib.sha256(encode(report).encode()).hexdigest(),
                parent=db.execute("SELECT max(id) FROM runs WHERE status='ok'").fetchone()[0],
                snapshot=hashlib.sha256(encode(parts).encode()).hexdigest())
            db.execute("""UPDATE runs SET status='ok',elapsed_ms=?,manifest=?,report=? WHERE id=?""",
                (round(1000*(time.monotonic()-started)),encode(manifest),encode(report),rid))
            db.commit()
            return dict(run=rid,origin=mode,manifest=manifest,report=report)
        except Exception as exc:
            db.execute("ROLLBACK TO publish")
            db.execute("UPDATE runs SET status='failed',elapsed_ms=?,error=? WHERE id=?",
                (round(1000*(time.monotonic()-started)),type(exc).__name__,rid))
            db.commit()
            raise


def verify(path, rid):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)) as db:
        row = db.execute("SELECT manifest,report FROM runs WHERE id=? AND status='ok'",(rid,)).fetchone()
        if not row:
            raise ValueError("Unknown run")
        if hashlib.sha256(row[1].encode()).hexdigest() != json.loads(row[0])["report_sha256"]:
            raise ValueError("Report mismatch")
        db.execute("""CREATE TEMP TABLE replay AS SELECT dataset,entity,body FROM (
          SELECT *,row_number() OVER (PARTITION BY dataset,entity ORDER BY run DESC) n
          FROM changes WHERE run<=?) WHERE n=1 AND body IS NOT NULL""",(rid,))
        if fingerprint(db,"replay") != json.loads(row[0])["datasets"]:
            raise ValueError("History mismatch")
        return dict(run=rid,verified=True)
