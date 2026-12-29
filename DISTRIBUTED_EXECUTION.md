# Distributed code execution

How RecruitO accepts, queues, runs and grades candidate code. Measurements are in [PERFORMANCE_BENCHMARKS.md](PERFORMANCE_BENCHMARKS.md), the reasoning and interview preparation in [SYSTEM_DESIGN.md](SYSTEM_DESIGN.md).

This feature needs database revision `0044_execution_jobs`. While that migration is pending, the API keeps grading synchronously, as before.

## Previous architecture

```mermaid
flowchart LR
  B[Browser] -->|POST code, waits| A[FastAPI request thread]
  A -->|semaphore, then docker run per test case| D[Docker sandbox]
  D --> A --> P[(PostgreSQL)]
  A -->|result after 2 to 25 s| B
```

One HTTP request held a server thread, and part of the time a database connection, until every test case had run.

| Problem | Effect |
|---|---|
| The request was the only record of the work | A restarted API or a closed connection lost the grading |
| Requests waited in the thread pool | With 50 practice users, unrelated pages stopped for up to 19 s |
| The deadline was checked again after grading | An answer sent in time could be refused because the queue was long |
| No fairness, no retries, no view for administrators | One person could take every slot, and a Docker fault was the candidate's problem |

## Architecture now

```mermaid
flowchart LR
  B[Browser] -->|1 submit| A[FastAPI]
  A -->|2 answer, job and outbox row in one transaction| P[(PostgreSQL: queue and truth)]
  A -->|3 202 accepted| B
  S[Dispatcher] -->|4 read outbox| P
  S -->|5 wake-up, no data| R[(Redis / Celery)]
  R --> W[Worker]
  W -->|6 claim with a lease| P
  W -->|7 one container per run| D[Sandbox: no network, no socket, no secrets]
  W -->|8 verdict, if the lease still holds| P
  P -->|9 NOTIFY| A
  A -->|10 event stream| B
```

**PostgreSQL is the queue. Redis is only the doorbell.** A message says "there is official work", nothing else. The worker then asks PostgreSQL which job to take. A lost message delays work by a few seconds, and a repeated one finds nothing to do.

`RECRUITO_EXECUTION` selects who runs code:

| Mode | Code runs in | Needs Redis | Use |
|---|---|---|---|
| `local` (default) | a pool inside the API | no | normal development. Nothing new to start |
| `distributed` | separate worker containers | yes | several workers, or grading that survives an API restart without a pause |
| `off` | the HTTP request | no | the old behaviour, for comparison and rollback |

Both `local` and `distributed` use the same jobs, retries and rules.

### Existing workers that stay as they are

Interview reminders, hiring events, job alerts, repository analysis, ML jobs and the data platform already keep their work in PostgreSQL with their own retries. Moving them to Celery would add risk without a gain. `RECRUITO_BACKGROUND=external` moves them out of the API into one process, `python -m app.background`. Only question generation can use its own Celery queue, in a worker without Docker access.

## Request lifecycle

```mermaid
sequenceDiagram
  participant C as Candidate
  participant A as API
  participant P as PostgreSQL
  participant R as Redis
  participant W as Worker
  participant D as Sandbox
  C->>A: Answer (Prefer: respond-async, Idempotency-Key)
  Note over A: The arrival time decides about the deadline
  A->>P: BEGIN, lock attempt, save answer, job, outbox, COMMIT
  A-->>C: 202 with the job id
  A->>R: Ring "official"
  R->>W: Wake up
  W->>P: Claim: running, lease of 30 s
  loop each test case
    W->>D: Run
    W->>P: Extend the lease
  end
  W->>P: BEGIN, check lease and current job, save verdict, COMMIT
  P-->>A: NOTIFY
  A-->>C: "Graded" (no verdict for an official answer)
```

No database transaction is open while Docker runs.

| Endpoint | Purpose |
|---|---|
| existing run, sample, submit and answer routes | With `Prefer: respond-async` they return 202 and a job. Without it they return the finished result, as before |
| `GET /executions/{id}` | State of one's own job |
| `GET /executions/stream` | Live updates of one's own jobs |
| `POST /executions/{id}/cancel` | Stop a practice run or a sample run |
| `/admin/execution/*` | Overview, list, detail, and retry, cancel or void |
| `/health/live`, `/health/ready`, `/metrics` | Health and metrics |

## Job state machine

```mermaid
stateDiagram-v2
  [*] --> created
  created --> queued: wake-up sent
  created --> running: claimed
  queued --> running: claimed
  running --> succeeded: graded, whatever the verdict
  running --> retry_pending: system fault
  retry_pending --> queued: due again
  retry_pending --> running: claimed
  running --> dead_lettered: attempts used up
  running --> timed_out: last attempt timed out
  running --> failed: cannot be repeated
  dead_lettered --> retry_pending: administrator
  timed_out --> retry_pending: administrator
  failed --> retry_pending: administrator
  created --> cancelled
  queued --> cancelled
  running --> cancelled: replaced or cancelled
  succeeded --> [*]
  cancelled --> [*]
```

