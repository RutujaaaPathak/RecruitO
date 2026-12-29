# Candidate discovery and talent marketplace

Candidates can choose to be found by companies before they apply. Recruiters search only the people who chose this, see why each one fits a vacancy, ask questions about the shared material, keep pools, and invite people to apply.

Candidate pages: **Discoverability** (`/dashboard/discoverability`) and **Company Invitations** (`/dashboard/invitations`). Company pages: **Discover Talent** (`/company/talent`), **Talent Pools** (`/company/pools`) and **Assistant** (`/company/assistant`). Everything here needs database revision `0043_offers_joining`. Until it is applied, the hiring endpoints answer 503 with the name of the pending update, the new company pages are hidden, and the rest of RecruitO works as before.

A match score orders people for review. It is **not** a hiring probability, not the ATS score, and it decides nothing.

## Architecture

```text
React   user_dashboard/hiring/Discoverability, Invitations     company_dashboard/hiring/Discover, Pools, Assistant, JobCheck
FastAPI routes/hiring_candidate.py  /hiring/me/*               routes/hiring_company.py  /hiring/*
services/hiring
        talent         consent, the shared copy, cleaning, embeddings, what a company may see
        talent_search  sentence to filters, retrieval, scoring, reasons, comparison, cited answers
        pools          pools, tags, saved searches, alerts        invitations   invitations and shared contact
        quality        job description checks                     assistant     tools for recruiter questions
PostgreSQL + pgvector  GIN on skill names and text, HNSW on embeddings
```

Reused: the job requirement reader and requirement-to-evidence judge, job facts and embeddings, skill verification, project evidence, resume versions, the local MiniLM model (`all-MiniLM-L6-v2`, 384 numbers), notifications and the configured AI provider. No package or paid service was added.

## Discoverability and consent

Discovery is **off** until a candidate turns it on. This choice is separate from applying: an application shares nothing with other companies, and leaving discovery does not touch applications.

| Audience | Who can find the candidate |
|---|---|
| Private (default) | nobody |
| Selected companies | only the companies on the allow list |
| All approved companies | every company an administrator approved, except blocked ones |

The candidate picks the headline, preferences, one resume version, projects and skill evidence. **Preview** runs the same code that companies use. Blocking a company also ends its pending invitations and shared contact.

- One rule, `talent.permitted(company)`, is part of every query that reads another person's shared copy. Consent is never checked after the fact in Python or only in the page.
- The company reads a **shared copy** (`talent_index`, `talent_passages`), not the profile or resume. Withdrawing deletes the copy in the same transaction, so the next search cannot find it.
- Email addresses, phone numbers and links are replaced by `[contact hidden]` before the copy is stored. When the candidate hides their name, it is removed from the text too.
- Contact is shared per invitation, only by the candidate, and can be taken back.
- Assessment answers, weak areas, mock interviews, other applications and proctoring are never in the copy.
- Every change of consent is kept in `talent_consent_log`, which the candidate can read.
- Closing an account deletes the profile, copy, pool entries and invitations.

**Limit:** cleaning is pattern based. A phone number written in words, or a name spelled differently, can stay in the text. The preview exists so that a candidate can notice this.

## Search

`talent_search.parse` turns a sentence into filters with fixed rules, so the same words always give the same filters. The page shows how the sentence was read and every filter can be edited. Later requests send the filters, not the words.

```text
"Backend engineer who has built payment services with FastAPI in Pune, female, Docker preferred"
 role      Backend engineer            required  FastAPI        preferred  Docker       location  Pune
 about     the described work, kept whole and used for meaning and words
 rejected  "female" was not used. Gender is not a hiring criterion in RecruitO.
```

Gender, age, marriage and family, religion, caste, ethnicity or nationality, disability, appearance and orientation are recognized and refused in words, not silently dropped.

A profile that **contradicts** a filter is excluded. A profile that **does not say** stays, and the page names what is missing.

## Retrieval

Three lists of up to 150 people are read with the consent rule and the filters in each query: nearest embeddings, overlap of skill names, and PostgreSQL full text. They are joined with reciprocal rank fusion:

```text
rrf(person) = sum over lists of 1 / (60 + position in the list)
```

