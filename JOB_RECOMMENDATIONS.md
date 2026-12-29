# Job discovery and recommendations

RecruitO orders open jobs and internships for each candidate, explains every position, and helps the candidate search, prepare, compare and keep track of them. The pages are **Jobs** (`/dashboard/jobs`) and **Internships** (`/dashboard/internships`). They need database revision `0038_job_discovery`. Until it is applied, both pages show the plain listings and applying works as before. Deadline timezones other than India need revision `0039_job_deadlines`.

The fit score only orders jobs for one candidate. It is **not** the ATS score, not a learned prediction and not a chance of being hired. Employers never see it.

## Architecture

```text
React  pages/user_dashboard/discovery/*        For you, Search, All listings, Saved, Compare, Alerts, Preferences
       pages/company_dashboard/JobForm.tsx     structured listing form for employers
  | JSON, bearer token
FastAPI  routes/job_discovery.py   candidate only      routes/jobs.py   listings, structured details
  |
services  job_fields     text to facts (pay, mode, type, years, places)   job_index   stored facts and embeddings
          job_candidate  candidate state, eligibility                     job_score   formulas, variety, reasons
          job_feed       retrieval, cache, sections, details, simulator, comparison
          job_search     sentence to filters, ranking                     job_alerts  alerts and the worker step
          deadlines      the one rule for application deadlines
  |
PostgreSQL + pgvector (HNSW on embeddings, GIN on skills)
```

Reused parts: the Phase 8 requirement reader and requirement-to-evidence judge, skill verification, project evidence, the roadmap and project catalogues, the MiniLM embedding model, notifications, the "Job alerts" and email settings, the resume picker and the application route. No new package or paid service was added.

## From listing to facts

`job_index` holds one derived row per job: employment type, work mode, pay, years, graduation years, education, places, skills, requirements, a search text and its 384-number embedding. An MD5 digest of the listing shows when a row is out of date. New and edited listings are indexed at once by the API, and a background step every 10 seconds adds embeddings and repairs anything missed.

Rules:

- What the employer entered in a structured field wins over text. If the text is edited later so that it contradicts a field, the field is cleared.
- A missing fact stays missing. "15k" without a period is shown as "15,000, period not stated" and is never compared with a monthly wish.
- Pay is compared per month: a yearly amount is divided by 12. Hourly pay and other currencies are not converted.
- A listing is an internship only when its type says so, or when its type is missing or unreadable and its title says so. Words such as "internal" do not count. The Internships page never falls back to other jobs. This replaces the old behaviour, which showed every job when no internship existed.

Existing listings are not changed. Employers can open an old listing, and the form starts with the facts that were read from it.

## Candidate information

| Source | Used for |
|---|---|
| Default resume | skills shown in work, experience dates, education, embedding |
| Skill verification, attributed project code, vivas | strongest skill evidence |
| Profile skills | "listed by you" |
| Completed roadmap topics | "studied" |
| Active roadmap goal, preferred roles | target role |
| Preferences | location, mode, type, pay, graduation year, companies |
| Saved, liked, disliked and applied jobs | feedback part |

Name, gender, photo, age, college name, mock interviews, proctoring and warnings are never used. Each skill has one state, from its strongest source:

| State | Credit `c` | Practical proof `p` |
|---|---|---|
| proven: checked by RecruitO | 1.00 | 1.0 |
| shown: described work in the resume | 0.85 | 0.7 |
| partial: one practical result | 0.70 | 0.5 |
| related: work with a tool that involves it | 0.50 | 0 |
| listed: stated only | 0.50 | 0 |
| studied | 0.30 | 0 |
| unsettled: conflicting information | 0.25 | 0 |
| missing | 0 | 0 |

## The hybrid score

Every part is in 0 to 1. For candidate *u* and job *j*:

```text
score(u,j) = E(u,j) * sum over parts k of  w_k * x_k,    x_k = v_k if known else 0.35
```

