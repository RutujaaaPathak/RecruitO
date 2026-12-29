"""Offline comparison of four ways to order jobs, on synthetic candidates and listings.

    ./venv/Scripts/python.exe -m tests.discovery_eval           (from backend, no database)
    ./venv/Scripts/python.exe -m tests.discovery_eval --tune    (weights on DEV only)
    ./venv/Scripts/python.exe -m tests.discovery_eval --fresh   (second independent split, see discovery_fresh.py)

Everything here was written by hand for this test by the author of the engine. It is not user behaviour,
and the figures do not predict clicks, applications or hiring.

Relevance comes from hidden attributes that no method can read: the candidate's true field, neighbouring
fields and true skills, and the listing's field and core skills. Two definitions are reported:
    topic  field and skills only. Every method sees the text this depends on.
    full   topic, lowered for years, employment type, place and pay that do not fit. The baselines do not
           read these, so part of the hybrid's lead under `full` is by design.
DEV and HELD use different fields, candidates and listings. Weights were chosen on DEV only.
"""
from datetime import date
import json
import math
import random
import sys
import time

if __name__=="__main__":
    sys.path[:0] = ["."]

TODAY = date(2026,12,25)
# field: title | skills | description | years | place | pay | type
JOBS = dict(DEV="""
backend: Backend Developer | Python, REST API, PostgreSQL | Build booking services and keep queries fast. | 1-3 years | Pune (Hybrid) | 7-10 LPA | Full-time
backend: Java Services Engineer | Java, Spring Boot, MySQL | Maintain payment services used by banks. | 3-5 years | Bengaluru | 12-16 LPA | Full-time
backend: API Engineering Intern | Python, FastAPI, SQL | Help write endpoints and tests for our order system. | | Remote | ₹20,000 per month | Internship
backend: Senior Platform Engineer | Python, PostgreSQL, Docker, Kubernetes | Lead the design of our core services. | 8+ years | Remote | 30-40 LPA | Full-time
backend: Server Side Developer | Node.js, MongoDB, REST API | Create services for a delivery app. | 0-2 years | Mumbai | 5 LPA | Full-time
backend: Junior Software Engineer | Python, Git | Fix defects in web services and learn from senior engineers. | 0-1 years | Remote | |
frontend: Frontend Developer | React, TypeScript, CSS | Create accessible pages for students. | 1-3 years | Remote | 6-9 LPA | Full-time
frontend: UI Engineer | JavaScript, HTML, CSS | Turn designs into responsive pages. | 0-2 years | Mumbai | 5-7 LPA | Full-time
frontend: Web Development Intern | HTML, CSS, JavaScript, React | Work on our public website. | | Pune | ₹10,000 per month | Internship
frontend: Angular Developer | Angular, TypeScript | Maintain an internal dashboard. | 2-4 years | Hyderabad | 8-12 LPA | Contract
frontend: Lead Frontend Engineer | React, TypeScript, Testing | Own the component library and guide a team. | 7+ years | Bengaluru | 25 LPA | Full-time
frontend: React Developer | React, Redux, REST API | Build screens for a finance product. | 1-2 years | Thane (Hybrid) | | Full-time
analyst: Data Analyst | SQL, Excel, Power BI | Prepare dashboards for sales managers. | 0-2 years | Mumbai | 5-7 LPA | Full-time
analyst: Business Intelligence Analyst | SQL, Tableau, Statistics | Explain customer trends with clear charts. | 2-4 years | Remote | 9-12 LPA | Full-time
analyst: Data Analysis Intern | Python, SQL, Excel | Clean survey data and write weekly summaries. | | Remote | ₹15,000 per month | Internship
analyst: Reporting Executive | Excel | Compile monthly reports for the branch office. | 1-2 years | Nagpur | 3 LPA | Full-time
analyst: Product Analyst | SQL, Python, A/B testing | Measure how features change user behaviour. | 2-3 years | Bengaluru | 14 LPA | Full-time
analyst: Senior Insights Manager | SQL, Statistics, Leadership | Lead a team of analysts. | 9+ years | Mumbai | 28 LPA | Full-time
testing: QA Engineer | Selenium, Java, Testing | Automate browser tests for our store. | 1-3 years | Pune | 6-8 LPA | Full-time
testing: Software Test Intern | Testing, SQL | Write test cases and report defects. | | Pune | ₹12,000 per month | Internship
testing: Automation Tester | Python, Pytest, REST API | Test services and their interfaces. | 1-2 years | Remote | 7 LPA | Full-time
testing: Manual Tester | Testing, Jira | Check releases by hand before launch. | 0-1 years | Indore | 3-4 LPA | Contract
testing: Performance Test Lead | JMeter, Testing | Plan load tests for large systems. | 8+ years | Chennai | 22 LPA | Full-time
mobile: Android Developer | Kotlin, Android | Build a travel app. | 1-3 years | Pune | 8 LPA | Full-time
mobile: Flutter Developer | Flutter, Dart, REST API | Create one app for two platforms. | 0-2 years | Remote | 5-8 LPA | Full-time
mobile: iOS Engineer | Swift, iOS | Improve our health app. | 3-5 years | Bengaluru | 18 LPA | Full-time
mobile: Mobile App Intern | Flutter, Dart | Help with screens and small fixes. | | Remote | ₹8,000 per month | Internship
sales: Field Sales Executive | Communication | Visit shops and explain our products. | 1-2 years | Mumbai | 4 LPA | Full-time
sales: Inside Sales Intern | Communication, Excel | Call leads and keep the list up to date. | | Remote | ₹10,000 per month | Internship
""",HELD="""
devops: DevOps Engineer | Docker, Kubernetes, CI/CD, Linux | Keep our releases fast and safe. | 1-3 years | Mumbai (Hybrid) | 9-13 LPA | Full-time
devops: Cloud Operations Intern | Linux, AWS | Watch servers and automate small tasks. | | Remote | ₹18,000 per month | Internship
devops: Site Reliability Engineer | Kubernetes, Terraform, Prometheus | Reduce outages of a large service. | 5-8 years | Bengaluru | 28 LPA | Full-time
devops: Build and Release Engineer | Jenkins, Git, Linux | Maintain the pipelines that ship our software. | 1-2 years | Remote | 8-10 LPA | Full-time
devops: Cloud Engineer | AWS, Terraform, Docker | Move workloads to the cloud. | 2-4 years | Pune | 12-15 LPA | Contract
devops: Systems Administrator | Linux, Networking | Look after office servers. | 0-2 years | Nashik | 3-4 LPA | Full-time
pipelines: Data Engineer | SQL, Python, Airflow, ETL | Move data from many sources into our warehouse every night. | 1-3 years | Remote | 10-14 LPA | Full-time
pipelines: Big Data Developer | Spark, Scala, Hadoop | Process clickstream data at scale. | 3-6 years | Hyderabad | 18-24 LPA | Full-time
pipelines: Data Engineering Intern | Python, SQL | Help load and check daily files. | | Pune (Hybrid) | ₹22,000 per month | Internship
pipelines: Warehouse Developer | SQL, Snowflake, ETL | Model tables for finance reporting. | 2-4 years | Mumbai | 12 LPA | Full-time
pipelines: Analytics Engineer | SQL, Python | Write tested transformations that analysts rely on. | 1-3 years | Remote | | Full-time
pipelines: Principal Data Architect | SQL, Spark, AWS | Set the data strategy. | 12+ years | Bengaluru | 50 LPA | Full-time
learning: Machine Learning Engineer | Python, Machine learning, Scikit-learn, Docker | Train and serve models that predict demand. | 1-3 years | Bengaluru | 14-18 LPA | Full-time
learning: Machine Learning Intern | Python, Pandas, Machine learning | Compare models on data they have not seen. | | Remote | ₹25,000 per month | Internship
learning: Computer Vision Engineer | Python, PyTorch, Deep learning | Detect defects in factory images. | 2-4 years | Pune | 15 LPA | Full-time
learning: NLP Research Assistant | Python, NLP, Deep learning | Study how language models summarise text. | 0-2 years | Remote | ₹35,000 per month | Contract
learning: Data Scientist | Python, Statistics, SQL, Machine learning | Answer business questions with models. | 2-5 years | Mumbai (Hybrid) | 16-20 LPA | Full-time
learning: Head of AI | Machine learning, Leadership | Build and lead the AI group. | 12+ years | Mumbai | 70 LPA | Full-time
security: Security Analyst | Networking, Linux, Cybersecurity | Investigate alerts and write incident notes. | 0-2 years | Pune | 6-9 LPA | Full-time
security: Cybersecurity Intern | Networking, Cybersecurity | Help review access logs. | | Remote | ₹15,000 per month | Internship
security: Penetration Tester | Cybersecurity, Python, Linux | Find weaknesses in web applications before attackers do. | 2-4 years | Remote | 12-16 LPA | Full-time
security: Security Operations Lead | Cybersecurity, Leadership | Run a round-the-clock operations centre. | 8+ years | Hyderabad | 26 LPA | Full-time
security: Network Engineer | Networking, Linux | Configure routers and firewalls. | 1-3 years | Chennai | 5-7 LPA | Full-time
design: Product Designer | Figma, User research | Design flows for a learning app and test them with students. | 1-3 years | Remote | 8-12 LPA | Full-time
design: UI/UX Design Intern | Figma | Draw screens and small icons. | | Mumbai | ₹12,000 per month | Internship
design: UX Researcher | User research, Statistics | Interview customers and share what you learn. | 2-4 years | Bengaluru | 14 LPA | Full-time
design: Graphic Designer | Photoshop, Illustrator | Create posters and social media images. | 0-2 years | Pune | 3-5 LPA | Full-time
design: Design Director | Figma, Leadership | Own the look of all products. | 10+ years | Mumbai | 40 LPA | Full-time
content: Content Writer | Writing, SEO | Write articles about personal finance. | 0-2 years | Remote | 4-6 LPA | Full-time
content: Technical Writer | Writing, Git, REST API | Document our developer platform. | 1-3 years | Remote | 9 LPA | Full-time
content: Social Media Intern | Writing, Canva | Plan posts and answer comments. | | Pune | ₹8,000 per month | Internship
content: SEO Specialist | SEO, Google Analytics | Improve how people find our site. | 1-3 years | Mumbai | 6 LPA | Full-time
content: Copywriter | Writing | Write short lines for adverts. | | | Competitive |
accounts: Junior Accountant | Tally, Excel, Accounting | Record invoices and prepare tax returns. | 0-2 years | Kalyan | 3-4 LPA | Full-time
accounts: Accounts Intern | Excel, Accounting | Match bank entries each week. | | Thane | ₹9,000 per month | Internship
accounts: Financial Analyst | Excel, Financial modelling | Forecast cash flow for the board. | 2-4 years | Mumbai | 10 LPA | Full-time
""")
# name: field, neighbouring fields, true skills, preferences, target role, profile skills, resume
CANDIDATES = dict(DEV=[
 dict(field="backend",near=["testing"],true="python rest_api sql postgresql fastapi git",years=2,prefs=dict(locations=["Pune"],salary=50000),role="Backend Developer",skills=["Python","SQL"],
  resume="EXPERIENCE\nSoftware Developer | Travel Co | Jan 2024 - Dec 2025\n- Built REST endpoints in FastAPI for hotel bookings.\n- Added indexes in PostgreSQL that made report queries faster.\nSKILLS\nPython, SQL, Git"),
 dict(field="frontend",near=[],true="react javascript html css typescript",years=0,prefs=dict(employment=["internship"],modes=["remote","onsite"],locations=["Pune"]),role="Frontend Developer",skills=["React"],
  resume="PROJECTS\nCampus Events\n- Created a React and TypeScript site where students register for events.\nPortfolio\n- Wrote responsive pages in HTML and CSS.\nEDUCATION\nB.Tech Computer Engineering | 2023 - 2027"),
 dict(field="analyst",near=[],true="sql excel python statistics tableau",years=1,prefs=dict(modes=["remote"],salary=40000),role="Data Analyst",skills=["Excel","SQL"],
  resume="EXPERIENCE\nOperations Associate | Retail Ltd | Jan 2025 - Dec 2025\n- Joined sales tables with SQL and charted weekly trends in Tableau.\n- Tested whether a price change mattered using a t-test.\nSKILLS\nExcel, SQL, Python"),
 dict(field="testing",near=["backend"],true="testing selenium java python pytest rest_api",years=2,prefs=dict(),role=None,skills=["Selenium","Java"],
  resume="EXPERIENCE\nTest Engineer | Shop Online | Jan 2024 - Dec 2025\n- Automated checkout tests with Selenium and Java.\n- Wrote pytest suites for REST services.\nSKILLS\nJira, Git"),
 dict(field="mobile",near=["frontend"],true="flutter dart",years=0,prefs=dict(modes=["remote"]),role="Mobile Developer",skills=["Flutter","Dart"],resume=""),
 dict(field="analyst",near=[],true="excel",years=0,prefs=dict(employment=["internship"],modes=["remote"]),role="Data Analyst",skills=[],resume=""),
],HELD=[
 dict(field="devops",near=["security"],true="docker linux ci/cd kubernetes git jenkins",years=2,prefs=dict(locations=["Mumbai"],modes=["hybrid","remote"]),role="DevOps Engineer",skills=["Docker"],
  resume="EXPERIENCE\nSystems Engineer | Hosting Co | Jan 2024 - Dec 2025\n- Packaged eight services as Docker images and ran them on Kubernetes.\n- Set up Jenkins pipelines that test and release every change.\nSKILLS\nLinux, Bash, Git"),
 dict(field="pipelines",near=["learning"],true="sql python etl airflow",years=2,prefs=dict(modes=["remote"],salary=70000),role="Data Engineer",skills=["SQL","Python"],
  resume="EXPERIENCE\nData Developer | Insurance Co | Jan 2024 - Dec 2025\n- Scheduled nightly loads with Airflow from six sources into one warehouse.\n- Wrote Python checks that stop a load when totals do not agree.\nSKILLS\nSQL, Git"),
 dict(field="learning",near=["pipelines"],true="python machine_learning pandas scikit-learn statistics",years=0,prefs=dict(employment=["internship"],modes=["remote"]),role="Machine Learning Engineer",skills=["Python","Machine learning"],
  resume="PROJECTS\nHouse Prices\n- Trained and compared scikit-learn models on held-out sales with pandas.\nCrop Disease\n- Classified leaf photos with a small PyTorch network.\nEDUCATION\nB.E Artificial Intelligence | 2023 - 2027"),
 dict(field="security",near=["devops"],true="networking linux cybersecurity",years=0,prefs=dict(locations=["Pune"]),role="Security Analyst",skills=["Networking","Linux"],
  resume="PROJECTS\nHome Lab\n- Configured a firewall and studied blocked traffic on a Linux server.\nCERTIFICATIONS\nCompTIA Security+\nEDUCATION\nB.Sc Information Technology | 2022 - 2025"),
 dict(field="design",near=["content"],true="figma user_research photoshop",years=1,prefs=dict(modes=["remote"]),role="Product Designer",skills=["Figma"],
  resume="EXPERIENCE\nDesign Associate | Study App | Jan 2025 - Dec 2025\n- Designed lesson screens in Figma and tested them with twelve students.\nSKILLS\nPhotoshop"),
 dict(field="content",near=["design"],true="writing seo canva",years=1,prefs=dict(modes=["remote"],employment=["full_time"]),role="Content Writer",skills=["SEO"],
  resume="EXPERIENCE\nJunior Writer | Money Blog | Jan 2025 - Dec 2025\n- Wrote forty articles about saving and tax.\n- Raised search visits by choosing better headings and links."),
 dict(field="accounts",near=[],true="accounting excel tally",years=1,prefs=dict(locations=["Mumbai"]),role=None,skills=["Tally","Excel"],
  resume="EXPERIENCE\nAccounts Assistant | Trading Firm | Jan 2025 - Dec 2025\n- Recorded invoices in Tally and matched bank statements in Excel.\nEDUCATION\nB.Com | 2021 - 2024"),
 dict(field="pipelines",near=["learning"],true="sql python spark",years=3,prefs=dict(),role=None,skills=["Spark","SQL","Python"],
  resume="EXPERIENCE\nSoftware Engineer | Ad Network | Jan 2023 - Dec 2025\n- Processed two billion click records a day with Spark.\n- Reduced the cost of nightly SQL jobs."),
 dict(field="security",near=["devops"],true="cybersecurity",years=0,prefs=dict(employment=["internship"]),role="Cybersecurity Analyst",skills=[],resume=""),
 dict(field="design",near=[],true="photoshop illustrator",years=0,prefs=dict(),role=None,skills=["Photoshop","Illustrator"],resume=""),
])
PLACES = dict(mumbai=("Mumbai","Thane","Kalyan"),pune=("Pune",))
from tests import discovery_fresh as _fresh
JOBS["FRESH"], CANDIDATES["FRESH"] = _fresh.JOBS,_fresh.CANDIDATES


