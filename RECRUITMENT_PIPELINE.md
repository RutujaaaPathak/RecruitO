# Recruitment pipeline

After an application arrives, a company can run it through its own hiring steps: reviews, assessments, interviews with scorecards, a decision, an offer and joining. Company pages: **Recruitment Pipelines** (`/company/pipeline`), **My Reviews** (`/company/my-reviews`), **Hiring Team** (`/company/team`), **Offers** (`/company/offers`) and **Analytics**. Candidate pages: **Applications**, **Interview** and **Offers and Joining**.

It needs database revision `0043_offers_joining`. Vacancies without a workflow keep working exactly as before.

**No result, score, date or AI output moves or rejects anybody.** A person with the right permission does.

## Architecture

```text
React    company_dashboard/hiring/*          user_dashboard/hiring/*       components/OfferParts (both sides)
FastAPI  routes/hiring_company.py            routes/hiring_candidate.py
services/hiring
         teams       roles, permissions, invitations, audit      workflow    versions, state machine, bulk actions
         stage_tests assessments inside a stage                  rounds, optimizer, planner   see INTERVIEW_SCHEDULING.md
         scorecards  templates, blind feedback, summary          offers      offers, versions, files, joining
         tracking    board, table, timelines                     analytics   figures and bottlenecks
         events      transactional outbox                        upkeep      expiry and other timed work
```

## Teams and permissions

Company data belongs to the company, not to one login. The owner creates a 7-day invitation code for a work email. The person signs in with a company account of that email and enters the code. RecruitO does not send the code. Only its SHA-256 hash is stored.

| Role | May do |
|---|---|
| Owner | everything, including the team and the company profile |
| Hiring Manager | everything except the team and the company profile; can decide and approve offers |
| Recruiter | discovery, vacancies, applications, moves, assessments, interviews, offer drafts, analytics |
| Technical and HR Interviewer | only the applications, reviews and scorecards assigned to them |
| Viewer | vacancy progress and analytics, without applications |

Each endpoint asks for a permission, not a role. Endpoints from before teams are covered by a list of rules in `teams.RULES`; a path without a rule is closed for members. Records of another company answer 404. Important changes go to `hiring_audit`, which is only appended to.

## Workflows and versions

A template has 2 or more ordered stages. Each stage has a kind, a time limit in days, instructions, optional reviewers and scorecard, whether it may be skipped, and what must be finished first (`reviews`, `assessment`, `interview`, `scorecards`).

- Exactly one **Final decision** stage. Offer and Joining can only come after it.
- **Preview** shows what reviewers and candidates will see. **Publish** freezes a version: the code edits draft versions only, and no endpoint changes a published one.
- Editing a published workflow starts a new draft version. Applications that are already running stay on their version. A vacancy uses the new one only when somebody assigns it.

**Example:** version 1 is Review → Coding test → Decision, with 30 people in it. HR adds "Manager talk" and publishes version 2. The 30 people still have three stages. New applicants get four after version 2 is assigned to the vacancy.

## State machine

```text
              hold                      select (from the decision stage)
  active  ---------->  on_hold      active ----------> selected ----> completed
    | ^   <----------                                     |
    | |     resume                                        |  offer, joining
    | '--- reopen --- rejected  <-------------------------'
    '--- advance, skip, return: stays active in another stage
  withdrawn: by the candidate, from every state that is still open. withdrawn and completed are final.
```

| Action | From | Permission | Rule |
|---|---|---|---|
| Advance | active, selected | move | everything the stage requires is finished |
| Advance anyway | active | decide | needs a reason; the open items are written to the history |
| Skip | active, selected | move | only optional stages |
| Return | active | move | needs a reason |
| Hold / resume | active / on_hold | move | hold needs a reason |
| Select | active, decision stage | decide | |
| Reject / reopen | open / rejected | decide | needs a reason; a live offer must be withdrawn first |

Reasons are internal. The candidate sees neutral wording and only feedback that somebody chose to share.

**Bulk actions** are previewed first: the page lists who can be changed and why the others cannot. Each application then goes through the same `move` function as a single change.

## Concurrency

