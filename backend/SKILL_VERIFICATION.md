# Skill verification v1

The reports summarize performance within a limited set of scored tasks. The confidence index is a deterministic policy, not a calibrated probability, professional credential or hiring recommendation. It never changes ATS, semantic similarity, candidate ranking, application status or ML labels.

## Report boundaries

- Candidate Profile calls GET /profile/skill-verification. Authentication supplies the user ID. The report considers the current profile, default resume version (or the latest upload) and that user's completed practice only.
- Company Applicant Details calls GET /jobs/{job_id}/applications/{application_id}/skill-verification. The company must be approved and own the job. The application must belong to that job, must not be withdrawn and must reference a visible, active candidate. Claims come from the shared profile and most recent available resume uploaded by application time. Skills are limited to recognized job skills, with the description as fallback.
- Only submitted, frozen assignments issued to that applicant by that company contribute to the company report. Assignments are company-scoped and may cover other jobs at that employer. No private practice data contributes, even indirectly. No recruiter scores feed the private report. Never compare the two confidence values as though they were calculated from identical evidence.
- No raw answers, transcripts, test cases, resume snippets, employer notes or candidate identifiers are returned. The reports use no-store. They reconstruct dated evidence per request, using the current claim set. Refresh after a new completion. There is no separate ledger of past confidence values, no copy of deleted evidence and no model inference.

## Rule set

Reuse the resume parser, ranking qualification filter and project matches. A project mention is self-reported context, never scored. Use submitted programming languages for coding, and an explicit single recognized technology in a question for technical quiz and interview attribution. Treat ambiguous prompts, ungraded exercises, HR answers, incomplete tests, responses without completion dates and coding infrastructure errors as unavailable. The most recent eligible occurrence of matching task text per skill counts. Exact case-insensitive matching after whitespace normalization cannot detect paraphrases.

Within each skill, evidence type and attempt, average eligible item scores using their quality weights. The attempt quality is the mean item quality. Technical MCQ quality is 0.8 multiplied by min(1, item count / 3). Coding quality is 1 for independent or company tasks, 0.45 with hints, 0.35 when assistance is unknown and zero for viewed answers. Evaluated technical interviews carry 0.5, reduced to 0.2 for fallback practice evaluations. No proctoring or independent identity verification is implied.

For each group, w = quality * 2^(-age_days / 365), rounded to four decimals. Use UTC completion dates. Let M be the weighted mean percentage and D the weighted mean absolute deviation from M. Confidence is round(max(0, M - D/2) * min(1, sum(w)/1.6)). No positive weights means no numeric score.

1. If results from the last 180 days include both a score below 50 and one at least 75, cap confidence at 59. Assign Partially Verified at confidence >=40, otherwise Unverified.
2. Verified requires confidence >=75 and two groups with performance >=75 and quality >=0.75 in the last 365 days, at least one within 180 days.
3. Otherwise Partially Verified needs confidence >=40 and M >=60. A mean below 60 is Unverified. Remaining cases are Insufficient Evidence.

These thresholds need empirical validation before high-stakes use. Claim coverage depends on the existing vocabulary. An explicit keyword can be incidental. Review evidence manually and avoid adverse decisions based on missing data.

## Test

From backend, run the following command with the existing development environment. By default the test uses a dedicated in-memory SQLite database.

~~~powershell
.\venv\Scripts\python.exe -B -m pytest -q tests/test_skill_verification.py -p no:cacheprovider
~~~

## Load test

Run `.\\venv\\Scripts\\python.exe -B qa_recruitment_data.py --skill-load` from the backend directory on Windows with PostgreSQL 17 and pgvector. The QA launcher starts a fresh loopback-only PostgreSQL cluster and a Uvicorn listener. The benchmark uses synthetic data and disables ML email and the ML worker. No production credentials are used for authentication.

The fixture has 10,000 applicants and one million scored items before updates. Two waves each issue 480 requests across 240 candidate accounts and an approved recruiter with up to 48 client threads. The first phase compares identical evidence across accounts. The second checks distinct reports under concurrent private updates, employer updates and access revocation. Timings cover HTTP reads on a single machine, without the costs of external networks or grading new submissions.

### Sustained multi-instance test

From backend, run `.\venv\Scripts\python.exe -B qa_recruitment_data.py --skill-cluster 120` for a two-minute load window plus fixture setup and teardown. Three independent Uvicorn processes share the disposable database. 48 client threads alternate candidate and recruiter reads while a writer changes coding and interview evidence atomically. Each personal report must match a complete reference state. Private changes must leave recruiter output unchanged. After load, the test checks employer evidence changes and 96 denied reads after withdrawal or disabled sharing.

Both report routes use a read-only PostgreSQL repeatable-read transaction scoped to the request. An in-flight request can finish with the snapshot it authorized against. A new request after a committed revocation must deny access. These tests measure single-host HTTP performance and consistency, without testing multi-host networking or replica lag.

For PostgreSQL the test supports SKILL_TEMP_PG=isolated only with a fresh empty loopback database named postgres owned by testonly. Never point the test at a working database. No migration or real mail is required.

## Practical evidence

Projects, repositories and vivas are kept in a separate private report that reads this one and never changes its scores. See [GITHUB_SKILL_VERIFICATION.md](../GITHUB_SKILL_VERIFICATION.md).
