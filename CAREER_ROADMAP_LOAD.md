# Career Roadmap load verification

Run from the original backend directory in PowerShell with the project environment and local PostgreSQL 17 + pgvector tooling.

```powershell
$env:ROADMAP_LOAD="100"
.\venv\Scripts\python.exe -B qa_recruitment_data.py --roadmap
```

For the additional Edge browser regression after a frontend build, set ROADMAP_BROWSER to 1 and include the local Playwright test tools on PYTHONPATH as described in [the roadmap guide](CAREER_ROADMAP.md).

## Scope

Each run used a new disposable cluster, 100 synthetic authenticated users and 15 synchronized 100-request waves against the real local FastAPI app. A second process replaced the first for persistence checks. The API queues roadmap requests before authentication with five admission slots per event loop. These tests exercise burst concurrency on one server at a time. They exclude live AI latency, email, simultaneous multiple server instances and long soak conditions. End-to-end seconds include queueing and response transfer. Tests were run with no access to live candidate records.

The workload spans 13 roles and a custom goal, three experience levels, manual claims and profile evidence, 50 synthetic resumes, aptitude averages above and below the reinforcement threshold, 0.5–3 study hours per day and one to seven days per week. Fifty deadlines are infeasible. The harness checks ownership markers, role settings, preferred topics, practice-based reinforcement, prerequisite order, daily budgets, available time, shortfall, completion dates and progress. It verifies these properties again on regenerated plans after restarting the test API.

## Findings and fixes

- A boolean per topic collapsed multiple started tasks into one. The scheduler now resumes each active duration in order against the remaining topic budget, splitting at shorter daily limits. Completed minutes are credited separately. Repeated completion does not increase credit.
- One cold restart wave produced 35 HTTP 500 responses near the 30-second connection timeout. This was consistent with worker and connection pool contention. The prior run did not capture a server exception trace. A roadmap-specific asynchronous admission queue now limits concurrent database work before synchronous authentication. Both repeats had zero unexpected HTTP statuses.
- In each run, 50 users issued duplicate simultaneous regeneration requests. Successful responses for each goal returned a single distinct ID. Expected conflicts protect busy goals. The following wave retried the same operation for those users and generated for the other 50. Exactly two versions per user persisted. All 100 cross-user writes returned 404 and all 100 historical writes returned 409. The independent browser regression passed in run two. Two existing deprecation warnings remain.

## Measurements

Run one

```text
..........ROADMAP isolated migration, seed, privacy, history and custom goals passed
ROADMAP create {200: 100} p50 p95 max 0.285 0.357 0.367
ROADMAP generate {200: 100} p50 p95 max 1.055 1.764 1.813
ROADMAP replay {200: 100} p50 p95 max 0.371 0.488 0.496
ROADMAP read {200: 100} p50 p95 max 0.768 1.135 1.157
ROADMAP foreign {404: 100} p50 p95 max 0.344 0.44 0.444
ROADMAP in_progress {200: 100} p50 p95 max 0.403 0.533 0.55
ROADMAP completed {200: 100} p50 p95 max 0.384 0.513 0.529
ROADMAP complete replay {200: 100} p50 p95 max 0.221 0.418 0.432
ROADMAP active {200: 100} p50 p95 max 0.227 0.391 0.407
ROADMAP active {200: 100} p50 p95 max 0.224 0.383 0.393
ROADMAP race {409: 30, 200: 70} p50 p95 max 0.696 1.052 1.174
ROADMAP regenerate {200: 100} p50 p95 max 0.605 1.182 1.187
ROADMAP restart {200: 100} p50 p95 max 0.567 0.984 1.013
ROADMAP history {200: 100} p50 p95 max 0.335 0.446 0.456
ROADMAP old write {409: 100} p50 p95 max 0.371 0.469 0.477
ROADMAP verified 100 users 200 versions 42218 tasks
23 passed, 2 warnings in 19.69s
```

Run two with additional browser checks

```text
..........ROADMAP isolated migration, seed, privacy, history and custom goals passed
ROADMAP create {200: 100} p50 p95 max 0.292 0.368 0.373
ROADMAP generate {200: 100} p50 p95 max 1.06 1.831 1.883
ROADMAP replay {200: 100} p50 p95 max 0.452 0.565 0.581
ROADMAP read {200: 100} p50 p95 max 0.633 1.027 1.065
ROADMAP foreign {404: 100} p50 p95 max 0.348 0.457 0.471
ROADMAP in_progress {200: 100} p50 p95 max 0.423 0.558 0.57
ROADMAP completed {200: 100} p50 p95 max 0.328 0.477 0.493
ROADMAP complete replay {200: 100} p50 p95 max 0.224 0.392 0.404
ROADMAP active {200: 100} p50 p95 max 0.276 0.462 0.467
ROADMAP active {200: 100} p50 p95 max 0.257 0.451 0.46
ROADMAP race {200: 89, 409: 11} p50 p95 max 0.743 1.09 1.105
ROADMAP regenerate {200: 100} p50 p95 max 0.655 1.185 1.209
ROADMAP restart {200: 100} p50 p95 max 0.576 1.002 1.049
ROADMAP history {200: 100} p50 p95 max 0.334 0.424 0.435
ROADMAP old write {409: 100} p50 p95 max 0.34 0.442 0.451
ROADMAP verified 100 users 200 versions 42218 tasks
ROADMAP browser created
ROADMAP browser progress, mobile, regeneration and history passed
23 passed, 2 warnings in 26.96s
```
