# RecruitO ranking — admin-only aggregate telemetry. No client-supplied paths.
from concurrent.futures import Future
from datetime import datetime, timedelta, timezone
from threading import Lock
import hashlib
import json
import math
import os
from pathlib import Path
import re

from sqlalchemy import text

from app.services import ranking, ranking_drift, ml_preferences


MODELS = ("ATS", "TF-IDF", "MiniLM", "logistic", "lightgbm", "lambdamart")
SCORES = ("ndcg5", "ndcg10", "precision5", "recall10", "mrr", "ms_pair")
GAPS = ("coverage", "top_k", "tpr", "fpr", "exposure")
SCENARIOS = ("control", "identity", "contact", "format", "missing")
MAX_BYTES = 4 * 1024 * 1024


def number(value, high=1):
    if type(value) in (int,float) and 0 <= value <= high and math.isfinite(value):
        return value
    return None


def count(value):
    return number(value, 10**10) if type(value) is int else None


def version(value):
    return value if isinstance(value,str) and re.fullmatch("[0-9a-f]{64}",value) else None


def deployment():
    configured = bool(os.getenv("RECRUITO_RANK_MODEL") or os.getenv("RECRUITO_RANK_SHA256"))
    try:
        model, digest = ranking.active_model()
        if model:
            return dict(model=model["kind"], version=digest, status="Approved")
    except Exception:
        configured = True
    return dict(model="ATS", version="ats-evidence-v4",
                status="Verification failed" if configured else "No ML model configured")


def approval(path, name, digest, source, active):
    if source == "synthetic":
        return "Synthetic only"
    if not digest:
        return "Unknown"
    if active["model"] == name and digest == active["version"]:
        return "Approved · active"
    artifact = path.parent / (digest + ".json")
    if not artifact.is_file() or artifact.is_symlink():
        return "Artifact unavailable"
    signature = Path(str(artifact)+".approval")
    if not signature.exists():
        return "No approval"
    try:
        if signature.is_symlink() or artifact.stat().st_size > MAX_BYTES:
            return "Unverified"
        if ranking.load_model(artifact, digest)["kind"] == name:
            return "Approved"
    except Exception:
        pass
    return "Unverified"


def comparison(data):
    # Only gap summaries, never group membership, labels or small-cell counts.
    metrics = data.get("metrics", {})
    result = {}
    for key in GAPS:
        metric = metrics.get(key,{})
        result[key] = dict(gap=number(metric.get("gap")),ratio=number(metric.get("ratio")),
                           worst=number(metric.get("worst_job_gap")),jobs=count(metric.get("jobs")))
    return dict(k=count(data.get("k")), metrics=result)


def fairness(report):
    views = {}
    for name in MODELS:
        scenarios = {}
        if report["source"] == "synthetic":
            audit = report.get("audit",{}).get(name,{})
            for key in SCENARIOS:
                if key not in audit:
                    continue
                item = audit[key]
                axes = {axis:comparison(item["axes"][axis])
                        for axis in ("intersection","age","gender") if axis in item["axes"]}
                if axes:
                    scenarios[key] = dict(changed=count(item.get("changed")),axes=axes)
        held = report.get("heldout_audit",{}).get(name)
        if held:
            scenarios["heldout"] = dict(changed=None,axes={"cohorts":comparison(held)})
        if scenarios:
            views[name] = scenarios
    return views


