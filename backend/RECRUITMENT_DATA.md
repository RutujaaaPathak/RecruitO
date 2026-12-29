# Recruitment data operations v1

Run from the original RecruitO backend on Windows with the existing application and ranking dependencies.
The CLI needs no application schema changes or external model calls. The admin dashboard also provides an optional local scheduler.

## Admin dashboard

Open /admin/data-platform with an active administrator session. Run now queues a local extraction. Manual only is the initial setting. Saving a frequency schedules the first run one interval later. Further intervals count from completion, including after a failure. Switching to manual stops future timed runs and leaves any current or queued work intact. The backend polls every five seconds while running. Missed intervals coalesce into one run on startup.

The API returns aggregates only. Current quality warnings cover positive counts in the latest successful report. Use View to inspect an older report and its lineage. The last good report remains visible during failures. No email is sent. Quality warnings clear when the next successful report has no affected rows.

The scheduler uses control.sqlite for the schedule, heartbeat, queue and admin action log, and worker.sqlite for a process lock beside recruitment.sqlite. Protect all files using the same OS ACLs. Use one host and one shared local account per source. Separate hosts do not share this lock. If interrupted, the next worker may repeat the run but the mart reconciles changes idempotently. The API never exposes the signing key or starts reviewed training exports.

## Commands

~~~powershell
.\venv\Scripts\python.exe -B qa_recruitment_data.py
.\venv\Scripts\python.exe -B recruitment_data.py run
.\venv\Scripts\python.exe -B recruitment_data.py verify --run 1
~~~

The first command creates a disposable localhost PostgreSQL 17 cluster with pgvector, starts the synthetic integration test and stops only that cluster. The other commands operate on the configured local recruito database and require an active admin session. Enter its access token only at the local hidden terminal prompt. Never put it in shell arguments, reports or chat. Use the returned run number for verification.

PostgreSQL is the source of truth. The operator process uses repeatable-read, read-only transactions. Local outputs live under %LOCALAPPDATA%\RecruitO\Data\operational. Use a private OS account, encrypted disk and restrictive directory ACLs. Treat the SQLite file and backup copies as sensitive, pseudonymous data. The HMAC salt lives inside the file. File access bypasses application roles. Synthetic operation requires a disposable postgres database, testonly user and isolation flag. Keep separate test infrastructure and never import fixtures into operational tables. The source tables do not contain tamper-proof human-origin markers.

## Data contract

- candidates includes visible active candidate profiles with recognized declared skills. Missing skills are unknown. No resume text, names, contact data, credentials or transcripts are persisted.
- jobs includes status, posting date, company alias, vacancies and recognized skills. Demand counts open postings per skill once per job. It does not infer demand from descriptions.
- applications is one candidate/job pair. Conversion is currently accepted divided by all included applications, including withdrawn. Skill gaps compare current declared skills with current job skills for each application with known inputs. Neither metric reconstructs application-time evidence.
- Stage duration is mean elapsed time between first observations of successive status/stage combinations, restricted to observed exits. A status change also starts a new interval. Custom stage names are pseudonymized. Transitions between runs and prior history cannot be recovered.
- assessments records practice attempts and company assignment sections. interviews covers scheduled, mock, video and company interview sections. Only completed or submitted scored records contribute to means. Mock and video ratings use a 10-point scale converted to percent. Scheduled interviews have no normalized score. Company sections reuse existing scoring and frozen papers. Legacy papers use current questions. Empty assignments have unknown kind and score.
- reviews includes all visible application review revisions, including null decisions and retractions. This history is never used directly as a training table.

## Million-application benchmark

From the backend directory on Windows with PostgreSQL 17 and pgvector installed, run:

~~~powershell
.\venv\Scripts\python.exe -B qa_recruitment_data.py --million
~~~

Allow several minutes and several GB of free temporary disk space. The launcher uses an isolated test cluster, temporary local data directory and no real email. It creates 1,000 synthetic candidates and 1,000 jobs with one application per pair. The rest of the fixture provides representative scoring, interview and review records. The launcher prints summary lines after pytest finishes.