`succeeded` means *graded*. A wrong answer is a succeeded job with the outcome `failed`. A failed job is a system fault and never counts as a wrong answer.

Every change goes through one function (`shift` in `app/execution/jobs.py`). It refuses impossible moves and writes the history row in the same transaction.

### Tables

| Table | Holds |
|---|---|
| `execution_jobs` | One row per job: owner, scope, state, times, lease, attempts, outcome |
| `execution_attempts` | One row per try: worker, start, end, outcome or error category |
| `execution_events` | Every change of state |
| `execution_outbox` | Which wake-ups still have to be sent |
| `execution_workers` | Heartbeat, slots and Docker access of each worker |
| `execution_closings` | Attempts that ended while grading was still open |
| `execution_actions` | What administrators did, and why |

Indexes cover waiting, running, unresolved and per-person access. Partial unique indexes allow one *current* job per question and one job per idempotency key.

## Idempotency

| Repeated thing | What stops a second effect |
|---|---|
| The browser repeats a request | The key is unique per person. The first job is returned. The same key with other code gets 409 |
| A message arrives twice | The claim is an atomic change of state. The second worker finds nothing |
| A worker finishes after its job was given away | Its lease no longer matches, so the result is discarded |
| An older submission finishes after a newer one | Only the current job of a question may write |
| A company would be told twice | `finalized` is set once, in the same transaction as the notification |

Delivery is **at least once**. Code may run twice after a crash, but its effect is stored once. This is not exactly-once processing, and RecruitO does not claim it.

## Transactional outbox

The answer, the job and the outbox row are one transaction. There is no moment in which an answer exists without its job.

A dispatcher reads due rows with `FOR UPDATE SKIP LOCKED`, sends the wake-up and marks the row. If it dies after sending and before the commit, the message goes out again, which is harmless. Every five seconds a reconciliation rings again for work that waits while no message is queued. If Redis stays away, each worker looks into PostgreSQL itself after six seconds.

Celery acknowledges a message as soon as it arrives. This is deliberate: the message is not the work. With late acknowledgement, a test that killed Redis left the Celery consumer stuck on messages it could no longer confirm.

## Workers and leases

- A claim gives a **lease** of 30 s. The heartbeat extends it every 5 s, and so does every test case.
- If a worker dies, its lease runs out and the job is taken back as `worker_lost`, then retried.
- A worker that cannot reach Docker takes no code, so an outage does not use up attempts.
- On a normal stop, a worker takes no new job and has two minutes to finish running ones.
- Claims run one after another under an advisory lock. This makes the fairness counts exact. The stand-in benchmark reached about 130 jobs per second, far above what Docker manages.

### Order of work

Each job gets a virtual deadline: the time it was accepted, plus an allowance (official answer 0 s, official sample 20 s, practice run 30 s, practice submission 45 s), plus 15 s for each job its owner already has running and 3 s per running job of the company. The earliest goes first.

- Official work normally goes first, but practice is overtaken for a limited time only, so it cannot starve.
- While assessments are active, one slot is never given to practice (with two or more slots).
- Practice is refused with 503 and `Retry-After` when 200 jobs wait. **Official answers are never refused because of load.**

## Retry policy

| Fault | Reaction |
|---|---|
| Worker lost, Docker unavailable, database error, time limit of the job | Retry after 5, 15, 45, 135, then 300 s, each ±20 % |
| Compile error, wrong output, crash or time limit of the *candidate's program* | A verdict. Never retried |
| Not repeatable, such as a removed question | `failed` at once |

Attempts: official answer 6, official sample 3, practice submission 4, practice run 2, question generation 2.

### Dead letters

After the last attempt a job stays in PostgreSQL as `dead_lettered` or `timed_out`. An administrator sees it under **System health** and can:

- **Grade again**, with new attempts and the originally stored code. The payload cannot be edited.
- **Take out of the result** (void): the question no longer counts, so the candidate is not punished.
- **Cancel** eligible open work that is not an official answer.

Each action needs a reason and is kept. The page shows error categories, never code, tests or answers.

## Assessment integrity

- **The arrival time counts.** The server notes when the request arrived, with five seconds of tolerance. Waiting and grading may go on long after the deadline.
- **The last accepted submission counts.** A newer answer cancels an older one that still waits, and an older one that is already running cannot write.
- A candidate can finish while answers are being graded. The attempt closes at once. The company gets the final result, and one notification, when the last answer is graded.
- The page shows "accepted", "waiting", "being graded" and "graded". It gives no verdict, number of hidden tests, queue position or estimated time.
- An official answer that could not be graded blocks the final result until somebody resolves it. It is never silently scored zero.

## Docker boundaries

| | Worker (trusted) | Sandbox (untrusted code) |
|---|---|---|
| Docker socket | yes | **no** |
| Network | database and Redis | none |
| Secrets | database address, Redis password | none |
| User | uid 1000, group 0 for the socket | uid 1000 |
| Filesystem | read-only, exchange volume, 32 MB `/tmp` | read-only, own folder only, small `/tmp` |
| Privileges | all capabilities dropped, `no-new-privileges` | the same |
| Limits | 384 MB, 1.5 CPU, 256 processes | memory, CPU, processes, time, file size, output size |

