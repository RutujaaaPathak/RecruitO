# Project mentor

Candidates choose a project that fits their goal, work through milestones, ask a mentor, take a viva and export portfolio text. GitHub analysis and skill evidence are described in [GITHUB_SKILL_VERIFICATION.md](GITHUB_SKILL_VERIFICATION.md).

The page is **Projects** in the candidate sidebar (`/dashboard/projects`). It needs database revision `0036_project_mentor`. Until that revision is applied, the page says so and the rest of RecruitO works as before.

## Architecture

```text
React  pages/user_dashboard/projects/*
  | JSON, bearer token
FastAPI  routes/projects.py            thin: validation, ownership, status codes
  |
services  project_match  ranking          project_review  milestone rubric
          projects       workspace        mentor          agent loop and tools
          project_index  retrieval        viva            questions and marks
          project_report evaluation, portfolio            project_jobs  queue
  |
PostgreSQL + pgvector    existing roadmap, knowledge, revision and assessment tables are read, not copied
```

One extra worker thread in the API process runs mentor sessions and repository analyses from the `project_jobs` table. There is no Redis, Celery or agent framework.

Reused parts: career goals and plans, knowledge estimates, Revision Center, learning resources, skill verification, the local interview grader, the local MiniLM embedding model and the configured AI provider.

## Workflow

1. A career goal and its roadmap lead to **Recommended**. A candidate can save, start, ask for alternatives or describe a custom project.
2. Starting creates milestones from the template of the project type. Later milestones are locked until earlier ones are demonstrated or marked done.
3. The candidate submits an explanation, a snippet, notes, results or repository files. The rubric returns a review.
4. The mentor plans, reviews, answers and suggests. Suggestions wait for approval.
5. The viva asks about the candidate's own code or plan.
6. The evaluation and portfolio are built from stored evidence.

**Self-reported and demonstrated progress are separate everywhere.** Marking a milestone done unlocks the next one but never counts as evidence. The career roadmap links to Projects, and time spent is still recorded there by the candidate.

## Recommendation

37 curated projects in 12 types are stored with roles, prerequisites and skills. The score is a weighted sum of six parts between 0 and 1.

| Part | Weight | Calculation |
|---|---|---|
| Career relevance | 0.25 | 1 if the project lists the role, otherwise weighted skill overlap up to 0.8 |
| Skill gaps covered | 0.25 | mean of importance x (1 - known) over the skills it develops, divided by 0.7 |
| Readiness | 0.20 | mean of min(1, known / 0.6) over prerequisites |
| Level and new skills | 0.10 | half level distance, half share of skills that are still new |
| Objective match | 0.10 | embedding similarity, with preferred technologies as half when given |
| Available time | 0.10 | hours left before the target date / estimated hours, up to 1 |

`known` uses the best source available: a knowledge estimate, assessment status, completed study, a claim (0.5) or nothing (0.15). A prerequisite below 0.4 is unmet.

The list is built greedily. A stretch project loses 0.04 and a repeated type loses 0.03. The first item is a project for the chosen role that is not a stretch, when one exists. For that reason the first match value can be lower than the second. All parts are shown to the candidate.

The optional AI line suggests an angle. It cannot change the ranking.

## Milestone review

Each requirement needs either code or a written explanation.

- **Code requirement:** a real implementation demonstrates it. Use without an implementation, unknown authorship, or a description without code is partial. Imports alone are missing.
- **Written requirement:** the text must cover every expected idea in proper sentences. Keyword lists, unfinished work ("I will add tests") and very short text are rejected.
- Hard-coded secrets, SQL injection patterns, dynamic code execution and likely data leakage give "Needs improvement".

The optional AI comment is stored next to the review and never changes it.

## Mentor agent

The agent is a bounded state machine. **Objective -> valid tools -> one tool -> saved result -> repeat.**

```text
queued -> running -> done
             |  \--> waiting   a suggestion needs a decision, then done
             |  \--> failed    a required tool failed after retries
             \-----> stopped   the candidate stopped it
```

`options(state)` returns the tools that make sense for what is known so far, so the path depends on results: missing requirements lead to a code search, gaps lead to resources, and only then to a practice task. With AI allowed, a model may pick among those tools or finish. It can never call anything else, and its choice is validated.

