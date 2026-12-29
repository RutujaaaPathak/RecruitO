# RecruitO ranking — offline training only. Never imports the application database.
import argparse
from datetime import datetime, timezone
from collections import Counter, defaultdict
from itertools import groupby
import json
import random
import time
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import ndcg_score
import lightgbm as lgb

from app.services import ranking as rank, ranking_provenance as provenance

REV = "178ab864dcad9910c5670d43e4bdbbb901a11f18"
SPLITS = ["train", "validation", "test"]


def synthetic(root):
    import pyarrow.parquet as pq
    def table(name):
        return pq.read_table(root / (name + ".parquet")).to_pylist()
    jobs = {r["job_id"]: r for r in table("jobs")}
    resumes = {r["resume_id"]: r for r in table("resumes")}
    matches = table("matches")
    rng = random.Random(241)
    ids = sorted(resumes)
    rng.shuffle(ids)
    rng.shuffle(matches)
    # Split both populations first. Never reuse an identity across partitions.
    used = set()
    for split, pool, limit in zip(SPLITS, [ids[:6000], ids[6000:8000], ids[8000:]], [60, 15, 15]):
        for m in matches:
            if m["job_id"] in used:
                continue
            job = jobs[m["job_id"]]
            relevant = set(m["relevant_resume_ids"])
            positives = sorted(relevant.intersection(pool))
            if len(positives) < 5:
                continue
            negatives = [i for i in pool if i not in relevant]
            same = [i for i in negatives if resumes[i]["role"] == job["job_title"]]
            hard = rng.sample(same, min(5, len(same)))
            chosen = rng.sample(positives, 5) + hard + rng.sample(
                [i for i in negatives if i not in hard], 15-len(hard))
            rng.shuffle(chosen)
            for i in chosen:
                r = resumes[i]
                yield dict(split=split, job=job["job_id"], candidate=i,
                           skills=job["must_have_skills"],
                           description=job["description"]+" "+" ".join(job["must_have_skills"]),
                           resume=r["summary"]+" "+" ".join(r["skills"]), label=int(i in relevant))
            used.add(m["job_id"])
            limit -= 1
            if not limit:
                break


def validate(rows):
    owners, pairs, jobs = {}, set(), {}
    for r in rows:
        if r["split"] not in SPLITS or type(r["label"]) is not int or r["label"] not in (0,1):
            raise ValueError("Expected binary relevance and explicit split")
        for key in ("job","candidate"):
            if not r[key] or owners.setdefault((key,r[key]), r["split"]) != r["split"]:
                raise ValueError("Candidate/job split leakage")
        pair = r["job"], r["candidate"]
        if pair in pairs:
            raise ValueError("Duplicate pair")
        pairs.add(pair)
        spec = (r["skills"], r["description"], r.get("experience"))
        if jobs.setdefault(r["job"], spec) != spec:
            raise ValueError("Inconsistent job")
    for s in SPLITS:
        part = [r for r in rows if r["split"] == s]
        if len({r["job"] for r in part}) < 2:
            raise ValueError("Need multiple jobs per split")
        for j in {r["job"] for r in part}:
            labels = [r["label"] for r in part if r["job"] == j]
            if len(labels) < 10 or len(set(labels)) < 2:
                raise ValueError("Each evaluation pool needs >=10 candidates and both labels")


def metrics(rows, scores):
    """Expected metrics under uniform permutations within each tied score block."""
    groups = defaultdict(list)
    for r, score in zip(rows, scores, strict=True):
        groups[r["job"]].append((rank.score_key(score),r["label"]))
    values = []
    for pairs in groups.values():
        pairs.sort(reverse=True)
        predicted, y = map(np.asarray, zip(*pairs))
        dcg = [ndcg_score([y], [predicted], k=k, ignore_ties=False) for k in (5,10)]
        start = 0
        hits = {5:0.,10:0.}
        rr = 0.
        for _, items in groupby(pairs, key=lambda p:p[0]):
            labels = [p[1] for p in items]
            size, relevant = len(labels), sum(labels)
            for k in hits:
                hits[k] += max(0,min(k-start,size)) * relevant / size
            if relevant and not rr:
                # Probability of reaching each slot without seeing a positive yet.
                remaining = 1.
                for i in range(size-relevant+1):
                    first = remaining * relevant / (size-i)
                    rr += first / (start+i+1)
                    remaining -= first
            start += size
        values.append(dcg + [hits[5]/5,hits[10]/max(1,y.sum()),rr])
    return dict(zip(["ndcg5","ndcg10","precision5","recall10","mrr"],
                    np.mean(sorted(values),axis=0).round(5).tolist()))


def canonical(rows):
    # Keep each job contiguous for LambdaMART. Random export aliases never
    # determine the example order, even for identical documents.
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["job"]].append(row)

    def content(row):
        return {k:v for k,v in row.items() if k not in ("candidate","job")}

    blocks = []
    for group in grouped.values():
        group.sort(key=lambda r: rank.fingerprint(content(r)))
        digest = rank.fingerprint([content(r) for r in group])
        random.Random(241).shuffle(group)
        blocks.append((SPLITS.index(group[0]["split"]),digest,group))
    return [r for _,_,g in sorted(blocks,key=lambda b:b[:2]) for r in g]


