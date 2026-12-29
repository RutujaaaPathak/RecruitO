"""Admin-only local data operations. No web endpoint or scheduling side effects."""
import argparse
from getpass import getpass
import hashlib
import json
import logging
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from app.auth import get_current_user
from app.database import engine
from app.routes.admin import admin_scoped
from app.services import recruitment_mart as mart


def authorize(bind, token):
    with mart.readonly(bind) as db:
        return admin_scoped(get_current_user(token, db)).id


def training_bytes(session, entries, alias_key):
    from export_reviews import collect
    from train_ranking import validate
    allowed = {"application_id","approved","split","skills","resume","description","experience",
               "evidence_hash","revision","origin"}
    for entry in entries:
        if (set(entry)-allowed or entry.get("origin") != "human-reviewed"
                or entry.get("approved") is not True or type(entry.get("application_id")) is not int
                or type(entry.get("revision")) is not int or not isinstance(entry.get("skills"),list)
                or not all(isinstance(x,str) for x in entry["skills"])
                or not isinstance(entry.get("experience",""),str)
                or not all(isinstance(entry.get(k),str) and entry[k].strip()
                           for k in ("resume","description","evidence_hash"))):
            raise ValueError("Expected approved de-identified inputs")
    rows = collect(session, entries, alias_key=alias_key, pinned=True)
    if len(rows) != len(entries) or not rows:
        raise ValueError("Ineligible review")
    validate(rows)
    documents = {}
    for row in rows:
        normalized = " ".join(row["resume"].casefold().split())
        if documents.setdefault(normalized,row["split"]) != row["split"]:
            raise ValueError("Repeated resume across splits")
    return "".join(sorted(mart.encode(r)+"\n" for r in rows)).encode()


def publish(bind, root, manifest_path, private_path):
    """Publish only a complete signed version, never an analytics-table join."""
    from app.services import ranking_provenance as proof
    mart.origin(bind,False)
    raw = manifest_path.read_bytes()
    entries = [json.loads(line) for line in raw.splitlines()]
    key = proof.private(private_path)
    manifest_id = hashlib.sha256(mart.encode(sorted(entries,key=lambda x:x["application_id"])).encode()).hexdigest()
    aliases = key.sign(b"RecruitO/review-alias/v1/"+manifest_id.encode())
    with mart.readonly(bind) as db:
        revision = db.execute(mart.text("SELECT version_num FROM alembic_version")).scalar_one()
        data = training_bytes(db,entries,aliases)
    signature = proof.attest(data,key)
    proof.verify_reviews(signature)
    version = signature["sha256"]
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    dest = root/version
    lineage = dict(revision=revision,manifest=manifest_id,rows=len(entries),sha256=version,
                   format="reviewed-v1",origin="operational")
    with TemporaryDirectory(dir=root) as temp:
        folder = Path(temp)
        (folder/"pairs.jsonl").write_bytes(data)
        (folder/"pairs.jsonl.proof.json").write_text(mart.encode(signature),encoding="utf8")
        (folder/"lineage.json").write_text(mart.encode(lineage),encoding="utf8")
        if dest.exists():
            if not all((dest/f.name).read_bytes()==f.read_bytes() for f in folder.iterdir()):
                raise ValueError("Version conflict")
        else:
            folder.rename(dest)
    return lineage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=["run","verify","publish"])
    parser.add_argument("--synthetic",action="store_true")
    parser.add_argument("--run",type=int)
    parser.add_argument("--manifest",type=Path)
    parser.add_argument("--review-key",type=Path)
    args = parser.parse_args()
    mode = mart.origin(engine,args.synthetic)
    if not sys.stdin.isatty():
        raise PermissionError("Interactive admin authorization required")
    authorize(engine,getpass("RecruitO admin access token (hidden): "))
    root = Path(os.getenv("LOCALAPPDATA",Path.home()))/"RecruitO"/"Data"
    if args.operation == "run":
        result = mart.run(engine,root,synthetic=args.synthetic)
    elif args.operation == "verify" and args.run:
        result = mart.verify(root/mode/"recruitment.sqlite",args.run)
    elif args.operation == "publish" and not args.synthetic and args.manifest and args.review_key:
        result = publish(engine,root/"operational"/"reviewed",args.manifest,args.review_key)
    else:
        parser.error("verify needs --run, publish needs operational --manifest and --review-key")
    print(mart.encode(result))


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    try:
        main()
    except Exception as exc:
        sys.exit("Data operation failed ("+type(exc).__name__+"). Check authorization, inputs and run history.")
