# Interview scheduling

## Use the feature

1. Candidate opens Interviews → My availability and saves a weekly schedule. Day numbers start at Monday (0). Times and dates off are local to the selected IANA zone. Split shifts are supported. Empty windows pause suggestions.
2. An approved company opens Interviews → Interviewer calendars. Save Me and/or add uniquely named team members. Each panel member is a company-managed calendar. There are no new interviewer accounts.
3. Open Applicants → applicant → Find an interview time. Choose everyone required, the round number, duration, buffer and time horizon. Select Rank available times, review the score breakdown, then select and confirm a time. Suggestions do not hold a slot.
4. A candidate can accept, decline or request a change. A change request keeps the original slot reserved. Declining or cancelling frees it. The company can change the panel or time under Interviews, which resets acceptance. Use View Details to complete or cancel. Complete earlier rounds before scheduling a subsequent round.
5. Both sides can inspect scheduling history. Recruiters see panel IDs. Candidates receive a restricted history without panel, actor, private evaluation or other candidates' data. Notifications stay in RecruitO. No external calendars or mail transports are required.

## API

Use the normal RecruitO bearer authentication. The new prefix is /interview-scheduling.

| Method and relative path | Access and payload |
| --- | --- |
| GET /calendars | Own calendars and versions |
| PUT /calendars | Own label, zone, windows, unavailable dates, preference and version. A candidate can save only self. |
| GET /calendars/history | Own availability changes |
| POST /suggest | Approved owning recruiter. application_id, round_number, panel (calendar IDs), duration, buffer, after, before. Include interview_id and version for changes. |
| POST /confirm | Same plan with offset-aware start and a unique key of 12–64 characters |
| POST /{id}/response | Owned interview, action, current version, unique key. Candidate accept, decline, request_reschedule or cancel. Company cancel only. |
| GET /{id}/history | Owned interview events |

The existing /interviews routes remain the source for lists, details, ratings and manual scheduling. A manual create accepts request_key. Legacy manual times without offsets are interpreted as UTC. The manual path checks saved calendars when present and conservatively reserves the company when a panel is unspecified. Smart booking requires explicit calendars. Retry a write with its original key and exact body. A retry returns the interview's current state. Conflicting key reuse or a stale version requires refreshing the booking.

## Algorithm and storage

The scheduler scans a 15-minute UTC grid for up to 31 days, returning up to 30 slots sorted by descending score then ascending time. Every participant must have a window containing the complete buffered interval. Durations range from 5–480 minutes, buffers from 0–120 minutes on both sides and panels from 1–12 members. It excludes overlaps with active bookings and, for panel scheduling, already running timed company assessments. Future flexible assignment windows do not reserve the candidate. Intervals crossing local midnight or a DST offset change are conservatively excluded. Repeated wall times remain distinct UTC instants.

- Overlap contributes half the minimum spare minutes on either side across participants, capped at 30 points.
- Preferences contribute 40 times the fraction whose preferred start matches. Any time counts as a match.
- Waiting contributes 30 multiplied by one minus elapsed days since the earliest permissible start divided by 31, floored at zero.

Migration 0029_interview_schedule follows 0028_ml_preferences. It retains interviews, adds round_number with default 1, replaces the old unique application index with a partial unique application/round index for non-cancelled rows, indexes start times and adds interview_calendars and interview_events. Booking metadata uses existing interview_preferences. Previous scheduling events before deployment cannot be reconstructed. No destructive automatic downgrade is provided.

PostgreSQL transaction advisory locks serialize the candidate and company in sorted order. Confirmations recheck current availability and conflicts under those locks. Booking state, event and in-app notification commit together. Every writer must use the shared scheduling path. Direct SQL updates bypass interval locking. SQLite tests do not establish concurrency guarantees.

## Multi-instance benchmark

From the backend folder run `.\venv\Scripts\python.exe -B qa_recruitment_data.py --schedule-cluster` with local PostgreSQL and pgvector available. The harness uses temporary PostgreSQL storage and three local API processes. It runs 1,000 synthetic candidates with 100 concurrent clients and eight interviewers per booking. Timings cover eleven request waves, excluding setup, interviewer calendar provisioning, the cancellation between races and final integrity checks.

Expect 8,001 successful responses and 2,999 intentional conflicts. Check the final database assertions for accepted bookings, buffered overlaps, event counts and notifications. Compare runs on the same idle host. This measures single-host contention and does not simulate network partitions or a long-duration soak.

## Reproduction on Windows

From backend with the project virtual environment, PostgreSQL 17 and pgvector:

    .\venv\Scripts\python.exe -B qa_recruitment_data.py --schedule

The test creates a disposable loopback cluster, reproduces the previous interview table shape, verifies the migration on synthetic records and runs two API servers. It does not run migrations against the configured application database. For the headless Edge check, build frontend first and use a test environment with Playwright available:

    $env:SCHEDULE_BROWSER='1'
    .\venv\Scripts\python.exe -B qa_recruitment_data.py --schedule
    Remove-Item Env:SCHEDULE_BROWSER

Edge uses a temporary browser profile, built local assets and synthetic sessions. Browser requests are routed to the isolated server. No real calendar provider is involved. The tests do not cover internet latency, enterprise SSO, distributed database clusters or direct SQL writers.
