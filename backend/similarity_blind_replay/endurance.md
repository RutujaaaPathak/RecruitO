# Similarity API memory and endurance

## Protocol

Three independent loopback Uvicorn processes on one Windows host used a freshly provisioned local PostgreSQL test cluster, 1,000 synthetic eligible candidate assignments and three equivalent Python questions. Each wave ran one authenticated POST per worker followed by report retrieval. Changes to synthetic trailing comments produced new input fingerprints while preserving evidence. No real accounts, emails or migrations were involved.

Every fresh report had 500 injected pair matches. The top 100 retained pairs, scores and line regions had to match across all instances and waves. The harness checks the count of distinct new report IDs in PostgreSQL. A separate nine-request race targets the same fresh question, expecting per-worker admission control and exactly one persisted report.

POST timings exclude follow-up GETs and fixture updates. Wall time includes them. Working set was sampled for the three server processes about every 100 ms via psutil. Aggregate peak sums concurrent samples, excluding the client and PostgreSQL. Shared pages may be counted more than once. Python allocation peaks come from separate tracemalloc runs. This is a single-host test, not a forecast of production capacity or a proof against leaks.

## Memory changes

The detector now packs token line coordinates in an unsigned integer array. It shares equal token tuples, syntax tuples and normalized windows through a request-local pool bounded at 8,192 keys per cohort. It releases temporary maps earlier and trims sorted detail candidates at 200 entries, retaining the best 100 and a separate total. This keeps the output contract and syntax-6 scoring unchanged. No global candidate cache was introduced.

The original blind run and the optimized replay had byte-identical sources.csv, pairs.csv and groups.csv. The code hashes in each metrics file intentionally differ.

## Matched workload

First 90 scans with a growing trailing comment on both versions. A first attempt failed only during the harness's final latency summary; that run was excluded and the corrected baseline rerun.

| Metric | Baseline | Optimized |
|---|---:|---:|
| Peak traced allocations, sparse 1,000 |31.12 MiB|14.94 MiB|
| Peak traced allocations, dense 1,000 |29.12 MiB|13.02 MiB|
| Aggregate worker peak RSS |534.1 MiB|478.2 MiB|
| Wall time |29.65 s|28.43 s|
| POST median |780.5 ms|740 ms|
| POST p95 |945 ms|962 ms|
| POST maximum |988 ms|1,104 ms|

The median improved 5.2% while p95 rose 1.8%. One run per configuration is insufficient to establish a latency improvement. Traced allocations fell 52.0% and 55.3%. Sampled process peak fell 10.5%.

## Extended load

Growing-input diagnostic: 540 fresh reports in 217.38 seconds, 973 ms median, 1,299 ms p95, 1,482 ms maximum, 483.2 MiB aggregate peak. First and last 15 medians were 731 and 1,289 ms. The fixtures accumulated a new line per wave, increasing parser work. A separate external replay overlapped part of this run. The harness now replaces a single fixed-width comment each wave. The growing-input numbers remain here for transparency.

Final fixed-width workload: 180 waves, 540/540 fresh persisted scans in 170.99 s (3.16 scans/s including synthetic updates and GETs). POST median 731 ms, p95 886 ms, maximum 1,043 ms. First 15 median 718 ms, last 15 median 726 ms. The first 90 took 27.61 seconds. Three-worker aggregate peak was 481.1 MiB across 1,558 samples.

| Worker | Start MiB | Peak MiB | End MiB |
|---|---:|---:|---:|
| A |154.5|160.2|160.1|
| B |154.2|161.0|160.9|
| C |153.5|160.2|159.6|

Working sets ended near their peaks. Longer monitoring is needed to distinguish allocation reuse from continued growth. The fixed-input result did not reproduce the earlier large latency drift. The concurrent duplicate race produced three HTTP 200 and six HTTP 429 responses with one stored report. All 45 tests passed in 213.48 s.

## Final fixed-input reproduction

PowerShell from backend. Requires PostgreSQL 17 with pgvector and psutil accessible to the test interpreter. The local psutil directory was already available. Use the audit flag to bypass the launcher's legacy migration path.

```powershell
$env:PYTHONPATH="$env:TEMP\recruito-review-qa-tools"
$env:SIM_AUDIT="1"
$env:SIM_SOAK="1"
$env:SIM_WAVES="180"
.\venv\Scripts\python.exe -B qa_recruitment_data.py --similarity
```