| Part | Weight | Value |
|---|---|---|
| Requirements you cover | 0.34 | `(sum(a_r*c_r) + 0.35) / (sum(a_r) + 1)` |
| Backed by practical work | 0.12 | the same with `p_r` in place of `c_r` |
| Similar to your profile | 0.20 | `clip((cos(profile, job) - 0.15) / 0.50)` |
| Fits your target role | 0.12 | the larger of title word overlap, normalised role similarity and share of target technologies |
| Fits your preferences | 0.14 | mean over stated preferences: 1 fits, 0 does not, 0.35 unknown |
| Recently posted | 0.04 | `0.5 ^ (age in days / 30)` |
| Similar to jobs you liked | 0.04 | `clip(0.5 + cos(liked centre, job) - cos(disliked centre, job))` |

- `a_r` is 1 for a mandatory skill, 0.5 for a preferred one and 0.25 for one that is only mentioned.
- The `+0.35` and `+1` pull a listing with few stated skills towards "unknown", so one matched skill is not a perfect fit.
- Pay below the wish loses twice the relative gap: `clip(1 - 2*(wish - pay)/wish)`.
- The cosine range 0.15 to 0.65 is where this model places unrelated and closely related job texts. It is a fixed normalisation, not one per result list, so scores of different jobs stay comparable.
- `E` is 1 normally, 0.9 for a small experience shortage and 0.45 when a stated rule is not met. A rule that cannot be checked costs nothing. A job with a rule that is not met is marked, not hidden.

**Topical closeness.** Pay, place and date must not lift a job from another field. For the parts "preferences" and "recently posted", a value above 0.35 is reduced:

```text
t   = weighted mean of x over (requirements, target role, profile similarity)
x_k = 0.35 + (v_k - 0.35) * min(1, t / 0.6)      only when v_k > 0.35
```

A misfit always counts in full. The details page shows the reduced value next to the original. For a candidate about whom no field is known, nothing is reduced. This was added in version `discovery-2`; see the evaluation.

**Missing data.** An unknown part counts as 0.35, below average. Leaving out pay therefore never helps a listing, and an incomplete profile is not treated as a failed one.

**Cold start.** With no resume, skills or goal, only stated preferences and freshness separate jobs. The page says this and names what would help. Someone who turns personalisation off gets the same treatment, and none of their records are read.

### Variety

The first positions use maximal marginal relevance. Each next job maximises:

```text
0.9 * (score - 0.02*min(3, views)) - 0.1 * max over chosen jobs of max(closeness, 0.5 if same company)
closeness = clip(2*cos(j, chosen) - 1)
```

Each job then appears **once** on the page, in the first section that needs it. "See all" shows the full section.

| Section | A job belongs when |
|---|---|
| Recommended for You | best overall order |
| Strong Skill Matches | raw coverage at least 70% with some practical proof, no broken rule |
| Opportunities Based on Your Projects | project work supports a required skill |
| Internships for You | the listing is an internship |
| Jobs You Can Prepare For | coverage 20% to 70% and one to four mandatory gaps |
| Recently Posted | posted in the last 14 days |
| Remote Opportunities | the listing says remote |
| Similar Jobs | close to jobs the candidate chose, else viewed |

Closed, expired, applied, dismissed and hidden-company jobs are excluded.

### Retrieval, cache and speed

Up to 300 eligible jobs are all scored. Above that, 300 are gathered from four retrievers: nearest embeddings (HNSW), shared skills (GIN), internships and remote jobs, filled up with the newest. Results are cached per candidate with a SHA-256 of everything they depend on: resume, evidence, preferences, feedback, applications, listings, date and weights. Any change produces a new digest, so an old order is never served.

With 5,012 synthetic listings on the development laptop (median of five requests, while another test suite was running): new feed 0.30 s, cached feed 0.04 s, job details 0.06 s, simulator 0.07 s, search 0.15 s. The model was already loaded. The older unpaginated `GET /jobs` took 2.4 s, and 1.0 s after its per-job queries were combined.

