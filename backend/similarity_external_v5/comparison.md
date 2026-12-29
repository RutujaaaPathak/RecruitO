# Coding review benchmark • syntax-4 to syntax-5

Outcome is priority for human inspection. Scores were unchanged on all 1,011 original benchmark rows. All original labels, variants and source manifests matched. No model training, production data access or automatic hiring action was involved.

| Pair set | TP | FP | TN | FN | F1 |
|---|---:|---:|---:|---:|---:|
| Synthetic same-language, both versions |59|0|60|4|96.7%|
| Synthetic including unsupported translations, both |59|0|72|16|88.1%|
| External repeat, v4 |645|2|214|3|99.6%|
| External repeat, v5 |648|0|216|0|100%|
| Additional 12 problems, v5 only |318|1|107|6|98.9%|

[Same synthetic cases](../similarity_v5/metrics.md) • [External repeat](metrics.md) • [Additional cases](../similarity_holdout_v5/metrics.md)

The external repeat is now a regression suite. Changes were informed by its known failures. The two level-order traversal controls remained visible at index 68 with limited support. The three heap variants had enough near-complete overlap to reach priority. Mixed-role groups detected rose from 166/216 to 216/216, including Java 59 to 72 and C++ 35 to 72. No control groups were flagged among 72. Identifier aliases are now assigned per grammar kind. This is not semantic scope resolution.

The added set used problem IDs 11,15,22,33,42,49,62,91,139,143,198,230 from the same pinned repositories. The IDs were disjoint from the previous external set. Shared algorithms and previously published guides are possible. The detector was frozen before these results. One Java Group Anagrams control scored 86. Another Java file failed parsing, excluding three copy probes and two control pairs. The three House Robber Python probes derived from a 48-token solution with one call. They remained context only. 107 of 108 derived groups were detected and 0 of 36 controls clustered. Skips count as no flag. See [pair details](../similarity_holdout_v5/pairs.csv).

Cross-repository controls are provisional. Independent authorship cannot be verified. Positive probes are exact, identifier-rewritten or extended versions, not independent human rewrites. The results do not estimate misconduct probability.

Reproduce in PowerShell from backend with cached MiniLM and access to public GitHub. Choose unused output names.

```powershell
$env:PYTHONPATH="."
.\venv\Scripts\python.exe -B tests/similarity_benchmark.py repeat_synthetic
.\venv\Scripts\python.exe -B tests/similarity_external.py repeat_external
.\venv\Scripts\python.exe -B -c "import sys;sys.path.insert(0,'tests');import similarity_external as ext; from similarity_external_score import score; ext.TASKS=(11,15,22,33,42,49,62,91,139,143,198,230);score(ext.freeze(),ext.TASKS,ext.LANG,ext.REPOS,ext.Path('repeat_extra'))"
$env:SIM_AUDIT="1"
.\venv\Scripts\python.exe -B qa_recruitment_data.py --similarity
```
