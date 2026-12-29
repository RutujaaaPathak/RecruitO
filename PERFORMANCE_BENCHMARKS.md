# Performance benchmarks

Measured on 26 December 2026 with real Docker sandboxes, synthetic people and a temporary PostgreSQL. The live database `recruito` was never used. How the system works: [DISTRIBUTED_EXECUTION.md](DISTRIBUTED_EXECUTION.md).

## Result in short

- **A single grading is not faster.** Starting a container takes most of the time, before and after.
- **The candidate no longer waits for it.** With 25 people submitting at once, the response comes after about 0.5 s in place of 8.3 s.
- **Practice traffic no longer blocks the site.** With 50 practice users, the slowest unrelated page took 16.5 to 18.7 s before and 0.7 s now.
- **Total throughput is about the same**: 113 to 116 gradings per minute before, 117 with two workers of four slots.
- **Nothing was lost or graded twice** in any run, including those with killed workers, Redis, API and database connections.
- The largest test had 50 simultaneous users. **Nothing is claimed for 1,000.**

## Hardware and environment

| | |
|---|---|
| Computer | Laptop, Intel Core 5 210H, 12 logical processors, 15.7 GB RAM |
| System | Windows 11, Docker Desktop with WSL 2 (12 processors, about 8 GB) |
| Software | Python 3.13, FastAPI, PostgreSQL 17 with default settings, Redis 7.4, Celery 5.7 |
| Placement | API and PostgreSQL on Windows. Redis, workers and sandboxes in Docker. Load generator on the same laptop |

The project brief mentioned about 24 GB of RAM. Windows reports 15.7 GB, so that is what counts here.

## Method

All users submit **in the same moment** and then wait for their result. This is harder than normal use. Each submission is a small Python program with two hidden tests, so two containers. Meanwhile, another person opens a page every 100 ms or so ("other page").

*Response* is the time until the server answers. In the old way this already contains the result. In the new way it means "accepted and saved". *Graded* is the time until the verdict is stored and seen. For the synchronous way both are the same.

The page load generator is written in Python with `httpx`, because it has to follow the event stream and check the database afterwards. It stops raising the load when memory gets low or errors appear. Rate limits were off for these runs. With at most 50 samples, p99 is the slowest or second slowest request. Each step ran once, so differences below about 10 % mean nothing.

## Single request

| Language | Time for one submission (s, median of 3) |
|---|---|
| Python | 1.9 |
| C++ | 2.7 |
| Java | 3.1 |

## Official assessments, all submitting at once