## Search

"Remote data analyst internships for a 2027 graduate with Python and SQL paying at least ₹15,000 per month" becomes role, skills, mode, type, graduation year and minimum pay. Every filter is shown and can be removed or edited.

- Reading is done by fixed rules. If the candidate ticks the AI box, only the sentence is sent, and the answer may only add words that occur in it. If the service fails, the rules are used and the page says so.
- Stated facts filter. Jobs that contradict a filter are left out. Jobs that *do not say* are listed separately under "Possible matches with missing information", with the missing fact named.
- Ranking: title 0.35, meaning 0.30, skills 0.25, freshness 0.10. A cosine of at least 0.38 is needed when nothing else matches.
- Only stored listings are ever returned.

## Explanations and preparation

Details show the reasons, each part with weight and points, eligibility rules, every requirement with its state, the job quote and the evidence behind it, supporting project work and the full description. Missing skills link to the Career Roadmap and its resources, practice assessments and matching projects of the project library.

**Simulator.** The candidate chooses skills to study or demonstrate and projects to complete. The same coverage formula, without the pull towards 0.35, runs on a changed copy. "Coverage now" and "Hypothetical coverage" are separate. Nothing is stored, eligibility rules do not change, and it says that it does not predict hiring.

**Comparison.** Two to four jobs over pay, location and mode, skills, eligibility, experience, time left and preparation. Total = `sum(weight*value) / sum(weight)` with the candidate's own weights from 0 to 5. Unknown values count as 0.35 and are named.

## Saved jobs, feedback and control

Candidates can save jobs into collections with notes, mark "more like this", "fewer like this" or "not interested", hide companies, clear their history, and save searches. The Preferences page lists everything that shapes the order, and has switches for personalisation and learning from feedback, and a reset. Feedback has a weight of 4%, and dismissed jobs leave the feed.

## Alerts

Six kinds: matching openings, preferred companies, internships, deadlines of saved jobs (three days before), jobs that became eligible, and jobs asking for a newly demonstrated skill. Saved searches can alert too. They use the existing bell and the existing master switch, and follow the existing email setting.

A unique key per candidate prevents repeats. All "new job" kinds share the key `new:{job}`, so a job that fits several kinds is announced once. The first check only records the starting point. A worker checks each candidate about once an hour, with a row lock so two workers never take the same person.

## Application deadlines

- A deadline is a **calendar day in a timezone**. Applications are accepted until that day ends there. The employer picks the timezone in the listing form. The default is `Asia/Kolkata`.
- `jobs.deadline` still holds the day exactly as typed. `job_deadlines` holds the chosen timezone and the closing moment in **UTC**. Daylight saving follows the date.
- Deadlines from before this change were not rewritten and have no row in `job_deadlines`. They end with their day in India, and the employer's form says that no timezone was chosen.
- One rule in `services/deadlines.py` serves applying, the feed, search, comparison, alerts, admin restore and the pages. `POST /applications` answers 400 after the deadline, whatever the page shows. An application sent before the deadline is never affected.
- Pages show the last minute in the employer's timezone, and in the reader's own when the clocks differ: "3 Jan 2027, 11:59 pm Eastern Standard Time (4 Jan 2027, 10:29 am your time)".
- Changing the day keeps the chosen timezone. Each row also stores the day it was computed for, so an old moment can never apply to a new date.
- Other timestamps are stored in UTC and shown in the reader's timezone.

## When recommendations refresh

The next request sees every change, because the cache key covers all inputs. Tests check this one at a time: profile skills, a new resume, an edited resume version, a new default resume, project evidence, preferences, feedback, applications and listing changes. Without a change the stored order is reused.

## Database

Revision `0038_job_discovery` adds 12 tables, all prefixed `discovery_`. No existing table changes. There is no automatic downgrade, because that would delete candidates' saved jobs. Restore a backup instead. Revision `0039_job_deadlines` adds one more table, `job_deadlines`.

