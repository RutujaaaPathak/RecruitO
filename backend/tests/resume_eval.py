"""Offline comparison of four matching methods on synthetic resumes and jobs.

    ./venv/Scripts/python.exe -m tests.resume_eval        (from backend, no database)

Every resume and label was written by hand for this test, by the same author as the rules, so the
figures describe this set and not real applicants. Thresholds were chosen on DEV only. HELD was
written to include hard negatives: skill lists without use, "learning X", "no experience with X",
similar but different tools, and people from other fields who share the vocabulary.
A label names the words that show the requirement. Listing a skill without use is labelled unsupported.
"""
import json
import math
import sys
import time

if __name__=="__main__":
    sys.path[:0] = ["."]

# Job: title, description, listed skills, {requirement: (search text, skill names or None for a duty)}
JOBS = dict(
 dev_api=("Python API Developer","Build and maintain backend services for a booking product. Required: Python, REST APIs, SQL. Docker is a plus.",["Python","REST API","SQL"],
    dict(python=("Python",["python"]),api=("REST APIs",["rest api"]),sql=("SQL",["sql"]),docker=("Docker",["docker"]),duty=("Fix slow database queries",None))),
 dev_bi=("BI Analyst","Turn sales data into dashboards for managers. Required: Power BI, SQL, Excel. Statistics is preferred.",["Power BI","SQL","Excel"],
    dict(powerbi=("Power BI",["power bi"]),sql=("SQL",["sql"]),excel=("Excel",["excel"]),stats=("Statistics",["statistics"]),duty=("Present findings to business managers",None))),
 backend=("Backend Engineer","We need an engineer for our payments platform. Must have Python, REST API design, PostgreSQL and automated testing. Kubernetes is preferred.",["Python","REST API","PostgreSQL","Testing"],
    dict(python=("Python",["python"]),api=("REST APIs",["rest api"]),pg=("PostgreSQL",["postgresql"]),test=("Software testing",["testing"]),k8s=("Kubernetes",["kubernetes"]),duty=("Investigate failures in production services",None))),
 frontend=("Frontend Developer","Create accessible web pages for students. Required: React, TypeScript, CSS. Testing is a plus.",["React","TypeScript","CSS"],
    dict(react=("React",["react"]),ts=("TypeScript",["typescript"]),css=("CSS",["css"]),test=("Software testing",["testing"]),duty=("Make pages usable with a keyboard and screen reader",None))),
 ml=("Machine Learning Engineer","Train and evaluate models that predict demand. Required: Python, machine learning, scikit-learn, pandas. Docker is preferred.",["Python","Machine learning","Scikit-learn","Pandas"],
    dict(python=("Python",["python"]),ml=("Machine learning",["machine learning"]),sk=("Scikit-learn",["scikit-learn"]),pandas=("Pandas",["pandas"]),docker=("Docker",["docker"]),duty=("Compare models on data they have not seen",None))),
 data=("Data Engineer","Move data from many sources into our warehouse every night. Required: SQL, ETL, Airflow, Python. Spark is preferred.",["SQL","ETL","Airflow","Python"],
    dict(sql=("SQL",["sql"]),etl=("ETL",["etl"]),airflow=("Apache Airflow",["airflow"]),python=("Python",["python"]),spark=("Apache Spark",["spark"]),duty=("Check that nightly loads are complete and correct",None))),
 devops=("DevOps Engineer","Keep our releases fast and safe. Required: Docker, Kubernetes, CI/CD, Linux. Terraform is preferred.",["Docker","Kubernetes","CI/CD","Linux"],
    dict(docker=("Docker",["docker"]),k8s=("Kubernetes",["kubernetes"]),cicd=("CI/CD",["ci/cd"]),linux=("Linux",["linux"]),tf=("Terraform",["terraform"]),duty=("Alert the team when a service is unhealthy",None))))

