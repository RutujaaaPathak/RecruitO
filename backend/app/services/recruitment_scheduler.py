"""Local ETL control plane. SQLite owns the cross-process lock, not the browser."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

from app.database import engine
from app.services import recruitment_mart as mart

DEFAULT = dict(minutes=0, due=None, queued=False, running=None, failed=None, checked=None)
INTERVALS = (0, 5, 15, 60, 360, 1440)


def location():
    synthetic = os.getenv("ML_TEMP_PG") == "isolated"
    mode = mart.origin(engine,synthetic)
    root = Path(os.environ.get("LOCALAPPDATA",Path.home()))/"RecruitO"/"Data"/mode
    for path in (root.parent.parent, root.parent, root, root/"control.sqlite",
                 root/"worker.sqlite", root/"recruitment.sqlite"):
        if path.is_symlink() or getattr(path,"is_junction",lambda:False)():
            raise PermissionError("Unexpected storage link")
    if root.exists() and os.name != "nt" and root.stat().st_mode & 0o077:
        raise PermissionError("Private directory required")
    return root


@contextmanager
def control(root):
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    with closing(sqlite3.connect(root/"control.sqlite")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY, state TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS events (at REAL, actor INTEGER, action TEXT)")
        row = db.execute("SELECT state FROM config WHERE id=1").fetchone()
        state = json.loads(row[0]) if row else DEFAULT.copy()
        if state.setdefault("source",mart.source_id(engine,root.name)) != mart.source_id(engine,root.name):
            raise PermissionError("Schedule belongs to another source")
        yield db,state
        if not row or row[0]!=mart.encode(state):
            db.execute("INSERT OR REPLACE INTO config VALUES(1,?)",(mart.encode(state),))


def request(actor, minutes=None):
    if minutes is not None and minutes not in INTERVALS:
        raise ValueError("Unknown interval")
    with control(location()) as (db,state):
        if minutes is None:
            if state["running"] or state["queued"]:
                return False
            state.update(queued=True,requested=time.time())
            action = "run"
        else:
            state.update(requested=time.time(),minutes=minutes,due=time.time()+minutes*60 if minutes else None)
            action = f"schedule/{minutes}"
        db.execute("INSERT INTO events VALUES(?,?,?)",(time.time(),actor,action))
    return True


def tick():
    # No directories, source queries or local writes until the first admin request.
    if engine.dialect.name != "postgresql":
        return
    root = location()
    if not (root/"control.sqlite").exists():
        return
    with closing(sqlite3.connect(root/"worker.sqlite",timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode == sqlite3.SQLITE_BUSY:
                return
            raise
        now = time.time()
        with control(root) as (_,state):
            if not state["checked"] or now-state["checked"] >= 30:
                state["checked"] = now
            # Only an interrupted worker can leave running set after releasing the lock.
            due = state["due"] is not None and now >= state["due"]
            if not (due or state["queued"] or state["running"]):
                return
            state.update(running=now,queued=False)
        failure = None
        try:
            mart.run(engine,root.parent,synthetic=root.name=="synthetic")
        except Exception as exc:
            failure = type(exc).__name__
            raise
        finally:
            with control(root) as (_,state):
                end = time.time()
                period = state["minutes"]*60
                state.update(running=None,checked=end,failed=failure,
                             due=end+period if period else None)


def history(page, selected):
    root = location()
    state = DEFAULT.copy()
    if (root/"control.sqlite").exists():
        with control(root) as (_,state):
            pass
    path = root/"recruitment.sqlite"
    out = dict(origin=root.name,worker=state,items=[],total=0,selected=None,alerts=[])
    alerts = out["alerts"]
    if state["failed"]:
        alerts.append("Worker failed. Check the local store and retry.")
    if state["running"] and time.time()-state["running"] > 900:
        alerts.append("Run has been active for more than 15 minutes.")
    if not state["running"] and (state["minutes"] or state["queued"]) and time.time()-max(state["checked"] or 0,state.get("requested",0))>90:
        alerts.append("Scheduler heartbeat overdue.")
    if not path.exists():
        if selected:
            raise LookupError
        return out
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        identity = db.execute("SELECT source,version FROM identity").fetchone()
        if not identity and (state["running"] or state["failed"]):
            return out
        if not identity or tuple(identity)!=(mart.source_id(engine,root.name),mart.VERSION):
            raise PermissionError("Wrong source")
        out["total"] = db.execute("SELECT count(*) FROM runs").fetchone()[0]
        out["items"] = [dict(r) for r in db.execute("""
            SELECT id,started,status,elapsed_ms,error,
              (SELECT sum(value) FROM json_each(runs.manifest,'$.changes')) AS changed
            FROM runs ORDER BY id DESC LIMIT 10 OFFSET ?""",((page-1)*10,))]
        latest = db.execute("SELECT status FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        if latest and latest[0]=="failed" and not state["failed"]:
            alerts.append("Latest ETL run failed. Last successful data retained.")
        def snapshot(run):
            row = db.execute("""SELECT id,started,manifest,report FROM runs
                WHERE status='ok' AND (? IS NULL OR id=?) ORDER BY id DESC LIMIT 1""",(run,run)).fetchone()
            if row is None:
                if run:
                    raise LookupError
                return None
            manifest = json.loads(row["manifest"])
            if hashlib.sha256(row["report"].encode()).hexdigest()!=manifest["report_sha256"]:
                raise ValueError("Report integrity failure")
            return dict(id=row["id"],started=row["started"],manifest=manifest,report=json.loads(row["report"]))
        current = snapshot(None)
        out["selected"] = snapshot(selected) if selected else current
        if current:
            for category,count in current["report"]["quality"].items():
                if count:
                    alerts.append(f"{category.replace('_',' ').capitalize()} · {count}")
    return out