| Table | Content |
|---|---|
| `job_details` | facts the employer entered |
| `job_index` | derived facts, skills, places, requirements, embedding |
| `preferences` | wishes, switches, alert kinds |
| `collections`, `saved_jobs` | saved jobs and notes |
| `feedback`, `hidden_companies`, `views` | choices and history |
| `saved_searches` | sentence, filters, alert switch |
| `alerts`, `watch` | what was announced, state at the last check |
| `feeds` | cached order and its digest |
| `job_deadlines` (0039, no prefix) | day, chosen timezone and closing moment in UTC |

Closing an account deletes the candidate's rows.

## API

All paths start with `/discovery` and need a candidate token. Other people's rows answer 404.

| Method and path | Purpose |
|---|---|
| `GET /feed`, `GET /sections/{key}?page=` | sections, one full section |
| `POST /search` | sentence or filters |
| `GET /jobs/{id}`, `GET /jobs/{id}/similar` | explanation, similar jobs |
| `POST /jobs/{id}/simulate`, `POST /compare` | simulator, comparison |
| `GET, PUT /preferences`, `GET /companies?q=`, `GET /signals` | wishes, company lookup, what is used |
| `GET /saved`, `PUT, DELETE /saved/{id}` | saved jobs |
| `POST /collections`, `PATCH, DELETE /collections/{id}` | collections |
| `PUT, DELETE /feedback/{id}`, `DELETE /feedback`, `GET /dismissed` | feedback |
| `PUT, DELETE /hidden/{company}` | hidden companies |
| `GET, DELETE /recent` | viewing history |
| `GET, POST /searches`, `PATCH, DELETE /searches/{id}` | saved searches |
| `GET /alerts` | alert history |

`POST /jobs` and `PUT /jobs/{id}` accept an optional `details` object and `deadline_timezone`. Job replies add `details`, `facts`, `deadline_timezone` and `closes_at`.

## Offline evaluation

```powershell
cd backend
.\venv\Scripts\python.exe -m tests.discovery_eval          # both splits
.\venv\Scripts\python.exe -m tests.discovery_eval --tune   # weights, development split only
.\venv\Scripts\python.exe -m tests.discovery_eval --fresh  # second independent split
```

**This is synthetic data written by the author of the engine. It is not user behaviour.** Relevance comes from hidden attributes that no method reads. There are two definitions: *topic* uses field and skills only, and *full* also lowers relevance when years, type, place or pay do not fit. The splits have different fields, candidates and listings. Weights and the variety strength were chosen on the development split, and the held-out split was run after that.

### First version (`discovery-1`)

Held-out split, 10 candidates and 36 listings:

| Method | P@5 | R@10 | NDCG@10 full | MRR | NDCG@10 topic | Diversity | Companies in top 10 | Coverage | ms |
|---|---|---|---|---|---|---|---|---|---|
| Keyword (existing ATS score) | 0.48 | 0.892 | 0.827 | 0.900 | 0.903 | 0.675 | 6.6 | 0.917 | 2.6 |
| TF-IDF cosine | 0.40 | 0.917 | 0.784 | 0.833 | 0.864 | 0.688 | 6.8 | 0.944 | 0.3 |
| Existing semantic match | 0.50 | 1.000 | 0.830 | 0.883 | **0.918** | 0.607 | 6.9 | 1.000 | 477 |
| Hybrid | **0.54** | 0.975 | **0.960** | **1.000** | 0.869 | 0.649 | **8.2** | 0.917 | 23.6 |

P@5, R@10 and MRR are for the full definition. Diversity is one minus the mean cosine of the top ten. The milliseconds are one full ordering of the split; they cover different work and are only a rough guide.

