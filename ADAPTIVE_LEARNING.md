# Adaptive Learning and Knowledge Retention Engine (Phases 4 and 5)

This layer sits on the career roadmap (`CAREER_ROADMAP.md`). It turns graded answers into a per-concept knowledge estimate, then uses that estimate to choose questions, schedule revision, plan the day and suggest roadmap changes. All mathematics is deterministic Python. No language model calculates a probability, score, date or schedule.

## Flow

```
Phase 3 quiz ----\
                  > learning_evidence (append-only) -> BKT -> knowledge_states
Adaptive session-/                                             |
                                                               +-> next question
                                                               +-> SM-2 schedule -> revision queue
                                                               +-> weak / developing / strong
                                                               +-> today's plan, roadmap preview, analytics, coach
```

Evidence is the source of truth. `knowledge_states` is a cache that can be rebuilt by replaying evidence in time order.

| File (under `backend/app`) | Role |
|---|---|
| `concept_catalog_v1.py` | 53 skills, 216 concepts, 110 prerequisite links |
| `adaptive_schema_v1.py` | Frozen tables and triggers for revision 0034 |
| `services/bkt.py` | Bayesian Knowledge Tracing, pure functions |
| `services/evidence.py` | Eligibility, recording, replay, weakness rules |
| `services/concept_questions.py` | Concept-tagged local question pool |
| `services/adaptive.py` | Question selection, stopping, sessions |
| `services/revision.py` | SM-2 and the candidate's calendar |
| `services/daily.py` | Today's time budget |
| `services/replan.py` | Roadmap signals, preview, accept, reject |
| `services/learning_analytics.py` | Separate measures, trends, forecast |
| `services/learning_coach.py` | Evidence-based answers, optional AI wording |
| `services/kt_evaluation.py` | Baselines, metrics, synthetic learners |
| `routes/adaptive_learning.py` | HTTP API |

## Bayesian Knowledge Tracing

The hidden state is binary: the concept is learned or it is not. `P(L)` is the belief that it is learned.

| Symbol | Meaning | Default |
|---|---|---|
| P(L0) | Learned before any answer | 0.25 |
| P(T) | Chance of learning at each practice step | 0.10 |
| P(G) | Correct answer without knowing | Choice .30/.22/.15, numeric .20/.15/.10, code .05/.03/.02 |
| P(S) | Wrong answer despite knowing | .05/.10/.20 |

Triples are Beginner/Intermediate/Advanced. Guess and slip depend on the item, as in KT-IDEM (Pardos and Heffernan, 2011).

```
P(correct)       = P(L)(1-S) + (1-P(L))G
P(L | correct)   = P(L)(1-S) / P(correct)
P(L | incorrect) = P(L)S / (1 - P(correct))
P(L next)        = P(L | answer) + (1 - P(L | answer)) T
```

**Worked example.** P(L)=.25 on an Intermediate choice question (G=.22, S=.10, T=.10).

- Correct: `.25*.90 = .225`, `.75*.22 = .165`, posterior `.225/.390 = .5769`, then `.5769 + .4231*.10 = .6192`.
- Incorrect: `.25*.10 = .025`, `.75*.78 = .585`, posterior `.025/.610 = .0410`, then `.0410 + .9590*.10 = .1369`.

**These defaults are hand-chosen heuristics, version `bkt-heuristic-v1`. They were not estimated from RecruitO candidates.** The page says so. A reviewed JSON file named by `BKT_PARAMETERS_FILE` can replace them and must declare its `version` and `source` (`heuristic` or `trained`). When the version changes, states are replayed on the next read. `G + S < 1` is enforced, otherwise a correct answer could lower the estimate.

### What counts as evidence

- Only submitted quiz items and answered adaptive items that map to a catalogue concept.
- Excluded: general practice papers, blanks, code that did not compile, unmapped concepts, self-ratings, completed tasks and completed resources.
- Code counts as correct only when every sandbox test passes.
- The same prompt within 14 days is stored but left out of the estimate, because its answer was already shown.
- `UNIQUE(source, source_id, item)` makes retries harmless. Database triggers reject updates and deletes.
- Phase 3 scores and mastery are unchanged and separate.
- Earlier quizzes are added only when the candidate presses "Add earlier quizzes". Repeating it adds nothing.

## Adaptive selection

This is a transparent heuristic, not a calibrated computerized adaptive test. Beginner, Intermediate and Advanced are content labels. The company-side Rasch assessment (`adaptive_irt.py`) is unrelated and unchanged.

`score = .40 information + .20 (1-P(L)) + .25 coverage + .15 recent mistake - .50 level distance - template reuse - same format`