Fusion uses positions only, so a cosine and a text score never have to be put on one scale. Without the model, the two word lists still work. Embeddings are made by a background step, so a new profile is found by words at once and by meaning a few seconds later. If a search has no role and no named skill, only described work, this order is final.

## Ranking formula

Each requirement gets one state from the shared copy:

| State | Coverage credit | Practical evidence |
|---|---|---|
| Demonstrated (described work, or checked by RecruitO) | 1.00 | 1.00 |
| Related evidence | 0.50 | 0.40 |
| Listed by the candidate | 0.50 | 0 |
| Insufficient evidence | 0.25 | 0 |
| Information not shared | 0.35 | 0.35 |
| Not demonstrated | 0 | 0 |

"Not shared" is unknown, so it gets the neutral value and not zero. With requirement weights `w` = 1 (mandatory), 0.5 (preferred), 0.25 (mentioned):

```text
steady   = (sum(w * credit) + 0.35) / (sum(w) + 1)        one matched skill is not a perfect fit
meaning  = clip((cosine - 0.15) / (0.65 - 0.15), 0, 1)
score    = 0.45 coverage + 0.15 evidence + 0.20 meaning + 0.10 role title + 0.10 stated preferences
```

A part that cannot be computed counts as 0.35. **Example:** two mandatory skills, one demonstrated and one listed, cosine 0.45, title fits fully, location fits:

```text
coverage (1 + 0.5 + 0.35) / 3 = 0.617     evidence (1 + 0 + 0.35) / 3 = 0.450     meaning (0.45 - 0.15) / 0.5 = 0.600
score = 0.45*0.617 + 0.15*0.450 + 0.20*0.600 + 0.10*1 + 0.10*1 = 0.665
```

The weights were set by judgement and checked on development data. They were not learned from hiring decisions, because such decisions can carry bias and none were available with consent.

Explanations use the same states: what is demonstrated, what is only listed, what is unknown, the quoted source, and an interview question per requirement. Comparison puts up to four people side by side per requirement and names no best candidate.

## Questions about a candidate (retrieval-augmented answers)

1. Refuse questions about personal characteristics.
2. Read this person's passages, with the consent rule in the query.
3. Order them by BM25, named skills, topic words (education, certificates) and embedding similarity, joined by rank fusion.
4. Keep a passage only if it names the asked skill, matches the topic, or has a cosine of at least 0.27. A question about a named technology accepts only passages about that technology.
5. Answer with quoted passages and numbered sources. If nothing is left, say that the shared material does not answer the question and that this is not evidence against the candidate.

The answer is extractive: it quotes and never writes new claims. Shared material is **not** sent to an external AI service. (`talent_profiles.external_ai` exists for a possible later generative answer and is always false.)

The **assistant** uses 11 read-only tools, each with its own permission check, argument schema, 8-second limit and call log. Fixed rules choose the tools. Only if the recruiter allows it per question, the configured model chooses them instead; it sees the question with candidate names, emails and phone numbers removed, and never a result. The assistant refuses to send, move, reject, book or offer.

## Pools, saved searches and invitations

- Pools and notes belong to the company. If consent ends, the entry shows "no longer shared with you" without a name.
- A saved search is checked about once an hour. Each person causes at most one alert per search.
- Invitations: at most 50 per company and day, and 3 to one person in 30 days. One live invitation per vacancy and person is enforced by a unique index. They notify in the app only. **No email is sent.**

## Job description check

`POST /hiring/jobs/check` runs while a listing is written. It points out short text, too many required skills, several interchangeable technologies, experience that does not fit the level, missing facts and unfair wording. It also shows roughly how many discoverable people fit. Groups under 5 are shown as "fewer than 5". It changes nothing by itself.

## Tables

`talent_profiles` 1–1 user; `talent_companies` (allow, block), `talent_consent_log`; `talent_index` 1–1 profile, `talent_passages` n–1 index; `talent_views`; `talent_searches` → `talent_search_hits`; `talent_pools` → `talent_pool_members`; `talent_invitations` (company, job, user, shared resume, application) → `talent_invitation_messages`. Deleting a user, company or job cascades.

## API

All under `/hiring`, with a bearer token.