- `move` locks the instance row, compares the `revision` that the person saw, and appends to `workflow_transitions`. A second person with an old page gets 409.
- An idempotency key per request makes a double click one change. The same key with other content is refused.
- One application has one instance, one live offer and one current version of an offer. Unique indexes enforce this, not only the code.
- The board uses 18 SQL statements for 10 or 100 rows.

## Assessments in a stage

Entering an assessment stage assigns the existing assessment through an event. The submitted result appears by reference, without questions or answer keys. A recruiter marks it as passed or not passed. Missed windows are reported and can be extended. Another attempt needs a reason, the `decide` permission and a different paper; the earlier attempt stays visible. A closing time never cuts a running attempt short.

## Interviews and scorecards

Rounds, panels, rooms and planning are described in [INTERVIEW_SCHEDULING.md](INTERVIEW_SCHEDULING.md).

A scorecard template has weighted criteria (sum 100). Saving it again makes a new version, and submitted cards keep theirs. Each score from 1 to 5 needs written evidence before submission.

- **Blind first:** nobody on a panel sees colleagues' feedback before submitting their own. This reduces copying.
- A submitted card is final.

```text
result of a card = sum(weight * score) / 100
agreement        = 1 - mean |difference of two reviewers on one criterion| / 4
dispersion       = population standard deviation of the results
```

**Example:** weights 60 and 40. Reviewer 1 gives 4 and 3, so 3.6. Reviewer 2 gives 2 and 4, so 2.8. The mean is 3.2, dispersion 0.4, agreement 1 − ((2 + 1) / 2) / 4 = 0.625, shown as 0.62. Depth differs by 2 points, so the page asks the panel to discuss it. Different templates are never averaged.

## Offers

```text
draft -> pending -> approved -> issued -> accepted -> joining
  ^        |            |          |---> declined | expired | withdrawn
  '--------'            '----------'---- change terms: next version, draft again
```

- An offer needs an application selected in the decision stage. RecruitO never suggests a pay amount.
- The author cannot approve their own version. Only the owner may, for companies of one person.
- The candidate sees an issued version only. During a revision they see that a new one is being prepared, without its terms or the internal reason. Accepting an older version than the current one is refused.
- PDF and Word files are generated from the stored version. They say that they are not signed and do not replace a contract.
- Offers expire by time. Negotiation messages, questions and versions form one history for both sides, without internal notes.

After acceptance, a joining record holds the date, requests for another date, a checklist for both sides, and the outcome (joined or did not join). It asks people **not** to upload identity or bank documents. RecruitO is not payroll.

## Events

Changes and their consequences must not come apart. `events.emit` writes a row to `hiring_events` in the caller's transaction (transactional outbox). A worker thread then handles it:

1. Claim one due row with `FOR UPDATE SKIP LOCKED` and a 60-second lease.
2. Run the handler and mark the event as done in one transaction.
3. On an error, roll back and try again after 10, 40, 160 and 640 seconds. After 5 attempts it is `failed`, and the owner can see and retry it on the team page.

Each event has a unique key, so a repeated request creates one event. An event that ran twice after a crash changes the database once, because its effect and its mark share a transaction. Delivery is in the app only. **These features send no email.**

Kafka or RabbitMQ would add a server and still need the outbox. One table is enough at this size, and several API processes can share it.

## Analytics

Reached stages, median and 75th percentile times, rates, sources, feedback load, and bottlenecks, with a CSV export. With fewer than 5 cases, the page shows the count and "not enough data", not a rate. A stage is called slow when its median is at least twice the median of all stages. The figures describe the process and say nothing about individuals' quality.

## Tables

```text
companies 1-n hiring_members, hiring_invites, hiring_audit, hiring_events
workflow_templates 1-n workflow_versions 1-n workflow_stages 1-n workflow_stage_reviewers
jobs 1-1 workflow_jobs n-1 workflow_versions
applications 1-1 workflow_instances 1-n workflow_transitions, workflow_reviews, workflow_assessments
applications 1-n application_notes, scorecards 1-n scorecard_scores      scorecard_rubrics 1-n scorecard_criteria
applications 1-n job_offers 1-n job_offer_versions, job_offer_events
applications 1-1 joining_records 1-n joining_items, joining_events
```