- *Information* is the exact expected entropy reduction in bits about the learned state, relative to the best candidate question.
- Two correct answers in a row raise the level, two misses lower it. Consecutive questions never differ by more than one level.
- Two misses on a concept trigger a check of an untested prerequisite.
- No prompt repeats in a session. Prompts seen in 30 days are avoided. If only seen prompts remain, the page says it is practice only.
- A session stops at the question limit, the time limit, when the candidate ends it, when no unused question is left, or when every concept is covered and the best remaining question adds under 0.1 bits.
- Answer keys stay on the server until that question is answered.
- With AI enabled on the goal, generated questions join the pool only if they validate and map to a concept. Otherwise the local pool is used.

## Spaced repetition

SM-2 (Wozniak, 1990) was chosen over FSRS and half-life regression. Those need fitted parameters from many real reviews, which RecruitO does not have. SM-2 is simple to explain and test, and needs no training data.

```
grade < 3 : interval 1 day, streak 0, one more lapse, ease unchanged
grade >= 3: interval 1, then 6, then ceil(interval * ease)
            ease = max(1.3, ease + .1 - (5-q)(.08 + (5-q).02))
```

Five perfect reviews from a new card give 1, 6, 17, 48 and 140 days.

Two documented changes: intervals are capped at 3 days while P(L) is under .50 and 14 days under .85 (180 overall), and successful practice before the due date does not lengthen the interval. A quiz maps to a grade by share correct: 100% is 5, 80% is 4, 60% is 3, 40% is 2, any is 1, none is 0. Self-ratings move the schedule but never the estimate.

Days use the candidate's IANA time zone, which the browser sends when the page opens (UTC until then). Missed reviews stay overdue and are ordered by lateness relative to their interval. Postponing keeps the interval and ease and is recorded. These intervals are a scheduling rule, not a measured forgetting curve.

## Weakness detection

| Status | Rule |
|---|---|
| Not enough evidence | Fewer than 3 eligible answers |
| Weak | P(L) < .50, or recurring misses with P(L) < .85 |
| Strong | P(L) >= .85 |
| Developing | Everything else |

Recurring means at least two misses in the last five answers, across at least two separate attempts. Feedback quotes the recorded counts and names a weak or unproven prerequisite first.

## Roadmap replanning

| Signal | Proposed change |
|---|---|
| Weak concept, or skill failing in 2 of the last 3 results | Up to 4 h of extra practice |
| Weak prerequisite of open topics | Extra practice, moved earlier |
| Strong evidence in 75% of a skill's concepts | Remaining study cut to 40%, at least 30 min |
| Missed or early sessions, changed hours, days or target | Open work rescheduled from today |

Nothing changes without a preview and an explicit accept. The preview stores the exact schedule it shows and a fingerprint of the goal, tasks and evidence. If any of those changes, or a day passes, accepting returns 409 and asks for a new preview. Accepting adds a plan version. Completed sessions keep their dates and minutes, and older versions stay read-only. A declined suggestion stays quiet until a different one appears. If the target is too short, the page shows the shortfall, a realistic date and the daily hours needed. It does not compress lessons.

## Today's plan

The budget is today's minutes (default: the goal's hours). New learning keeps at least 35% when roadmap work is open. Revision may use 35%, or 50% when the backlog is large. The rest goes to weak prerequisites, a check on untested topics and recent mistakes. Every item states its reason. Rebuilding keeps finished items. Completion is read from real tasks, reviews and quizzes. Only mistake review is self-marked.

## Analytics

Task completion, resource completion, assessment score, estimated knowledge and sandbox-verified code are five separate measures and are never blended. Missing data is shown as missing. Quiz and practice scores, like evidence, belong to the candidate: they count in every goal that has the topic, and only there. The pace forecast needs 7 days and 1 hour of completed study.

## Learning coach

The coach lives in Overview, and the existing career chat uses the same facts for learning questions, so there is no second chatbot. Facts, counts and resource links come from the database and the existing local retriever. If the goal allows AI and the candidate asks for it, the configured provider may reword those facts. It never receives the typed question, resume, prompts or answers. A reply with a number not in the facts, or any link, is discarded. If the provider fails, the facts still appear.

## Database (revision `0034_adaptive_learning`)

| Table | Content |
|---|---|
| `skill_concepts`, `concept_prerequisites` | Concept catalogue |
| `learning_profiles` | Time zone |
| `learning_evidence` | Append-only graded answers |
| `knowledge_states` | Cached P(L) per candidate and concept |
| `adaptive_sessions`, `adaptive_questions` | Sessions, frozen items, reasons, answers. One open session per skill |
| `revision_schedules`, `revision_reviews` | Current SM-2 card and append-only review log |
| `roadmap_revisions` | Proposals and decisions. One open per goal |
| `study_days` | One plan per goal and local day |

The migration only adds tables. Each candidate's learning writes are serialized by a PostgreSQL advisory transaction lock, taken after the goal, attempt or session row lock. Downgrade refuses, to protect evidence. Restore a backup instead.

**Run the migration before starting the new backend.** Importing the application never touches the database. Server startup (`app/bootstrap.py`) creates missing tables only in a database that Alembic does not manage yet or that is already at head. If a migration is pending it creates nothing and logs a warning with the upgrade command.