def listings(split):
    """Listings with age, company and hidden field. The order and the ages are random but fixed."""
    from app.services import job_fields
    rng = random.Random(dict(DEV=7,HELD=11,FRESH=23)[split])
    out = []
    for line in JOBS[split].strip().splitlines():
        field,rest = line.split(":",1)
        title,skills,description,years,place,pay,kind = [x.strip() for x in rest.split("|")]
        skills = [s.strip() for s in skills.split(",")]
        out.append(dict(field=field,title=title,raw=skills,description=description,years=years,place=place,pay=pay,kind=kind,age=rng.randint(0,45),company=rng.randint(1,12),views=0,
            facts=job_fields.read(title,place,kind,years,pay,skills,description)))
    rng.shuffle(out)
    return [dict(j,id=n) for n,j in enumerate(out,1)]


def slug(s):
    return s.lower().replace(" ","_")


def grade(c, j, full=True):
    """0 to 3 from hidden attributes. See the module text."""
    need = int(j["years"].split("-")[0].rstrip("+ years")) if j["years"] else 0
    core = [slug(s) for s in j["raw"]]
    have = sum(s in c["true"].split() for s in core)/len(core)
    base = (3 if have>=.5 else 2 if have>0 else 1) if j["field"]==c["field"] else (2 if have>=.5 else 1 if have>0 else 0) if j["field"] in c["near"] else 0
    if not full or not base:
        return base
    p = c["prefs"]
    if need-c["years"]>1:
        return 0
    if p.get("employment") and j["kind"] and slug(j["kind"]).replace("-","_") not in p["employment"]:
        return max(0,base-2)
    remote, hybrid = "Remote" in j["place"],"Hybrid" in j["place"]
    misses = 0
    if p.get("locations") and j["place"] and not remote:
        misses += not any(x in j["place"] for x in PLACES[p["locations"][0].lower()])
    if p.get("modes") and j["place"]:
        misses += ("remote" if remote else "hybrid" if hybrid else "onsite") not in p["modes"]
    top = {"LPA":1e5/12,"month":1.}
    if p.get("salary") and j["pay"] and j["pay"]!="Competitive":
        unit = top["LPA"] if "LPA" in j["pay"] else 1.
        number = float(j["pay"].replace("₹","").replace(",","").replace("LPA","").replace("per month","").strip().split("-")[-1])
        misses += number*unit<p["salary"]
    return max(1 if misses<2 else 0,base-misses)


