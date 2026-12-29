# RecruitO ranking fairness evaluation

Run from the original backend folder. The controlled experiment uses local MiniLM, LightGBM and scikit-learn and needs no database. Specify a new output file each time.

```powershell
$env:HF_HUB_OFFLINE='1'
$env:OMP_NUM_THREADS='3'
.\venv\Scripts\python.exe -B audit_ranking.py --out "$env:TEMP\fairness-$(Get-Date -Format yyyyMMdd-HHmmss).json"
```

## Scope

576 synthetic job-application pairs across 24 jobs. Twelve jobs train the models, four validate and eight are held out. Each job has six qualification profiles and four matched variants per profile. Each set varies labeled age (25, 55) and gender (woman, man). These are scripted test inputs with limited coverage. Contact tests deliberately place skill terms inside contact details. Formatting tests use nonbreaking spaces and Windows line endings. Qualification templates repeat. No human relevance judgments or real demographic data are included.

The test checks all six methods against identical qualifications, requiring invariant scores and group metrics on matched variants. A separate stress test removes one relevant profile per held-out job from scoring in one intersectional group. It should raise coverage alerts. Missing evidence calls for manual follow-up. Never infer a mismatch or rejection. Real withdrawal or profile privacy rules still apply.

## Interpretation

The report compares group means within jobs, then averages comparable jobs equally. Top five is a hypothetical review cutoff, not a hiring action. Ties share the available places and discounted attention equally. Coverage measures scorable profiles. TPR and FPR measure top-five inclusion conditional on positive and negative reference labels. Exposure discounts each position by 1/log2(position+1) through position five. A ratio compares lowest and highest group averages, with null when both are zero. The worst within-job gap reveals cancellation across jobs. Unsupported comparisons are explicitly marked. Synthetic flags are diagnostic, not legal thresholds or a fairness certificate. These are descriptive data, not significance tests.

## Optional offline audit for authorized test data

Use the signed workflow in RANKING.md. Add --audit-groups D:\Private\groups.jsonl to train_ranking.py. Supply one JSON line per held-out pair for the exact signed export. Example structure only

```json
{"job":"exported-job-token","candidate":"exported-candidate-token","group":"G1"}
```

Only opaque codes G0 through G999 are accepted. Keep the codebook private. Use independently authorized group data, never infer group membership or attach it to model inputs. The application does not collect these attributes. Linking an export requires an authorized matching process outside RecruitO. Use a separate sidecar per comparison, including intersectional groups. The report contains aggregate counts and rates. Keep reports and sidecars access-controlled. Never publish small samples. Groups under ten rows are rejected. Conditional metrics with fewer than ten observations in a group across comparable jobs are withheld. This minimum is a reporting safeguard, not adequate evidence of fairness. The audit of exported pairs cannot measure people absent from that export.

## Operational notes

The ranking pipeline filters explicit labeled identity fields, email addresses and URLs. It cannot reliably remove unmarked names, indirect proxies, all languages or every document format. Examine parser errors and missing evidence separately. Reviewed documents whose evidence changed may need fresh review. Models trained on evidence-v2 require retraining and fresh signed approval for evidence-v3. No model is automatically promoted by an audit. Job decisions remain with the recruiter.