HEAD = "{name}\n{role}\nperson@example.com\n"
# Resume text and, for each job it is judged against, a grade (0 to 3) and the words that show each requirement.
RESUMES = dict(
 dev_a=("Experience\nBackend Developer | Travel Co | Jan 2022 - Dec 2023\n- Built REST endpoints in FastAPI for hotel bookings.\n- Added indexes that made report queries faster.\n- Wrote SQL migrations for the bookings schema.\nSkills\nPython, SQL, Docker",
    dict(dev_api=(3,dict(python="REST endpoints in FastAPI",api="REST endpoints",sql="SQL migrations",duty="Added indexes")),dev_bi=(1,dict(sql="SQL migrations")))),
 dev_b=("Experience\nSales Analyst | Retail Co | Jan 2021 - Dec 2023\n- Created Power BI dashboards of weekly sales.\n- Presented monthly results to store managers.\n- Queried order tables with SQL joins.\n- Cleaned supplier lists in Excel.\nSkills\nPower BI, Excel, SQL",
    dict(dev_api=(1,dict(sql="SQL joins")),dev_bi=(3,dict(powerbi="Power BI dashboards",sql="SQL joins",excel="Excel",duty="Presented monthly results")))),
 dev_c=("Summary\nEager to learn backend development. Currently learning Docker and Python.\nExperience\nCashier | Shop | Jan 2022 - Dec 2023\n- Handled customer payments at the till.\nSkills\nPython, REST API, SQL, Docker, Power BI, Excel, Statistics",
    dict(dev_api=(0,{}),dev_bi=(0,{}))),
 dev_d=("Projects\nExam results study\n- Ran hypothesis tests on exam scores in R.\n- Plotted score distributions and explained them to teachers.\nSkills\nR, Statistics, Tableau",
    dict(dev_api=(0,{}),dev_bi=(1,dict(stats="hypothesis tests",duty="explained them to teachers")))),
 api_strong=("Experience\nSoftware Engineer | Pay Co | Jan 2020 - Dec 2023\n- Designed REST APIs in Django for card payments.\n- Tuned PostgreSQL indexes for the ledger.\n- Wrote pytest suites that run on every commit.\n- Traced outages of the live payment service to their cause.\nSkills\nPython, Django, PostgreSQL",
    dict(backend=(3,dict(python="REST APIs in Django",api="REST APIs",pg="PostgreSQL indexes",test="pytest suites",duty="Traced outages")),frontend=(0,dict(test="pytest suites")),ml=(1,dict(python="REST APIs in Django")),data=(1,dict(sql="PostgreSQL indexes",python="REST APIs in Django")),devops=(1,dict(cicd=None)))),
 api_words=("Experience\nDeveloper | Clinic Co | Jan 2021 - Dec 2023\n- Wrote Flask services that return patient records as JSON.\n- Stored visits in Postgres and added integration tests.\n- Moved the services to a k8s cluster.\nSkills\nFlask, Postgres",
    dict(backend=(3,dict(python="Flask services",pg="Postgres",test="integration tests",k8s="k8s cluster",api="return patient records as JSON")),frontend=(0,dict(test="integration tests")),ml=(0,dict(python="Flask services")),data=(1,dict(sql="Postgres",python="Flask services")),devops=(1,dict(k8s="k8s cluster",docker="k8s cluster")))),
 stuffed=("Summary\nHard working graduate who wants a technology job.\nExperience\nHotel Receptionist | Inn | Jan 2021 - Dec 2023\n- Checked guests in and answered the phone.\nSkills\nPython, REST API, PostgreSQL, Testing, Kubernetes, React, TypeScript, CSS, Machine learning, Scikit-learn, Pandas, SQL, ETL, Airflow, Spark, Docker, CI/CD, Linux, Terraform",
    dict(backend=(0,{}),frontend=(0,{}),ml=(0,{}),data=(0,{}),devops=(0,{}))),
 learner=("Summary\nSupport agent interested in Kubernetes and machine learning.\nExperience\nSupport Agent | Telecom | Jan 2021 - Dec 2023\n- Answered questions about broadband faults.\n- Currently learning Python and Docker in evening classes.\n- No experience with React or TypeScript.\nSkills\nCustomer service",
    dict(backend=(0,{}),frontend=(0,{}),ml=(0,{}),data=(0,{}),devops=(0,{}))),
 recruiter=("Experience\nTechnical Recruiter | Staffing Co | Jan 2020 - Dec 2023\n- Screened engineers for backend and data teams.\n- Wrote job adverts for software testing roles.\n- Reported hiring numbers in Excel.\nSkills\nSourcing, Excel, Communication",
    dict(backend=(0,{}),frontend=(0,{}),ml=(0,{}),data=(0,{}),devops=(0,{}))),
 ui=("Experience\nWeb Developer | School Co | Jan 2021 - Dec 2023\n- Built React pages in TypeScript for course sign-up.\n- Added focus order and labels so that blind students can use every form.\n- Styled layouts with Tailwind.\n- Covered components with Jest.\nSkills\nReact, TypeScript",
    dict(backend=(1,dict(test="Jest")),frontend=(3,dict(react="React pages",ts="TypeScript",css="Tailwind",test="Jest",duty="focus order and labels")),ml=(0,{}),data=(0,{}),devops=(0,{}))),
 angular=("Experience\nWeb Developer | Bank | Jan 2021 - Dec 2023\n- Built account screens in Angular.\n- Wrote Sass themes for two brands.\nSkills\nAngular, Sass",
    dict(backend=(0,{}),frontend=(2,dict(ts="Angular",css="Sass themes")),ml=(0,{}),data=(0,{}),devops=(0,{}))),
 modeler=("Projects\nShop demand forecast\n- Trained gradient boosting models in scikit-learn on two years of sales.\n- Held back the last three months to compare models fairly.\n- Prepared features with Pandas.\nTicket sorter\n- Packed the classifier as a Docker image.\nSkills\nPython, Pandas",
    dict(backend=(1,dict(python="Pandas")),frontend=(0,{}),ml=(3,dict(python="Pandas",ml="scikit-learn",sk="scikit-learn",pandas="Pandas",docker="Docker image",duty="Held back the last three months")),data=(1,dict(python="Pandas")),devops=(1,dict(docker="Docker image")))),
 torch=("Projects\nLeaf disease finder\n- Trained a neural network in PyTorch to label leaf photos.\n- Measured accuracy on photos from another farm.\nSkills\nPyTorch, NumPy",
    dict(backend=(0,dict(python="PyTorch")),frontend=(0,{}),ml=(2,dict(python="PyTorch",ml="neural network",duty="Measured accuracy")),data=(0,dict(python="PyTorch")),devops=(0,{}))),
 pipeline=("Experience\nData Engineer | Media Co | Jan 2020 - Dec 2023\n- Scheduled daily Airflow jobs that load ad data.\n- Built ETL steps in PySpark with row count checks after each load.\n- Modelled reporting tables in Snowflake with SQL.\nSkills\nSQL, Airflow, Spark, Python",
    dict(backend=(1,{}),frontend=(0,{}),ml=(0,{}),data=(3,dict(sql="with SQL",etl="ETL steps",airflow="Airflow jobs",spark="PySpark",python=None,duty="row count checks")),devops=(0,{}))),
 cron=("Experience\nReporting Analyst | Logistics Co | Jan 2020 - Dec 2023\n- Wrote Python scripts that copy orders from three systems into one MySQL database each night.\n- Compared daily totals with the source systems and fixed gaps.\nSkills\nPython, MySQL",
    dict(backend=(1,dict(python="Python scripts")),frontend=(0,{}),ml=(0,dict(python="Python scripts")),data=(2,dict(sql="MySQL",etl="copy orders from three systems",python="Python scripts",duty="Compared daily totals")),devops=(0,{}))),
 ops=("Experience\nPlatform Engineer | Games Co | Jan 2020 - Dec 2023\n- Ran services on Kubernetes across two regions.\n- Set up GitHub Actions to build and release containers.\n- Wrote Terraform modules for the network.\n- Paged the on-call engineer from Prometheus rules when error rates rose.\n- Patched Ubuntu servers every month.\nSkills\nKubernetes, Terraform, Linux",
    dict(backend=(1,dict(k8s="Kubernetes",duty=None)),frontend=(0,{}),ml=(0,dict(docker="containers")),data=(0,{}),devops=(3,dict(docker="containers",k8s="Kubernetes",cicd="GitHub Actions",linux="Ubuntu",tf="Terraform",duty="Paged the on-call")))),
 dock=("Projects\nHome server\n- Ran a photo library in Docker Compose on an old laptop.\n- Automated backups with shell scripts.\nSkills\nDocker, Linux",
    dict(backend=(0,{}),frontend=(0,{}),ml=(0,dict(docker="Docker Compose")),data=(0,{}),devops=(1,dict(docker="Docker Compose",linux="shell scripts")))))
