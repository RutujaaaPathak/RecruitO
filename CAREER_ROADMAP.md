# Career Roadmap & Personalized Learning • Phase 1

Candidate navigation: Dashboard → Career Roadmap, /dashboard/career-roadmap. Sign in as a candidate. Choose New goal, confirm or exclude claims and add current skills. Save the goal to inspect the analysis. Generation is separate. Editing a goal does not silently replace its schedule. Regeneration requires confirmation. Use the history selector to view earlier versions. Archive is read-only and does not delete anything.

## Architecture and files

New files under backend:

- app/roadmap_schema_v1.py and app/roadmap_catalog_v1.py contain the initial relational schema and reviewed curriculum inputs. Treat them as migration dependencies and introduce new revisions for future changes.
- alembic/versions/0031_career_roadmap.py adds the tables and seeds the catalogue from 0030_code_review. The insert uses PostgreSQL ON CONFLICT DO NOTHING. Reapplying the seed does not overwrite rows. The migration intentionally refuses destructive downgrade.
- app/services/roadmap_analysis.py uses profile skills, the text of the default resume version (or the latest upload), existing ATS gap and evidence services, finished personal practice and eligible job tags.
- app/services/roadmap_schedule.py contains prerequisite validation, ordering, time budgets and progress calculations.
- app/services/roadmap_coach.py uses the configured Gemini-first provider factory and a bounded Pydantic response schema.
- app/services/roadmap.py manages ownership, saves versions, carries work and builds task descriptions.
- app/routes/roadmap.py exposes private candidate APIs. tests/test_roadmap.py covers algorithms, provider errors, API, migration, database and optional browser checks.

The new frontend/src/pages/user_dashboard/CareerRoadmap.tsx uses the existing dashboard shell, authenticated API client, shared Button component and Tailwind dark styles. Existing files changed were backend/app/main.py, backend/app/models.py, backend/qa_recruitment_data.py, frontend/src/App.tsx and frontend/src/pages/user_dashboard/DashboardLayout.tsx. No new runtime package is required.

## Storage and authorization

- career_roles (13 named paths plus Custom) and career_skills (53 topics) are linked through career_role_skills (186 initial importance assignments). career_prerequisites holds 44 directed edges. Learning hours are curriculum estimates.
- users → career_goals → career_plans → career_milestones → career_tasks. One user may own multiple goals. Settings and evidence snapshots use JSON so old plans retain their context. Milestones freeze topic metadata. Task rows store minutes, day, sequence, progress state and update time. No copies of uploaded documents, questions or answers are stored by the planner.
- Candidate authorization uses RoleChecker(["user"]) and the existing authenticated user dependency. All object lookups start at a user-owned goal. The current version alone accepts writes. A goal row lock, expected revision, previous version pointer and unique version constraint protect generation. A competing request can receive HTTP 409. Refresh the current goal before retrying.
- Self-reported claims, resume text matches and practice evidence are separate. Unchecking a claim excludes it from this goal without mutating the account. A user cannot mark a skill verified by completing the plan. Company question papers, answers, private notes and employer scoring paths are excluded.
- AI coaching is optional. Only allowlisted topic, role or generic custom label, gap category and preset preferences can be sent. No objective, free-form technologies, company names, identity, raw resume, transcripts or numeric account results are sent. Custom topics use local coaching. Timeout, quota, malformed responses and configuration failures fall back to local exercises. The model cannot change the order, duration, progress or gap status.

## HTTP API

All routes require a candidate bearer token. Responses are private and no-store.

| Method | Route | Purpose |
|---|---|---|
| GET | /career/roles | Catalogue and career options |
| GET | /career/profile | Detected claims, evidence and scored practice summary |
| GET, POST | /career/goals | List goals including archives, or create |
| PUT | /career/goals/{gid} | Edit with revision |
| POST | /career/goals/{gid}/archive | Archive |
| GET | /career/goals/{gid}/analysis | Recompute current requirements and gaps |
| GET, POST | /career/goals/{gid}/plans | List history or generate with revision and optional previous plan ID |
| GET | /career/goals/{gid}/plans/{pid} | Retrieve the saved snapshot, tasks and progress |
| PATCH | /career/goals/{gid}/plans/{pid}/tasks/{tid} | Set pending, in_progress or completed |

## Planning rules