| Setup | Users | Response p50 / p95 (s) | Graded p50 / p95 / p99 (s) | Graded per minute | Other page p50 / p95 / max (ms) | CPU mean / max (%) | Errors |
|---|---|---|---|---|---|---|---|
| Before (original code) | 5 | 3.1 / 3.2 | 3.1 / 3.2 / 3.2 | 94 | 18 / 43 / 50 | 54 / 67 | 0 |
| Before (original code) | 10 | 4.5 / 6.2 | 4.5 / 6.2 / 6.2 | 96 | 20 / 37 / 57 | 57 / 75 | 0 |
| Before (original code) | 25 | 8.5 / 12.8 | 8.5 / 12.8 / 13.9 | 108 | 25 / 38 / 99 | 65 / 82 | 0 |
| Before (original code) | 50 | 15.9 / 24.9 | 15.9 / 24.9 / 26.4 | 113 | 26 / 35 / 126 | 69 / 84 | 0 |
| `off`, measured with the rows below | 5 | 3.0 / 3.1 | 3.0 / 3.1 / 3.1 | 98 | 15 / 37 / 41 | 50 / 55 | 0 |
| `off`, measured with the rows below | 10 | 4.3 / 5.9 | 4.3 / 5.9 / 5.9 | 101 | 21 / 33 / 69 | 55 / 69 | 0 |
| `off`, measured with the rows below | 25 | 8.3 / 12.6 | 8.3 / 12.6 / 13.7 | 109 | 20 / 36 / 84 | 60 / 82 | 0 |
| `off`, measured with the rows below | 50 | 15.6 / 24.4 | 15.6 / 24.4 / 25.8 | 116 | 20 / 36 / 136 | 61 / 78 | 0 |
| `local`, 4 slots | 5 | 0.09 / 0.16 | 3.0 / 4.6 / 4.6 | 65 | 16 / 41 / 54 | 41 / 54 | 0 |
| `local`, 4 slots | 10 | 0.11 / 0.20 | 5.3 / 7.9 / 7.9 | 76 | 21 / 44 / 182 | 51 / 66 | 0 |
| `local`, 4 slots | 25 | 0.44 / 0.71 | 10.7 / 17.0 / 18.1 | 83 | 20 / 47 / 247 | 53 / 81 | 0 |
| `local`, 4 slots | 50 | 0.85 / 1.44 | 18.7 / 32.2 / 34.1 | 88 | 21 / 42 / 280 | 58 / 94 | 0 |
| `local`, 8 slots | 5 | 0.10 / 0.16 | 3.2 / 3.3 / 3.3 | 91 | 29 / 52 / 68 | 55 / 67 | 0 |
| `local`, 8 slots | 10 | 0.21 / 0.24 | 4.4 / 6.4 / 6.4 | 94 | 24 / 66 / 181 | 59 / 84 | 0 |
| `local`, 8 slots | 25 | 0.46 / 0.89 | 9.0 / 13.1 / 14.4 | 104 | 25 / 66 / 371 | 66 / 93 | 0 |
| `local`, 8 slots | 50 | 0.95 / 1.69 | 16.5 / 25.8 / 27.1 | 110 | 28 / 62 / 357 | 68 / 98 | 0 |
| 1 worker x 2 slots | 5 | 0.07 / 0.17 | 3.8 / 5.2 / 5.2 | 58 | 16 / 41 / 133 | 45 / 53 | 0 |
| 1 worker x 2 slots | 10 | 0.12 / 0.24 | 5.6 / 50.4 / 50.4 | 12 | 22 / 33 / 214 | 20 / 59 | 0 |
| 1 worker x 2 slots | 25 | 0.39 / 0.71 | 12.9 / 21.9 / 23.3 | 64 | 19 / 41 / 279 | 45 / 73 | 0 |
| 1 worker x 2 slots | 50 | 0.85 / 1.59 | 23.7 / 43.6 / 45.4 | 66 | 18 / 39 / 384 | 48 / 86 | 0 |
| 2 workers x 2 slots | 5 | 0.08 / 0.09 | 2.6 / 4.0 / 4.0 | 75 | 20 / 46 / 153 | 51 / 66 | 0 |
| 2 workers x 2 slots | 10 | 0.21 / 0.26 | 4.6 / 6.5 / 6.5 | 92 | 22 / 56 / 117 | 57 / 65 | 0 |
| 2 workers x 2 slots | 25 | 0.54 / 0.91 | 10.0 / 15.6 / 16.4 | 91 | 26 / 54 / 305 | 63 / 95 | 0 |
| 2 workers x 2 slots | 50 | 1.78 / 2.65 | 18.3 / 31.4 / 32.8 | 91 | 37 / 76 / 1164 | 71 / 97 | 0 |
| 2 workers x 4 slots | 5 | 0.17 / 0.28 | 2.6 / 3.8 / 3.8 | 80 | 32 / 66 / 176 | 52 / 82 | 0 |
| 2 workers x 4 slots | 10 | 0.36 / 0.56 | 4.2 / 5.6 / 5.6 | 107 | 27 / 185 / 192 | 57 / 74 | 0 |
| 2 workers x 4 slots | 25 | 0.54 / 0.86 | 8.1 / 12.3 / 13.1 | 114 | 26 / 48 / 406 | 66 / 93 | 0 |
| 2 workers x 4 slots | 50 | 1.07 / 1.96 | 15.3 / 24.6 / 25.6 | 117 | 22 / 51 / 459 | 63 / 100 | 0 |

One result stands out: *1 worker x 2 slots with 10 users*. One of its jobs needed a second attempt and was finished after 50 s. It was not lost, but the reason was not recorded. The same case was then repeated ten times: 100 of 100 jobs finished on the first attempt, each group in 8.5 to 8.9 s. The cause is unknown. The benchmark now records the reason for every repeated or slow attempt.