# Development pairs for the meaning thresholds: (duty, described work, shows it).
DUTIES = [("Support customers by email","Replied to buyer questions in the help inbox.",True),("Support customers by email","Designed email templates for the marketing team.",False),
    ("Train new team members","Taught three new starters how to use the ticket system.",True),("Train new team members","Trained a neural network on ticket text.",False),
    ("Write technical documentation","Wrote setup guides that other developers follow.",True),("Write technical documentation","Read the vendor documentation before each upgrade.",False),
    ("Reduce the cost of cloud services","Moved idle servers to smaller sizes and cut the monthly bill.",True),("Reduce the cost of cloud services","Opened a cloud account for the course project.",False),
    ("Plan and run user interviews","Spoke with twelve shoppers about how they search and noted the problems.",True),("Plan and run user interviews","Prepared for job interviews with friends.",False),
    ("Review code from other developers","Checked pull requests from the team and suggested fixes.",True),("Review code from other developers","Wrote reviews of programming books.",False),
    ("Protect user data","Encrypted stored addresses and limited who could read them.",True),("Protect user data","Collected user data for a class survey.",False),
    ("Monitor data quality","Added checks that stop a load when required fields are empty.",True),("Monitor data quality","Loaded a public dataset into a notebook.",False)]
NAMES = dict(ats="Rule-based ATS",tfidf="TF-IDF cosine",semantic="Whole-text or sentence embedding",hybrid="Requirement-level hybrid")