| Company | Purpose |
|---|---|
| `POST /talent/search`, `GET /talent/recommended`, `GET /talent/recent` | search, best few per vacancy, viewed |
| `GET /talent/{id}?job=`, `POST /talent/compare`, `POST /talent/{id}/ask` | explained profile, comparison, cited answers |
| `/pools…`, `/saved/{id}`, `/searches…` | pools, notes, tags, saved searches |
| `GET /invitations/draft`, `GET, POST /invitations`, `…/{id}/messages`, `…/{id}/withdraw` | invitations |
| `POST /jobs/check`, `POST /assistant`, `GET, DELETE /assistant/{id}` | description check, assistant |

| Candidate | Purpose |
|---|---|
| `GET, PUT /me/discovery`, `GET /me/discovery/preview` | settings, preview |
| `GET /me/companies`, `POST /me/companies/{id}/block` | choose or block companies |
| `GET /me/invitations`, `…/{id}/view`, `/answer`, `/contact`, `/messages` | invitations |

## Evaluation

```powershell
cd backend
$env:PYTEST_ADDOPTS = "-k retrieval"      # or passages, scale, pipeline
.\venv\Scripts\python.exe -B qa_recruitment_data.py --hiring --hiring-bench
```

**The data is synthetic and was written by the author of the engine.** Labels come from hidden attributes that no method reads: a person's true field and true skills. A quarter of the people list skills they do not have, and strong people often leave skills out. The splits share no field, person or wording. The baselines read the whole sentence; the hybrid runs exactly the code of the search page.

The first run found a real fault: sentences that only describe work ("someone who automates releases") were read as a nonsense role, and NDCG@10 for them was 0.126 on development data. The `about` filter fixed this. The fix was made on DEV, but HELD had already been measured once (0.714 for the final order), so FRESH was written and measured afterwards.

| Split | Method | P@5 | R@10 | MRR | NDCG@10 | Relevant people reached | People shown in a top 10 | Median ms |
|---|---|---|---|---|---|---|---|---|
| DEV, 96 people, 16 searches | Keyword | 0.925 | 0.837 | 1.000 | 0.806 | 0.969 | 83% | 4 |
| | TF-IDF | 0.963 | 0.947 | 1.000 | 0.860 | 0.969 | 91% | 1 |
| | Sentence Transformer | 0.963 | 0.969 | 1.000 | 0.872 | 1.000 | 83% | 11 |
| | Hybrid retrieval | 0.925 | 0.914 | 1.000 | 0.858 | 1.000 | 84% | 17 |
| | Hybrid + evidence score | 0.950 | 0.961 | 1.000 | **0.909** | 0.984 | 84% | 49 |
| HELD, 96 people, 15 searches | Keyword | 0.960 | 0.863 | 1.000 | 0.818 | 0.931 | 85% | 7 |
| | TF-IDF | 0.933 | 0.913 | 0.933 | 0.823 | 0.889 | 86% | 1 |
| | Sentence Transformer | 1.000 | 0.952 | 1.000 | **0.887** | 1.000 | 86% | 13 |
| | Hybrid retrieval | 0.907 | 0.887 | 0.956 | 0.824 | 1.000 | 90% | 20 |
| | Hybrid + evidence score | 0.893 | 0.885 | 0.947 | 0.817 | 0.946 | 84% | 56 |
| FRESH, 80 people, 12 searches | Keyword | 0.883 | 0.817 | 0.875 | 0.682 | 0.810 | 84% | 7 |
| | TF-IDF | 0.883 | 0.842 | 0.917 | 0.684 | 0.810 | 85% | 1 |
| | Sentence Transformer | 0.950 | 0.875 | 1.000 | 0.770 | 1.000 | 88% | 11 |
| | Hybrid retrieval | 0.983 | 0.908 | 1.000 | **0.817** | 1.000 | 85% | 19 |
| | Hybrid + evidence score | 0.967 | 0.917 | 1.000 | 0.812 | 0.966 | 86% | 55 |

What this shows, and what it does not:

- The product order does **not** beat plain sentence embeddings everywhere. It is behind on HELD (difference −0.071, 95% bootstrap interval −0.173 to +0.009) and ahead on FRESH (+0.042, −0.015 to +0.109). Both intervals include zero.
- The gap on HELD comes from searches that only describe work: 0.594 for the product and 0.804 for embeddings, over 5 searches. With a named technology the two are equal (0.928 and 0.929).
- It was not tuned further against HELD. Giving embeddings more weight for described work is a sensible next experiment, on new data.
- The reasons, evidence states and "unknown is not unmet" rule are why the final step stays. This evaluation cannot measure whether recruiters find them useful.
- 80 to 96 people per split is small. Milliseconds are for this size.

Answers from shared material, 10 or 11 answerable and 7 unanswerable questions per split:

| Split | Right passage in top 5 | Right passage first | MRR | Silent when nothing answers | Wrongly silent |
|---|---|---|---|---|---|
| DEV, before (limit 0.42) | 64% | 55% | 0.59 | 100% | 36% |
| DEV, now (0.27) | 100% | 91% | 0.95 | 100% | 0% |
| HELD, before | 55% | 55% | 0.55 | 86% | 36% |
| HELD, now | 82% | 82% | 0.82 | 86% | 9% |
| FRESH, now | 90% | 70% | 0.78 | 86% | 0% |

About one unanswerable question in seven still got a passage, so a recruiter must read the quote.

## Scale

Disposable PostgreSQL 17 cluster with default settings, Intel Core 5 210H (12 threads), 15.7 GB memory, Windows 11, API and database on the same machine. Profiles were cloned from 240 synthetic people with changed vectors and filters, so repeated texts make caches look better than in real use.

| Profiles | Search median | p95 | Retrieval only | HNSW recall@150 | 8 recruiters at once | Their median / p95 | Size |
|---|---|---|---|---|---|---|---|
| 1,000 | 104 ms | 130 ms | 38 ms | 1.000 | 13.5 searches/s | 526 / 1,136 ms | 7 MB |
| 5,000 | 247 ms | 290 ms | 165 ms | 1.000 | 10.9 searches/s | 675 / 1,058 ms | 33 MB |
| 10,000 | 360 ms | 444 ms | 266 ms | 0.939 | 9.8 searches/s | 778 / 1,267 ms | 66 MB |

One search needs 9 or 10 SQL statements at every size.

Profiling the first run (286 ms at 1,000 and 593 ms at 10,000 profiles; about 3.5 searches per second) showed 85% of the scoring time in the skill-name matcher, which tried one large pattern at every character. It now tries only names with the right first letter. The output was compared with the old code on 20,000 texts without a difference, and that function took 0.37 s instead of 29.6 s.

`EXPLAIN ANALYZE` at 10,000 profiles, for one query with three common skills: nearest vectors 22 ms, skill names 13 ms, full text 142 ms. PostgreSQL chose sequential scans, because the words matched a large part of this small table. Full text ranking is the next bottleneck. The API is one Python process here; more processes would raise the throughput of the scoring part.

## Trade-offs

- **PostgreSQL only.** Vectors, words, filters and consent stay in one query and one transaction. A separate vector store would need its own copy of the consent state, and that copy could be out of date.
- **Compute at request time.** No stored match can outlive a withdrawn consent. The cost is the latency above.
- **Fixed rules for sentences.** They are predictable, free and testable, and less flexible than a language model.

## Interview questions and answers

**How do you guarantee that a revoked profile disappears?** The shared copy is deleted in the transaction that changes the choice, and every read joins the consent rule. There is no cache to clear.

**Why rank fusion and not a weighted sum in retrieval?** BM25-like scores and cosines have different scales that change per query. Positions are comparable without calibration.

**Why is "not shared" not zero?** Zero would punish privacy. It gets a neutral prior and is shown as unknown, with a question to ask.

**Why two stages?** The first is cheap and must not miss people. The second reads evidence for at most 150 and must be explainable.

**What did your evaluation teach you?** It exposed a parser fault that unit tests missed, and it showed that the full pipeline does not beat a simple embedding baseline on every split.

**How would you scale to a million profiles?** Partition by region or activity, keep HNSW for the first stage, replace `ts_rank` over many matches with a limited candidate set, and run several API processes.
