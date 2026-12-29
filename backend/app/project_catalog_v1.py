"""Curated project library. Seed input for migration 0036.

Header fields: key | title | family | level | hours | roles | requires | develops | stack | alternatives | datasets
Then one line each for: problem, use, functional, technical, architecture, interview, extensions.
Hours are editorial estimates. Dataset pages were opened on 2026-12-25. Always check
the current terms on the linked page before using the data.
"""
DATASETS = {
    "retail": ("Online Retail II","https://archive.ics.uci.edu/dataset/502/online+retail+ii"),
    "bank": ("Bank Marketing","https://archive.ics.uci.edu/dataset/222/bank+marketing"),
    "sms": ("SMS Spam Collection","https://archive.ics.uci.edu/dataset/228/sms+spam+collection"),
    "bike": ("Bike Sharing","https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset"),
    "machine": ("AI4I 2020 Predictive Maintenance (synthetic)","https://archive.ics.uci.edu/dataset/601/ai4i+2020+predictive+maintenance+dataset"),
    "taxi": ("NYC TLC trip records","https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page"),
    "movies": ("MovieLens","https://grouplens.org/datasets/movielens/"),
    "squad": ("SQuAD question answering","https://rajpurkar.github.io/SQuAD-explorer/"),
    "weather": ("NOAA GHCN daily climate records","https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily"),
    "air": ("OpenAQ air quality API","https://docs.openaq.org/"),
    "github": ("GH Archive public events","https://www.gharchive.org/"),
    "india": ("Open Government Data Platform India","https://www.data.gov.in/"),
    "fashion": ("Fashion-MNIST","https://github.com/zalandoresearch/fashion-mnist"),
    "marco": ("MS MARCO","https://microsoft.github.io/msmarco/"),
    "postgres": ("PostgreSQL documentation","https://www.postgresql.org/docs/current/"),
    "forecast": ("Open-Meteo forecast API","https://open-meteo.com/en/docs"),
    "gtfs": ("GTFS schedule reference","https://gtfs.org/documentation/schedule/reference/"),
    "requests": ("NYC 311 service requests","https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2010-to-Present/erm2-nwe9"),
}
FIELDS = "problem use functional technical architecture interview extensions".split()
DATA = """
retail-cohorts | Retail Cohort and Returns Analysis | analytics | Beginner | 22 | Data Analyst,Business Analyst | SQL,Excel | Joins,Data cleaning,Data visualization,Business understanding | Python,Pandas,SQL,Power BI | SQLite,DuckDB,Excel | retail
A gift retailer cannot tell whether revenue comes from loyal customers or from one-off orders, and cancellations distort its reports.
Merchandising teams use cohort retention to decide where discounts are worth paying for.
Load two years of invoices;Separate cancellations from sales;Show monthly cohort retention;Rank products by return rate
Documented cleaning rules;Queries that reconcile to the raw totals;A dashboard with date and country filters
Raw file, cleaning script, clean table, cohort queries, dashboard. Each layer can be rebuilt from the one before it.
You can explain how you defined a cohort, treated cancellations and proved that totals still match.
Add customer lifetime value;Test whether a discount changed retention

campaign-funnel | Marketing Funnel and Segment Performance | analytics | Intermediate | 34 | Data Analyst,Business Analyst | SQL,Joins,Statistics | Window functions,Statistics,Power BI,Business understanding | PostgreSQL,Python,Pandas,Power BI | DuckDB,Metabase,Matplotlib | bank
A bank calls thousands of customers but does not know which segments respond because of the call and which would respond anyway.
Campaign managers use segment comparisons with uncertainty to plan a limited number of calls.
Compare response by segment;Rank segments with window functions;Show confidence intervals;Recommend a call list size
Reusable SQL views;Interval estimates;A dashboard that states sample sizes
Source file, staging table, SQL views per question, statistics notebook, dashboard.
You can defend a recommendation while explaining why correlation in campaign data is not a causal effect.
Simulate a randomized holdout;Add a cost and benefit model

service-requests | City Service Request Backlog Analysis | analytics | Advanced | 48 | Data Analyst,Business Analyst | Window functions,Data cleaning,Statistics | SQL,Window functions,Statistics,Data visualization | PostgreSQL,Python,Pandas | DuckDB,Power BI | requests
A city publishes millions of service requests, yet agencies are compared on averages that hide old, unresolved cases.
Operations teams use ageing and percentile views to find where backlogs really grow.
Ingest one bounded year of requests;Measure open case ageing;Compare agencies fairly;Flag unusual weeks
Indexed tables;Percentile and window queries;Automated reconciliation checks
API extract, staging table, indexed fact table, metric views, report. Checks run after each load.
You can discuss censored durations, percentile choice, query plans and fair comparison.
Forecast next week's volume;Publish a refresh schedule

bike-demand | Bike Rental Demand Forecast | ml | Beginner | 28 | Data Scientist,Machine Learning Engineer | Python,Pandas,Statistics | Machine learning,Scikit-learn,Data visualization | Python,Pandas,scikit-learn,Matplotlib | Polars,LightGBM | bike
A bike rental operator moves bikes overnight using last week's average and runs out when the weather changes.
Operations planners use an hourly forecast with its typical error to position bikes.
Forecast hourly rentals;Compare with a last-week baseline;Show error by hour and weather
Time-ordered validation;A reproducible training script;Error reported in rentals
Raw data, feature functions, time-ordered split, baseline and model, error report.
You can explain why a random split leaks the future and how you judged the model against a baseline.
Predict intervals;Add holiday features

campaign-response | Campaign Response Scoring Service | ml | Intermediate | 42 | Data Scientist,Machine Learning Engineer | Machine learning,Scikit-learn,REST API | Scikit-learn,FastAPI,Testing | Python,scikit-learn,FastAPI,pytest | LightGBM,Flask | bank
A bank wants to call only the customers most likely to respond, but some fields are known only after the call.
Marketing systems request a score with a reason and a threshold chosen from call costs.
Score a customer record;Choose a threshold from costs;Reject unknown categories safely
One preprocessing and model pipeline;Leakage audit;Validated scoring endpoint with tests
Training script saves a versioned pipeline. A small API loads it, validates input and returns a score with the model version.
You can explain leakage, class imbalance, threshold choice and training-serving consistency.
Calibrate probabilities;Add a fairness report

maintenance-risk | Machine Failure Risk Model | ml | Advanced | 58 | Data Scientist,Machine Learning Engineer | Scikit-learn,Probability,Testing | Machine learning,Scikit-learn,Monitoring | Python,scikit-learn,SHAP,FastAPI | LightGBM,XGBoost | machine
A plant repairs machines after they fail. Failures are rare, so a model with high accuracy can still miss nearly all of them.
Maintenance planners rank machines by expected cost and inspect the riskiest first.
Rank machines by risk;Compare expected inspection and failure costs;Explain the main factors
Imbalance-aware validation;Cost-based threshold;Drift check on input data
Feature pipeline, cross-validated training, cost evaluation, explanation report, scoring service with drift metrics.
You can discuss rare events, cost curves, explanation limits and why synthetic data restricts your claims.
Model time to failure;Simulate delayed labels

model-monitor | Monitored Model Delivery Platform | ml | Advanced | 66 | Machine Learning Engineer | Scikit-learn,FastAPI,Docker | Docker,CI/CD,Monitoring,Testing | Python,FastAPI,scikit-learn,Docker,GitHub Actions,Prometheus | BentoML,MLflow | bike
A forecasting model works in a notebook, but nobody can say which version is live or when its error started to rise.
ML teams use versioned releases and drift alerts to know when to retrain or roll back.
Serve a versioned model;Record prediction statistics;Alert on input drift;Roll back to the previous version
Automated tests in CI;Container image;Metrics endpoint;Model metadata file
CI trains and tests a candidate, builds an image, and the service exposes predictions plus metrics that an alert rule reads.
You can walk through release, monitoring and rollback, and separate data drift from model error.
Shadow deployment;Scheduled retraining with approval

message-triage | Support Message Triage Classifier | deep | Beginner | 26 | AI Engineer | Python,Pandas,Machine learning | NLP,Machine learning,Data cleaning | Python,scikit-learn,Pandas | spaCy,fastText | sms
Unwanted messages bury real customer requests, and deleting a real request costs more than reading a junk one.
Support desks use a conservative filter that sends uncertain messages to a person.
Classify a message;Send low-confidence cases to review;List the most common mistakes
Text pipeline without leakage;Per-class metrics;A threshold justified by costs
Loader, cleaning function, vectorizer and linear model in one pipeline, evaluation report.
You can explain precision against recall, text features and why uncertain cases go to people.
Add character features;Compare a small transformer

garment-vision | Garment Image Quality Classifier | deep | Intermediate | 44 | AI Engineer | Machine learning,NumPy | Deep learning,AI evaluation | Python,PyTorch,FastAPI | TensorFlow,Keras | fashion
A marketplace receives product photos in the wrong category, which breaks search and causes returns.
Catalogue teams use suggestions with confidence to correct listings faster.
Suggest a category for an image;Show confidence;Report confusing category pairs
Baseline before the network;Early stopping;Input size and type checks
Dataset loader, linear baseline, small convolutional network, evaluation report, upload endpoint with limits.
You can read training curves, explain a convolution and discuss which classes are confused and why.
Distil the model;Test robustness to rotation

semantic-search | Semantic Search Service for Technical Questions | deep | Advanced | 60 | AI Engineer | NLP,FastAPI,Deep learning | NLP,AI evaluation,Docker,FastAPI | Python,Sentence Transformers,PostgreSQL,pgvector,FastAPI | Qdrant,Elasticsearch | marco
Keyword search misses relevant passages when the question uses different words from the document.
Knowledge teams combine keyword and semantic ranking to find answers faster.
Index passages;Return ranked results with scores;Compare keyword, semantic and hybrid search
Labelled evaluation with Recall@K and MRR;Batch indexing;Latency measurements
Batch indexer writes text and vectors. The API runs both searches, fuses the ranks and logs latency.
You can explain embeddings, approximate search trade-offs, rank fusion and how you measured quality.
Re-rank the top results;Fine-tune on hard negatives

policy-answers | Cited Answers over Public Documents | rag | Beginner | 28 | Generative AI Engineer | Python,LLMs | RAG,LLMs,Testing | Python,Sentence Transformers,FAISS | Chroma,Ollama | india
People cannot find the right clause in long public documents, and a chatbot that guesses makes it worse.
Help desks use answers that quote the source passage and admit when it is missing.
Ask a question;Show the supporting passage;Say when no passage supports an answer
Traceable chunks;Local embeddings;A fixed set of test questions
Loader, chunker with page references, vector index, retriever, answer step that only sees retrieved passages.
You can explain chunk size, retrieval failure and why citations need checking.
Add Hindi or Marathi documents;Highlight the quoted sentence

support-assistant | Grounded Support Assistant with Refusals | rag | Intermediate | 46 | Generative AI Engineer | RAG,FastAPI | RAG,AI evaluation,FastAPI,Docker | Python,FastAPI,PostgreSQL,pgvector,Sentence Transformers | Qdrant,Ollama,LangGraph | postgres
Engineers ask the same database questions, but a general assistant mixes versions and invents options.
Platform teams use an assistant limited to one version of the documentation, with citations.
Answer from one documentation version;Cite sections;Refuse unsupported questions;Collect feedback
Hybrid retrieval;Prompt injection tests;Timeouts and a fallback without a model
Indexer, hybrid retriever, generation service with a citation check, evaluation runner and a small API.
You can explain grounding, refusal thresholds, injection risks and what your evaluation cannot show.
Conversation memory;Cost and latency budget

rag-lab | Retrieval Evaluation and Regression Lab | rag | Advanced | 60 | Generative AI Engineer | RAG,AI evaluation,Testing | AI evaluation,RAG,CI/CD,Testing | Python,FastAPI,pgvector,pytest,GitHub Actions | Qdrant,DuckDB | squad
Teams change prompts and chunk sizes by feel, and a change that helps one question silently breaks ten others.
AI teams block a release when retrieval or answer quality drops on a fixed set.
Run experiments from configuration;Compare Recall@K, MRR and answer support;Fail the build on a regression
Versioned question set;Deterministic retrieval metrics;Separate reporting of model-judged scores
Experiment runner reads a configuration, stores results by version, and CI compares them with the accepted baseline.
You can separate retrieval errors from generation errors and discuss judge bias and statistical noise.
Bootstrap confidence intervals;Adversarial question generation

taxi-pipeline | Incremental Trip Data Pipeline | data | Beginner | 30 | Data Engineer | Python,SQL,Joins | ETL,Data modeling,Testing | Python,PostgreSQL,Pandas | DuckDB,Polars | taxi
Analysts download monthly trip files by hand and sometimes load the same month twice.
Mobility teams need a table that is safe to refresh and easy to trust.
Download one month at a time;Load it without duplicates;Reject impossible trips with reasons
Upserts with a natural key;Row count reconciliation;A tested transformation module
Extractor saves the raw file, transformer validates it, loader upserts into a star schema and writes an audit row.
You can explain grain, idempotency and what happens when a load fails halfway.
Partition by month;Add data freshness alerts

event-lake | Public Developer Event Lake | data | Intermediate | 46 | Data Engineer | ETL,Data modeling | Spark,Airflow,Data modeling | Python,Spark,Airflow,Parquet | DuckDB,Prefect | github
Hourly event files arrive late and change shape, so simple scripts break and nobody notices.
Platform teams need daily activity tables that recover from late and malformed files.
Ingest hourly files;Quarantine malformed events;Build daily aggregates;Backfill a chosen day
Partitioned storage;Retries and backfills;Schema checks
Scheduler runs extract, validate, transform and publish tasks. Raw, clean and aggregate layers stay separate.
You can discuss late data, partitioning, backfills and small-file problems.
Handle schema evolution;Compare Spark with DuckDB at this size

quality-warehouse | Data Quality and Lineage Warehouse | data | Advanced | 64 | Data Engineer | Spark,Airflow,Window functions | Airflow,Data modeling,Testing,Docker | Python,PostgreSQL,Airflow,Docker | Dagster,DuckDB | weather
Weather stations go silent or change units, and downstream models quietly train on wrong values.
Data teams use quality scores and lineage to stop bad data before it spreads.
Load station history;Score completeness and plausibility;Block a failing partition;Trace a value to its source
Slowly changing dimensions;Quality gates;Replayable loads
Orchestrated layers with a quality gate between them. A lineage table links every published partition to its inputs.
You can explain quality gates, slowly changing dimensions and recovery from a bad publish.
Anomaly detection on quality metrics;Cost-aware retention

stock-reservations | Inventory Reservation API | backend | Beginner | 26 | Backend Developer | Python,SQL | REST API,FastAPI,PostgreSQL,Testing | Python,FastAPI,PostgreSQL,pytest | Flask,Django |
Two shoppers buy the last item because stock is checked first and reduced later.
Shops hold stock for a few minutes while a customer pays, then release it if the payment never arrives.
Create products;Reserve stock with an expiry;Confirm or release a reservation
Database constraints that prevent negative stock;Validation errors with useful messages;Tests for concurrent reservations
API layer, service layer with one transaction per reservation, PostgreSQL with constraints, expiry job.
You can explain race conditions, transactions and why a check before a write is not enough.
Idempotency keys;Event log for stock changes

room-booking | Conflict-Free Booking Service | backend | Intermediate | 40 | Backend Developer | FastAPI,Joins,Testing | PostgreSQL,Testing,Docker,Data modeling | Python,FastAPI,PostgreSQL,Docker | Spring Boot,Node.js |
Shared rooms are double booked when two requests overlap or when a recurring booking changes.
Offices and labs need bookings that respect opening hours, roles and time zones.
Search availability;Book and cancel;Support recurring bookings;Restrict changes to owners and admins
Exclusion constraints;Role checks;Pagination;Concurrency tests
API with authentication, booking service using range constraints, notification outbox, container image.
You can explain overlap queries, isolation levels, time zones and authorization checks.
Waiting list;Calendar export

payment-ledger | Double-Entry Payment Ledger | backend | Advanced | 60 | Backend Developer | PostgreSQL,FastAPI,Testing | System design,PostgreSQL,Testing,Docker | Python,FastAPI,PostgreSQL,Docker | Java,Spring Boot |
Balances stored in one column drift from the real transactions, and retries charge people twice.
Finance teams need an auditable record where money can never appear or vanish.
Post balanced entries;Reverse a transaction;Return statements;Accept retried requests safely
Append-only entries;Idempotency keys;Property tests for invariants;Load test
API validates and posts entries in one transaction. Balances are derived. An outbox publishes events after commit.
You can defend invariants, idempotency, isolation levels and scaling reads without losing correctness.
Multi-currency;Reconciliation against a bank file

commute-board | Weather-Aware Commute Board | frontend | Beginner | 24 | Frontend Developer | HTML,CSS,JavaScript | React,TypeScript,REST API | React,TypeScript,Vite | Vue,Svelte | forecast
Commuters compare several pages each morning to decide when to leave and what to bring.
Travellers want one glance that explains the next few hours for saved places.
Save places;Show the hours ahead;Explain why a time is recommended;Work without a connection using the last data
Typed API client;Loading, empty and error states;Keyboard access
Page, feature components, typed client and a small cache in local storage.
You can explain state ownership, effect cleanup and how the page behaves when the network fails.
Compare two routes;Installable offline app

air-explorer | Air Quality Explorer | frontend | Intermediate | 38 | Frontend Developer | React,TypeScript | TypeScript,Testing,React | React,TypeScript,Recharts,Vitest | Vue,D3 | air
Air quality pages show one number without saying how old it is or how it compares with last week.
Parents and runners decide when it is reasonable to be outside, and see when data is missing.
Search a location;Compare days;Show data age and gaps;Share a view by link
URL as state;Accessible charts with a table view;Component tests
Route state in the URL, cached queries, chart components with a table alternative, test suite.
You can discuss URL state, race conditions between searches and accessible charts.
Virtualized station list;Performance budget in CI

team-board | Offline-First Team Board | frontend | Advanced | 58 | Frontend Developer | React,TypeScript,Testing | System design,Testing,TypeScript | React,TypeScript,IndexedDB,Vitest,Playwright | Vue,Yjs |
Field teams lose updates when the connection drops, and two people overwrite the same card.
Site crews update tasks underground or on the road and synchronize later.
Edit offline;Queue and replay changes;Show and resolve conflicts;Move cards by keyboard
Optimistic updates;Conflict rules with tests;End-to-end offline test
Interface reads a local store. A sync queue sends changes, handles conflicts and reconciles with the server copy.
You can compare last-write-wins with merging and explain how you tested failure cases.
Presence indicators;End-to-end encryption

expense-approval | Expense Approval Workspace | fullstack | Beginner | 34 | Full Stack Developer | JavaScript,SQL,HTML | React,Node.js,PostgreSQL | React,TypeScript,Node.js,Express,PostgreSQL | FastAPI,MySQL |
Receipts travel by email, so nobody knows who approved what or why a claim was rejected.
Small companies need a clear approval trail with limits per role.
Submit an expense;Approve or reject with a reason;Show the full history
Role checks on the server;Database constraints;Tests for the approval rules
React client, Express API with an approval service, PostgreSQL with a status history table.
You can explain server-side authorization, state transitions and audit history.
Receipt upload limits;Monthly export

clinic-scheduler | Clinic Appointment Coordinator | fullstack | Intermediate | 48 | Full Stack Developer | React,Node.js,PostgreSQL | TypeScript,Testing,PostgreSQL,Docker | React,TypeScript,Node.js,PostgreSQL,Docker | Next.js,FastAPI |
Reception staff juggle phone calls and a shared sheet, which causes double bookings and missed slots.
Clinics need shared availability with privacy between patients. Use invented patients only.
Offer free slots;Book, move and cancel;Separate patient and staff views;Fill a cancelled slot
Conflict-safe bookings;Role-based access;End-to-end test of a booking
Typed client, API with role checks, booking transaction, waiting list worker, containers for local use.
You can explain concurrency, privacy by design and how the client handles a slot that was just taken.
Reminders without external services;Time zone support

repair-marketplace | Local Repair Marketplace | fullstack | Advanced | 70 | Full Stack Developer | React,Node.js,PostgreSQL,Testing | System design,Docker,Testing,TypeScript | React,TypeScript,Node.js,PostgreSQL,Docker | Next.js,Redis |
People throw away repairable items because quotes are hard to compare and nobody trusts unknown repairers.
Neighbourhood repair services need requests, quotes and reviews that resist abuse.
Post a request;Receive live quotes;Accept one;Review only completed work
Real-time updates with a polling fallback;Rate limits;Search with pagination;Load test
Client, API modules per domain, PostgreSQL search, event stream for quotes, background jobs, containers.
You can discuss module boundaries, real-time delivery, abuse prevention and scaling the busiest path.
Escrow simulation;Moderation queue

log-inspector | Streaming Log Inspector | software | Beginner | 22 | Software Development Engineer | Java,Git | Algorithms,Testing,Java | Java,JUnit,Maven | Python,Go |
Support engineers open gigabyte log files in an editor and run out of memory.
Teams need the slowest requests and most frequent errors without loading the file.
Parse a log format;Report top errors and slowest paths;Skip malformed lines with a count
Constant memory;Bounded heap for top results;Unit tests for malformed input
Reader streams lines to a parser, aggregators keep bounded state and a formatter prints the report.
You can explain heaps, streaming, complexity and how you measured memory.
Parallel aggregation;Plugin parsers

transit-router | Public Transit Route Planner | software | Intermediate | 42 | Software Development Engineer | Java,Algorithms | Algorithms,Data modeling,Testing | Java,JUnit | Python,C++ | gtfs
Shortest distance is not the earliest arrival once timetables and transfers matter.
Riders ask for the earliest arrival with few changes.
Load a small timetable;Find the earliest arrival;Limit transfers;Explain the route
Graph or connection scan;Tests against hand-checked routes;Benchmark report
Loader validates the feed, a compact timetable index serves the search and a formatter explains each leg.
You can compare Dijkstra with a timetable scan, and discuss complexity and correctness tests.
Real-time delays;Range queries

job-scheduler | Fault-Tolerant Job Scheduler | software | Advanced | 58 | Software Development Engineer | Java,Data modeling,Testing | System design,Algorithms,Testing | Java,PostgreSQL,JUnit | Go,Python |
Background jobs run twice or never when a worker crashes at the wrong moment.
Platforms schedule emails, reports and clean-up across several workers.
Schedule one-off and recurring jobs;Claim jobs safely;Retry with backoff;Show stuck jobs
Leases and heartbeats;At-least-once delivery with idempotent handlers;Crash tests
Workers claim due rows with a lease, extend it while running and return failed work with backoff.
You can explain delivery guarantees, leases, clock problems and why exactly-once is misleading.
Priorities and quotas;Leader election

delivery-pipeline | Safe Delivery Pipeline | devops | Beginner | 24 | DevOps Engineer | Git,Linux,Python | Docker,CI/CD,Testing | Docker,GitHub Actions,Python | GitLab CI,Podman |
A small service is deployed by copying files, so each release is different and hard to undo.
Teams want every change tested, packaged the same way and easy to reverse.
Test every change;Build a versioned image;Release after approval;Return to the previous version
Multi-stage image;Non-root user;Cached builds;Documented rollback
Commit triggers tests, then an image build with an immutable tag. Release and rollback only change the tag.
You can explain image layers, immutable tags, pipeline stages and a rollback rehearsal.
Image signing;Preview environments

observability-stack | Service Observability Stack | devops | Intermediate | 38 | DevOps Engineer | Docker,Linux | Monitoring,Docker,Kubernetes | Docker Compose,Prometheus,Grafana,Python | OpenTelemetry,Loki |
Users report outages before the team notices, and alerts fire so often that people ignore them.
On-call engineers need a few alerts tied to user impact, with a runbook for each.
Export request metrics;Show latency and errors;Alert on user impact;Link each alert to a runbook
Service level objective;Load generator;Alert tests
Instrumented service, metrics collector, dashboard and alert rules started together with Compose.
You can discuss percentiles, error budgets, metric cardinality and alert fatigue.
Tracing across two services;Synthetic checks

progressive-rollout | Progressive Rollout with Automatic Rollback | devops | Advanced | 60 | DevOps Engineer | Kubernetes,CI/CD,Monitoring | Kubernetes,Terraform,Monitoring | Kubernetes,Helm,Prometheus,GitHub Actions | Argo Rollouts,Kustomize |
A faulty release reaches everyone at once because health checks only prove that the process started.
Platform teams release to a small share of traffic and stop when user-facing errors rise.
Release to a small share;Compare error rates;Promote or roll back;Record the decision
Local cluster;Readiness and liveness probes;Policy for minimum evidence
Declarative manifests, a rollout controller or script reading metrics, and a decision log.
You can explain probes, canary statistics, rollback of data changes and blast radius.
Database migration strategy;Chaos experiments

private-notes-cloud | Least-Privilege Notes Service | cloud | Beginner | 26 | Cloud Engineer | Linux,Networking,Python | AWS,Docker,Terraform | Terraform,Docker,Python,LocalStack | OpenTofu,Azure |
A demo application runs with administrator rights and a public database because that was quickest.
Small teams need a private data store, narrow permissions and a cost they can predict.
Create and read notes;Keep data private;Destroy everything cleanly
Infrastructure as code;Narrow access policies;Local emulator or reviewed plan instead of a paid account
Network with private data subnet, one service role per component and a small API, all defined in code.
You can explain least privilege, network boundaries and how you reviewed a plan without paying for it.
Key rotation;Budget alarm

three-tier-iac | Reviewable Three-Tier Environment | cloud | Intermediate | 40 | Cloud Engineer | AWS,Docker | Terraform,AWS,Monitoring | Terraform,Docker,LocalStack,GitHub Actions | OpenTofu,Pulumi |
Test and production environments drift apart because people change settings by hand.
Teams review infrastructure like code and recreate an environment when needed.
Create matching environments;Detect drift;Estimate cost before applying
Reusable modules;Remote state design;Policy checks in CI
Modules for network, service and data, one configuration per environment, plan and policy checks in CI.
You can discuss modules, state locking, drift and the cost of high availability.
Blue-green environments;Policy as code

recovery-drill | Regional Recovery Drill | cloud | Advanced | 58 | Cloud Engineer | Terraform,Monitoring,AWS | AWS,Terraform,Monitoring,Kubernetes | Terraform,Docker,PostgreSQL,LocalStack | OpenTofu,Kubernetes |
Backups exist, but nobody has restored one or measured how long it takes.
Business owners choose recovery targets using a rehearsed time and cost.
Back up data;Restore in a second environment;Measure recovery time and data loss;Document the switch
Automated restore test;Recovery targets;Local simulation of two regions
Primary and recovery environments from the same modules, scheduled backup and restore checks, a decision runbook.
You can explain recovery time and point objectives, replication trade-offs and what your simulation leaves out.
Active-active comparison;Cost model per target

onboarding-process | Customer Onboarding Process Redesign | business | Beginner | 22 | Business Analyst | Excel,Business understanding | Requirements gathering,Process mapping,Excel | Excel,Power BI,BPMN | Google Sheets,Draw.io | 
New customers wait for weeks because the same form is checked by three teams.
Operations managers need evidence for removing a step without adding risk.
Map the current steps;Measure waiting time on sample records;Propose a redesigned flow;Write acceptance criteria
Documented assumptions;Traceable requirements;Labelled sample data
Interview notes lead to a process map, measured KPIs, options and a requirements table with links between them.
You can explain how you separated working time from waiting time and handled disagreement.
Simulate the new queue;Create a pilot plan

service-level-case | Service Level Improvement Case | business | Intermediate | 36 | Business Analyst | Requirements gathering,Joins,Excel | Process mapping,Power BI,Statistics,SQL | SQL,Power BI,Excel | Python,Tableau | requests
A service desk reports that most cases meet the target, while customers complain about the ones that do not.
Service owners need a target that reflects the customer's experience and a costed plan.
Compare target definitions;Segment late cases;Estimate the effect of two options;Define monitoring
Reproducible queries;Decision matrix;Reconciled totals
Extract, metric definitions, queries, dashboard and a decision paper that traces each claim to a query.
You can defend a metric definition and explain a costed choice with its uncertainty.
Queueing simulation;Executive one-page summary

pricing-experiment | Pricing Change Decision Pack | business | Advanced | 50 | Business Analyst | Statistics,Joins,Requirements gathering | Statistics,Window functions,Business understanding | SQL,Python,Excel,Power BI | R,Tableau | retail
A retailer wants to raise prices, but past price changes happened together with seasonal demand.
Commercial leaders need an estimate with honest limits and a safe way to test it.
Describe past price changes;Separate seasonal effects;Design an experiment;Recommend a decision rule
Pre-registered metric;Sample size calculation;Sensitivity table
Clean transactions feed price histories, a comparison model, an experiment design and a decision pack.
You can explain confounding, sample size and why you would not promise a revenue figure.
Bayesian decision analysis;Guardrail metrics
"""


