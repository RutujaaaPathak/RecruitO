# RecruitO similarity audit • syntax-3

[Full matrices and score bins](metrics.md) · [Pair evidence](pairs.csv) · [Generator](../tests/similarity_benchmark.py)

## Scope
The outcome measured is queue priority for a pair of solutions. It cannot establish authorship, intent or misconduct. No submission was taken from the live database. No thresholds were fitted. The corpus is a controlled stress test, with no independent human labels or representative production prevalence.

Four variations of a consecutive-run aggregation task use different predicates and contributions. Per language and task, five derived positives cover exact copying, identifier and whitespace edits, temporary extraction, statement movement and loop conversion. Five controls cover a separately constructed forward accumulator, reverse traversal, a nested run search and that search with shared helper code known or unknown to the detector. One short copy per language tests abstention. Each language combination adds four direct translations and four alternate designs. Labels follow construction history. These examples share scaffolding, are statistically dependent and cannot substitute for independently authored human solutions. Loops and input sizes are bounded for checks. Each same-language pair agreed on 100 generated arrays, with Python run locally and Java and C++ compiled in offline Docker. This is equivalence sampling, not proof of correctness.

## Measurements
A true positive means the designated copy reached review priority. A false positive means a control reached that priority. Skips count as no flag, including out-of-scope language pairs in the combined table. Each pair was analyzed alone. In a cohort, patterns shared above the frequency cutoff are suppressed. Even four identical submissions together produced no pair in the regression test. Large-batch retrieval cannot be inferred from the pair experiment.

Each diagnostic column uses a fixed 65 cutoff on a 100-point scale. AST compares multisets of local named node and child types. Token uses exact 4-gram multiset Dice. Normalized uses distinct identifier-normalized 12-token window Dice after known guide and starter removal. Blend uses 55% normalized, 30% syntax and 15% token. Experimental adds 25% cosine embedding to 75% blend. Both diagnostic blends omit production gates. Embedding uses offline all-MiniLM-L6-v2, 256 model tokens maximum, unchunked raw text, rounded cosine times 100. This general text model is outside RecruitO's detector and can truncate shared headers. Encoding 123 distinct texts took 10.367 s excluding startup. Direct comparisons between grammars are diagnostic only.

Production limits comparisons to the same problem fingerprint and language and filters invalid, short, common or template-heavy evidence. At least eight shared patterns and either 25 normalized points or 60 containment points are needed for a reported match. Priority additionally requires both sides at least 70 tokens, at least 28 shared patterns covering 35% of the shorter token count, and either 65 blend points or both 80 containment and 60 syntax points. Context in the table means any match including priority. No probability model or calibrated likelihood exists. Only 13 of 25 reported pairs scoring 65–79 were positives. Task 0's identical Python solution scored 100 but remained context only. Task 0's unrelated implementations sharing ten helper functions scored 75, 77 and 76 for Python, Java and C++. All 12 template flags disappeared when supplied as starter metadata. The snapshot serializer has no starter_code field, so this service-level mitigation cannot be assumed for live assessments. Verify template provenance before review. Do not change cutoffs from this small benchmark.

## Reliability and data protection
36 tests passed in 66.15 s, including existing results regressions. Sparse 100/500/1000 submission scans took 0.127/0.743/1.213 s with 2.25/11.19/22.54 MiB peak traced Python allocations on separate memory runs. Dense 1000 submission scan took 1.517 s and 20.49 MiB traced. All 500 injected pairs matched, only the top 100 retained. Tracing excludes native parser memory, server RSS and database buffers.

Three independent loopback Uvicorn processes on one host each scanned a separate 1000-submission question. POST times were 1.952, 1.955 and 1.948 s. Returned top 100 pairs including regions were equal. Nine simultaneous POSTs for one fresh question returned three successes in 1.906, 1.899 and 1.885 s and six 429 responses. History contained one report. Clients need bounded retry with jitter. This is a single burst with synthetic Python submissions and legacy question metadata, not sustained throughput or a multi-host benchmark.

Isolated PostgreSQL tests checked anonymous denial, company approval, foreign company, admin and candidate denial, applicant and submission eligibility, deleted candidates, different frozen versions, history reuse, changed inputs, stale excerpt denial, no-store headers and hidden sentinel exclusion. Stored report JSON excluded source. Excerpts include whole lines and can include surrounding comments or sensitive code. Access depends on any application to the owning company plus assessment assignment, not a particular job link. Recheck this policy before wider rollout. Browser behavior, production access logs and full penetration testing were outside scope.

## Corrections and reproduction
Ignored comments and imports previously affected parent syntax signatures. A leading Python comment reduced structural similarity to 98 and the index to 99. Pair orientation depended on input order. Filtering child signatures and sorting by assignment fixed these defects across all three grammars. Version syntax-3 separates new scans from old reports. Existing stored data was untouched.

From the original backend directory in PowerShell with the local virtual environment, cached MiniLM, PostgreSQL 17 and pgvector installed, use a new output folder and the audit flag. The flag selects empty-schema metadata creation instead of the legacy migration test.

```powershell
$env:SIM_AUDIT = "1"
.\venv\Scripts\python.exe -B qa_recruitment_data.py --similarity
$env:PYTHONPATH = "."
.\venv\Scripts\python.exe -B tests/similarity_benchmark.py ("similarity_" + (Get-Date -Format yyyyMMddHHmmss))
```

Future validation should use consented independent solutions, held-out problem families, real starter metadata, realistic cohort sizes and per-language length strata. Measure top-100 recall and reviewer workload before changing priority or adding a code-specific encoder.
