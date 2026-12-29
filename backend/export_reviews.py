# RecruitO ranking — operator-only join to authorized, de-identified text.
import argparse
import hashlib
import hmac
import json
import secrets
from pathlib import Path

from sqlalchemy.orm import Session
from app import models as m
from app.database import engine
from app.services import ranking_provenance as provenance
from app.routes.relevance_reviews import (
    applicants, application_resume, latest_reviews, visible, digest, source, RUBRIC,
)


def collect(db, manifest, *, alias_key=None, pinned=False):
    """One manifest includes all partitions. Never copy raw DB text to training."""
    allowed = {}
    for record in manifest:
        ident = record["application_id"]
        if ident in allowed or record.get("approved") is not True:
            raise ValueError("Duplicate or unapproved entry")
        if record.get("split") not in ("train", "validation", "test"):
            raise ValueError("Specify one partition per pair")
        allowed[ident] = record
    if not allowed:
        return []
    key = alias_key or secrets.token_bytes(32)

    def alias(kind, value):
        return hmac.new(key, f"{kind}/{value}".encode(), hashlib.sha256).hexdigest()

    job_ids = db.query(m.Application.job_id).filter(m.Application.id.in_(allowed)).distinct()
    rows = []
    groups = {}
    for (job_id,) in job_ids:
        job = db.get(m.Job, job_id)
        if not job.company.approved or not job.company.user.is_active or job.company.user.deleted_at:
            continue
        latest = latest_reviews(db, job_id)
        query = applicants(db, job_id).filter(m.Application.id.in_(allowed))
        for app, user, doc in query.add_columns(application_resume(db)):
            review = latest.get(app.id)
            if (not visible(user) or not review or review["label"] is None
                    or not review["independent"] or review["rubric"] != RUBRIC
                    or review["reviewer_id"] != job.company.user_id
                    or review["evidence_hash"] != digest(job, source(job, doc))):
                continue
            safe = allowed[app.id]
            if pinned:
                from app.routes.relevance_reviews import LABELS
                if LABELS.get(review["reason"]) != review["label"]:
                    raise ValueError("Review reason mismatch")
            if pinned and (safe["revision"] != review["revision"]
                           or safe["evidence_hash"] != review["evidence_hash"]):
                raise ValueError("Reviewed evidence changed")
            for name, value in (("job", job_id), ("candidate", user.id)):
                if groups.setdefault((name,value),safe["split"]) != safe["split"]:
                    raise ValueError("Candidate or job crosses partitions")
            rows.append(dict(job=alias("job",job_id),candidate=alias("candidate",user.id),
                             split=safe["split"],label=review["label"],
                             resume=safe["resume"],skills=safe["skills"],
                             description=safe["description"],experience=safe.get("experience","")))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--review-key", type=Path, required=True)
    args = parser.parse_args()
    key = provenance.private(args.review_key)
    entries = [json.loads(line) for line in args.manifest.read_text(encoding="utf8").splitlines()]
    with Session(engine.execution_options(isolation_level="REPEATABLE READ",
                                          postgresql_readonly=True)) as db:
        records = collect(db, entries)
    if not records:
        raise SystemExit("No eligible reviews")
    data = "".join(json.dumps(item)+"\n" for item in records).encode("utf8")
    proof = provenance.attest(data, key)
    sidecar = Path(str(args.out) + ".proof.json")
    if sidecar.exists():
        raise FileExistsError("Review proof already exists")
    with args.out.open("xb") as output:
        output.write(data)
    with sidecar.open("x", encoding="utf8") as signature:
        json.dump(proof, signature)
    print("Exported",len(records),"of",len(entries),"approved pairs")