1. Match at most 200 recent open non-expired listings from approved companies with the role phrase in their title. Only posts with recognized catalogue tags count. Demand weighting starts with three posts. Supplement a skill if it occurs in at least two and at least a third of those posts. These counts describe local RecruitO listings only.
2. Verified practice is demonstrated. Partial or weak practice calls for improvement. Untested claims require verification. No matching evidence is missing. Optional advanced subjects are excluded unless selected. A scored aptitude average below 60 adds quantitative preparation. A low interview average adds interview time. Practice results are task-specific, not a measure of professional mastery.
3. Expand prerequisites. Order by Kahn's topological sort with a max-priority heap and alphabetical ties. Portfolio follows scheduled skills. Interview preparation follows portfolio. Unknown dependencies and cycles are rejected. Complexity is O(E + V log V) excluding data collection and calendar expansion.
4. Priority = 10 × importance + 5 × gap urgency + 3 × direct dependents + 10 × local posting fraction − estimated minutes / 240. Importance ranges from 1 to 5. Urgency is 4 for improvement, 3 missing, 2 verification, 0 demonstrated and −1 optional. This is a planning heuristic, not a probability.
5. Base hours × experience multiplier (1.2 beginner, 1 intermediate, 0.9 experienced) × gap factor (1 missing or optional, 0.8 improve, 0.55 verify, 0.2 demonstrated), rounded up to half-hours. Milestones and quantitative practice keep fixed hours. Reinforcement adds four hours. Tasks use at most 60 minutes and never exceed daily capacity.
6. Day one is the UTC generation date. The first selected number of days in each seven-day block are study days. Target date is inclusive. Shortfall is remaining minutes minus available minutes, floored at zero. The generator continues past an infeasible target and reports the feasible finish. It does not shorten lessons to fit.
7. Progress is completed minutes divided by scheduled minutes, rounded down to a whole percentage. On regeneration for the same role, completed minutes are credited by matching topic up to the new allocation. Started sessions resume before pending work, in order, up to the remaining topic budget. A smaller daily budget can split an active session without adding completion credit. Prior versions and carried credits are read-only. Task descriptions derive from the saved topic, sequence and goal.

## Running locally

Use separate PowerShell terminals in the original checkout. The local database is already at 0031. For another database, verify revision 0030 and create and verify a backup before running the upgrade with authorization.

```powershell
cd C:\Users\Rutuja\Desktop\Recruito\RecruitO\backend
.\venv\Scripts\python.exe -m alembic current
# Only on an approved and backed-up database still at 0030
# .\venv\Scripts\python.exe -m alembic upgrade 0031_career_roadmap
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
cd C:\Users\Rutuja\Desktop\Recruito\RecruitO\frontend
npm.cmd run build
npm.cmd run dev
```

## Isolated verification

PostgreSQL 17 and pgvector are used by the existing disposable loopback launcher. It creates the pre-0031 schema using SQLAlchemy metadata, stamps 0030 in the temporary cluster and exercises the actual 0031 upgrade. It does not replay migrations 0001–0030. The optional browser test uses the built frontend, existing Playwright test tools and Edge.

```powershell
cd C:\Users\Rutuja\Desktop\Recruito\RecruitO\backend
.\venv\Scripts\python.exe -B qa_recruitment_data.py --roadmap
# Optional browser run on this workstation after building frontend
$env:PYTHONPATH="$env:TEMP\recruito-review-qa-tools"
$env:ROADMAP_BROWSER="1"
.\venv\Scripts\python.exe -B qa_recruitment_data.py --roadmap
```

The final browser-enabled run passed 21 tests including the related skill-gap and skill-verification suites. Two deprecation warnings come from Starlette's test client and an existing UTC call in test_skill_verification.py. The browser check used a synthetic login, desktop creation, progress after reload, a 390-pixel viewport, regeneration and read-only history. Live provider validation used a separate synthetic Data Analyst/SQL request. No personal data was sent.

## Phase 2 learning resources

After generating a plan, open Learning resources on a daily session or Topic resources under a skill in the Skills panel. Saved resources lists your bookmarks. Use Show alternatives for the next three matches. Completion and ratings follow a resource within a topic across versions. Neither action changes study hours or verified skills.

Revision `0032_learning_resources` adds five tables. Only upgrade another environment after approval and backup, using `.\\venv\\Scripts\\python.exe -m alembic upgrade 0032_learning_resources` from backend. Restart the API and rebuild or restart the frontend with the commands above. No new packages are needed.