def test_panel(rows):
    """Hash evaluation content and job boundaries without random export aliases."""
    jobs = defaultdict(list)
    for r in rows:
        if r["split"] == "test":
            jobs[r["job"]].append(rank.fingerprint(
                {k:v for k,v in r.items() if k not in ("candidate","job")}))
    return rank.fingerprint(sorted(sorted(items) for items in jobs.values()))


def train(rows, output, source, *, audit=None, audit_groups=None):
    proof = None
    if source == "reviewed":
        if not isinstance(rows, Path):
            raise ValueError("Reviewed training requires a signed file")
        rows, proof = provenance.reviewed_file(rows)
    elif source != "synthetic":
        raise ValueError("Unknown dataset source")
    validate(rows)
    rows = canonical(rows)
    ix = {s:np.array([i for i,r in enumerate(rows) if r["split"]==s]) for s in SPLITS}
    tr = ix["train"]
    y = np.array([r["label"] for r in rows])
    raw = np.array([d["values"] for d in rank.features(rows)], dtype=float)
    median = [float(np.nanmedian(c)) if np.isfinite(c).any() else 0. for c in raw[tr].T]
    x = np.where(np.isfinite(raw),raw,median)
    def text_field(row, key):
        return rank.qualification_text(row[key]) if key == "resume" else row[key]
    tf = TfidfVectorizer().fit([text_field(rows[i],k) for i in tr for k in ("resume","description")])
    def tfidf(part):
        a,b = [tf.transform([text_field(r,k) for r in part]) for k in ("resume","description")]
        return np.asarray(a.multiply(b).sum(axis=1)).ravel()
    methods = {
        "ATS": lambda p: np.array([rank.baseline(r) for r in p]),
        "TF-IDF": tfidf,
        "MiniLM": lambda p: np.array(rank.similarities([(text_field(r,"resume"),r["description"]) for r in p]),float)
    }
    report = dict(source=source, test_panel=test_panel(rows), reviews=proof, metric_version="expected-ties-v1", data=rank.fingerprint(rows), schema=rank.SCHEMA,
                  revision=REV if source=="synthetic" else None,
                  counts={s:len(v) for s,v in ix.items()}, versions={}, results={})
    output.mkdir(exist_ok=True,parents=True)
    groups = list(Counter(rows[i]["job"] for i in tr).values())
    for kind in ["logistic","lightgbm","lambdamart"]:
        payload = dict(features=rank.FEATURES, schema=rank.SCHEMA, kind=kind, median=median,
                       source=source, reviews=proof, data=report["data"])
        if kind == "logistic":
            model = LogisticRegression(max_iter=500).fit(x[tr], y[tr])
            payload.update(coef=model.coef_[0].tolist(), intercept=float(model.intercept_[0]))
        else:
            params = dict(n_estimators=40, num_leaves=7, n_jobs=2, deterministic=True, force_col_wise=True, random_state=241, verbosity=-1)
            if kind == "lightgbm":
                model = lgb.LGBMClassifier(**params).fit(x[tr],y[tr])
            else:
                model = lgb.LGBMRanker(objective="lambdarank",**params).fit(x[tr],y[tr],group=groups)
            payload["model"] = model.booster_.model_to_string()
        version = rank.fingerprint(payload)
        path = output/(version+".json")
        path.write_text(json.dumps(payload),encoding="utf8")
        loaded = rank.load_model(path, version, testing=True)
        report["versions"][kind] = version
        methods[kind] = lambda p,m=loaded: rank.predict(
            m,np.array([d["values"] for d in rank.features(p)],float))[0]
    for split in ("validation","test"):
        part = [rows[i] for i in ix[split]]
        results = {}
        for name,fn in methods.items():
            start = time.perf_counter()
            pred = fn(part)
            ms = (time.perf_counter()-start)*1000/len(part)
            again = fn(part[::-1])[::-1]
            if not np.isfinite(pred).all():
                raise ValueError("Missing baseline evidence")
            results[name] = dict(**metrics(part,pred), ms_pair=round(ms,4),
                                 stable=[rank.score_key(v) for v in pred] == [rank.score_key(v) for v in again])
        report["results"][split] = results
    if audit_groups is not None:
        from app.services.ranking_fairness import heldout_audit
        report["heldout_audit"] = heldout_audit(methods, [rows[i] for i in ix["test"]], audit_groups)
    if audit is not None:
        if source != "synthetic":
            raise ValueError("Only synthetic fixtures support the controlled audit")
        report["audit"] = audit(methods, [rows[i] for i in ix["test"]])
    report["trained_at"] = datetime.now(timezone.utc).isoformat()
    (output/(rank.fingerprint(report)+".report.json")).write_text(json.dumps(report,indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--synthetic",type=Path)
    src.add_argument("--reviewed",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--audit-groups", type=Path)
    args = parser.parse_args()
    if args.synthetic:
        rows = list(synthetic(args.synthetic))
    else:
        rows = args.reviewed
    print(json.dumps(train(rows,args.out,"synthetic" if args.synthetic else "reviewed", audit_groups=args.audit_groups)))