def rank_metrics(order, grades, cosines, companies):
    gains = [grades[j] for j in order]
    good = lambda g: g>=2
    ideal = sorted(grades.values(),reverse=True)
    dcg = lambda g: sum((2**x-1)/math.log2(n+2) for n,x in enumerate(g[:10]))
    total = sum(map(good,grades.values()))
    top = order[:10]
    pairs = [1-cosines[a][b] for n,a in enumerate(top) for b in top[n+1:]]
    return {"P@5":sum(map(good,gains[:5]))/5,"R@10":sum(map(good,gains[:10]))/total if total else None,"NDCG@10":dcg(gains)/dcg(ideal) if dcg(ideal) else None,
        "MRR":next((1/n for n,g in enumerate(gains,1) if good(g)),0.),"diversity":sum(pairs)/len(pairs),"companies@10":len({companies[j] for j in top})}


def prepare(split):
    from app.services import job_candidate as people, resume_retriever, resume_structure as structure
    jobs = listings(split)
    model = resume_retriever.get_model()
    assert model is not None,"The local language model is needed"
    for j,v in zip(jobs,resume_retriever.embed_texts(model,[j["facts"]["document"] for j in jobs])):
        j["embedding"] = v
    cands = []
    for c in CANDIDATES[split]:
        who = people.build(structure.parse(c["resume"]) if c["resume"] else None,c["skills"],prefs=dict(c["prefs"],roles=[c["role"]] if c["role"] else []),today=TODAY)
        cands.append((c,who," ".join(filter(None,(c["role"],", ".join(c["skills"]),c["resume"])))))
    return jobs,cands


