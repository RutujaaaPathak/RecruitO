# RecruitO

**RecruitO connects job search, skill development and hiring in one application.** Candidates can compare a resume with a vacancy, practise the skills they are missing and apply with a chosen resume. Companies can review applicants, run assessments, schedule interviews and manage offers. Administrators oversee accounts, recruitment activity and system health.

[Run locally](#run-locally) · [Explore the dashboards](#explore-the-dashboards) · [Understand the scores](#understand-the-scores) · [Run tests](#run-tests) · [Deploy](#deploy) · [Documentation](#documentation)

![RecruitO candidate dashboard in light mode](frontend/public/product/candidate-wide-light.webp)

## Explore the dashboards

### Candidate

| Area | What you can do |
| --- | --- |
| Profile and resumes | Maintain multiple resumes, check document quality, compare job requirements, tailor claims with evidence and choose the version submitted with each application. |
| Jobs and internships | Search, compare and save opportunities. Inspect why a role was recommended, review gaps and ask the career assistant for preparation guidance. |
| Career roadmap | Choose a role, target date, skills, schedule, language, learning format and budget. Review prerequisites, follow daily tasks and revisit earlier plan versions. |
| Learning resources | Explore curated documentation, tutorials, courses, videos and exercises. Bookmark, rate, complete or request alternatives. Optional YouTube discovery supplements the catalogue. |
| Knowledge and revision | Take topic quizzes, solve practical tasks, review mistakes and retry. Adaptive sessions update concept estimates, suggest revision and help plan the day. |
| Projects and evidence | Work through project milestones with a mentor, practise a viva, export portfolio text and link selected public GitHub repositories for evidence review. |
| Practice and assessments | Practise aptitude, technical questions, coding, HR and technical interviews. Complete assigned tests separately from personal practice. |
| Applications and offers | Track stages, respond to interview proposals, review offers and follow joining steps. Opt in to recruiter discovery if desired. |

**A first walkthrough:** choose a job, compare it with a resume and identify one missing skill. Open **Career Roadmap**, generate a plan and select **Learning resources** on a session. Use **Test Your Knowledge**, submit the answers and follow **Revision resources**. Marking a task complete records study progress. Graded answers supply separate evidence of mastery.

### Company

![RecruitO company dashboard in light mode](frontend/public/product/company-wide-light.webp)

1. **Prepare the workspace.** Maintain the company profile, manage hiring team membership and set up recruitment stages.
2. **Find candidates.** Publish jobs or internships, search profiles that opted into discovery, maintain talent pools and invite people to apply.
3. **Review applications.** Inspect the submitted resume, skill coverage and evidence. Compare applicants for a specific job and record structured relevance reviews separately from hiring decisions.
4. **Assess applicants.** Configure a test, review generated questions where supported, publish it, assign candidates and inspect submissions. Coding comparisons highlight matching regions for human review.
5. **Coordinate interviews.** Compare available time slots across participants, time zones, working hours and buffers. Manage multiple rounds, rescheduling, cancellations and scorecards.
6. **Complete hiring.** Record decisions, manage offers and joining, and follow recruitment activity through analytics.

### Administrator

- Manage candidate and company accounts, company approvals, job listings, applications and assessment activity.
- Review platform analytics, downloadable reports, alerts, settings and administrative audit history.
- Inspect ranking experiments, approval status, drift, fairness indicators, monitoring thresholds and incident history.
- Monitor scheduled data processing, dataset versions, quality alerts and recruitment metrics.
- Inspect coding job queues, worker availability and execution failures.

Account settings include notification preferences, authenticator-based two-factor authentication and account closure. Access to private records is checked by the API.

## Assessment and interview workflows

| Format | Interaction | Feedback and review |
| --- | --- | --- |
| Aptitude and technical | Timed questions, with optional adaptive selection where configured | Scoring, topic breakdowns and guidance. Adaptive estimates have separate calibration limits. |
| Coding / DSA | Enter Python, Java or C++, run visible examples and submit for hidden tests | Sandbox verdicts and test-case scoring. Practice history distinguishes independent solutions, hint use and viewed solutions. |
| HR and technical interviews | Answer interview questions, use camera and microphone where supported, inspect transcripts and retake spoken answers | Follow-up questions, evaluation, saved reports and improvement suggestions. |
| Roadmap knowledge checks | Select difficulty and answer conceptual, scenario, output and practical or coding questions | Review explanations, weak concepts, score changes and revision resources. |

Company assessment papers preserve question snapshots. Candidates receive their permitted feedback, while detailed company evaluation data stays restricted to authorized reviewers. Personal mock results are separate from employer assessments. A code similarity score calls for a reviewer to inspect evidence and common templates. It does not establish misconduct.

## Understand the scores

RecruitO answers several different questions. A high number in one report does not automatically translate into another.

| Signal | Interpretation |
| --- | --- |
| [ATS skill coverage](backend/app/services/match_score.py) | How much of the job's skill list is supported by resume wording? Required skills carry more weight than preferred or mentioned skills. Related tools or skills still being learned can earn partial credit. |
| [Semantic match](backend/app/services/semantic_matcher.py) | How similar are the meanings of the resume and job description? Local sentence embeddings use cosine similarity. Check the fallback indicator when the model is unavailable. |
| [Job recommendations](JOB_RECOMMENDATIONS.md) | Which open jobs should a candidate explore first? The ordering has its own reasons and is separate from the ATS calculation. |
| [Applicant ranking](backend/RANKING.md) | How do applicants compare for one job? The ranking workflow supports baselines, supervised experiments, explanations, version tracking and model approval. |
| [Skill verification](backend/SKILL_VERIFICATION.md) | What evidence supports a claimed skill? A resume mention alone cannot verify competence. Private practice evidence has different visibility from recruiter evidence. |
| [Learning estimates](ADAPTIVE_LEARNING.md) | What should the learner practise next? Graded evidence updates concept estimates through Bayesian Knowledge Tracing. SM-2 schedules revision. |
| [Adaptive assessment](backend/ADAPTIVE_ASSESSMENTS.md) | Which item should be selected next? Item Response Theory supports ability estimation and question selection, with fallback behavior when calibration evidence is limited. |

The ATS calculation is `100 × sum(weight × credit) / sum(weight)`. A job with no recognized requirements has no comparable skill score. For example, a fully matched required skill and an unmatched preferred skill give about 67% coverage when their weights are 1 and 0.5.

**Interpretation matters.** These signals do not guarantee selection or measure professional competence in isolation. Recruiters remain responsible for decisions. Synthetic benchmarks exercise the software and cannot establish real-world predictive accuracy or fairness.

## Architecture

```mermaid
flowchart LR
    UI["React dashboards"] --> API["FastAPI"]
    API --> DB[("PostgreSQL + pgvector")]
    API --> AI["Gemini / configured LLM"]
    API --> Local["Embeddings and speech transcription"]
    API --> Sandbox["Local Docker runner"]
    API -. "distributed mode" .-> Redis["Redis"]
    Redis -. "wake-ups" .-> Workers["Execution workers"]
    Workers --> DB
    Workers --> Boxes["Isolated Docker sandboxes"]
    Background["Background jobs"] --> DB
```

| Layer | Main components |
| --- | --- |
| Web | React, TypeScript, Vite, Tailwind CSS, React Router, Recharts |
| API and identity | FastAPI, Pydantic, SQLAlchemy, JWT authentication, role and ownership checks |
| Storage | PostgreSQL, pgvector, Alembic migrations and application file storage |
| AI and ML | Gemini, configurable Ollama or OpenAI-compatible providers, Sentence Transformers, retrieval-augmented generation, faster-whisper and optional ranking dependencies |
| Execution and operations | Docker, optional Redis and workers, Prometheus, Grafana and Caddy |

PostgreSQL stores the durable execution jobs and results. Redis supports coordination in distributed mode. See [System design](SYSTEM_DESIGN.md) for trade-offs and [Distributed execution](DISTRIBUTED_EXECUTION.md) for worker configuration.

<details>
<summary>Repository layout</summary>

```text
RecruitO/
├── backend/
│   ├── app/
│   │   ├── main.py           FastAPI application and route registration
│   │   ├── routes/           HTTP endpoints and access checks
│   │   ├── services/         Recruitment, learning, AI and scoring logic
│   │   ├── execution/        Code execution jobs and worker coordination
│   │   └── models.py         Database mappings
│   ├── alembic/versions/     Schema revisions and catalogue seeds
│   ├── docker/               API, worker and code runner images
│   ├── tests/                Unit, workflow, browser and load tests
│   └── qa_recruitment_data.py  Isolated PostgreSQL test launcher
├── frontend/
│   ├── src/pages/            Candidate, company and admin screens
│   ├── src/components/       Shared interface components
│   ├── src/lib/              API client and browser utilities
│   └── public/product/       Dashboard previews
└── infra/                    Local orchestration, monitoring and production stack
```

</details>

## Run locally

These PowerShell instructions assume a Windows checkout. Start in the repository root. **Already configured?** Go to [Start the application](#start-the-application). Keep the existing environment file and database.

### First-time setup

Use Python 3.13 and Node.js 24 with npm to match the deployment images. Install PostgreSQL 17 with the **pgvector** extension available on the server. Docker Desktop with Linux containers is needed for sandboxed programming tasks. Allow disk space for model downloads and Docker images.

```powershell
git clone https://github.com/RutujaaaPathak/RecruitO.git
Set-Location RecruitO
Set-Location backend
py -3.13 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
Set-Location ..\frontend
npm.cmd ci
Set-Location ..
```

Use the package lock in **frontend/**. For supervised ranking experiments, install the additional dependencies in [requirements-ranking.txt](backend/requirements-ranking.txt) as described in the [ranking guide](backend/RANKING.md).

### Configure the backend

Edit the local `backend/.env` using [the template](backend/.env.example) as a starting point. Replace placeholders. Some optional integrations require adding keys to the file.

| Setting | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection URL for the intended database. Use a dedicated development database and role. |
| `SECRET_KEY` | Required JWT signing secret. Generate a unique, random value of at least 32 characters. Keep it stable across API instances. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Used by the optional first-admin seed command. Use a unique password. |
| `EMAIL_ADDRESS`, `EMAIL_PASSWORD` | SMTP credentials for verification codes and account recovery. Use a test mailbox during development. |
| `CORS_ORIGINS` | Comma-separated browser origins. Include the exact protocol, hostname and port used by the frontend. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Gemini-enabled generation. Set a model available to your Google project. Quotas and feature-specific fallbacks vary. |
| `AI_PROVIDER` | Choose `ollama` with `OLLAMA_BASE_URL` and `OLLAMA_MODEL`, or `openai_compatible` with `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` for the shared provider. |
| `YOUTUBE_API_KEY` | Optional YouTube Data API discovery. Curated resources remain accessible without a key. |
| `RECRUITO_ML_EMAIL` | Keep `off` to disable ML incident emails. This setting does not disable account verification emails. |

Keep credentials out of Git, screenshots, test fixtures and browser code. Values prefixed with `VITE_` are visible to browsers. Use `VITE_API_URL` only for the public API address when overriding the development default or the production `/api` path.

### Initialize a new database

Create an **empty** database and a role with the permissions needed for schema creation. Ensure the server has pgvector installed and either enable `vector` in the target database or allow the migration role to enable it. Confirm that `DATABASE_URL` points to this new database.

```powershell
Set-Location backend
.\venv\Scripts\python.exe -m alembic heads
.\venv\Scripts\python.exe -m alembic upgrade head
# Optional, after configuring the first administrator
.\venv\Scripts\python.exe -m app.seed_admin
Set-Location ..
```

**Existing installation:** compare `alembic current` with `alembic heads` from the backend directory using the virtual environment. Review pending migrations, obtain approval and verify a backup before upgrading. A server start can create missing tables on an unversioned database. Use the migration chain for catalogue seeds and schema changes.

### Start the application

Open two terminals at the repository root. Start PostgreSQL first.

**Terminal 1 — FastAPI**

```powershell
Set-Location backend
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — React**

```powershell
Set-Location frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

| Local endpoint | What to check |
| --- | --- |
| [RecruitO](http://127.0.0.1:5173/) | Landing page, sign-in and role-specific dashboards |
| [OpenAPI documentation](http://127.0.0.1:8000/docs) | Available routes, request schemas and authorization requirements |
| [Liveness](http://127.0.0.1:8000/health/live) | API process responds |
| [Readiness](http://127.0.0.1:8000/health/ready) | Inspect the response body for database, worker or migration issues. A degraded service may still return HTTP 200. |

Use Ctrl+C in each terminal to stop the development servers. The first model-backed request may take longer while weights load.

### Enable coding and interview features

For local code execution, start Docker and build the existing runner from the repository root.

```powershell
docker build -t recruito-code-runner:latest ./backend/docker/code-runner
```

For distributed grading, follow the [worker startup guide](DISTRIBUTED_EXECUTION.md). The supplied PowerShell scripts use the database configured in the backend. Check the target before starting workers.

For spoken interviews, use a browser with microphone and camera permissions on a loopback address or HTTPS. Check the input device, preview and live transcript before submitting. Model availability and browser permissions can affect transcription.

## Run tests

The Windows QA launcher uses PostgreSQL 17 tools and a temporary cluster. Install pgvector for that PostgreSQL installation. Run one suite per invocation from **backend/** using synthetic data. Review optional live-provider and load-test flags before using them because they can consume quota or significant machine resources.

```powershell
.\venv\Scripts\python.exe -B qa_recruitment_data.py --help
.\venv\Scripts\python.exe -B qa_recruitment_data.py --roadmap
.\venv\Scripts\python.exe -B qa_recruitment_data.py --learning
.\venv\Scripts\python.exe -B qa_recruitment_data.py --hiring
```

Other suites include `--resumes`, `--projects`, `--discovery`, `--schedule`, `--adaptive`, `--similarity` and `--execution`. See the linked feature guides for browser, Docker and model prerequisites.

From **frontend/**, check linting and compile the production bundle.

```powershell
npm.cmd run lint
npm.cmd run build
npm.cmd run preview
```

The build writes to `frontend/dist/`. Preview serves the built files. An API proxy or a build-time `VITE_API_URL` is needed for API calls outside the supplied production stack.

## Deploy

The [deployment guide](DEPLOYMENT.md) describes the [single-server Docker Compose stack](infra/production/compose.yml). Caddy serves the web app over HTTPS and forwards API requests. Separate services handle migrations, API traffic, workers, immediate code execution, PostgreSQL and Redis.

Before accepting real users:

- Review the migration service. It upgrades the database and seeds the first administrator on startup. Back up the database and persistent files, then test restoration separately.
- Use fresh production secrets. Rotate any credential that has appeared in tracked files or Git history. Keep the database, Redis and Docker control interfaces private.
- Configure HTTPS, allowed origins, email delivery, AI quotas and monitoring. Test camera permissions and sandbox isolation on the target host.
- Set `CONTACT_EMAIL` for the privacy page at `/privacy`, and have its text checked for your country. Verify role access with separate candidate, company and administrator accounts.
- Paid plans are shown as coming soon. Payment collection and paid subscription enforcement are not implemented.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| API refuses to start | Verify the virtual environment, database address and signing secret. Check for a placeholder or a key shorter than 32 characters. |
| Missing tables or empty catalogues | Compare the connected database revision with the code's migration head. Review migration history before changing the database. |
| Browser reports a failed request | Confirm the API is live, verify the frontend API URL and match the exact browser origin in `CORS_ORIGINS`. |
| No verification code | Check the test mailbox, SMTP configuration and provider restrictions. |
| AI generation fails or falls back | Check provider choice, model access, network connectivity and quota. For Ollama, check that the local service can load the chosen model. |
| Code stays queued | Check Docker, the runner image and worker health. In distributed mode inspect Redis and execution jobs. |
| Video or audio is unavailable | Check browser and operating-system permissions, the active device and the secure origin. |

## Documentation

| Area | Guides |
| --- | --- |
| Candidate matching | [Resume intelligence](RESUME_INTELLIGENCE.md) · [Job recommendations](JOB_RECOMMENDATIONS.md) · [Talent discovery](CANDIDATE_DISCOVERY.md) |
| Learning | [Career roadmap](CAREER_ROADMAP.md) · [Adaptive learning](ADAPTIVE_LEARNING.md) · [Roadmap load tests](CAREER_ROADMAP_LOAD.md) |
| Practical evidence | [Project mentor](PROJECT_MENTOR.md) · [GitHub evidence](GITHUB_SKILL_VERIFICATION.md) · [Skill verification](backend/SKILL_VERIFICATION.md) |
| Hiring | [Recruitment pipeline](RECRUITMENT_PIPELINE.md) · [Scheduling](INTERVIEW_SCHEDULING.md) · [Scheduling internals](backend/INTERVIEW_SCHEDULING.md) |
| Assessments | [Adaptive assessments](backend/ADAPTIVE_ASSESSMENTS.md) · [Similarity audit](backend/similarity_verified/audit.md) · [Benchmark comparison](backend/similarity_blind_v7_final/comparison.md) |
| ML and data | [Reviewer labels](backend/RELEVANCE_REVIEW.md) · [Ranking](backend/RANKING.md) · [Fairness](backend/FAIRNESS.md) · [Monitoring](backend/ML_MONITORING.md) · [Data pipelines](backend/RECRUITMENT_DATA.md) |
| Engineering | [Design system](frontend/DESIGN_SYSTEM.md) · [Architecture](SYSTEM_DESIGN.md) · [Code execution](DISTRIBUTED_EXECUTION.md) · [Performance measurements](PERFORMANCE_BENCHMARKS.md) · [Deployment](DEPLOYMENT.md) |

## Contributors

- Rutuja Pathak
- Shrey Ruparel

## License

RecruitO was created for education and learning. This repository does not currently include a standalone software license. Contact the contributors before redistributing the code.
