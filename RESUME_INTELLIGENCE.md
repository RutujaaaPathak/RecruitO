# Resume intelligence

Candidates keep several resumes, check their quality, compare them with a job, tailor them with evidence and choose which one to send. Each application keeps its own copy of what was sent.

The page is **Resume** in the candidate sidebar (`/dashboard/resume`). It needs database revision `0037_resume_intelligence`. Until that revision is applied, the page says so, and uploads and applications work as before.

## Architecture

```text
React  pages/user_dashboard/Resume.tsx and resume/*
  | JSON, bearer token
FastAPI  routes/resume_workspace.py    candidate only, private responses
         routes/applications.py        apply with a version, submission record
  |
services  resume_structure   document to sections and back      job_requirements  job text to requirements
          resume_terms       skill names, aliases, implications resume_match      requirement to evidence
          resume_quality     general checks                     resume_facts      unsupported-claim guard
          resume_tailor      suggestions, simulator             resume_bullets    Action, XYZ and STAR drafts
          resume_evidence    projects, skills, own statements   resume_coach      chatbot answers
          resume_versions    versions, history, cache           resume_export     PDF and DOCX
          application_snapshot  the copy kept with an application
  |
PostgreSQL
```

Reused parts: the resume parser and ATS score, the semantic matcher, the chunker and MiniLM model, the local NLI cross-encoder, the chatbot, skill verification, practical evidence, projects, the roadmap catalogue and the configured AI provider. No new service is needed. `reportlab` is the one new Python package.

## Workflows

1. **Upload or build.** An upload becomes a version and the default. A new version can start from the profile, from RecruitO projects or empty. Earlier uploads become versions when the page first opens. The files do not change.
2. **Edit.** Every save adds a revision. Any revision can be viewed or restored. The preview uses the same order as the exports.
3. **Analyze.** Checks are grouped by section. Each problem shows the text and a tip.
4. **Match.** Choose a RecruitO job or paste a description. Compare up to six versions.
5. **Tailor.** Accept, edit or reject each suggestion, view the before and after figures, then create a new version. The original is not changed.
6. **Apply.** The apply dialog asks which resume to send and can check it first.

## Reading a resume

PDF text comes from the existing parser. DOCX files are read again in document order, so tables stay in place. Headings, dates, contact details and bullet shapes find the sections. A line that fits no shape stays as plain text. The reader reports how many words it could not place, and it reports tables, text in headers and similar layout risks.

## General quality

`resume_quality` runs fixed rules on contact details, sections, summary, bullets, projects, dates, repetition, language, claims and formatting. The page shows checks met, for example 21 of 29. It is not a score and is separate from every job result. A check with nothing to look at is "not checked".

## Job matching

`job_requirements` splits the job text into clauses and marks them mandatory, preferred or mentioned, using headings and nearby words. It finds skills, alternatives such as "AWS or Azure", years, degrees, certificates, eligibility and duties. Negated clauses are skipped. With consent, the AI provider may add requirements, but only with an exact quote from the job.

For each requirement, `resume_match`:

1. looks for the skill or an alias in described work, then in lists
2. looks for work that implies it, for example FastAPI for Python
3. ranks passages with BM25 and MiniLM embeddings, joined by reciprocal rank fusion
4. lets the cross-encoder reorder the best passages for skills and duties that names did not settle, up to 12 per resume
5. returns a state, a reason and the quoted lines

| State | Meaning |
| --- | --- |
| Demonstrated | Named in described work, or proven by dates or a degree |
| Related work | A skill that implies it, or work with the same meaning |
| Listed only | Self-reported, without a description of use |
| Not settled | The text does not decide it |
| Missing | Not found |

The ATS score and the semantic match are shown beside these states. The ATS score is the weighted share of the skills the job asks for that the resume names, in any known spelling (`match_score.py`). The semantic match compares each job sentence with the closest described work (`semantic_matcher.py`). A job without skills or without a description is not scored, which is not 0. RecruitO does not combine them into one figure. No figure is a chance of being hired, and other ATS products work differently.

## Tailoring and bullets

Suggestions cover skill names, evidenced skills, order of skills, projects and bullets, repeats, weak openings, completed projects and the summary. Each one stores its evidence. Missing skills are listed as gaps with roadmap topics, practice and projects. They are never suggested as text.

`resume_facts` compares new text with its sources. It looks for new numbers, amounts, skills, names, leadership, deployment, results, proficiency, certificates and scale. AI wording that fails is dropped. Text a candidate edits is kept, with a visible warning.

The bullet generator uses resume bullets, project code whose authorship RecruitO confirmed, and results the candidate types. If a result is missing, it asks and leaves the result out.

The simulator recalculates requirement coverage, ATS score, similarity and quality checks. It names the gaps that wording cannot close.

## Application records

`application_snapshots` stores the resume text and structure, template, job text, required skills, requirements, results, method version and time. It is written in the same transaction as the application. Skill gap, semantic match, retrieved passages, recommendations, the chatbot and employer ranking read this copy. Later edits, uploads, deletions and job changes do not alter it.

Applications made before this revision have no record. The page says so. Those applications still use the current resume, as before.

## Resume coach

The existing chatbot answers questions about fit, missing requirements, which project or version to use, what to learn, and the summary. These answers come from stored results, cite their sources and do not call an AI service. Other questions work as before.

