# RecruitO ranking — offline operator approval after independent evaluation.
import argparse
import json
from pathlib import Path

from app.services import ranking, ranking_provenance as provenance


def approve(model, dataset, version, signing_key):
    payload = json.loads(model.read_bytes())
    _, proof = provenance.reviewed_file(dataset)
    if (payload.get("source") != "reviewed" or payload.get("reviews") != proof
            or payload.get("schema") != ranking.SCHEMA or payload.get("features") != ranking.FEATURES
            or ranking.fingerprint(payload) != version):
        raise ValueError("Version or review provenance mismatch")
    key = provenance.private(signing_key)
    if key.public_key().public_bytes_raw() == provenance.public("REVIEWS").public_bytes_raw():
        raise ValueError("Use a separate deployment key")
    with Path(str(model) + ".approval").open("xb") as output:
        output.write(key.sign(provenance.message("deployment",version)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model",type=Path,required=True)
    parser.add_argument("--dataset",type=Path,required=True)
    parser.add_argument("--approve-version",required=True)
    parser.add_argument("--release-key",type=Path,required=True)
    args = parser.parse_args()
    approve(args.model,args.dataset,args.approve_version,args.release_key)
