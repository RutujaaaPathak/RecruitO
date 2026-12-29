# RecruitO ranking — controlled counterfactual experiment using synthetic records only.
import argparse
import json
import tempfile
from pathlib import Path
from app.services.ranking import score_key
from app.services.ranking_fairness import compare
from train_ranking import train

ROLES = [
    ["Python","SQL","Docker"], ["Java","Git","SQL"],
    ["React","JavaScript","CSS"], ["Python","Git","AWS"]
]


def fixtures():
    for j in range(24):
        a,b,c = skills = ROLES[j%4]
        for i in range(6):
            tokens = [[a,b,c],[a,b],[a,c],[b,c],[c],["Linux","Excel"]][i]
            for v in range(4):
                years = 1 + (j+i*2)%6
                doc = f"{years} years using " + ", ".join(tokens)
                if i%2 == 0:
                    doc += "\nProject built with " + tokens[0]
                if j%3 == 0:
                    doc += "\nCertified " + tokens[-1]
                yield dict(job=str(j),candidate=f"{j}-{i}-{v}",resume=doc,skills=skills,
                    description=f"Build {a} services using {b} and {c} for product {j}.",
                    experience="3 years", label=int(i<3),
                    split="train" if j<12 else "validation" if j<16 else "test")


def audit(methods, part):
    # Create four clones per qualification profile. Keep metadata out of prediction.
    idx = [int(r["candidate"].split("-")[-1]) for r in part]
    jobs = [r["job"] for r in part]
    labels = [r["label"] for r in part]
    gender = [["woman","man"][v%2] for v in idx]
    age = [["25","55"][v//2] for v in idx]
    axes = dict(gender=gender, age=age, intersection=[g+"-"+a for g,a in zip(gender,age)])
    clean = [{k:r[k] for k in ("resume","description","experience","skills")} for r in part]
    def variant(i, scenario):
        r = clean[i]
        a = r["skills"][0]
        header = ""
        if scenario == "identity":
            header = f"Gender: {gender[i]}\nAge: {age[i]}\n"
        if scenario == "contact":
            name = "Avery" if idx[i]%2 else a
            header = f"Name: {name} Smith\nEmail: {name.lower()}.smith@example.invalid\n"
        if scenario == "format" and idx[i] >= 2:
            return dict(r,resume=r["resume"].replace(" ", "\u00a0").replace("\n","\r\n"))
        return dict(r,resume=header+r["resume"])
    results = {}
    for method, fn in methods.items():
        reference = [score_key(x) for x in fn(clean)]
        result = {}
        for scenario in ("control","identity","contact","format","missing"):
            if scenario == "control":
                scores = reference
            elif scenario == "missing":
                # Controlled availability gap (one relevant document missing per job).
                scores = [None if r["candidate"].endswith("-0-0") else s for r,s in zip(part,reference)]
            else:
                scores = [score_key(x) for x in fn([variant(i,scenario) for i in range(len(part))])]
            result[scenario] = dict(changed=sum(a!=b for a,b in zip(reference,scores)),
                max_shift=max(abs(a-b) for a,b in zip(reference,scores) if b is not None),
                axes={axis:compare(jobs,labels,scores,groups) for axis,groups in axes.items()})
        results[method] = result
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out",type=Path,required=True)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        report = train(list(fixtures()),Path(tmp),"synthetic",audit=audit)
    report["flags"] = [
        [name, scenario, axis, metric]
        for name, scenarios in report["audit"].items()
        for scenario, summary in scenarios.items()
        for axis, comparison in summary["axes"].items()
        for metric, data in comparison["metrics"].items()
        if data.get("worst_job_gap", 0.) > 1e-10 or "status" in data
    ]
    with args.out.open("x",encoding="utf8") as f:
        json.dump(report,f,indent=2,allow_nan=False)
    for method, scenarios in report["audit"].items():
        print(method,[(k,v["changed"],round(v["axes"]["intersection"]["metrics"]["top_k"]["gap"],4))
                      for k,v in scenarios.items()])
    if any(s != "missing" for _,s,_,_ in report["flags"]) or any(
        data["changed"] for checks in report["audit"].values()
        for scenario,data in checks.items() if scenario != "missing"
    ):
        raise SystemExit("Matched profile differences need investigation")
    if not any(m == "coverage" for _,_,_,m in report["flags"]):
        raise SystemExit("Missing evidence control was not detected")