def records():
    """Catalogue rows and their role and skill links."""
    rows, roles, skills = [], [], []
    split = lambda text, sep=";": [v.strip() for v in text.split(sep) if v.strip()]
    for block in DATA.strip().split("\n\n"):
        head, *lines = block.splitlines()
        key,title,family,level,hours,names,requires,develops,stack,alternatives,data = (v.strip() for v in head.split("|"))
        body = dict(zip(FIELDS,lines,strict=True))
        for name in ("functional","technical","extensions"):
            body[name] = split(body[name])
        body.update(stack=split(stack,","),alternatives=split(alternatives,","),
                    datasets=[dict(name=DATASETS[d][0],url=DATASETS[d][1]) for d in split(data,",")])
        rows.append(dict(key=key,title=title,family=family,level=level,hours=int(hours),data=body))
        roles += [dict(project=key,role=r) for r in split(names,",")]
        first = split(requires,",")
        skills += [dict(project=key,skill=s,kind="requires") for s in first]
        skills += [dict(project=key,skill=s,kind="develops") for s in split(develops,",") if s not in first]
    return rows, roles, skills


def seed(conn, tables):
    from sqlalchemy.dialects.postgresql import insert
    for name,rows in zip(("catalog","catalog_roles","catalog_skills"),records()):
        conn.execute(insert(tables[name]).values(rows).on_conflict_do_nothing())