def parse_report(path, active):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError()
    raw = path.read_bytes()
    data = json.loads(raw)
    source = data["source"]
    if source not in ("synthetic","reviewed"):
        raise ValueError()
    if path.name.endswith(".report.json"):
        if path.name != ranking.fingerprint(data)+".report.json":
            raise ValueError()
    elif source != "synthetic" or "audit" not in data:
        raise ValueError()
    saved = datetime.fromtimestamp(path.stat().st_mtime,timezone.utc)
    if "trained_at" in data:
        trained = datetime.fromisoformat(data["trained_at"])
        if trained.tzinfo is None:
            raise ValueError()
        saved = trained.astimezone(timezone.utc)
    counts = {s:count(data["counts"][s]) for s in ("train","validation","test")}
    if None in counts.values():
        raise ValueError()
    results = {}
    for split in ("test","validation"):
        results[split] = {}
        for name in MODELS:
            stats = data["results"][split][name]
            values = {k:number(stats.get(k), 1e9 if k=="ms_pair" else 1) for k in SCORES}
            if values["ndcg5"] is None:
                raise ValueError()
            values["stable"] = stats.get("stable") if type(stats.get("stable")) is bool else None
            results[split][name] = values
    releases = {}
    for name in MODELS[3:]:
        digest = version(data["versions"].get(name))
        releases[name] = dict(version=digest,status=approval(path,name,digest,source,active))
    return dict(id=hashlib.sha256(raw).hexdigest(),source=source,at=saved.isoformat(),
                panel=version(data.get("test_panel")),
                timestamp="Trained" if "trained_at" in data else "File modified",
                current_schema=data.get("schema")==ranking.SCHEMA,
                tie_aware=data.get("metric_version")=="expected-ties-v1",
                counts=counts,results=results,models=releases,fairness=fairness(data))


def report_root():
    configured = os.getenv("RECRUITO_RANK_REPORTS")
    return Path(configured) if configured else Path(os.getenv("LOCALAPPDATA",Path.home()))/"RecruitO"/"ranking"


_pending = {}
_pending_lock = Lock()


def dashboard_snapshot(db):
    """Share overlapping admin reads only. Never cache a completed scan."""
    policy = ml_preferences.read(db)
    key = (db.get_bind(), policy, report_root())
    with _pending_lock:
        task = _pending.get(key)
        if task is None:
            task = _pending[key] = Future()
            leader = True
        else:
            leader = False
    if not leader:
        return task.result()
    try:
        result = monitor(db, policy=policy)
        task.set_result(result)
        return result
    except BaseException as exc:
        task.set_exception(exc)
        raise
    finally:
        with _pending_lock:
            del _pending[key]


def monitor(db, evaluated=None, policy=None, *, include_usage=True):
    checked = datetime.now(timezone.utc)
    # ranking_history.created_at is a timezone-naive server DEFAULT now().
    # Compare against the same wall clock, even when PostgreSQL isn't on UTC.
    now = (db.execute(text("SELECT LOCALTIMESTAMP")).scalar_one()
           if db.get_bind().dialect.name == "postgresql" else checked.replace(tzinfo=None))
    cutoff = now - timedelta(days=30)
    usage = db.execute(text("""
        SELECT count(distinct run_id), count(*), max(created_at)
        FROM ranking_history WHERE created_at >= :since
    """), {"since":cutoff}).one() if include_usage else None
    active = deployment()
    root = report_root()
    paths = []
    skipped = 0
    for directory in (root,root/"synthetic",root/"reviewed",root/"fairness"):
        try:
            if directory.is_symlink() or not directory.is_dir() or getattr(directory, 'is_junction', lambda:False)():
                continue
            for path in directory.glob("*.json"):
                if not (path.name.endswith(".report.json") or directory == root/"fairness"):
                    continue
                paths.append((path.lstat().st_mtime,path))
        except OSError:
            skipped += 1
    reports = {}
    for _,path in sorted(paths,reverse=True)[:50]:
        try:
            run = parse_report(path,active)
            reports[run["id"]] = run
        except (ValueError,TypeError,KeyError,AttributeError,OSError,OverflowError,RecursionError):
            skipped += 1
    ordered = sorted(reports.values(),key=lambda x:x["at"],reverse=True)
    policy = policy or ml_preferences.read(db)
    signals = ranking_drift.checks(db, active, ordered, now, evaluated, policy)
    signals["policy"] = policy.model_dump(include={"interval_seconds","window_days","ks_floor",
                                                   "performance_drop","fairness_gap","fairness_ratio"})
    signals["checked"] = checked.isoformat()
    for run in ordered:
        run.pop("panel", None)
    return dict(active=active,signals=signals,usage=dict(runs=usage[0],rows=usage[1],last=usage[2]) if usage else None,
                reports=ordered,
                skipped=skipped, limited=len(paths)>50)