- The catalogue contains 82 checked external links across 53 skills plus four local exercise patterns. Unknown technologies use local practice. Duration is a suggested study block. Levels and quality are editorial estimates. All current materials are free to read or watch. Paid preferences fall back to free materials. External labs, certifications or cloud usage may have separate costs.
- Candidate-only POST `/career/goals/{gid}/plans/{pid}/resources` accepts topic, optional task ID and zero-based page. PATCH `/career/resources/{rid}` accepts bookmarked, completed and rating (1 to 5). GET `/career/resources/saved` returns bookmarks.
- Topic links restrict retrieval. The local ranking combines cosine similarity (21%), keyword overlap (12%), editorial quality (13%), level (13%), format (15%), language (16%) and time fit (10%), plus bonuses for curated matches, budget and practice intent. Without local embeddings, keyword overlap replaces the cosine contribution. Scores are ordering signals only.
- Optional `YOUTUBE_API_KEY` uses YouTube Data API v3 search and public video/playlist metadata. Restrict the server key to that API. Only catalogue topics and preset language codes enter searches. Results are cached for 24 hours. Empty results or failures retry after 15 minutes. Without a key, curated videos and playlists still work. Regional availability can vary.
- Opt-in coaching uses the existing Gemini configuration and retrieved public resource metadata. No free-form profile fields enter generation. Stable explanations are cached for seven days. Local reasons remain when generation fails or is disabled. Dynamic video titles are excluded from prompts.
- The isolated test command above now migrates through 0032 and checks resource access, persistence, ranking, fallback and simulated YouTube responses. Set ROADMAP_BROWSER=1 as above for the browser flow. Live discovery requires a separate key.

### Evidence-based resources (revision `0035_resource_details`)

This section replaces the catalogue size, ranking, coaching and test notes above.

- **Catalogue.** `resource_catalog_v1.py` holds 430 links (348 new) covering all 216 concepts. Titles, providers and page context come from the fetched pages, checked on 25 Dec 2026. Levels, concept tags and study time are editorial. Sites that refused the check were left out.
- **Duration.** Video length is the runtime YouTube publishes. Playlists show "Not published". Suggested study time is separate.
- **Ranking.** `resource_match.py` adds a concept score to the preference score: weak estimate, mistakes in the last 30 days, due revision, the session objective, and the concept or quiz the candidate opened, which always comes first. Weak concepts step the level down and strong ones step it up. Completed and poorly rated items move down. Candidates without answers start with broad material.
- **Reasons.** Computed from the candidate's records and stored with the recommendation. "Explain with AI" appears when the goal allows AI, and sends those reasons only on click. Replies with a link or a figure missing from the evidence are dropped.
- **API.** The resources POST also accepts `kind` (videos, documentation, tutorials, exercises), `seen` (recommendation IDs already shown) and `explain` (up to three IDs).
- **Live YouTube search** is off until `YOUTUBE_API_KEY` is set. Its results are labelled "Found on YouTube, not reviewed". Nothing re-checks links automatically.
- **Upgrade** after a verified backup: `.\venv\Scripts\python.exe -m alembic upgrade 0035_resource_details` from backend. The current code requires this revision.
- **Tests** run with `--learning` and `--roadmap`. `tests/test_learning_resources.py` checks every concept without a database.

## Phase 3 knowledge checks

Open **Test Your Knowledge** on a scheduled topic or daily task. Choose Beginner, Intermediate or Advanced. The default reflects the plan level. Each topic has one open quiz per plan version, shared across its task buttons. Opening the panel again resumes that paper. Only submitted responses persist. Finish an open quiz before regenerating or archiving a plan. Use the history to inspect earlier submissions, then open Revision resources for Phase 2 recommendations informed by weak concepts.

### Assessment design

- The four equally weighted slots cover a concept, scenario, output prediction and a practical or programming exercise. Non-coding tasks check a final integer, not the process or uploaded work. A general validation exercise is clearly marked for unlisted custom technologies and excluded from mastery.
- Enable AI in goal settings and generate a plan to use the configured Gemini provider. The knowledge bank retrieves Phase 2 resources using existing local semantic and keyword ranking. Grounding uses public catalogue objectives, concept cards, resource titles and local exercise instructions. It also supplies preset preferences, the session number and recent question prompts. It does not fetch external article bodies or video transcripts. No resumes, raw answers, custom objectives or confidential company results enter generation.
- The existing MCQ validator checks each generated item. Failed items retain local alternatives. Recent prompts discourage repeats. Reuse remains possible with a finite catalogue, especially offline. Generated answer correctness needs subject review for high-stakes use.
- Python, Java, C++ and Algorithms milestones include array programming challenges. The existing Docker runner accepts Python, Java Main and C++ with standard input. Run samples exposes only visible test results. Final grading uses two visible and five hidden cases. A runner failure leaves the quiz open. Reference solutions are in Python.