def orders(jobs, cands):
    """{method: ([order per candidate], milliseconds per candidate)}"""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from app.services import job_candidate as people, job_score as scoring, resume_retriever
    from app.services.resume_parser import compute_match_score
    from app.services.semantic_matcher import compute_semantic_score
    model = resume_retriever.get_model()
    tfidf = TfidfVectorizer(stop_words="english",sublinear_tf=True).fit([j["facts"]["document"] for j in jobs])
    matrix = tfidf.transform([j["facts"]["document"] for j in jobs])
    vectors = {j["id"]:j["embedding"] for j in jobs}
    def by(values):
        return [j["id"] for _,j in sorted(zip(values,jobs),key=lambda x:(-x[0],x[1]["id"]))]
    def keyword(who, text):
        return by([compute_match_score(text,j["raw"],j["description"]) or 0 for j in jobs])
    def words(who, text):
        return by((matrix@tfidf.transform([text]).T).toarray()[:,0])
    def semantic(who, text):
        return by([compute_semantic_score(text,j["facts"]["document"]).cosine_similarity for j in jobs])
    def topical(who, text):         # Shows how much topical order the engine gives up for rules, preferences and variety.
        prefs = dict(who["prefs"],locations=[],modes=[],employment=[],salary=None)
        return hybrid(dict(who,prefs=prefs),text,True)
    def hybrid(who, text, plain=False):
        who = dict(who,memo={},vector=people.vector(who))
        aim = resume_retriever.embed_texts(model,[who["roles"][0]])[0] if who["roles"] else None
        items = [dict(scoring.score(who,j,j["embedding"],scoring.cosine(aim,j["embedding"])),company=j["company"],views=0) for j in jobs]
        if plain:
            return by([i["score"]/i["factor"]-scoring.WEIGHTS["freshness"]*i["counted"]["freshness"] for i in items])
        return [i["job"] for i in scoring.diversify(items,vectors)]
    def previous(who, text):        # The first version of the engine, without topical closeness.
        kept, scoring.NEAR = scoring.NEAR,1e-9
        try:
            return hybrid(who,text)
        finally:
            scoring.NEAR = kept
    out = {}
    for name,f in (("keyword (existing ATS score)",keyword),("TF-IDF cosine",words),("semantic (existing)",semantic),("hybrid, first version",previous),("hybrid",hybrid),("hybrid, topic parts only",topical)):
        f(cands[0][1],cands[0][2])      # Warm up, so that loading is not measured.
        start = time.perf_counter()
        ranked = [f(who,text) for _,who,text in cands]
        out[name] = (ranked,1000*(time.perf_counter()-start)/len(cands))
    return out


