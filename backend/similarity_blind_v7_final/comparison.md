# RecruitO syntax-7 review regression

[Original blind results](../similarity_blind_v6/metrics.md) · [Final replay](metrics.md) · [Pair data](pairs.csv) · [Groups](groups.csv) · [Sources](sources.csv)

The original blind run informed these fixes. This replay measures regression behavior on known examples. Public controls are provisional because different repositories may share sources. No match proves copying or misconduct. The 263 available files, including their pinned hashes, matched the original manifest. Seven unavailable source paths remained missing.

| Review outcome | syntax-6 | syntax-7 |
|---|---:|---:|
| Derived pairs prioritized |729/789|789/789|
| Control pairs prioritized |4/256|0/256|
| F1 |95.8%|100%|
| Derived groups found |260/263|263/263|
| Control groups found |0/83|0/83|

Four standard-algorithm controls retained their scores of 77 (Java palindromic substrings), 70 and 72 (Python and Java daily temperatures), and 70 (Python partition labels). They stay context only. At least 90% syntax overlap with under 60% raw token overlap and under 80% containment calls for more evidence. Heavily rewritten copies may also meet this condition.

Short routines of 30–69 tokens can qualify with at least 18 surviving distinct patterns covering 35% of the token count. This path requires one return, computational evidence, consistent renaming across the entire shorter routine or a complete top-level prefix, a length ratio at most two, complete containment of the shorter patterns and at least 65% syntax overlap. It includes semicolons following C++ classes. Trivial code below 30 tokens remains excluded. Independently written canonical solutions can coincide, particularly on short tasks.

The Java parser can retain evidence when the only missing element is a zero-width final closing brace of the last top-level class at EOF. The original bytes and lines stay intact. Ambiguous errors and missing method bodies remain excluded. This does not imply compilation. The dashboard identifies recovered inputs. Historical reports keep their own version.

The initial syntax-7 trial in similarity_blind_v7 preceded the final parser fixes. Use similarity_blind_v7_final. The earlier 864- and 432-pair suites produced byte-identical source, pair and group CSVs compared with version 6. All 147 synthetic priority decisions were unchanged, including previous abstentions and unsupported cross-language comparisons.

## Reproduction

Run in the original backend using PowerShell with public GitHub access for the static replay, local PostgreSQL 17 with pgvector and installed psutil test tools. Keep SIM_AUDIT set for isolated metadata creation without migrations.

```powershell
$env:PYTHONPATH="."
.\venv\Scripts\python.exe -B tests/similarity_blind.py ("replay7_" + (Get-Date -Format yyyyMMddHHmmss))
$env:PYTHONPATH="$env:TEMP\recruito-review-qa-tools"
$env:SIM_AUDIT="1"
$env:SIM_SOAK="1"
$env:SIM_WAVES="180"
.\venv\Scripts\python.exe -B qa_recruitment_data.py --similarity
```

## Sustained API test

[Filtered test log](soak-20261224220209.txt)

180 waves on three local Uvicorn processes with a disposable PostgreSQL cluster and fixed-width synthetic changes. Each report covered 1,000 Python submissions, with 500 matches and identical top 100 evidence across instances. All 540 fresh reports persisted in 133.60 seconds. POST median was 508 ms, p95 857 ms and maximum 934 ms. Medians for the first and last 15 were 788 and 490 ms. The prior version's median and p95 were 731 and 886 ms. Timing varies across runs and machines. Aggregate sampled worker RSS peaked at 484.0 MiB versus 481.1 previously. The 1,000-source sparse tracemalloc peak stayed at 14.94 MiB. The nine-request duplicate race produced three HTTP 200 and six HTTP 429 responses and one stored report. All 50 tests passed. This single-host exercise cannot establish multi-host capacity or long-term leak freedom.
