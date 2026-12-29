# RecruitO adaptive MCQs

## Company setup

Open a company assessment, set its duration and availability, then add or edit one aptitude or technical section. Enable **Adaptive questions**. Choose a 3–60 item cap, topic names, difficulty bounds and optionally a precision threshold. A blank list includes all eligible topics. The maximum is 20 topics and at least one question per topic must fit the cap. Match the bank's category names. Case and spacing are normalized. A blank category maps to general.

Use the existing question editor or generation and review workflow. For a 12-question test on SQL and Python, start with at least four distinct approved items per difficulty per topic. Larger banks allow more variation and retakes across assignments. Check for misleading categories and duplicated concepts manually. Set a duration appropriate to the cap. A single difficulty level allows topic balancing but no movement between levels.

Publish and assign normally. Assignment validates the approved, valid pool against the constraints. Mixed-section adaptive papers are rejected. Empty or undersized pools need more items or a lower cap. Settings and questions are frozen on assignment. Changes to the bank affect future assignments. If prior exposure blocks a start, the company needs a fresh assignment with sufficient unseen items. Fixed assessments remain the default.

## Components and data

- Section settings store adaptive_v1. Candidate-supplied values cannot set ability, calibration or the next item.
- The assignment's paper_snapshot contains the frozen bank and an adjacent delivery_v1 object. Its policy, model version, topic set and difficulty map are fixed. Ordered item IDs, normalized prompt hashes and the stop reason track delivery. The outer JSON is rewritten transactionally. No database migration is needed.
- Start, attempt, answer, expiry, feedback and result routes reuse existing ownership, timer and scoring paths. The delivery projection in assessment_snapshot.py limits company scoring and skill evidence to delivered items. Skill verification consumes actual technical MCQ responses, never estimated ability.
- PostgreSQL assignment locking serializes answers. A candidate row lock serializes new exposures across concurrent papers. An answer, next item or final status and completion notification commit together. A stale answer cannot change a locked response. Reopen the attempt after an ambiguous network failure.
- Candidates see the current question only. Keys, unserved questions, raw company marks and verdicts stay server-side. After submission the feedback view shows aggregate ability and uncertainty, topic suggestions, difficulty progression, missing count and stop reason. Estimates with fewer than three responses are withheld. The estimates still convey performance information. Never assume mathematical secrecy of an aggregate over a small number of questions.
- Matching uses RecruitO's normalized question text hash across the candidate's started company snapshots, including fixed papers. Legacy attempts without snapshots, mock practice, paraphrases and sharing between people are outside this guarantee. Ties use random choice. There is no population-wide exposure cap.

## Experimental model

Rasch 1PL uses P(correct) = logistic(theta - b). A new attempt starts with a standard normal prior. Overall and per-category EAP estimates use separate posterior grids from -5 to +5 in 0.1 logit steps. An unanswered item supplies no likelihood. Raw company marks still apply the existing grading policy to delivered items. Posterior standard deviation is conditional on fixed difficulties and the prior. It omits difficulty calibration error.

The engine selects a least-covered available topic and minimizes distance to its estimated ability, equivalent to maximizing 1PL item information within that coverage constraint. An unseen topic uses the pooled estimate for targeting. Early precision stopping requires at least five answers overall, three per topic and overall and per-topic posterior SD at or below the target. The cap, deadline or exhaustion of the remaining unseen pool also ends the test. Deadlines are finalized through existing request-driven checks.

Live difficulty uses provisional easy, medium and hard labels at -0.75, 0 and +0.75 logits. Unknown difficulty uses the medium prior only with an unrestricted range. No live items have been declared calibrated. The offline fit uses bisection to match summed model probabilities to observed correct responses at known anchor abilities. The input is keyed by independent examinee. Minimum screening requires 200 nonmissing responses and at least 20 of each outcome. These are engineering guards, not psychometric validation.

## Reproduction

From the original backend directory with local PostgreSQL 17 and pgvector installed, run

    .\venv\Scripts\python.exe -B qa_recruitment_data.py --adaptive

The disposable database is checked before bootstrap. The synthetic HTTP test uses a temporary loopback Uvicorn process, fake accounts and disabled ML email. It tests both assessment types, concurrent requests, overlapping papers, bank constraints, answer security, stop conditions, feedback and recruiter visibility. The calibration simulation uses seed 162 and 2,000 independently simulated known-ability respondents per difficulty at -1, 0 and 1. It is a numerical recovery check only.

### Multi-instance checks

The adaptive HTTP checks exercise duplicate starts, duplicate answer saves and overlapping assessments across three Uvicorn workers. To run a separate sustained benchmark from backend use

    .\venv\Scripts\python.exe -B qa_recruitment_data.py --adaptive-cluster 10

The last argument is hundreds of unique synthetic candidates (1–10). At most 100 sessions run at once. Each follows 12 questions and a mid-test reload through rotating servers sharing disposable PostgreSQL. The two banks each contain 900 MCQs. Reported HTTP timings exclude provisioning, assignment and final company result validation. This is a single-machine test without think time.

Each process keeps at most 16 immutable selection indexes for banks up to 5,000 items. A server-generated random batch key scopes each index. Older snapshots rebuild it locally. Candidate state stays in PostgreSQL. The results list streams assignments in batches of 16, while the answer index and summary list still grow with the number of candidates.

From frontend run

    npm.cmd run build

## Before wider rollout

Use as a pilot. Do not compare raw percentages across different adaptive paths as if they had equal difficulty. Validate item fit, dimensionality, subgroup behavior, topic coverage, reliability and stopping criteria against independent data before using estimates in decision making. A real calibration release needs anchored responses, item-version matching and approved parameter publication. The current implementation does not import production calibrations. Budget for JSON writes and per-candidate history scans on large banks. Test longer sessions, browser refresh and mobile workflows, high concurrency and cross-process competition before rollout.