### Results and storage

The server grades a frozen paper. Each correct response earns 100 on its item, a blank earns zero and code receives the rounded percentage of cases passed. The topic score is the four-item mean rounded to one decimal. History shows percentage-point differences across attempts, including changes in difficulty. Mastery is the mean of the last five eligible scores for that goal and skill across plan versions, each multiplied by 0.70, 0.85 or 1.00 for increasing difficulty. It is a practice indicator, not a calibrated ability measure. Completion hours, recruiter assessments and skill verification remain independent. These fixed quizzes do not adapt. Phases 4 and 5 use their graded answers as evidence but do not change this score.

Revision `0033_knowledge_attempts` adds `career_knowledge_attempts` with a partial unique index on open milestones. Access follows the authenticated candidate's goal, plan and milestone. Submission locks the attempt and returns the existing report on a retry. Before submission only public question fields and sample cases leave the server. Stored code, answers and private snapshots require the same backup and retention protections as other personal records.

- GET `/career/goals/{gid}/plans/{pid}/knowledge?topic=SQL` returns the active paper, submitted history and mastery.
- POST to the same path with topic, optional task and difficulty starts or resumes a quiz.
- POST `/career/knowledge/{rid}/sample` takes language and code. POST `/career/knowledge/{rid}/submit` additionally takes four answers, using zero-based choice indices, integers or null. Use null for the coding slot.
- Phase 2 resource queries accept an optional submitted attempt ID from that candidate's goal and topic.

### Reproduction

Only upgrade additional databases after approval and a verified backup. From the backend directory the migration target is `0035_resource_details`, which the current code requires. Restart the backend and frontend using the commands above. No new key or package is needed. For the isolated browser test build the frontend first, start Docker Desktop with the existing RecruitO runner image and use the Playwright tools described above.

```powershell
$env:ROADMAP_BROWSER="1"
$env:ROADMAP_DOCKER="1"
.\venv\Scripts\python.exe -B qa_recruitment_data.py --roadmap
```

The isolated suite now runs through 0033. The browser and Docker run passed 29 tests with two warnings. A separate synthetic SQL provider check accepted three generated items. Python references passed Docker checks for all three levels. Java and C++ beginner smoke tests each passed seven cases.

## Phases 4 and 5 adaptive learning and retention

Revision `0034_adaptive_learning` adds concept-level knowledge tracing, adaptive practice, spaced repetition, weakness detection, a daily study plan, roadmap change previews, learning analytics and an evidence-based coach. The page now has Overview, My Roadmap, Today's Plan, Adaptive Practice, Revision Center and Learning Analytics sections. See [ADAPTIVE_LEARNING.md](ADAPTIVE_LEARNING.md) for the mathematics, API, evaluation and limits.

Missed days can now be rescheduled from Roadmap changes. Completed sessions and earlier versions are preserved. Run the isolated checks with `qa_recruitment_data.py --learning`.

## Phase 1 limits and next steps (historical)

This phase does not deliver course links, adaptive quizzes, a learning-resource index or external skill credentials. An unknown custom role uses the general template and selected technologies. Unknown technologies receive an eight-hour introductory estimate. Catalogue descriptions and the core UI are English. Language and cost preferences guide coaching, not verified resource availability. Weekly time blocks do not support specific weekdays, holidays or rescheduling missed days. The design is suitable for functional evaluation. High-volume concurrent generation, accessibility audits and long-term retention policies need separate review. Phase 2 should map curated resources to the existing skill keys with language, budget, accessibility and licensing metadata and collect learner feedback to refine effort estimates.

## Phases 6 and 7 projects and practical evidence

Revision `0036_project_mentor` adds project recommendations, a guided workspace, the mentor, GitHub analysis, a technical viva and portfolio export. It is the current migration target, and only the Projects pages need it. The Portfolio project milestone links to Projects. See [PROJECT_MENTOR.md](PROJECT_MENTOR.md) and [GITHUB_SKILL_VERIFICATION.md](GITHUB_SKILL_VERIFICATION.md).