| Tool | Reads |
|---|---|
| `retrieve_project_requirements`, `suggest_next_milestone`, `evaluate_milestone` | plan, submissions, rubric |
| `get_candidate_skills`, `get_knowledge_estimates`, `get_learning_progress`, `identify_skill_gaps` | existing skill and learning services |
| `inspect_repository`, `retrieve_code_evidence` | stored analysis and index |
| `retrieve_learning_resources` | existing resource catalogue |
| `generate_practice_task` | creates a suggestion only |
| `generate_viva_questions`, `generate_project_report` | evidence of this project |

Limits: 10 steps, 4 AI calls, 60 seconds, 2 retries for temporary errors. Every step is saved before the next one, so another worker resumes a session after a crash. Ownership is checked again before each tool. The page shows the tools and their results, not private model reasoning.

Suggestions can add a practice task, a Revision Center item or a skill to the career goal. Each applies once, after approval.

## Project search (RAG)

- **Chunks:** requirements, milestones, submissions, reviews, evidence notes, and code by function or class. Code is stored only for repositories where the candidate allowed it.
- **Filter first:** user and project are part of the SQL condition, so other candidates' rows are never ranked.
- **Two rankings:** cosine distance on 384-dimension MiniLM vectors and BM25 with split camelCase and snake_case names. An exact function or file name gets a strong boost.
- **Fusion:** reciprocal rank fusion, `sum(1 / (60 + rank))`. One kind of source fills at most half of the results.
- **Answer:** without AI, the relevant places are listed with file, lines and commit. With AI, a worded answer is kept only if it cites supplied passages and contains no new number or link.

Text in repositories and submissions is treated as data. It cannot add tools, change marks or approve suggestions.

## Technical viva

Eight main questions and up to three follow-ups come from 52 reviewed questions. The choice prefers topics with evidence in the project, unused categories, and harder questions after strong answers. A new attempt avoids the previous questions while others remain.

Most questions have three private reference points: core fact, reason, and how to check. The local language inference model decides whether the answer supports each point, with weights 4, 3 and 3. Six criteria are reported separately: correctness, implementation, reasoning, explanation, limitations and justification. Only correctness gives the mark. If no point is recognized, the wording criteria stay "Not assessed", because fluent text about another subject is not reasoning.

Weak topics become suggested revisions. There is no emotion, accent or personality analysis.

## Evaluation and portfolio

The evaluation has nine areas: requirements, implementation, organization, testing, documentation, skill evidence, problem-solving, explanation and maintainability. Implementation checks depend on the project type. Each check is met, not met or unknown, with its source. An area with only unknown checks shows "Not assessed". There is no total score.

Each portfolio statement is marked "Evidence", "Not verified" or "Plan or suggestion". Accuracy, user numbers, deployment and business impact are never written, because nothing here can verify them. Candidates can edit every section, and edited text is marked as their own. Exports are DOCX and Markdown. PDF export is not built, but a DOCX file can be saved as PDF in Word.

## Database

Revision `0036_project_mentor` adds 25 tables and changes no existing table.

| Group | Tables |
|---|---|
| Library | `project_catalog`, `project_catalog_roles`, `project_catalog_skills` |
| Workspace | `candidate_projects`, `project_recommendations`, `project_milestones`, `project_milestone_links`, `project_submissions` |
| GitHub | `github_connections`, `github_challenges`, `github_cache`, `project_repositories`, `repository_analyses`, `repository_files`, `code_evidence` |
| Mentor | `mentor_sessions`, `mentor_steps`, `project_proposals`, `project_messages`, `project_jobs`, `project_chunks` |
| Results | `project_vivas`, `project_viva_questions`, `project_reports`, `practical_skill_evidence` |

Foreign keys cascade from the user and the project. Unique constraints and row locks make starts, submissions, approvals and jobs safe to repeat. Deleting a candidate account removes all of these rows.

## API

All paths start with `/projects` and need a candidate token.