def pairs(split):
    return [(j,r) for r,(_,g) in RESUMES.items() for j in g if j.startswith("dev_")==(split=="dev")]


def gains(order, k):
    return sum((2**g-1)/math.log2(n+2) for n,g in enumerate(order[:k]))


def run():
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    from app.services import resume_match as match, resume_structure as structure, resume_terms as terms
    from app.services.resume_parser import _contains, _normalize, compute_match_score
    from app.services.semantic_matcher import compute_semantic_score
    match.vectors(["warm up"])
    text = {r:HEAD.format(name="Test Person",role="Applicant")+t for r,(t,_) in RESUMES.items()}
    content = {r:structure.parse(t) for r,t in text.items()}
    units = {r:structure.units(c) for r,c in content.items()}
    fit = TfidfVectorizer(sublinear_tf=True,stop_words="english",ngram_range=(1,2)).fit([text[r] for r in RESUMES if r.startswith("dev_")]+[JOBS[j][1] for j in JOBS if j.startswith("dev_")])
    vector = {r:match.vectors([u["text"] for u in v]) for r,v in units.items()}
    rows, ranks, clock, retrieval = [], [], {n:0. for n in NAMES}, {n:[0,0,0] for n in ("bm25","semantic","hybrid","reranked")}
    def timed(name, f):
        t = time.perf_counter()
        out = f()
        clock[name] += time.perf_counter()-t
        return out
    for split in ("dev","held"):
        for j,r in pairs(split):
            title,description,skills,wanted = JOBS[j]
            grade,gold = RESUMES[r][1][j]
            asked = [dict(text=t,kind="skill" if names else "duty",importance="preferred" if f"{t} is a plus" in description or f"{t.split()[-1]} is preferred" in description or not names else "mandatory",skills=names or [],years=None,quote=None,origin="rules") for t,names in wanted.values()]
            report = timed("hybrid",lambda:match.match(content[r],text[r],dict(description=description,skills=skills),asked))
            norm = _normalize(text[r])
            tf = timed("tfidf",lambda:(fit.transform([a["text"] for a in asked])@fit.transform([u["text"] for u in units[r]]).T).toarray().max(1))
            em = timed("semantic",lambda:(np.array(match.vectors([a["text"] for a in asked]))@np.array(vector[r]).T))
            ats = timed("ats",lambda:compute_match_score(text[r],skills,description))
            for n,(key,(t,names)) in enumerate(wanted.items()):
                if key in gold and gold[key] is None:
                    continue            # Genuinely debatable, so it is left out for every method.
                rows.append(dict(split=split,job=j,resume=r,key=key,gold=key in gold,ats=float(any(_contains(norm,x) for x in names)) if names else 0.,tfidf=float(tf[n]),semantic=float(em[n].max()),
                                 hybrid=float(report["requirements"][n]["state"] in ("demonstrated","related")),state=report["requirements"][n]["state"]))
                if split=="held" and gold.get(key):
                    query = match.spoken(asked[n])
                    fused = [u["text"] for u,_,_ in match.rank(query,units[r],match.vectors([query])[0],vector[r])]
                    words = match.bm25(match.tokens(query),[match.tokens(u["text"]) for u in units[r]])
                    orders = dict(bm25=[units[r][i]["text"] for i in sorted(range(len(words)),key=lambda i:-words[i]) if words[i]>0][:3],semantic=[units[r][i]["text"] for i in np.argsort(-em[n])[:3]],hybrid=fused)
                    kind = dict(asked[n],kind="skill" if names else "duty")
                    orders["reranked"] = [x[0]["text"] for x in match.rerank(kind,match.rank(query,units[r],match.vectors([query])[0],vector[r],4))][:3]
                    for name,got in orders.items():
                        retrieval[name][0] += gold[key] in (got[0] if got else "")
                        retrieval[name][1] += any(gold[key] in g for g in got)
                        retrieval[name][2] += 1
            ranks.append(dict(split=split,job=j,grade=grade,ats=ats,tfidf=float((fit.transform([text[r]])@fit.transform([description]).T).toarray()[0,0]),semantic=compute_semantic_score(text[r],description).score,hybrid=match.strength(report["requirements"])))
    def score(name, cut, some):
        tp = sum(x["gold"] and x[name]>=cut for x in some)
        fp = sum(not x["gold"] and x[name]>=cut for x in some)
        fn = sum(x["gold"] and x[name]<cut for x in some)
        p,q = tp/(tp+fp) if tp+fp else 0.,tp/(tp+fn) if tp+fn else 0.
        return dict(precision=round(p,3),recall=round(q,3),f1=round(2*p*q/(p+q),3) if p+q else 0.,tp=tp,fp=fp,fn=fn)
    dev,held = [x for x in rows if x["split"]=="dev"],[x for x in rows if x["split"]=="held"]
    out = dict(pairs=dict(dev=len(pairs("dev")),held=len(pairs("held"))),requirements=dict(dev=len(dev),held=len(held),supported=sum(x["gold"] for x in held)),methods={})
    for name in NAMES:
        cut = .5 if name in ("ats","hybrid") else max((c/100 for c in range(5,95)),key=lambda c:score(name,c,dev)["f1"])
        nd = {}
        for k in (3,5):
            each = []
            for j in {x["job"] for x in ranks if x["split"]=="held"}:
                some = [x for x in ranks if x["job"]==j]
                # Ties count as the average over their possible orders, so input order cannot help.
                order, best = [], sorted((x["grade"] for x in some),reverse=True)
                for v in sorted({x[name] for x in some},reverse=True):
                    tied = [2**x["grade"]-1 for x in some if x[name]==v]
                    order += [sum(tied)/len(tied)]*len(tied)
                each.append(sum(g/math.log2(n+2) for n,g in enumerate(order[:k]))/gains(best,k))
            nd[k] = round(sum(each)/len(each),3)
        out["methods"][name] = dict(score(name,cut,held),cut=cut,ndcg3=nd[3],ndcg5=nd[5],ms=round(clock[name]*1000/len(ranks),1))
    out["retrieval"] = {n:dict(top1=round(a/c,3),top3=round(b/c,3),n=c) for n,(a,b,c) in retrieval.items()}
    out["errors"] = [f"{x['resume']}/{x['job']}/{x['key']}: labelled {'supported' if x['gold'] else 'unsupported'}, got {x['state']}" for x in rows if x["gold"]!=(x["hybrid"]>0)]
    return out


def meaning():
    """Development figures behind the thresholds in resume_match."""
    from app.services import resume_match as match
    near = [1-match.resume_retriever._cosine_distance(*match.vectors([d,w])) for d,w,_ in DUTIES]
    sure = [match.entailed(d,[w],False)[0] for d,w,_ in DUTIES]
    return [dict(duty=d,work=w,shows=y,cosine=round(a,2),entailment=round(b,2)) for (d,w,y),a,b in zip(DUTIES,near,sure)]


if __name__=="__main__":
    if "duties" in sys.argv:
        print(json.dumps(meaning(),indent=0))
        raise SystemExit
    print(json.dumps(run(),indent=1))