## Database

Revision `0037_resume_intelligence` adds 11 tables and changes no existing table: `resume_versions`, `resume_revisions`, `resume_analyses`, `resume_targets`, `resume_requirements`, `resume_matches`, `resume_facts`, `resume_tailorings`, `resume_suggestions`, `resume_suggestion_evidence` and `application_snapshots`. Analyses and matches are cached by revision, job text and method version. Downgrade is blocked, because it would delete resumes and records.

## API

All paths start with `/resume-workspace`.

| Method and path | Purpose |
| --- | --- |
| `GET /` | Versions, templates and formats |
| `POST /versions`, `GET PUT PATCH DELETE /versions/{id}` | Create, read, save, rename, default, archive, delete |
| `POST /versions/{id}/duplicate`, `/restore`, `GET /revisions/{n}` | Copies and history |
| `GET /versions/{id}/analysis`, `/export`, `/original` | Checks and files |
| `GET POST /targets`, `DELETE /targets/{id}` | Jobs to compare with |
| `POST /match`, `/compare` | Results for one or several versions |
| `GET /evidence`, `POST /facts`, `DELETE /facts/{id}`, `POST /bullets` | Evidence and drafts |
| `/tailorings` and below | Suggestions, decisions, simulator, new version |

`POST /applications` accepts `resume_version_id`. `GET /applications/{id}/submission` returns the record.

## Privacy

- Only the owner can open a version, target, statement or session. Other candidates get 404. Employers see only what was submitted to them.
- Resume text goes to the AI provider only when the candidate ticks the box for that request. Contact details are left out. Career recommendations follow the same rule.
- Responses are `private, no-store`. Original files are served only from the upload folder.
- Deleting a version deletes its uploaded file. A submitted copy stays with its application. Closing the account removes the workspace and the copies kept with applications. Uploaded files follow the existing account closure rules.

## Set up

```powershell
cd backend
./venv/Scripts/python.exe -m pip install -r requirements.txt
./venv/Scripts/python.exe -m alembic upgrade head
```

Back up the database first. Then restart the backend.

## Tests and measurements

```powershell
./venv/Scripts/python.exe -m pytest tests/test_resume_intelligence.py
./venv/Scripts/python.exe qa_recruitment_data.py --resumes
./venv/Scripts/python.exe -m tests.resume_eval
```

`--resumes` uses a temporary PostgreSQL cluster. Set `RESUMES_BROWSER=1` for the browser journey. It needs Edge, Playwright and a production build.

Offline comparison on 65 synthetic resume and job pairs with 374 requirements, 64 of them supported:

| Method | Precision | Recall | F1 | NDCG@3 | NDCG@5 | Time per pair |
| --- | --- | --- | --- | --- | --- | --- |
| Rule-based ATS | 0.415 | 0.422 | 0.419 | 0.624 | 0.658 | 1.0 ms |
| TF-IDF cosine | 0.444 | 0.250 | 0.320 | 0.415 | 0.435 | 1.4 ms |
| Embedding similarity | 0.471 | 0.625 | 0.537 | 0.879 | 0.887 | 14 ms |
| Requirement-level hybrid | 0.948 | 0.859 | 0.902 | 0.891 | 0.920 | 200 ms |

| Finding the right passage | First result | First three |
| --- | --- | --- |
| BM25 | 0.281 | 0.469 |
| Embeddings | 0.422 | 0.828 |
| BM25 and embeddings | 0.422 | 0.875 |
| With the cross-encoder | 0.766 | 0.875 |

Read these figures with care:

- One author wrote the rules, the resumes and the labels. Real resumes are more varied, so expect lower results.
- A skill that is only listed is labelled unsupported. The ATS score counts it, which lowers its precision here. It was built for a different question.
- Thresholds came from separate development examples. The 65 pairs were seen while the matcher was being improved, so they are not a blind test. The cross-encoder was added after a trial on them.
- Times are from one laptop with models loaded. The first request also loads the models and takes several seconds.

## Limits

- Duties are the weakest part. All seven supported duties the matcher missed are shown as "not settled", so the candidate decides.
- A recruiter who writes adverts for testing roles is read as having done testing. Rules cannot always tell the topic from the work.
- Skill names come from a fixed list. Unlisted names are matched as written.
- Grammar checks are rules, not a proofreader. The parser and the checks expect English.
- Scanned PDFs have no text and cannot be read. Old `.doc` files keep the existing parser's limits.
- PDF exports need a font that covers the characters. For scripts such as Devanagari the page asks for DOCX.
- Exports were read back with RecruitO's own parser only. Other ATS products were not tested.
- Mock interviews still use the newest upload, not the default version.
- The preview does not show page breaks.

## Future work

Real, consented and independently labelled pairs; a learned skill vocabulary; other languages; OCR; page-accurate preview.

## Interview notes

- **Why states instead of one score?** A state with a quote can be checked and corrected. One number hides why.
- **Why keep the ATS score?** It is a baseline and existing features use it.
- **Why hybrid retrieval?** Names need exact matching, described work needs meaning. The cross-encoder then reads both texts together, which raised first-result accuracy from 0.42 to 0.77 here.
- **How are false claims prevented?** New text is compared with its sources before a candidate sees it, and gaps never become suggestions.
- **Why immutable revisions and snapshots?** An employer and a candidate must see the same document later, even after edits.