def summary(jobs, cands, ranked, full):
    from app.services import job_score as scoring
    cos = {a["id"]:{b["id"]:scoring.cosine(a["embedding"],b["embedding"]) for b in jobs} for a in jobs}
    firms = {j["id"]:j["company"] for j in jobs}
    rows = [rank_metrics(o,{j["id"]:grade(c,j,full) for j in jobs},cos,firms) for (c,_,_),o in zip(cands,ranked)]
    mean = {k:round(sum(v)/len(v),3) for k in rows[0] for v in [[r[k] for r in rows if r[k] is not None]]}
    return dict(mean,coverage=round(len({j for o in ranked for j in o[:10]})/len(jobs),3)),rows


def evaluate(split):
    jobs,cands = prepare(split)
    found = orders(jobs,cands)
    out = dict(split=split,jobs=len(jobs),candidates=len(cands),results={})
    for full in (False,True):
        out["results"]["full" if full else "topic"] = {n:dict(summary(jobs,cands,r,full)[0],ms=round(ms,1)) for n,(r,ms) in found.items()}
    # Paired differences on NDCG between the hybrid and another method, resampling candidates.
    out["paired"] = []
    for full in (False,True):
        rows = {n:[r["NDCG@10"] for r in summary(jobs,cands,o,full)[1]] for n,(o,_) in found.items()}
        best = max((n for n in rows if not n.startswith("hybrid")),key=lambda n:sum(rows[n]))
        for other in (best,"hybrid, first version"):
            gap = [round(a-b,9) for a,b in zip(rows["hybrid"],rows[other]) if a is not None and b is not None]
            rng = random.Random(3)
            draws = sorted(sum(rng.choice(gap) for _ in gap)/len(gap) for _ in range(5000))
            out["paired"].append(dict(kind="full" if full else "topic",baseline=other,mean=round(sum(gap)/len(gap),3),low=round(draws[125],3),high=round(draws[4875],3),wins=sum(g>0 for g in gap),losses=sum(g<0 for g in gap),n=len(gap)))
    return out


