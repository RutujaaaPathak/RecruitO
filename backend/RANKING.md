# RecruitO ranking

Open Company Dashboard → Job Postings → a job → Rank applicants. Each request saves a run for scorable applications. Only an approved owner or admin can request results or GET /jobs/{job_id}/ranking/history (up to 500 recent entries). History stores IDs, model, hash, positions, scores and timestamps. No names, resume text or raw model inputs are stored there. Profile visibility and withdrawal are rechecked on history reads. Review other applications in Applicants. Do not treat an empty result, missing evidence or low score as a rejection. No hiring action is triggered.

## Run in PowerShell

From the original backend directory using its configured virtual environment, with the approved 0025_ranking_history schema installed

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-ranking.txt
.\venv\Scripts\python.exe -B run_chat_backend.py
```

In a separate terminal in frontend run `npm.cmd run dev`. Ranking uses local MiniLM and does not call Gemini. With no approved model or failed inference, the ranking view recalculates ATS from filtered evidence and current job requirements. The original application score and historical rankings stay unchanged. Documents without usable text need manual review. See FAIRNESS.md for controls and limitations. Evidence uses the latest document uploaded by application time. RecruitO does not store a permanent application document snapshot, so deleted documents cannot be recovered.

## Reproduce the synthetic benchmark

Source [Michael Ozon, candidate-matching-synthetic](https://huggingface.co/datasets/michaelozon/candidate-matching-synthetic), MIT per repository metadata. Use only for synthetic tests. No dataset files are redistributed here.

```powershell
$dir=Join-Path $env:TEMP 'recruito-ranking-178ab864'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
foreach($name in 'jobs','resumes','matches'){
$file=Join-Path $dir "$name.parquet"
if(!(Test-Path $file)){Invoke-WebRequest "https://huggingface.co/datasets/michaelozon/candidate-matching-synthetic/resolve/178ab864dcad9910c5670d43e4bdbbb901a11f18/$name/train-00000-of-00001.parquet" -OutFile $file -ErrorAction Stop}
}
$env:OMP_NUM_THREADS='3'
$env:HF_HUB_OFFLINE='1'
.\venv\Scripts\python.exe -B train_ranking.py --synthetic $dir --out "$env:LOCALAPPDATA\RecruitO\ranking\synthetic"
```

Offline mode needs cached sentence-transformers/all-MiniLM-L6-v2. The seeded sample takes 60/15/15 separate jobs, each with five listed relevant resumes, up to five unlisted same-role resumes, and other unlisted resumes treated as negatives. Absence from the list is a proxy, not independently verified irrelevance. No shared job or resume IDs across splits. Similar templates may recur. Relevance is binary. Validation and test labels are never fitted. The same synthetic benchmark was inspected during feature development and is unsuitable for final quality claims.

The original ATS and MiniLM baselines use the resume summary plus skills against the description plus must-have skills. TF-IDF vocabulary and medians use only training rows. Supervised inference limits resume embeddings to canonical skills plus explicit matches. Project/certification lines and years on lines containing a required skill are heuristic, unverified evidence. Unknowns are filled from training medians, or zero when a column has no observations. Synthetic rows lack rich projects, job-specific experience thresholds and certifications. No verified skill, mandatory education, or job-linked assessment fields currently exist. Never join a company test by candidate alone or use mock scores or hiring status. 

Reports contain validation and test metrics averaged over jobs. Scores use ten decimal places for ordering. Equal scores share competition ranks (1, 1, 3). NDCG, precision, recall and reciprocal rank average over all equivalent orders within tied blocks. The first relevant position uses sampling without replacement. Training groups are ordered by content independently of random identifiers. Stability compares normalized scores after reversed-input realignment. Randomized IDs, signature metadata, versions and latency can vary between exports. Latency is warm batch elapsed time per pair including feature preparation, excluding database, network and startup. Logistic contributions are coefficient times input. Tree models use native TreeSHAP. Contributions add to the raw score with the intercept or expected value. Values are local model effects, not causal claims.

## Reviewed data and controlled deployment

Use only independently reviewed, authorized, de-identified job/resume pairs with stable pseudonymous IDs. Assign entire connected candidate/job groups to separate partitions. Use the signed export from RELEVANCE_REVIEW.md. It produces JSON Lines with fields split (train, validation or test), job, candidate, description, skills (array of required strings), resume (de-identified string), optional experience (job requirement string) and label (integer 0 or 1 from a review rubric). Include at least two jobs per partition and ten candidates per job with both labels. This is a technical minimum only. Keep reviewed data and artifacts in an access-restricted folder outside Git. Never relabel synthetic rows as reviewed.

```powershell
$env:RECRUITO_REVIEWS_PUBLIC_KEY = 'D:\Trusted\reviews-public.pem'
.\venv\Scripts\python.exe -B train_ranking.py --reviewed D:\Private\reviewed.jsonl --out D:\Private\models
```

Use the report to select by validation performance. Require a fresh independent holdout, exposure and subgroup fairness review, privacy review and owner sign-off before deployment. The dataset and its .proof.json sidecar must remain together. Training checks the exact signed bytes. Approval binds a specific model version to that review proof. Signatures identify trusted operators and protect integrity. They cannot establish human judgment, accuracy or fairness. Synthetic exercises must use separate disposable keys that production never trusts.

The release officer must verify the experiment and its training inputs before signing. Use a different Ed25519 key from the exporter. Keep both private keys on their respective offline hosts in access-controlled, unencrypted PKCS8 PEM files. Configure only the two independently trusted public PEM files on the API. Existing unsigned artifacts must be re-exported, retrained and approved.

```powershell
$env:RECRUITO_REVIEWS_PUBLIC_KEY = 'D:\Trusted\reviews-public.pem'
$v = Read-Host 'Approved reviewed version'
.\venv\Scripts\python.exe -B approve_ranking.py --model "D:\Private\models\$v.json" --dataset D:\Private\reviewed.jsonl --approve-version $v --release-key D:\Private\release-private.pem
```

Deploy the model and its .approval file together. Removal of approval invalidates subsequent requests even after a successful load. Missing or invalid signatures cause ATS fallback. Never accept client-provided paths. Pin the approved 64-character version from the report via the backend process environment.

```powershell
$env:RECRUITO_REVIEWS_PUBLIC_KEY = 'D:\Trusted\reviews-public.pem'
$env:RECRUITO_RELEASE_PUBLIC_KEY = 'D:\Trusted\release-public.pem'
$env:RECRUITO_RANK_SHA256 = Read-Host 'Approved reviewed version'
$env:RECRUITO_RANK_MODEL = "D:\Private\models\$env:RECRUITO_RANK_SHA256.json"
.\venv\Scripts\python.exe -B run_chat_backend.py
```

Restart without these process variables to return to ATS. Files are JSON with coefficients or native LightGBM text, identified by the SHA-256 digest of canonical payloads. Use trusted artifact storage. Local content-addressed reports replace an external experiment server for this single-machine setup. No external telemetry is required.

For isolated tests use the following from backend. Never set RANKING_QA for a real database.

```powershell
$env:DATABASE_URL = 'sqlite://'
.\venv\Scripts\python.exe -B -m pytest -q tests/test_job_ranking.py tests/test_ranking_integrity.py
Remove-Item Env:DATABASE_URL
```
