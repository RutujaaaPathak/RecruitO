# RecruitO ranking — offline audit. Group membership never enters the score function.
import math
from collections import defaultdict
from itertools import groupby

from app.services.ranking import score_key


def exposure(scores, k):
    """Expected top-k inclusion and discounted attention under random tie order."""
    result = [(0., 0.)] * len(scores)
    order = []
    for i, value in enumerate(scores):
        if value is None:
            continue
        if not math.isfinite(value):
            raise ValueError("Non-finite score")
        order.append((score_key(value), i))
    offset = 0
    for _, block in groupby(sorted(order, reverse=True), key=lambda v:v[0]):
        ids = [i for _, i in block]
        end = offset + len(ids)
        slots = range(offset, min(end, k))
        chance = len(slots) / len(ids)
        weight = sum(1/math.log2(p+2) for p in slots) / len(ids)
        for i in ids:
            result[i] = chance, weight
        offset = end
    return result


def compare(jobs, labels, scores, groups, k=5, minimum=5):
    """Equal-weight within-job rates. Missing scores count as unranked, not rejects."""
    if k <= 0 or minimum < 1:
        raise ValueError("Invalid cutoff or support")
    buckets = defaultdict(list)
    for job, label, score, group in zip(jobs, labels, scores, groups, strict=True):
        if label not in (0,1) or not group:
            raise ValueError("Require binary labels and explicit audit groups")
        buckets[job].append((label, score, group))
    names = sorted(set(groups))
    if len(names) < 2:
        raise ValueError("Need at least two audit groups")
    metrics = ("coverage", "top_k", "tpr", "fpr", "exposure")
    counts = {g:dict(total=0, relevant=0, scored=0) for g in names}
    support = {m:{g:0 for g in names} for m in metrics}
    by_metric = {m:[] for m in metrics}
    for pool in buckets.values():
        observations = {g:{m:[] for m in metrics} for g in names}
        for (label, score, g), (chance, attention) in zip(pool, exposure([r[1] for r in pool], k)):
            counts[g]["total"] += 1
            counts[g]["relevant"] += int(label)
            counts[g]["scored"] += int(score is not None)
            observed = observations[g]
            observed["top_k"].append(chance)
            observed["coverage"].append(float(score is not None))
            observed["tpr" if label else "fpr"].append(chance)
            observed["exposure"].append(attention)
        for m in metrics:
            if all(observations[g][m] for g in names):
                for g in names:
                    support[m][g] += len(observations[g][m])
                by_metric[m].append({g:sum(observations[g][m])/len(observations[g][m]) for g in names})
    report = dict(k=k, jobs=len(buckets), counts=counts, metrics={})
    for m, values in by_metric.items():
        if not values or min(support[m].values()) < minimum:
            report["metrics"][m] = dict(jobs=len(values), status="insufficient evidence")
            continue
        rates = {g:sum(v[g] for v in values)/len(values) for g in names}
        low, high = min(rates.values()), max(rates.values())
        report["metrics"][m] = dict(jobs=len(values), rates=rates, gap=high-low, support=support[m],
            ratio=low/high if high else None,
            worst_job_gap=max(max(v.values())-min(v.values()) for v in values))
    return report

def heldout_audit(methods, part, sidecar):
    """Join opaque group codes to held-out predictions only, outside the trainer."""
    import json
    import re

    codes = {}
    for line in sidecar.read_text(encoding="utf8").splitlines():
        item = json.loads(line)
        key = (item["job"], item["candidate"])
        if key in codes or not re.fullmatch(r"G[0-9]{1,3}", item["group"]):
            raise ValueError("Expected a single opaque group code per held-out pair")
        codes[key] = item["group"]
    pairs = [(r["job"],r["candidate"]) for r in part]
    if set(pairs) != codes.keys():
        raise ValueError("Audit file must cover exactly the held-out pairs")
    groups = [codes[k] for k in pairs]
    if min(groups.count(g) for g in set(groups)) < 10:
        raise ValueError("Insufficient group support for an aggregate report")
    results = {}
    for name, score in methods.items():
        scores = score(part)
        results[name] = compare([r["job"] for r in part], [r["label"] for r in part],
                                scores, groups, minimum=10)
    return results