Because evidence cannot be deleted, a future account-erasure feature needs a reviewed procedure that disables the triggers for that candidate.

## HTTP API

All routes are under `/career`, candidate-only, and return 404 for another candidate's data.

| Method and path | Purpose |
|---|---|
| PUT `/learning/timezone` | Set the time zone |
| POST `/learning/replay` | Add earlier quizzes as evidence |
| GET `/concepts` | Concepts by skill |
| GET, POST `/goals/{gid}/practice` | Session history, start or resume |
| GET `/practice/{sid}`, POST `.../answer`, POST `.../end` | Run a session |
| GET `/goals/{gid}/revision` | Overdue, due, upcoming, completed |
| POST `/revision/review`, `/revision/postpone` | Self-rate or postpone (version checked) |
| POST `/goals/{gid}/today`, PATCH `.../today/mistakes` | Daily plan |
| GET `/goals/{gid}/mistakes`, `/insights` | Recent mistakes, analytics |
| GET, POST `/goals/{gid}/changes`, POST `.../changes/{id}` | Signals, preview, decide |
| POST `/goals/{gid}/coach` | Learning coach |

## Evaluation

```powershell
cd backend
.\venv\Scripts\python.exe evaluate_knowledge_tracing.py
```

It takes about 10 seconds and writes `knowledge_tracing_results/metrics.md` and `metrics.json`. Each model predicts an answer before seeing it, in time order. Parameters are fitted only on the earlier period and scored on the later one. Intervals resample whole candidates. Learners are simulated as beginner, fast, slow, inconsistent and misconception. Results are means over 5 seeds.

| Model | World A log loss | A Brier | A AUC | A calibration error | World B log loss | B Brier | B AUC | B calibration error |
|---|---|---|---|---|---|---|---|---|
| Historical accuracy | .6082 | .2053 | .7519 | .1036 | **.6334** | **.2212** | .6906 | **.0446** |
| Moving average (5) | .5820 | .1928 | .7651 | .0719 | .6433 | .2238 | **.6922** | .0671 |
| BKT without item features | .5696 | .1877 | .7656 | .0666 | .7021 | .2450 | .6834 | .1359 |
| BKT (heuristic, in use) | **.5431** | **.1802** | **.7839** | **.0250** | .6728 | .2360 | .6857 | .1119 |
| BKT (fitted) | .5450 | .1812 | .7831 | .0332 | .6402 | .2239 | .6893 | .0456 |

World A generates answers from a BKT process, so BKT is expected to win, and it does in 5 of 5 seeds. World B uses continuous ability with forgetting, which breaks BKT's assumptions. There BKT loses to plain historical accuracy in 5 of 5 seeds, and the heuristic version is noticeably overconfident. **The model works when its assumptions hold and can lose to a simple average when they do not. Neither result says how well it predicts real candidates.**

`--real --authorized` evaluates stored evidence. Use it only with authorization. It reports insufficient data rather than a score when there are too few answers. Before calling parameters trained: collect consented answers, fit on the earlier period, require better log loss and calibration than historical accuracy on the later one, review by candidate group, then publish a new version through `BKT_PARAMETERS_FILE`.

## Running and testing

```powershell
cd backend
.\venv\Scripts\python.exe -m alembic upgrade 0034_adaptive_learning   # after a verified backup
.\venv\Scripts\python.exe -B qa_recruitment_data.py --learning        # disposable PostgreSQL cluster
$env:LEARNING_BROWSER='1'   # also measures text contrast in both themes. LEARNING_DOCKER='1' grades real code
$env:PYTHONPATH="$env:TEMP\recruito-review-qa-tools"
.\venv\Scripts\python.exe -B qa_recruitment_data.py --learning        # adds Edge against the built frontend
```

No package, key or service was added.

## Limitations

- Defaults are not fitted, and no real learner data was available to test them.
- BKT has no forgetting. SM-2 schedules reviews, but P(L) does not decay between them.
- Concepts are independent. Prerequisites guide choices but do not pass probability between concepts.
- The local pool is template-based. Heavy practice on one concept uses it up and then repeats prompts as practice only.
- The concept catalogue, labels and coach are English. Custom skills outside the 53 use fixed quizzes only.
- Study days follow a seven-day rhythm, not chosen weekdays or holidays.
- Adaptive sessions use choice and numeric items. Coding evidence comes from Phase 3 and needs Docker.

## Interview notes

- **Why BKT and not deep knowledge tracing?** It is explainable, works from the first answer and can be checked by hand. DKT needs large sequence data that does not exist here.
- **Why store evidence and derive state?** Retries, late history and new parameters can all be handled by replay.
- **How are races handled?** Unique keys, row locks, one advisory lock per candidate, version checks and preview fingerprints.
- **How was leakage prevented?** Predict first, then update. Split by time. A test flips future outcomes and confirms earlier predictions do not move.
- **What did the evaluation teach?** Matching assumptions matter more than model complexity.
