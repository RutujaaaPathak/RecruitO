# Interview scheduling

Interviews can be booked one at a time, or RecruitO can propose a schedule for several candidates. The planner lives in `backend/app/services/hiring/optimizer.py` (the mathematics, no database) and `planner.py` (hours, bookings, saving and applying a plan). Pages: **Interviews** (`/company/interview`), **My Reviews** for interviewers' hours, and **Interview** for candidates. It needs database revision `0043_offers_joining`; the scheduling features from before keep working without it.

A plan is a **proposal**. Nothing is booked until a person confirms it, and an accepted interview is never moved.

## Model

Time is divided into quarter hours. For interview `r`, start `s`, panel `p` and room `q`:

| Variable | Meaning |
|---|---|
| `x[r,s,p,q]` ∈ {0,1} | interview `r` starts at `s` with panel `p` in room `q` |
| `z[i,d]` ∈ {0,1} | interviewer `i` has an interview on day `d` |
| `L` ≥ 0 | largest number of planned interviews of one interviewer |

A variable `x` is created only when the time fits everybody's own hours, notice, breaks, buffers and existing bookings. So those rules are kept by construction and the model stays small.

**Objective**

```text
maximize   sum x * (1000 - wait - wish - moved)  -  4 * sum z  -  6 * L

wait   0 to 30   share of the planning range between the earliest start and s
wish   0 to 20   share of the candidate and interviewers whose stated preference is missed
moved  60        the interview had another time, panel or room before
```

**Hard constraints**

```text
sum of x for one interview                         <= 1
sum of x that cover one quarter hour (with buffer) <= 1     for each candidate, interviewer and room
x[r,s,p,q]                                         <= z[i, day of s]    for each i in p
sum of x with interviewer i                        <= L
```

**Soft goals** are the costs in the objective: start early, respect preferences, do not move people, use few interviewer days, share the load. One more interview is worth 1000 and the costs of one interview are at most 110, so the planner prefers to schedule one more person over any nicer plan of this size (at most 60 interviews, checked by the tests).

## Algorithms

- **Integer program.** `scipy.optimize.milp` with the HiGHS solver, limit 10 seconds, relative gap 1e-4. When it stops with "optimal", no better plan exists for these rules within that gap. Equal constraints and quarter hours that only one interview can use are left out.
- **Greedy baseline.** One interview after the other, each at its cheapest free option. It is used for comparison only.
- **Independent check.** `optimizer.conflicts` counts double bookings without sharing code with either planner. A plan with a conflict is never stored.

**Why not OR-Tools?** The current OR-Tools release needs an older `protobuf` than the one installed for other features. SciPy was already present, and HiGHS solves the same model exactly. For harder sequencing rules, CP-SAT would be the better tool.

## Worked example

Three candidates need 30 minutes. A is free at 09:00, 09:30 and 10:00, B only at 09:00, C at 09:00 and 09:30. Interviewer 1 is free at all three times and interviewer 2 only at 10:00.

| Planner | A | B | C | Scheduled | Load difference |
|---|---|---|---|---|---|
| Greedy, in the order A, B, C | 09:00 with 1 | **no time left** | 09:30 with 1 | 2 of 3 | 2 |
| Integer program | 10:00 with 2 | 09:00 with 1 | 09:30 with 1 | 3 of 3 | 1 |

Greedy gives A the earliest time, which is the only time for B. The integer program sees that A can wait.

## From plan to booking

1. `POST /hiring/plans` reads hours and bookings, solves, checks and stores a draft that is valid for 24 hours. People without a time get a reason: no free hours, no common time, no room, or too much competition for the common times.
2. The recruiter can leave people out and confirms.
3. `POST /hiring/plans/{id}/apply` locks everybody in one fixed order, checks each booking again with the same rules as a manual booking, and books all or nothing. If anybody changed something in between, nothing is booked and the message names the interview.

**Repair.** When interviewers change, unconfirmed interviews can be included again. The cost `moved` keeps the others where they are.

**Conflicts at the same moment.** Advisory locks per person serialize bookings of the same people. Rooms, buffers and the version that the user saw are checked under these locks. An idempotency key makes a repeated request return the first booking.

## Rounds

A round has a kind, a mode (online, on site, phone), a panel, an optional room and an optional scorecard template. The candidate can accept, decline, or ask for another time. After the interview, a panel member records attendance. A no-show does not reject anybody. RecruitO does not create video rooms: the recruiter enters an https link.

Hours are weekly windows with an IANA time zone, unavailable dates and a morning or afternoon preference. Times are stored in UTC and shown in the reader's time zone, so a change to summer time moves the clock time in UTC and not in the interviewer's calendar.