def tune():
    """Move one weight at a time on DEV and keep a change only when both definitions agree."""
    from app.services import job_score as scoring
    jobs,cands = prepare("DEV")
    def value():
        r = orders_hybrid(jobs,cands)
        return sum(summary(jobs,cands,r,f)[0]["NDCG@10"] for f in (False,True))/2
    start = value()
    print("start",round(start,4),scoring.WEIGHTS)
    for k in list(scoring.WEIGHTS):
        for step in (-.06,.06):
            old = dict(scoring.WEIGHTS)
            new = dict(old,**{k:max(.02,old[k]+step)})
            size = sum(new.values())
            scoring.WEIGHTS.update({n:v/size for n,v in new.items()})
            print(f"{k:12}{step:+.2f} {value()-start:+.4f}")
            scoring.WEIGHTS.update(old)


def orders_hybrid(jobs, cands):
    from app.services import job_candidate as people, job_score as scoring, resume_retriever
    model = resume_retriever.get_model()
    vectors = {j["id"]:j["embedding"] for j in jobs}
    out = []
    for _,who,_ in cands:
        who.setdefault("ready",(people.vector(who),resume_retriever.embed_texts(model,[who["roles"][0]])[0] if who["roles"] else None))
        me = dict(who,vector=who["ready"][0])
        items = [dict(scoring.score(me,j,j["embedding"],scoring.cosine(who["ready"][1],j["embedding"])),company=j["company"],views=0) for j in jobs]
        out.append([i["job"] for i in scoring.diversify(items,vectors)])
    return out


def show(r):
    keys = ["P@5","R@10","NDCG@10","MRR","diversity","companies@10","coverage","ms"]
    print(f"\n{r['split']}: {r['candidates']} candidates, {r['jobs']} listings")
    for kind,rows in r["results"].items():
        print(f"  {kind:<30}"+"".join(f"{k:>13}" for k in keys))
        for n,v in rows.items():
            print(f"  {n:<30}"+"".join(f"{v[k]:>13}" for k in keys))
    for p in r["paired"]:
        print(f"  NDCG@10 ({p['kind']}), hybrid minus {p['baseline']}: {p['mean']:+} (95% bootstrap {p['low']} to {p['high']}), better for {p['wins']}, worse for {p['losses']} of {p['n']}")


if __name__=="__main__":
    if "--tune" in sys.argv:
        tune()
    else:
        found = [evaluate(s) for s in (["FRESH"] if "--fresh" in sys.argv else ["DEV"] if "--dev" in sys.argv else ["DEV","HELD"])]
        for r in found:
            show(r)
        if "--json" in sys.argv:
            print(json.dumps(found,indent=1))
        print("\nSynthetic data written by the author of the engine. Not user behaviour and not a hiring outcome.")