- **Full definition:** the hybrid leads the best baseline by 0.131 NDCG@10 (95% bootstrap interval 0.042 to 0.239). It is better for 8 candidates and worse for 2.
- **Topic definition:** the hybrid is **worse** than the existing semantic match (0.869 against 0.918). It gives up some topical closeness for place, pay, type, years and variety.
- Part of the lead is by design, because the baselines cannot read preferences or eligibility. The result shows that the engine does what it was built to do. It does not show that people would prefer it.

Development split for this version, NDCG@10 full and topic: keyword 0.825 and 0.822, TF-IDF 0.781 and 0.874, semantic 0.822 and 0.919, hybrid 0.967 and 0.830. No single weight step changed the development result by more than 0.0135, so the exact weights matter little.

### Improving topic relevance (`discovery-2`)

The first version lost to the existing semantic match on topic. Variants were compared **on the development split only**. More weight on profile similarity helped, as did reducing preference and date bonuses for jobs outside the candidate's field. The second was chosen because it keeps the weights, has a clear reason, and gives the same result for any threshold from 0.4 to 0.8. Development NDCG@10 went from 0.830 to 0.860 for topic and from 0.967 to 0.970 for full.

The old held-out split had been seen, so it was not used. A new split with other fields was written **before** the engine was changed (`tests/discovery_fresh.py`, SHA-256 `bcad4561ea5f14a1…`, unchanged since). It was run once, after the engine was frozen. 14 candidates, 39 listings:

| Method | NDCG@10 topic | NDCG@10 full | P@5 full | R@10 full | MRR full | Companies in top 10 |
|---|---|---|---|---|---|---|
| Keyword (existing ATS score) | **0.862** | 0.860 | **0.414** | **0.976** | 0.929 | 7.0 |
| TF-IDF cosine | 0.826 | 0.841 | 0.400 | 0.899 | 0.917 | 6.9 |
| Existing semantic match | 0.855 | 0.857 | **0.414** | 0.917 | 0.902 | 6.9 |
| Hybrid, first version | 0.819 | 0.924 | 0.400 | 0.964 | **1.000** | 7.9 |
| **Hybrid, now** | 0.855 | **0.928** | **0.414** | 0.964 | **1.000** | **8.6** |

- **Now against the first version, topic:** +0.036 (95% bootstrap 0.005 to 0.072), better for 10 candidates, worse for 2.
- **Now against the first version, full:** +0.005 (-0.011 to 0.018). No loss was found, and no gain can be claimed.
- **Against the best baseline, topic:** -0.007 (-0.053 to 0.042). This is a tie, not a win.
- **Against the best baseline, full:** +0.068 (0.013 to 0.130). This is smaller than the 0.131 on the first held-out split.
- With eligibility, preferences and variety switched off, the same engine reaches 0.918 on topic and 0.890 on full. So the rest of the topic gap is a deliberate trade, not a weakness of the matching.

The author of the engine also wrote this split. It is independent of the tuning, not of the author.

## Privacy and safety

- Candidate data is read only for the signed-in candidate. Companies get no score, preference, saved job or view.
- Nothing personal goes to an AI provider. Only a search sentence can, after the candidate ticks the box for that search. Embeddings run locally.
- "Detect Location" is an older button. After the browser's permission it sends coordinates to OpenStreetMap to find a city name.
- The engine learns nothing from hiring outcomes and has no trained parameters.

## Tests

```powershell
cd backend
.\venv\Scripts\python.exe -m pytest tests/test_job_matching.py       # pure rules
.\venv\Scripts\python.exe qa_recruitment_data.py --discovery          # real migration and API on a temporary PostgreSQL
```

`DISCOVERY_BROWSER=1` adds the browser journey (needs a frontend build, Playwright and Edge). `DISCOVERY_SCALE=1` with `-k scale` runs the 5,000 listing timing check.

## Manual testing

Start both servers, then open `http://localhost:5173`.

