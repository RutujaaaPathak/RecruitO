# Syntax-6 review benchmark

[147 synthetic pairs](../similarity_v6/metrics.md) • [864 external pairs](metrics.md) • [432 additional pairs](../similarity_holdout_v6/metrics.md)

These are regression results. Known cases from all three sets informed the changes. Public controls use different repositories with unverified independent authorship. Positives are mechanical copies, lexical rewrites and rewrites with an extra helper. The endpoint is human-review priority. No scores represent probabilities.

| Corpus | TP | FP | TN | FN | F1 before | F1 after |
|---|---:|---:|---:|---:|---:|---:|
| Synthetic same language |59|0|60|4|96.7%|96.7%|
| Synthetic including unsupported ports |59|0|72|16|88.1%|88.1%|
| Original external |648|0|216|0|100%|100%|
| Additional external |324|0|108|0|98.9%|100%|

Both external source manifests were byte-identical to syntax-5. Only seven priority decisions changed. The additional set recovered three variants of a Java file with a bare divider between complete declarations and three variants of a 48-token Python implementation. One Java control with a single-pass library algorithm and 86 index points moved to context only. Its underlying score remains visible. The Java fallback is static recovery, not proof that a submission compiles. Python routines shorter than 40 tokens remain excluded.

The unchanged external group probes detected 216/216 and 107/108 derived groups with zero clusters across 108 control cohorts. The remaining miss involved a lexical renamer operating on the malformed Java file. Normalizing its separator before renaming gave a consistent four-member cluster in a separate diagnostic. This diagnostic does not replace the original result.

## Controlled performance

Four timed runs per version, alternating order, both versions loaded in the same interpreter, warmed published-guide indexes, garbage collection before each run, one problem and 1,000 Python submissions per run. Checked report equality apart from the new Java recovery counter. Times exclude HTTP, DB and tracemalloc. Syntax-5 was loaded from the pre-edit in-memory source. No candidate content retained between scans.

| Workload | Syntax-5 seconds | Syntax-6 seconds | Median reduction |
|---|---|---|---:|
| Unique constants |2.2037, 2.2255, 2.3305, 2.1420|1.8835, 1.8920, 1.9359, 1.7720|14.8%|
| 500 renamed pairs |2.1832, 2.1270, 2.1599, 2.0695|1.7497, 1.8365, 2.0763, 1.7370|16.3%|
| Identical |1.9774, 2.0088, 2.0577, 1.9458|0.1661, 0.1574, 0.1622, 0.1586|92.0%|

From the original backend in PowerShell with distinct output directories and the cached offline MiniLM model:

```powershell
$env:PYTHONPATH="."
.\venv\Scripts\python.exe -B tests/similarity_benchmark.py repeat_synthetic6
$env:PYTHONPATH="."; .\venv\Scripts\python.exe -B -c "import sys;sys.path.insert(0,'tests');import similarity_external as ext;from similarity_external_score import score; orig=ext.TASKS; extra=(11,15,22,33,42,49,62,91,139,143,198,230);ext.TASKS=orig+extra; data=ext.freeze();score(data,orig,ext.LANG,ext.REPOS,ext.Path('repeat_external6'));score(data,extra,ext.LANG,ext.REPOS,ext.Path('repeat_extra6'))"
$env:SIM_AUDIT="1"
.\venv\Scripts\python.exe -B qa_recruitment_data.py --similarity
```