43 tables are new, including discovery and the assistant. Migrations `0040` to `0043` only add tables and indexes; no existing row is changed.

## API

All under `/hiring`.

| Area | Endpoints |
|---|---|
| Team | `GET /access`, `GET /team`, `POST /team/invites`, `POST /team/join`, `POST /team/leave`, `PUT, DELETE /team/members/{id}`, `GET /audit`, `GET /failures`, `POST /failures/{id}/retry` |
| Workflows | `GET, POST /workflows`, `PUT /workflows/{id}`, `POST …/publish`, `PUT /jobs/{job}/workflow/{id}`, `POST /jobs/{job}/enrol` |
| Pipeline | `GET /pipeline/{job}`, `GET /applications/{id}`, `POST /instances/{id}/move`, `POST /instances/bulk`, `PUT /instances/{id}/reviewers`, `POST /applications/{id}/notes` |
| Assessments | `POST /instances/{id}/assessment`, `POST /tests/{id}/review`, `POST /tests/{id}/extend`, `POST /instances/{id}/retake` |
| Reviewers | `GET /mine`, `GET /mine/applications/{id}`, `POST /reviews/{id}`, `PUT /scorecards/{id}`, `/rubrics…` |
| Offers | `GET, POST /offers`, `PUT /offers/{id}`, `POST …/submit, decide, issue, withdraw, messages`, `GET …/versions/{n}/{pdf or docx}` |
| Joining | `GET /joining`, `PUT /joining/{id}/date`, `POST …/close`, `…/items` |
| Analytics | `GET /analytics`, `GET /analytics.csv` |
| Candidate | `GET /me/applications/{id}`, `GET /me/offers`, `POST /me/offers/{id}/answer`, `GET /me/joining`, `POST /me/joining/{id}/date`, `PUT /me/joining/{id}/items/{item}` |

## Measurements

One vacancy with 5,000 applications, disposable PostgreSQL 17, Intel Core 5 210H, 15.7 GB memory, 12 requests each:

| Request | Median | Worst | SQL statements |
|---|---|---|---|
| First page of 50 | 27 ms | 61 ms | 18 |
| Filter by name | 19 ms | 26 ms | 18 |
| Overdue, by deadline | 24 ms | 25 ms | 18 |
| Page 100 | 29 ms | 50 ms | 18 |
| One application | 14 ms | 19 ms | 22 |
| Analytics | 84 ms | 302 ms | 17 |

Reproduce with `PYTEST_ADDOPTS="-k pipeline"` and `qa_recruitment_data.py --hiring --hiring-bench`.

## Tests

```powershell
cd backend
.\venv\Scripts\python.exe -B qa_recruitment_data.py --hiring
```

This starts a temporary PostgreSQL server, runs the real migrations over existing data, and covers discovery, permissions, workflows, assessments, interviews, scorecards, offers, joining, events, account closure and four complete journeys in a browser, including a server restart. The browser part needs Playwright with Microsoft Edge and a built frontend.

## Applying and undoing the migration

Take a backup with `pg_dump -Fc`, then run `alembic upgrade head` in `backend` and restart the API. The downgrade of these revisions stops with an error on purpose, because it would delete hiring records. To go back, restore the backup; data written after it would be lost.

## Limits

- Moving is done with buttons, not by dragging cards.
- No email or outside calendar invitations. The invitation code for a colleague has to be passed on by the owner.
- Offers are not electronically signed.
- One person can be a member of one company at a time.
- The candidate sees the company's stage names, so companies should choose names that are fit for candidates.

## Interview questions and answers

**Why version workflows?** A running application must not change its rules. Frozen versions make a decision explainable months later.

**Why lock and also check a revision?** The lock orders two simultaneous writes. The revision catches the person who acts on an outdated page.

**What does the outbox solve?** Without it, a crash between saving and notifying loses the message, or sends one for a change that was rolled back.

**Is delivery exactly once?** Handling is at least once. The effect on the database is once, because effect and mark are in one transaction.

**Why blind feedback?** People adapt to the first opinion they read. Independent scores also make the agreement figure meaningful.