1. **Employer, new listing.** Job Postings, Create Job. Choose Internship, Remote, pay 15000 per month, graduation years 2026 to 2027 and a last day to apply. The timezone starts at Asia/Kolkata. Save and open the listing. "Apply By" shows the time and timezone.
2. **Timezone.** Edit the listing and choose America/New York. The candidate page shows both times.
3. **Deadline.** Set the last day to yesterday. The candidate sees "Deadline passed" under All listings, the job leaves For you, and a direct `POST /applications` answers 400.
4. **Candidate, For you.** Read the reasons on a card, open Details, and expand "How the fit was calculated".
5. **Refresh.** Add a skill in Profile, upload another resume, or change Preferences. Open Jobs again. The order and "You have shown" follow.
6. **Search.** Use the example sentence, remove a filter chip, save the search.
7. **Saved.** Save a job, add a collection and a note, reload. Hide a job and show it again.
8. **Compare.** Tick two to four jobs, open Compare, move a weight and update.
9. **Simulator.** In Details choose "Demonstrate it in an assessment" for a missing skill. The two numbers differ, and the requirement still says Missing.
10. **Alerts.** Save a job that closes within three days, then turn alerts on in Preferences and press Save preferences. An alert appears under the bell within about a minute. Later changes are picked up by the hourly check.
11. **Internships.** Only internships are listed, also under All listings.
12. **Resume choice.** Apply Now asks which resume version to send. Applications shows what was sent.

## Limitations

- There is no evaluation on real users. Weights are reasoned defaults checked on small synthetic data.
- Facts are read from English text and common Indian formats. Unusual wording stays "not stated", and some listings will be read wrongly. Employers can correct this in the form.
- Skills outside the RecruitO vocabulary are matched by name only. Distances between cities are not known, apart from a few metropolitan regions.
- Only the first 60 jobs are diversified. Above 300 eligible jobs, a job that no retriever finds is not scored.
- A deadline is a whole day. An employer cannot choose an hour.
- A new listing is ranked at once, but without profile similarity until the worker has added its embedding. Its position can change shortly after posting.
- Unstated pay counts neither for nor against a job. A close match without stated pay can rank slightly above one whose pay fits.
- `GET /jobs` still returns every open listing without pages.
- Alert checks take one candidate per worker step, so a very large user base needs more workers.
- Replies of a real AI provider for search were not tested.

## Interview explanations

**Why a hybrid?** Embeddings find similar topics but cannot tell "must know Docker" from "Docker is a plus", and ignore pay and place. Rules can, but miss different wording. Combining them covers both, and each part can be shown.

**Why not collaborative filtering or a trained ranker?** Both need many real interactions. RecruitO has very few, and inventing outcomes would teach the model invented preferences. The design can later take logged feedback as training data.

**How do you handle missing data?** With a fixed prior of 0.35 per part, below the middle. Dropping the part and rescaling would reward listings that hide their pay.

**How does MMR work?** It picks jobs one at a time, trading score against similarity to those already picked. Here the trade is 0.9 to 0.1. Stronger variety gave more companies but lower relevance on the development split.

**How is the cache invalidated?** Nothing is invalidated by hand. The key is a hash of every input, so a changed input is a different key.

**HNSW or IVFFlat?** HNSW needs no training step and keeps its recall as rows are added. It uses more memory, which is small for this number of jobs.

**How do you prevent duplicate alerts under concurrency?** The database does: a unique key with `ON CONFLICT DO NOTHING RETURNING`. Only the insert that returns a row sends a message.

**What does NDCG@10 measure?** Graded relevance discounted by position, divided by the best possible order. The hybrid leads when pay, place and eligibility count, and only ties on topic alone, which shows why the definition of relevance must be stated.

**How did you improve the engine without fooling yourself?** The new test set was written and hashed first, tuning used only the development split, the engine was frozen, and the new set was run once. The old held-out set was not reused, because its result was already known.

**Why store a deadline as a day plus a timezone, and also a UTC moment?** The day and timezone are what the employer meant. The moment is what the server compares. Keeping only the moment would lose the meaning, and keeping only the day is ambiguous by up to 26 hours.