| Path | Purpose |
|---|---|
| `GET /`, `GET /library`, `GET/POST /recommendations` | list, options, matching |
| `POST /start`, `POST /custom`, `GET /{id}` | create and open |
| `PUT /{id}/status`, `PUT /{id}/ai`, `PUT /{id}/milestones/{mid}`, `.../tasks/{n}` | candidate choices |
| `GET/POST /{id}/milestones/{mid}/submissions` | review; `request` makes a repeat return the first result |
| `GET/POST /{id}/mentor`, `GET .../{session}`, `POST .../{session}/stop`, `POST /{id}/proposals/{n}` | agent |
| `GET/POST /{id}/vivas`, `GET .../{viva}`, `POST .../answers`, `POST .../finish` | viva |
| `GET/POST /{id}/evaluation`, `GET/POST/PUT /{id}/portfolio`, `GET /{id}/portfolio/{docx or md}` | reports |
| `GET /skills`, `/github/...` | see the other document |

## Privacy

- AI use is off for each project until the candidate allows it. Repository code needs a second permission for each repository.
- With AI off, everything runs on the RecruitO server.
- Practical evidence, vivas and mentor messages are private to the candidate. Recruiter pages do not show them.

## Set up

Back up the database first. From `backend`:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
.\venv\Scripts\python.exe -m alembic upgrade 0036_project_mentor
```

Then restart the backend. No new key is required.

## Tests and measurements

```powershell
.\venv\Scripts\python.exe -B qa_recruitment_data.py --projects
```

```powershell
.\venv\Scripts\python.exe -B -m pytest -q -s tests/test_project_analysis.py -p no:cacheprovider
```

The first command creates a temporary database and a synthetic GitHub. Set `PROJECTS_BROWSER=1` to include the browser test, which needs a production build, Edge and Playwright on `PYTHONPATH`.

Measured on 25 Dec 2026. **These sets are small, synthetic and written during development. They are not production results.**

| Retrieval, 20 questions, 10 files | Recall@1 | Recall@3 | Recall@5 | MRR@5 |
|---|---|---|---|---|
| Keyword | 0.50 | 0.55 | 0.55 | 0.517 |
| Semantic | 0.90 | 0.90 | 0.95 | 0.912 |
| Hybrid (used) | 0.75 | 0.90 | 0.95 | 0.829 |

Semantic search alone ranked better on this set. Hybrid stays the default because candidates often type exact function or file names, but a larger set of real questions should confirm that choice.

Viva marks for 8 questions: correct answers in other words averaged 6.62 of 10, wrong answers 0 and unrelated answers 0. Correct answers did not reach 10, because each covered two of the three points.

## Limits

- Rubrics check for evidence, not for quality in the way a human reviewer would.
- A pasted snippet or a viva answer can come from someone else. Nothing checks identity.
- The viva can miss correct answers that are worded very differently.
- Project hours and curated projects are editorial. Dataset links are not rechecked automatically.
- Mentor wording by a live AI provider was tested only with simulated replies.

Possible next steps: human-reviewed viva answers for calibration, a larger retrieval set from consenting users, PDF export, and sandboxed test runs for projects that candidates submit on purpose.

## Interview notes

**Why call it an agent?** It has a goal, chooses its next action from observations, uses tools, keeps state and knows when to stop. A chatbot only turns a prompt into text.

**Why not give the model full control?** The valid tools are calculated in code. The model only orders them. That bounds cost, prevents invented tools, makes tests repeatable and keeps the feature working without a model.

**How does it survive a crash?** Each step commits with its result. A job has a 180 second lease, and `FOR UPDATE SKIP LOCKED` lets one worker claim it. An expired lease is claimed again and continues from the last saved step.

**Why reciprocal rank fusion?** BM25 scores and cosine distances use different scales. Fusion uses only ranks, so there is nothing to normalize. The cost is visible above: a weak ranking can pull down a strong one.

**Why a weighted score instead of a trained recommender?** There is no outcome data yet. A transparent score works from the first user and can be explained. A learned ranker becomes sensible after enough candidates have started and finished projects.

**How is prompt injection handled?** Retrieved text is passed as data, the model has no write access, tool arguments are validated, and answers need valid citations. Marks do not come from the model at all.

**What does idempotent mean here?** A repeated submission, approval or analysis request returns the first result instead of creating a second one. Unique keys enforce that in the database.
