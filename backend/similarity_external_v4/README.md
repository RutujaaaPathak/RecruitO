# External benchmark of RecruitO syntax-4

[Metrics](metrics.md) | [Pinned source manifest](sources.csv) | [Pair results](pairs.csv) | [Cohorts](groups.csv) | [Exact group diagnostics](diagnostics.csv) | [Alias check](alias_check.csv)

24 LeetCode problems outside the previous synthetic consecutive-run tasks and RecruitO guide list. The files were fetched from walkccc/LeetCode (MIT), neetcode-gh/leetcode (MIT) and doocs/leetcode (CC BY-SA 4.0). Each file was checked against its pinned Git blob. No external code was executed or redistributed. This measures static comparison without the database. No detector thresholds were changed. Prior exposure by any contributor cannot be ruled out.

Each task and language has three separately maintained public implementations. All three unordered pairs provide provisional negative controls. None were byte-identical after trimming. Separate repository provenance cannot establish independent authorship. The positive probes are exact copies, lexical identifier rewrites, and the same rewrites with a small extra helper. Rewrites are uncompiled stress tests and share the original implementation. No trials of independently rewritten algorithmic logic were included. Results are correlated within tasks and the 3:1 class mix is artificial. Confidence in generalization is limited.

All 864 pairs were eligible. Priority matched the benchmark label in 859/864 (99.42%). 43/216 controls had any report evidence, but only two reached priority. Both scored 68 for problem 102, binary tree level order traversal, with queue processing by level and left then right insertion. Python involved walkccc and doocs. Java involved neetcode-gh and doocs. Both flags are consistent with ordinary algorithm overlap. All three misses came from one 58-token Python heap solution for problem 215. Even its exact copy scored 100 but remained context only. Removing pairs involving the six files with multiple class Solution declarations leaves 2/204 control flags and 627/630 positive hits.

No normalized clusters or priority flags appeared in the 72 three-origin cohorts. The same two pair alerts disappeared with cohort filtering. Four identical copies clustered for all 216 files. In groups of two originals and two lexical rewrites the primary probe detected Python 72/72, Java 59/72 and C++ 35/72. The initial rewrite edits plain identifier nodes only. Identical text can also occur as field or type identifiers, changing alias relationships. A supplemental probe left mixed-role names untouched. Every source still changed and all 216 groups clustered. This follow-up is diagnostic, not a replacement for the original outcome. Grouping requires consistent full-stream alias structure.

Run from backend in PowerShell with public GitHub access and a new directory.

```powershell
$env:PYTHONPATH = "."
$out = "external_" + (Get-Date -Format yyyyMMddHHmmss)
.\venv\Scripts\python.exe -B tests/similarity_external.py $out
.\venv\Scripts\python.exe -B tests/similarity_external_diagnostics.py $out
```