## Coding practice, all submitting at once

| Setup | Users | Response p50 / p95 (s) | Graded p50 / p95 / p99 (s) | Graded per minute | Other page p50 / p95 / max (ms) | CPU mean / max (%) | Errors |
|---|---|---|---|---|---|---|---|
| Before (original code) | 5 | 3.1 / 3.2 | 3.1 / 3.2 / 3.2 | 93 | 18 / 36 / 40 | 56 / 67 | 0 |
| Before (original code) | 10 | 5.1 / 5.4 | 5.1 / 5.4 / 5.4 | 111 | 28 / 55 / 106 | 67 / 87 | 0 |
| Before (original code) | 25 | 9.0 / 12.9 | 9.0 / 12.9 / 13.0 | 115 | 24 / 94 / 8838 | 73 / 93 | 0 |
| Before (original code) | 50 | 17.3 / 25.2 | 17.3 / 25.2 / 25.3 | 118 | 28 / 426 / 16467 | 64 / 94 | 0 |
| `off`, measured with the rows below | 5 | 3.0 / 3.1 | 3.0 / 3.1 / 3.1 | 97 | 21 / 45 / 60 | 56 / 61 | 0 |
| `off`, measured with the rows below | 10 | 4.8 / 5.2 | 4.8 / 5.2 / 5.2 | 114 | 18 / 36 / 101 | 61 / 70 | 0 |
| `off`, measured with the rows below | 25 | 8.1 / 12.0 | 8.1 / 12.0 / 12.1 | 124 | 22 / 146 / 7476 | 61 / 73 | 0 |
| `off`, measured with the rows below | 50 | 17.3 / 24.6 | 17.3 / 24.6 / 24.7 | 121 | 26 / 62 / 18709 | 60 / 84 | 0 |
| 2 workers x 4 slots | 5 | 0.07 / 0.11 | 2.8 / 2.8 / 2.8 | 105 | 17 / 47 / 58 | 57 / 62 | 0 |
| 2 workers x 4 slots | 10 | 0.12 / 0.25 | 4.0 / 5.7 / 5.7 | 105 | 22 / 58 / 214 | 60 / 65 | 0 |
| 2 workers x 4 slots | 25 | 0.30 / 0.55 | 7.8 / 13.0 / 13.1 | 114 | 24 / 53 / 355 | 63 / 93 | 0 |
| 2 workers x 4 slots | 50 | 0.48 / 0.96 | 14.6 / 25.4 / 26.4 | 114 | 25 / 56 / 667 | 64 / 94 | 0 |

"Other page" is the clearest difference. In the old way, practice requests filled the server's threads, and other people's pages waited behind them.

## Worker scaling

With 50 official submissions:

| Workers x slots | Graded per minute | Compared with 1 x 2 | Efficiency per slot |
|---|---|---|---|
| 1 x 2 | 66 | 1.0 | 100 % |
| 2 x 2 | 91 | 1.4 | 69 % |
| 2 x 4 | 117 | 1.8 | 44 % |

All workers share one processor and one Docker, so more slots help less and less. Separate machines should scale better, but that was not tested.

## Mixed traffic

13 official and 12 practice submissions arrive together, while six pages are opened again and again. No page failed.

| Page | Synchronous p50 / p95 / max (ms) | 2 workers x 2 slots p50 / p95 / max (ms) |
|---|---|---|
| Job search | 27 / 78 / 205 | 35 / 238 / 392 |
| Applications | 28 / 66 / 117 | 32 / 110 / 354 |
| Resume workspace | 29 / 93 / 357 | 29 / 128 / 354 |
| Company results | 42 / 129 / 153 | 58 / 215 / 746 |
| Admin dashboard | 34 / 107 / 155 | 38 / 133 / 386 |
| System health | 153 / 396 / 523 | 164 / 372 / 825 |

| Graded p50 / p95 (s) | Synchronous | 2 workers x 2 slots |
|---|---|---|
| Official | 10.8 / 13.5 | 7.7 / 11.3 |
| Practice | 10.4 / 11.4 | 13.1 / 17.3 |