Four concurrent scheduler calls compete for one due run. The fixture advances only the stored deadline to exercise a five-minute schedule without waiting five minutes per cycle. It checks initial and unchanged loads, updates 1,000 applications and injects a failure after staging 101 additional changes. The FastAPI lifespan worker retries the due run while concurrent in-process API requests read history. Assertions cover conversion, stage transitions, gaps, performance, rollback, historical views and replay. This is a single-host test using a simulated application exception. It does not measure network latency, an OS crash or disk exhaustion.

### Live HTTP variant

~~~powershell
.\venv\Scripts\python.exe -B qa_recruitment_data.py --million --live-http
~~~

This variant starts an independent Uvicorn listener on a random loopback port. It uses the same application and lifespan worker as the regular backend. It does not target port 8000. A synthetic admin configures the schedule and queues runs over HTTP. Eight HTTP requests poll in parallel through each phase, including an injected exception and a scheduled retry. Only the test deadline is accelerated. Results include observed wall time, worker time, completed reads and per-phase p95 latency. The launcher buffers results until pytest exits. A missing authorization header should produce HTTP 401 and a duplicate queue request should produce HTTP 409.

## Operations and recovery

Each successful transaction writes a manifest and aggregate report in runs, upserts current rows and appends changes. A null change body means that the item is no longer in scope. Earlier versions remain available. Store retention and subject-erasure procedures must be agreed before real use. Verification replays the chosen version and checks dataset and report digests. Digests detect unintended changes, not malicious changes to both manifests and data. Preserve the entire SQLite file using a consistent SQLite backup, plus the exact source and dependency versions. The local mart uses SQLite write-ahead logging so readers can see committed data while the next snapshot is prepared. Use the SQLite backup API instead of copying just the main file while active. Keep the store on a local filesystem supporting shared memory and locks. New stores use different pseudonyms.

Applications have no reliable modification timestamp. Every run scans source signatures by 512-ID range and hydrates changed blocks. Candidate inclusion changes invalidate this cache. Other projections are read each run and reconciled by canonical content. This is incremental storage with bounded block reuse, not WAL change capture. Unchanged application blocks remain in the current store. Prior dataset fingerprints are checked before reuse. A verified aggregate report can be reused if the transform and data are unchanged. Other runs recalculate aggregates. A single SQLite writer serializes reruns with a 15-second lock timeout. Retry a failed run using the same command. Caught extraction failures roll back publication and log only the exception class. Hard process exits, authorization and pre-lock failures may leave no log. Inspect locally with a read-only SQLite connection.

~~~sql
SELECT id, started, status, elapsed_ms, error, json_extract(manifest,'$.changes') FROM runs ORDER BY id DESC;
SELECT report FROM runs WHERE id=1 AND status='ok';
~~~

## Reviewed ML export

An authorized operator must independently check provenance, consent, redaction and feature timing. Provide one JSONL record per pair with application_id, approved=true, origin="human-reviewed", revision, evidence_hash, split, resume, skills (array), description and optional experience. Use only redacted evidence known when the candidate applied. Never include decisions, grades, reviewer notes or candidate identifiers in the text. The current application database cannot prove that a human wrote a label or that a manually supplied redaction is faithful.

~~~powershell
.\venv\Scripts\python.exe -B recruitment_data.py publish --manifest $approvedManifest --review-key $offlineReviewKey
~~~

Use the existing trusted RECRUITO_REVIEWS_PUBLIC_KEY configuration and a matching offline Ed25519 key. Do not distribute signing keys to API servers. The publisher rechecks live evidence and ownership through export_reviews.collect and pins each revision. Eligibility changes fail the batch. Use disjoint train, validation and test candidate/job groups with at least two jobs per split, ten candidates per job and both classes per job. Exact normalized resume duplicates across splits are blocked. Near-duplicates, target cues in text and temporal drift still require review.

The content-addressed reviewed directory contains pairs.jsonl, its standard signature proof and lineage.json. Keep approved manifests and their revisions offline. Use only the existing reviewed-file verifier and training command. A valid old signature does not detect subsequent revocations. Recheck immediately before training. Never train directly from analytics, hiring outcomes or synthetic test files.
