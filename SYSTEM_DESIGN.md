# System design of RecruitO

The reasoning behind [DISTRIBUTED_EXECUTION.md](DISTRIBUTED_EXECUTION.md), and preparation for placement interviews. Every number comes from [PERFORMANCE_BENCHMARKS.md](PERFORMANCE_BENCHMARKS.md).

## Overview

```mermaid
flowchart TB
  subgraph Windows
    F[React website] --> API[FastAPI]
    API --> PG[(PostgreSQL + pgvector)]
    API -. optional .-> BG[app.background: reminders, events, alerts]
    BG --> PG
  end
  subgraph Docker
    R[(Redis)]
    W1[Worker 1] & W2[Worker 2] --> SB[One sandbox per run]
    PR[Prometheus] --> G[Grafana]
  end
  API <-->|wake-ups, limits, cache| R
  R --> W1 & W2
  W1 & W2 <-->|claims, leases, results| PG
  PR -->|/metrics| API
```

## Questions about the design

**How are simultaneous requests handled?** The API only validates, stores and answers. It accepts an answer in about 0.1 s with 5 users, and in 1 to 2.7 s when 50 arrive in the same moment. Slots decide how much code runs at a time, and the rest waits in PostgreSQL.

**Why a queue?** Fifty candidates finish together, but a laptop can run about eight containers well. A queue turns a burst into waiting work. It also separates "your answer is safe" from "your answer is graded".

**Why is PostgreSQL the source of truth?** The answer already lives there. If the job lives there too, one transaction saves both. With the job only in Redis, a crash between the two writes would lose one of them.

**Then why Redis?** It wakes workers immediately, shares rate limits between processes and holds a small cache. All three are replaceable. Redis was killed during a test with its data lost, and all 12 answers were graded.

**How do workers coordinate?** They do not talk to each other. Each claims a job in a short transaction. An advisory lock and `FOR UPDATE SKIP LOCKED` make sure that two workers never get the same job.

**How are duplicates prevented?** An idempotency key per request, one current job per question, a lease checked before writing, and unique constraints behind all of it.

**How is a dead worker noticed?** It stops extending its lease. Nobody has to prove that it is dead. If it was only slow, its late result is discarded.

**How does consistency hold?** Everything that must agree changes in one transaction. Everything else, such as the page, becomes correct shortly after.

**How does it scale beyond one machine?**

1. Workers on more machines, with the same table.
2. Several API processes behind a load balancer. Live updates and limits already work across processes.
3. A connection pooler, and a read replica for dashboards.
4. Pre-started sandboxes or micro-VMs, because container start is the largest cost.
5. If claiming ever limits throughput, split the queue by company. The stand-in test reached about 130 jobs per second, and Docker on this laptop manages about 2.

### Recovery of a lost worker

```mermaid
sequenceDiagram
  participant W1 as Worker 1
  participant P as PostgreSQL
  participant W2 as Worker 2
  W1->>P: Claim job 7, lease A
  Note over W1: Process is killed
  Note over P: Lease A runs out
  W2->>P: Housekeeping: job 7 becomes retry_pending (worker_lost)
  W2->>P: Claim job 7, lease B
  W2->>P: Save verdict with lease B
  W1--xP: A late result with lease A is discarded
```

## Trade-offs

| Decision | Instead of | Gain | Price |
|---|---|---|---|
| PostgreSQL as queue | jobs only in Redis, or RabbitMQ or Kafka | One transaction, one backup, easy to inspect | Lower limit of throughput, more load on the database |
| Celery only as doorbell | Celery with payload and result store | Lost and repeated messages are harmless, no code in Redis | Less of Celery is used |
| Early acknowledgement | late acknowledgement | No stuck consumer after a Redis failure | Recovery comes from leases, not from the broker |
| One claim at a time | parallel claims | Exact fairness | Claims do not run in parallel |
| Leases | asking whether a worker is alive | Works after any kind of failure | Up to 30 s until recovery |
| Server-sent events | WebSocket | Plain HTTP, one direction is enough | One open connection per page |
| New container per run | reused containers | No candidate sees another's files | 1 to 2 s per run |
| Local mode by default | always distributed | Nothing new to install or start | Two modes to test |