## Benchmark

```powershell
cd backend
.\venv\Scripts\python.exe -m tests.schedule_eval      # synthetic calendars, no database, about 20 seconds
```

Intel Core 5 210H, 15.7 GB memory, SciPy 1.18.1. Six random calendars per case (three for 60 people). Both planners get the same options and costs. Interviews last 45 minutes.

| Case | Planner | Scheduled | Mean wait (days) | Load difference | Conflicts | Objective per person | Median s | Worst s |
|---|---|---|---|---|---|---|---|---|
| 6 people, 3 interviewers, open calendars | Greedy | 100% | 0.76 | 3.00 | 0 | 978.8 | 0.001 | 0.001 |
| | Integer program | 100% | 0.76 | 0.00 | 0 | 981.0 | 0.263 | 0.644 |
| 15 people, 4 interviewers, open calendars | Greedy | 100% | 0.68 | 4.00 | 0 | 981.3 | 0.002 | 0.003 |
| | Integer program | 100% | 0.68 | 1.00 | 0 | 983.0 | 0.995 | 3.757 |
| 15 people, 2 interviewers, tight | Greedy | 75.6% | 1.06 | 0.67 | 0 | 736.0 | <0.001 | <0.001 |
| | Integer program | **85.5%** | 1.01 | 0.50 | 0 | 834.4 | 0.014 | 0.023 |
| 20 panels of two, 2 rooms | Greedy | 91.7% | 1.86 | 5.00 | 0 | 891.5 | 0.002 | 0.003 |
| | Integer program | **99.2%** | 1.78 | 0.33 | 0 | 966.8 | 0.188 | 0.505 |
| 30 people, 4 interviewers, tight | Greedy | 92.2% | 1.60 | 4.33 | 0 | 898.3 | 0.001 | 0.001 |
| | Integer program | **96.1%** | 1.59 | 1.33 | 0 | 937.1 | 0.093 | 0.177 |
| 60 people, 8 interviewers, five days | Greedy | 100% | 1.03 | 7.67 | 0 | 980.9 | 0.008 | 0.008 |
| | Integer program | 100% | 0.87 | 2.67 | 0 | 983.0 | 2.205 | 4.526 |

Every integer program finished with a proven optimum.

**Repair.** In 30 plans the busiest interviewer lost their busiest day, which directly affected 105 interviews:

| Planner | Scheduled afterwards | Unaffected interviews that moved |
|---|---|---|
| Integer program | 92.2% | 10 |
| Greedy with the `moved` cost | 90.6% | 23 |
| Greedy without it | 87.7% | 247 |

**Reading the results.** With open calendars, both planners schedule everybody and greedy is hundreds of times faster; the gain is only a fairer load. The integer program matters when time is scarce. Open calendars are the slow case, because many plans are almost equally good. These are random calendars, not data from real teams.

**Booking at the same time**, over HTTP on a disposable database with 5,000 applications and 10 parallel requests: 40 people for the same half hour gave exactly 1 booking and 39 refusals (median 124 ms). 40 different half hours gave 40 bookings (42 per second, median 195 ms, p95 368 ms).

## Data and API

`interviews` (existing) 1–1 `interview_details` (kind, mode, link, room, stage, attendance); `interview_panel` (interview, user); `interview_rooms`; `interview_plans` (request, result, status); `scorecards` are requested per panel member.

| Endpoint | Purpose |
|---|---|
| `PUT /hiring/mine/hours` | an interviewer's hours |
| `GET, POST /hiring/rounds`, `…/{id}/finish`, `…/{id}/cancel` | list, book or move, attendance, cancel |
| `POST /hiring/rooms`, `DELETE /hiring/rooms/{id}` | rooms |
| `POST /hiring/plans`, `…/{id}/apply`, `DELETE …/{id}` | propose, confirm, discard |
| `GET /hiring/me/interviews` | the candidate's rounds |

## Limits

- No connection to outside calendars beyond the existing calendar file and feed. A meeting elsewhere is unknown to the planner.
- Choices of panels are limited to the first 40 combinations, and one plan to 60 applications.
- Travel time, and the order of several rounds on one day, are not modelled.

## Interview questions and answers

**Why is this an integer program?** Choices are yes or no, and they exclude each other through shared people and rooms. The relaxed linear program could split an interview between two times.

**Why index by start time and not by minutes?** With only feasible starts as variables, availability needs no constraints, and overlap is a sum per quarter hour.

**What if the solver runs out of time?** It returns the best plan found with its gap, and the page says that it may not be the best one.

**What if somebody books between plan and confirmation?** Confirmation checks everything again under locks and books all or nothing.
