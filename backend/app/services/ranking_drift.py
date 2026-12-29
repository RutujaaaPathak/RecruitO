# RecruitO ranking — current conditions, recomputed without database writes.
from collections import defaultdict
from datetime import timedelta
from itertools import groupby
from math import sqrt

from sqlalchemy import text

from app.services.ml_preferences import MLPreferences

DEFAULTS = MLPreferences()
EPS = 1e-10


def distance(left, right):
    """Two-sample KS distance, moving both CDFs together at tied scores."""
    a = b = 0
    greatest = 0.
    values = [(x,0) for x in left] + [(x,1) for x in right]
    for _, tied in groupby(sorted(values), key=lambda x:x[0]):
        for _, side in tied:
            if side:
                b += 1
            else:
                a += 1
        greatest = max(greatest, abs(a/len(left)-b/len(right)))
    return greatest


def live(db, active, now, policy=DEFAULTS):
    # Only the latest score per application in each window counts.
    params = dict(start=now-timedelta(days=2*policy.window_days),
                  middle=now-timedelta(days=policy.window_days), end=now,
                  model=active["model"], version=active["version"])
    if db.get_bind().dialect.name == "postgresql":
        # Keep the same timestamp/id tie-break. Transfer one row per job.
        rows = db.execute(text("""
            WITH recent AS (
              SELECT DISTINCT ON (job_id, application_id, (created_at >= :middle))
                     job_id, created_at >= :middle AS current_window, score
              FROM ranking_history WHERE created_at >= :start AND created_at < :end
                AND model = :model AND version = :version AND score IS NOT NULL
              ORDER BY job_id, application_id, (created_at >= :middle), created_at DESC, id DESC
            )
            SELECT array_agg(score) FILTER (WHERE NOT current_window),
                   array_agg(score) FILTER (WHERE current_window)
            FROM recent GROUP BY job_id ORDER BY job_id
        """), params)
        groups = ((left or [], right or []) for left, right in rows)
    else:
        groups = _portable_groups(db, params)
    return _summarize(groups, policy)


def _portable_groups(db, params):
    rows = db.execute(text("""
        WITH recent AS (
          SELECT job_id, score, CASE WHEN created_at >= :middle THEN 1 ELSE 0 END AS period,
                 row_number() OVER (
                   PARTITION BY job_id, application_id, (created_at >= :middle)
                   ORDER BY created_at DESC, id DESC
                 ) AS rn
          FROM ranking_history WHERE created_at >= :start AND created_at < :end
            AND model = :model AND version = :version AND score IS NOT NULL
        )
        SELECT job_id, period, score FROM recent WHERE rn = 1
    """), params)
    pools = defaultdict(lambda: [[],[]])
    for job, period, score in rows:
        pools[job][period].append(score)
    return pools.values()


def _summarize(groups, policy):
    total = eligible = shifted = 0
    peak = trigger = None
    for left, right in groups:
        total += 1
        if min(len(left),len(right)) < policy.minimum_sample:
            continue
        eligible += 1
        d = distance(left, right)
        limit = max(policy.ks_floor, 1.36 * sqrt(1/len(left)+1/len(right)))
        if peak is None or d > peak:
            peak = d
        if d >= limit:
            shifted += 1
            if trigger is None or trigger["value"] < d:
                trigger = dict(value=d, limit=limit)
    return dict(eligible=eligible, insufficient=total-eligible, shifted=shifted,
                minimum=policy.minimum_sample, peak=peak, trigger=trigger)


def checks(db, active, reports, now, evaluated=None, policy=DEFAULTS):
    drift = live(db, active, now, policy)
    gap, ratio = policy.fairness_gap, policy.fairness_ratio
    alerts = []
    if evaluated is None:
        evaluated = []
    evaluated.append(dict(type="deployment",source="live",model="ATS"))
    if drift["eligible"]:
        evaluated.append(dict(type="drift",source="live",model=active["model"],version=active["version"]))
    if drift["shifted"]:
        alerts.append(dict(type="drift", source="live", model=active["model"],
                           metric="KS", version=active["version"], **drift["trigger"]))
    if active["status"]=="Verification failed":
        alerts.append(dict(type="deployment", source="live", model="ATS", metric="signature"))
    # Newest report of each comparison panel supersedes its predecessor.
    panels = defaultdict(list)
    audits = set()
    comparisons = 0
    available = False
    for run in reports:
        if not run["current_schema"] or not run["tie_aware"]:
            continue
        source = run["source"]
        if run.get("panel") and run["timestamp"]=="Trained":
            panels[source,run["panel"]].append(run)
        for model, scenarios in run["fairness"].items():
            for scenario, item in scenarios.items():
                if scenario == "missing" or (source,model,scenario) in audits:
                    continue
                audits.add((source,model,scenario))
                info = dict(source=source, model=model, report=run["id"], scenario=scenario)
                if item["changed"] is not None and source=="synthetic":
                    evaluated.append(dict(type="invariance",**info))
                if item["changed"] and source=="synthetic":
                    alerts.append(dict(type="invariance",metric="scores",value=item["changed"],
                                       limit=0,**info))
                findings = []
                for axis, comparison in item["axes"].items():
                    for metric, line in comparison["metrics"].items():
                        if not line["jobs"] or line["gap"] is None:
                            continue
                        available = True
                        if line["gap"]+EPS >= gap:
                            findings.append((line["gap"]/gap,axis,metric,line["gap"],gap,"gap"))
                        if line["ratio"] is not None and line["ratio"] < ratio-EPS:
                            findings.append(((1-line["ratio"])/(1-ratio),axis,metric,line["ratio"],ratio,"ratio"))
                if any(line["jobs"] and line["gap"] is not None
                       for comparison in item["axes"].values() for line in comparison["metrics"].values()):
                    evaluated.append(dict(type="fairness",**info))
                if findings:
                    _,axis,metric,value,limit,measure = max(findings)
                    alerts.append(dict(type="fairness",axis=axis,metric=metric,measure=measure,
                                       value=value,limit=limit,**info))
    for runs in panels.values():
        if len(runs)<2:
            continue
        new,old = runs[:2]
        comparisons += 1
        for model, values in new["results"]["test"].items():
            changes = []
            for metric in ("ndcg5","ndcg10","precision5","recall10","mrr"):
                a,b = old["results"]["test"][model][metric],values[metric]
                if a is not None and b is not None and a-b+EPS >= policy.performance_drop:
                    changes.append((a-b,metric,a,b))
            if all(values[k] is not None and old["results"]["test"][model][k] is not None
                   for k in ("ndcg5","ndcg10","precision5","recall10","mrr")):
                evaluated.append(dict(type="performance",source=new["source"],model=model,panel=new["panel"]))
            if changes:
                _,metric,previous,value=max(changes)
                alerts.append(dict(type="performance",source=new["source"],model=model,
                                   metric=metric,value=value,previous=previous,limit=policy.performance_drop,
                                   report=new["id"],baseline=old["id"],panel=new["panel"]))
    return dict(drift=drift,comparisons=comparisons,
                audits=len(audits), available=available,alerts=alerts)