Each run gets a new container and its own subfolder of the exchange volume. Containers carry a label, and only labelled leftovers of the same project are swept. There is no fallback that runs code on the host.

**The worker's socket is powerful.** Whoever controls it controls the Docker host. That is why it is only given to this worker, which runs only RecruitO's own code, and never to the AI worker or a sandbox. No Docker network port is opened.

**This is not production-grade isolation for hostile public workloads.** Containers share the kernel. A public deployment needs at least: gVisor, Kata or Firecracker; dedicated machines without other data; a small start-container service in place of the raw socket; user namespaces and a tested seccomp profile; and separate credentials with limited database rights for workers.

## Live updates

The page opens one event stream with the normal `Authorization` header. No token is placed in an address. PostgreSQL `LISTEN/NOTIFY` delivers changes only after a commit, across several API processes. If the stream breaks, the page asks again every few seconds. A refresh finds open jobs through the API, so nothing depends on the open page.

## Database consistency

- The attempt row is locked before an answer is accepted, so two tabs are handled one after the other.
- Writing a verdict locks the attempt, then the job, always in that order.
- `pool_pre_ping` replaces broken connections. A short outage while saving a result is retried for about 15 s, then the lease rule applies.
- Retention: run and sample results 1 day, the job's own copy of code 90 days, worker rows 7 days. Assessment answers and their history stay under the existing rules.

## Caching

Memory first, then Redis. Names are HMACs, so Redis never shows what was searched. Each name contains the model or format version. Lifetimes vary slightly, and only one caller computes a missing value.

Used for embeddings of search text and for the administrator overview (5 s). **Not cached:** access, consent, candidate lists, assessment data, answer keys and execution results. One cached embedding saves about 6 ms, which is small. The main gain is less processor work when a search repeats.

## Rate limits

Sliding windows per person: code runs 30 per minute, submissions 20 per minute, AI and resume actions 20 per 10 minutes, repository analysis 15 per 10 minutes, searches 60 per minute. A refused request gets 429 and `Retry-After`. With Redis the limit is shared by all API processes. Without it each process counts alone. The login and OTP limits are unchanged.

## Monitoring

- **Admin > System health:** real numbers from PostgreSQL, refreshed every five seconds. No extra program needed.
- **`/metrics`:** for Prometheus, only with the metrics token or as an administrator. Labels never contain people or jobs.
- **Logs:** `RECRUITO_LOG=json` writes one object per line. One correlation id joins request, job and worker log, and is shown in the job details.

*Alive* means that the process answers (`/health/live`). *Ready* means that it can accept work (`/health/ready`). Without the database the answer is 503. With a missing Redis, no code worker or a pending migration it is 200 with the status `degraded`, because answers are still accepted and kept.

## Local setup on Windows

Once, from the repository root:

```powershell
backend\venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```
```powershell
docker build -t recruito-code-runner:latest backend/docker/code-runner
```

Apply the migration from `backend`, after a backup:

```powershell
.\venv\Scripts\python.exe -m alembic upgrade head
```

**Simple mode.** Start the backend as before. Code runs in its own pool.

**Distributed mode:**

```powershell
powershell -ExecutionPolicy Bypass -File infra\start.ps1
```
```powershell
powershell -ExecutionPolicy Bypass -File infra\api.ps1
```

`start.ps1` creates random local passwords in `infra/.env.execution` (ignored by Git) and reads the database address from `backend/.env` in memory. It uses the existing PostgreSQL and creates no other database.

| Need | Command |
|---|---|
| Two workers with two slots each | `infra\start.ps1 -Workers 2 -Slots 2` |
| Rebuild after a change in the backend | `infra\start.ps1 -Build` |
| Redis only | `infra\start.ps1 -Profile minimal`, then `infra\api.ps1 -Local` |
| Prometheus (9090) and Grafana (3001) | `infra\start.ps1 -Monitoring` |
| Stop | `infra\stop.ps1`, or `infra\stop.ps1 -Remove` |

If PostgreSQL accepts connections only from `localhost`, containers reach it through Docker Desktop's `host.docker.internal`. This worked in the tests on this computer. All published ports are bound to 127.0.0.1.

### Tests

From `backend`. Each command creates and removes its own PostgreSQL.

```powershell
.\venv\Scripts\python.exe -B qa_recruitment_data.py --execution
```

Set `EXECUTION_BROWSER=local,distributed` to add the browser journeys.

## Horizontal scaling

More workers need no change of code: they claim from the same table. On another machine a worker needs the database, Redis, Docker and the sandbox image. On one laptop, add slots only while the processor has room. Two workers with four slots each used all 12 logical processors at times.

## Limitations

- Tested on one laptop with at most 50 simultaneous users. Nothing is claimed for 1,000.
- Starting containers is the bottleneck. This design does not make a single grading faster.
- PostgreSQL is a single point of failure. While it is down, nothing is accepted.
- A dead worker is noticed only after its lease, up to 30 s plus the first retry delay.
- Rate limits without Redis are per process.
- Container isolation only, see above.
- Prometheus shows alerts on its own page. Nothing is sent anywhere.
