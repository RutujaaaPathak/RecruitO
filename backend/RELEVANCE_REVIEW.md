# RecruitO ranking reviews

Open Company Dashboard → Job Postings → a job → Review applicants. Do this before ranking or changing hiring stages. Only the approved company owner can review. The queue includes visible, active applicants still in the applied stage with no hiring stage recorded. A private profile or withdrawal excludes the pair. Review order is independent of the model. The queue hides candidate names, contact details, scores and hiring outcomes.

Use the job requirements and evidence shown. A missing keyword is not proof of a mismatch. Review project and certification mentions as unverified indicators. Skip if the material is insufficient, the parser is unclear, or you already saw the applicant's scores. Binary choices require independent review confirmation. Independence is self-attested. No system can establish that a reviewer has never seen an external score.

- Relevant supplies a binary 1. Select the strongest supporting reason.
- Not relevant supplies 0. Require a substantive mismatch in skills or scope.
- Insufficient evidence supplies no label. It counts as reviewed.
- Retract makes an earlier review ineligible and returns the item to pending.

Select an earlier applicant in the dropdown to correct or retract while eligible. Saving appends a revision. Only the latest revision counts. Changed job or document evidence invalidates old labels. Review history remains separate from application status. Never infer labels from status or ATS results.

## Offline data preparation

No online training or bulk personal-data download is enabled. The controlled export joins current labels to an operator-approved JSON Lines manifest stored outside Git. Obtain authorization for each pair and verify that de-identified text matches the reviewed evidence. The approval flag records your assertion and cannot enforce de-identification. Include only the required fields and omit all sensitive details. Example structure only

```json
{"application_id":123,"approved":true,"split":"train","resume":"Built a Python API","skills":["Python"],"description":"Develop Python APIs","experience":"2 years"}
```

Use train, validation or test. Allocate all linked job and candidate identities to the same partition. Use one combined manifest per dataset. IDs are pseudonymized with a fresh key on each export, so never combine separate exports. The exporter ignores supplied labels and excludes stale, withdrawn, private, retracted and uncertain reviews. Re-export before training and after any relevant privacy change. Securely manage exported files under your retention policy.

The authorized exporter signs only approved, independently reviewed data. Use a dedicated Ed25519 private key stored outside Git with access limited to the export operator. Never use production keys for synthetic runs. The exporter writes a .proof.json signature alongside the dataset. Transfer both files to the trainer. Share only the independently trusted public key with the trainer and API. See RANKING.md for the separate release signature.

From the original backend folder in PowerShell

```powershell
.\venv\Scripts\python.exe -B export_reviews.py --review-key D:\Private\reviews-private.pem --manifest D:\Private\approved.jsonl --out D:\Private\reviewed.jsonl
$env:RECRUITO_REVIEWS_PUBLIC_KEY = 'D:\Trusted\reviews-public.pem'
.\venv\Scripts\python.exe -B train_ranking.py --reviewed D:\Private\reviewed.jsonl --out D:\Private\models
```

Output must be a new path. Consult RANKING.md for minimum group sizes, held-out testing, deployment gates and limitations. Do not deploy without quality and fairness checks. These labels measure evidence of job relevance, not hiring success.
