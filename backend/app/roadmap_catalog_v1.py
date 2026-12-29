"""Reviewed curriculum inputs for 0031. Hours are estimates, not observations."""
# name | category | hours | prerequisites | practical outcome
DATA = """Excel|Analysis|10||Reconcile two tables with lookups and a pivot report
SQL|Databases|12||Filter and aggregate orders with explicit null handling
Joins|Databases|6|SQL|Reconcile customers and orders without duplicating sales
Subqueries|Databases|5|Joins|Identify customers above their regional average
Window functions|Databases|7|Subqueries|Rank monthly sales and compute a rolling total
Python|Programming|18||Build a command line data validator with functions and tests
NumPy|Analysis|6|Python|Transform arrays and compare vectorized results
Pandas|Analysis|10|NumPy|Combine and summarize two data frames
Statistics|Mathematics|12||Compare distributions with robust measures of spread
Probability|Mathematics|8|Statistics|Estimate conditional event rates from a sample
Data cleaning|Analysis|8|Pandas|Audit missing values and document deduplication rules
Data visualization|Analytics|8||Choose charts that communicate a trend without distortion
Power BI|Analytics|12|Data visualization|Create a filterable dashboard with calculated measures
Business understanding|Business|6||Translate a stakeholder question into measurable KPIs
Requirements gathering|Business|8|Business understanding|Write acceptance criteria for a stakeholder request
Process mapping|Business|6|Requirements gathering|Diagram the current process and identify bottlenecks
Machine learning|Modeling|24|Probability,Pandas|Train a baseline with leakage-safe validation
Scikit-learn|Modeling|10|Machine learning|Compare cross-validated preprocessing pipelines
Deep learning|Modeling|20|Machine learning|Diagnose overfitting from training curves
NLP|Modeling|14|Machine learning|Evaluate a text classifier including error analysis
LLMs|Generative AI|14|NLP|Compare prompt variants on a fixed evaluation set
RAG|Generative AI|16|LLMs|Build retrieval with citations and test unsupported queries
AI evaluation|Generative AI|8|LLMs|Audit relevance and factual errors against a rubric
ETL|Data systems|14|Python,Joins|Build an incremental loader with retry-safe writes
Data modeling|Data systems|10|Joins|Design a normalized transactional schema
Spark|Data systems|16|ETL|Profile partition skew in a batch job
Airflow|Data systems|10|ETL|Schedule dependent tasks and retry a failed step
Git|Engineering|5||Resolve a branch conflict and explain the history
Java|Programming|20||Implement typed domain classes with unit tests
C++|Programming|22||Implement an ownership-safe container with tests
Algorithms|Engineering|24||Solve search and graph problems and analyze complexity
Testing|Engineering|8|Git|Write boundary, failure and regression tests
REST API|Engineering|12||Design paginated endpoints with validation and error handling
FastAPI|Engineering|10|Python,REST API|Build and test a validated resource endpoint
PostgreSQL|Databases|10|Joins|Inspect an execution plan and explain an index choice
System design|Engineering|16|REST API,Data modeling|Design a scalable service and justify consistency choices
HTML|Web|6||Build a semantic accessible form
CSS|Web|10|HTML|Implement a responsive keyboard-friendly layout
JavaScript|Web|18||Handle asynchronous requests and failure states
TypeScript|Web|10|JavaScript|Model API data with checked types
React|Web|16|JavaScript,CSS|Build a stateful accessible search interface
Node.js|Web|12|JavaScript,REST API|Serve authenticated requests with error middleware
Linux|Infrastructure|10||Inspect processes and permissions in a sandbox
Networking|Infrastructure|10||Trace a request through DNS, TCP and HTTP
Docker|Infrastructure|10|Linux|Package and run a service with resource limits
Kubernetes|Infrastructure|16|Docker,Networking|Deploy a service and inspect a failed rollout
CI/CD|Infrastructure|10|Git,Testing|Build a pipeline with a rollback gate
AWS|Cloud|16|Networking|Design a least-privilege cloud deployment and cost estimate
Terraform|Cloud|12|AWS|Review an infrastructure plan before applying changes
Monitoring|Infrastructure|8|Linux|Create a service dashboard with actionable alerts
Quantitative reasoning|Practice|6||Solve timed ratio and probability questions and explain errors
Portfolio project|Milestone|12||Deliver a reproducible case study with a README and evaluation
Interview preparation|Milestone|6|Portfolio project|Present your project and defend two technical decisions"""
ROLES = {
    "Data Analyst":"Excel,Window functions,Data cleaning,Statistics,Power BI,Business understanding|Probability",
    "Data Scientist":"Machine learning,Scikit-learn,Window functions,Data visualization,Data cleaning|Deep learning",
    "Machine Learning Engineer":"Scikit-learn,Testing,FastAPI,Docker,Monitoring|Deep learning",
    "AI Engineer":"Deep learning,NLP,FastAPI,Docker|AI evaluation",
    "Generative AI Engineer":"RAG,AI evaluation,FastAPI,Docker|Deep learning",
    "Data Engineer":"ETL,Data modeling,Spark,Airflow,Window functions|Docker",
    "Backend Developer":"FastAPI,PostgreSQL,Testing,Docker|System design",
    "Frontend Developer":"React,TypeScript,Testing,REST API|Node.js",
    "Full Stack Developer":"React,TypeScript,Node.js,PostgreSQL,Testing|Docker",
    "Software Development Engineer":"Algorithms,Java,Testing,Data modeling,REST API|System design",
    "DevOps Engineer":"CI/CD,Kubernetes,Monitoring,Python|Terraform",
    "Cloud Engineer":"AWS,Linux,Terraform,Docker,Monitoring|Kubernetes",
    "Business Analyst":"Requirements gathering,Process mapping,Excel,Joins,Power BI,Statistics|Window functions",
    "Custom":"Git|Testing",
}


def records():
    skills, edges, links = [], [], []
    for line in DATA.splitlines():
        name, category, hours, deps, outcome = line.split("|")
        skills.append(dict(name=name,category=category,hours=int(hours),
            difficulty="Advanced" if int(hours)>=14 and deps else "Intermediate" if deps else "Foundation",
            description=f"{category} practice focused on {name}.",objective=outcome,
            target="Deliver and explain independently" if category=="Milestone" else "Apply without a walkthrough"))
        edges.extend(dict(skill=name,requires=p) for p in deps.split(",") if p)
    parents = {s["name"]:set() for s in skills}
    for edge in edges:
        parents[edge["skill"]].add(edge["requires"])
    for role, spec in ROLES.items():
        core, optional = spec.split("|")
        weights = {}
        def include(name, weight):
            if weights.get(name,0)>=weight:
                return
            weights[name]=weight
            for dep in parents[name]:
                include(dep,4 if weight>1 else 1)
        for name in core.split(",")+["Portfolio project","Interview preparation"]:
            include(name,5)
        include(optional,1)
        links.extend(dict(role=role,skill=name,importance=w) for name,w in sorted(weights.items()))
    return [dict(name=r) for r in ROLES], skills, edges, links


def seed(conn, tables):
    from sqlalchemy.dialects.postgresql import insert
    for table, rows in zip(tables,records()):
        conn.execute(insert(table).values(rows).on_conflict_do_nothing())