## Interview preparation

**Synchronous and asynchronous.** Synchronous: the caller waits for the result. Asynchronous: the caller gets a receipt. In RecruitO, 25 candidates waited 8.3 s (median) for the response before. Now they get "accepted" in about 0.5 s, while grading still takes about 8 s. *Asynchronous is not faster, it is freer.*

**Processes and threads.** Threads share memory, processes do not. Workers use threads because they mostly wait for Docker, so Python's global lock hardly matters. Each candidate program runs in its own process, in its own container.

**Concurrency and parallelism.** Concurrency means dealing with many things at once, parallelism means doing them at the same moment. The API holds 50 streams concurrently. Eight containers on 12 logical processors run in parallel.

**Message broker.** It passes messages between programs that need not run at the same time. Here it is Redis, used through Celery.

**Producer and consumer.** The API produces jobs, workers consume them. They run at different speeds, and the queue absorbs the difference.

**At-least-once delivery.** A message may arrive twice but should not get lost. The dispatcher sends first and records afterwards, so a crash in between sends again.

**Idempotency.** Doing it twice has the effect of doing it once. The test sent every request four times and added 50 extra messages: 10 jobs, 10 attempts, 10 results.

**Race condition.** The result depends on who is first. Example: an old submission finishes after a new one. RecruitO marks one job per question as current and checks this inside the writing transaction.

**Deadlock.** Two transactions each wait for the other's lock. RecruitO always locks the attempt first and the job second, so no circle can form.

**Database transaction.** All or nothing. Answer, job and outbox row are saved together. The test aborts in the middle and finds none of the three.

**Horizontal and vertical scaling.** Vertical: a bigger machine or more slots. Horizontal: more workers. From one to two workers with two slots, throughput rose from 66 to 91 per minute, not double, because both share one processor.

**Backpressure.** Telling the producer to slow down. When 200 practice jobs wait, the next gets 503 with `Retry-After`. Official answers are exempt, because there can only be one waiting per question.

**Eventual consistency.** For a moment a company sees "grading open" although the candidate has finished. Shortly after, the result is final. The page says so and shows no preliminary score as final.

**Cache invalidation.** The best rule is not to need it. The key contains the model version and a hash of the text, so changed input has another key. Consent and access are never cached, because a stale answer there would be a privacy fault.

**Load testing.** Real Docker runs with 5, 10, 25 and 50 users, against a separate database, once with the old way and once with the new one, on the same machine. A stand-in runner measures the job system alone.

**P95 and P99.** 95 % or 99 % of requests are at least this fast. With 50 practice users on the old path, the median of an unrelated page was 26 ms and its P99 was 18.7 s. An average would have hidden this. With 50 samples, P99 is simply the slowest one.

**Fault tolerance.** Parts may fail and the system still keeps its promise. Tested: worker killed, Redis lost, Redis never back, API killed, every database connection cut. No accepted answer was lost.

**Docker isolation.** Namespaces and limits separate programs, but the kernel is shared. It is a good fence for a course project or trusted students, not a wall against professional attackers.

**Trade-offs in distributed systems.** Each part added is a part that can fail. That is why Redis is optional here, and why existing PostgreSQL workers were not rewritten.

### Good follow-up questions

- *Why not exactly-once?* A worker can crash after running code and before saving. Nobody can tell this apart from "not run". So it runs again, and only one result is stored.
- *What if the lease ends while the worker is still working?* The heartbeat extends it. If the worker is cut off from the database, another one takes over and the first result is discarded.
- *What would you change first for 1,000 candidates?* Measure container start and buy more worker machines, then use pre-started sandboxes. At about 115 gradings per minute, 1,000 answers would take nearly nine minutes on this laptop. That is arithmetic, not a test.
- *What was the best bug?* After Redis was killed and restarted, Celery stopped taking work because it kept trying to acknowledge old messages. Unit tests passed. Only killing the real program showed it.