At this moderate load the pages are **not** faster with workers, and some were slower. The benefit here is order: official answers are ready earlier, practice later. The synchronous way used up to 8 containers at once here, the workers 4.

A second test started 15 practice jobs first and 15 official ones 1.5 s later. Official: 6.1 s median, 10.4 s p95. Practice: 14.8 s median, 19.0 s p95. All were graded.

## Queue saturation

50 practice submissions on one worker with two slots: all graded after 67 s, no errors. Another page took 18 ms (median), 40 ms (p95) and 435 ms at most.

## Cost of the job system without Docker

A stand-in runner that answers at once, 400 jobs:

| Slots | Accepted per second | Processed per second | Per job and slot (ms) |
|---|---|---|---|
| 1 | 384 | 79 | 12.7 |
| 4 | 384 | 130 | 30.9 |
| 8 | 384 | 133 | 60.2 |

Claims run one after another, so this part levels off at about 130 jobs per second. Docker on this laptop reaches about 2 per second, so the job system is not the limit. These numbers say nothing about grading speed.

## Failures

12 users each, two workers with two slots, unless noted. *Attempts* above the number of jobs are repeated work.

| Injected fault | Result | Attempts | Finished after |
|---|---|---|---|
| One worker killed (lease set to 10 s) | 12 of 12 graded | 14 (2 `worker_lost`) | 24.3 s |
| Redis killed for 8 s, all its data lost | 12 of 12 | 12 | 9.6 s |
| Redis killed, never returns | 12 of 12 | 12 | 17.0 s |
| Every database connection cut | 12 of 12, one page view failed once | 13 (1 `database`) | 9.3 s |
| API killed after accepting 8 answers | 8 of 8 | 8 | 4.5 s |
| Every request sent 4 times, 50 extra messages | 10 jobs for 10 people | 10 | 7.8 s |
| Deadline passes while answers wait | 12 in time graded, 12 late refused, 12 companies told once | | 8.5 s |

With the normal lease of 30 s, recovery from a killed worker takes about 20 s longer than shown.

Lost submissions: 0. Submissions graded twice: 0.

## Resources

| Part | Memory measured | Limit |
|---|---|---|
| Worker | 110 to 146 MB each | 384 MB |
| Redis | 4 to 9 MB | 160 MB |
| Prometheus | 22 MB | 256 MB |
| Grafana | 205 MB | 320 MB |

The processor averaged 41 to 71 % and reached 100 % briefly with 2 x 4. Free memory stayed above 2.8 GB. One or two workers with two slots are a sensible setting for this laptop.

## Shared limits and cache

- Two processes, 200 requests, limit 30: exactly 30 passed.
- 32 callers asking for the same missing value: computed once.
- One embedding: 6.1 ms computed, 0.008 ms from memory (medians). The saving is real but small.
- The first call after Redis disappears was delayed by 0.5 s. Later calls skip Redis for a while.

## Bottlenecks

1. **Container start**, about 0.7 to 0.9 s per container. Reusing warm containers would be faster, but one candidate's program could then leave something for the next.
2. **The shared processor** of the laptop.
3. **Accepting 50 answers at once**: 1 to 2.7 s, because one API process validates and stores them.

## Run it again

From `backend`. A run creates its own PostgreSQL and a separate Docker project, and removes both.

```powershell
docker build -t recruito-code-runner:latest backend/docker/code-runner
```
```powershell
$env:BENCH_PARTS="distributed"; $env:BENCH_USERS="5,10"; .\venv\Scripts\python.exe -B qa_recruitment_data.py --execution-bench
```

(The first command runs from the repository root.)

| Setting | Values |
|---|---|
| `BENCH_PARTS` | `sync`, `local`, `distributed`, `traffic`, `mixed`, `saturation`, `simulated`, `killed`, `broker`, `nobroker`, `database`, `restart`, `duplicates`, `deadline`, `shared`, `scripts` |
| `BENCH_USERS` | for example `5,10,25,50` |
| `BENCH_SHAPES` | workers x slots, for example `1x2,2x4` |
| `BENCH_KINDS` | `official,practice` |
| `BENCH_OUT` | file for the results, one JSON object per line |

`scripts` tests `infra/start.ps1` itself and refuses to run while that infrastructure is in use.
