# RecruitO blind static evaluation

[Metrics](metrics.md) · [Source pins and missing files](sources.csv) · [Decisions](pairs.csv) · [Group checks](groups.csv)

## Protocol

The 30 problem IDs in tests/similarity_blind.py were fixed before running the existing syntax-6 engine. They are disjoint from both previous public benchmark lists and the synthetic run-aggregation task. Unseen refers to those evaluation sets. This does not establish that no developer has seen the problems. Problem families and repository coding styles can repeat.

Three public repositories at the same pinned commits as the earlier evaluation provided 263 of 270 requested files. Missing primary paths were recorded rather than replaced. Git blob identity was verified before static parsing. No third-party submission was executed. The three sources were walkccc/LeetCode, neetcode-gh/leetcode and doocs/leetcode. No production records were read.

Each available file yielded three positive probes, an exact copy, a lexical identifier rewrite, and the rewrite with an added helper. Each pair of distinct origins for the same task and language was a provisional negative. No cross-origin pair had identical trimmed text. Independent authorship cannot be proven. These transformations do not establish semantic equivalence or model sophisticated rewriting. Results are correlated within tasks, and precision depends on the artificial mix of 789 positives and 256 controls.

## Results

Queue priority is the measured outcome. Skips score as no flag. The 729 true positives, four control flags, 252 true negatives and 60 misses yield 93.9% overall agreement. 780 positive and 250 control pairs were eligible, giving 93.5% recall and 1.6% control flag rate among eligible pairs. All 780 eligible positives produced context evidence. 50 additional controls were context only.

Control flags occurred on Palindromic Substrings (Java), Daily Temperatures (Java and Python) and Partition Labels (Python). Standard algorithms are a plausible explanation. No copying or wrongdoing can be inferred. 51 missed probes remained available as context. Nine were skipped across three source files, including a 35-token Python example, a 38-token Java example and an incomplete Java class with a missing closing brace. The detector should not fabricate missing source text. Review thresholds were kept fixed.

260/263 derived four-member cohorts clustered. None of 83 three-origin control cohorts clustered, though one had a priority pair. The group count and the pair review count are different measures.

## Reproduction

From the original backend using PowerShell, a fresh output directory and network access to public GitHub:

```powershell
$env:PYTHONPATH="."
.\venv\Scripts\python.exe -B tests/similarity_blind.py ("repeat_" + (Get-Date -Format yyyyMMddHHmmss))
```

A replay after memory optimization is a regression check. Only the original run was blind.
