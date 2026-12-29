# RecruitO ranking monitoring

Sign in as an administrator and open **ML & fairness** at /admin/ml-monitoring. A shared poll checks conditions when the admin layout opens and every 60 seconds after the previous request completes. A header badge links to ML & fairness. Notifications shows the same active conditions. Browser timers may pause in background tabs. Refresh for an immediate check. The API now runs its own monitoring worker independently of browser polling. The live panel recomputes current findings, while Incident history keeps opening and latest readings and recovery times. No model changes are automatic. Access is read-only. No file paths, raw application data, per-group membership, credentials or model coefficients are returned to the browser.

## Background worker and email

Apply through 0028_ml_preferences before using persistent monitoring. FastAPI lifespan starts a scanning thread and an independent email dispatcher. Keep the backend, PostgreSQL and host running. Stopping the backend, sleep or power loss suspends scans. Restarting resumes them. Multiple API processes coordinate through a PostgreSQL singleton row and delivery row locks. The scan interval defaults to one minute. A heartbeat older than three configured intervals indicates a problem. Disable scanning with RECRUITO_ML_WORKER=off for maintenance or test servers.

GET /admin/ml-incidents?page=1&size=10 is admin-only. Each continuing issue retains one open record. A matching successful check resolves it. Unavailable evidence can leave incidents open. A later recurrence opens a new incident. The timeline stores aggregate measurements, never candidate documents or recipient email addresses. Synthetic findings stay visible but are excluded from email.

RECRUITO_ML_EMAIL defaults to off. To enable later with authorization, configure RECRUITO_ML_EMAIL=on consistently in the backend process environment and restart. No email is queued while disabled, no historical backfill occurs, and outstanding queued deliveries are cancelled by the next disabled scan. The existing SMTP settings are used with certificate-verified STARTTLS. Active admin accounts receive individual opening emails for live and reviewed incidents. Only admins who received an opening email receive the associated resolution. Recipient eligibility is rechecked before sending. The dispatcher polls every ten seconds. Failures retry after 1, 2, 4 and 8 minutes, then show as failed. SMTP acceptance is not inbox confirmation. A process crash between SMTP acceptance and the database commit can result in duplicate delivery.

## Admin configuration

In Settings & audit, save ML settings to update the shared policy. Changes are audited. The worker checks scheduling every five seconds and uses the new thresholds on the next scan, which can open or resolve incidents. Browser refresh is independent. Choose 15–3600 seconds in five-second steps, 1–90 days per window and 10–10000 samples. Rates are decimals. Email category and recovery preferences only restrict delivery. They cannot enable server email or authorize synthetic reports.

## Drift and alert defaults

These are initial investigation thresholds. Calibrate them against approved representative data. They do not establish model accuracy or fairness.

- Live score drift compares adjacent 14-day windows using the ranking database wall clock. It takes one latest non-null score per job and application per window, for the current serving model and version only. A job needs 30 applications on each side. The two-sample Kolmogorov–Smirnov distance triggers at or above the larger of 0.20 and 1.36 times sqrt(1/n + 1/m). This is an operational heuristic because applicants may recur and scores may tie. The dashboard reports counts and the largest triggered distance. Review changes in applicant mix, parser behavior and model data. This does not measure outcome drift.
- Offline performance checks the two latest training runs sharing a source, current feature schema, tie-aware evaluation and identical held-out panel fingerprint. That digest excludes export aliases and includes job boundaries, test evidence and labels. Reports predating panel tracking cannot be compared. The largest absolute decrease of at least 0.05 across NDCG@5, NDCG@10, Precision@5, Recall@10 and MRR triggers one alert per panel and model. The comparison rolls forward on each new report.
- Fairness checks the latest available current-schema tie-aware audit per model, source and scenario. The largest normalized breach is shown if a supported average gap reaches 0.10 or a low/high ratio is below 0.80. Synthetic matched-profile score changes also alert. The deliberate missing-document control remains in the fairness detail only. Inspect worst-job differences and unavailable comparisons separately. These are offline evaluations, not inferred demographics from live applicants.
- Failed serving verification raises an alert even when no comparison is possible. Missing history and missing evidence are not treated as passes. Results depend on accessible files and the latest 50 monitored reports. Read the source tag before interpreting any alert.

## Inputs

The dashboard uses GET /admin/ml-monitoring and the existing admin authorization dependency. Ranking runs count distinct run IDs recorded in ranking_history in the last 30 days. Ranking rows count every saved position, including repeated scoring. An empty run without saved positions is absent. These counts do not measure actual hiring outcomes.

The default report directory is %LOCALAPPDATA%\RecruitO\ranking on Windows, or ~/RecruitO/ranking otherwise. Set RECRUITO_RANK_REPORTS in the backend process to choose a different trusted directory. No dashboard upload is supported. Protect the report directory against unauthorized writes.

- Put content-addressed *.report.json training reports directly under that directory, synthetic or reviewed. The filename must match the existing training tool's canonical report hash.
- Put standalone synthetic audit JSON files from audit_ranking.py under fairness. Use a new filename for each run. Those standalone files contain benchmark metrics, not deployments.
- Use the 50 most recently modified report files. Invalid, unreadable and oversized files (over 4 MiB) are skipped. Duplicate copies with identical bytes appear once. New training reports record UTC completion time. The dashboard labels the fallback file modification time for older reports.

## Interpretation

Select a training run and switch between validation and test results. The bar chart uses a fixed zero-to-one scale. Latency is the measured offline batch time per pair. Stability checks reversed-input predictions. Legacy reports may differ in preprocessing and treatment of ties. Avoid treating different datasets as a single performance trend.

Select a model, scenario and comparison in the fairness section. Coverage counts scorable profiles, inclusion measures top-k placement, TPR and FPR are conditional on relevance labels, and exposure weights earlier positions more. Compare average and worst within-job gaps. A 0.10 rate gap is ten percentage points. Missing evidence is a deliberate stress test. An absent audit, an unsupported comparison or an undefined ratio is distinct from a measured zero. Group codes and per-group rates stay outside the dashboard.

## Approval

The serving card checks the configured version through the same loader as ranking. A failed verification falls back to ATS. Per-run approval checks use the matching artifact and approval file alongside a reviewed report, or the verified active version. The source label describes the report, not independent verification of training quality. No synthetic report can authorize a deployment. Approval and revocation stay offline. See RANKING.md and FAIRNESS.md for signing, deployment and evaluation instructions.
