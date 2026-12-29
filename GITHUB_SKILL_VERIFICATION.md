# GitHub analysis and practical skill evidence

Candidates can link public repositories they choose. RecruitO reads them, finds what the code implements, checks which files the candidate changed, and adds this to their private skill evidence. **It never writes to GitHub and never runs repository code.** The mentor, viva and portfolio are described in [PROJECT_MENTOR.md](PROJECT_MENTOR.md).

GitHub is optional. Snippets, explanations, assessments and the viva work without it.

## Connect

1. Open **Projects > GitHub** and enter a username. RecruitO shows a one-time code.
2. Add the code to the public GitHub bio and save it there.
3. Choose **Check my bio**. The code can then be removed from the bio.
4. Select repositories one at a time. Nothing is analyzed without a selection.

The code expires after 15 minutes, works once and is stored only as a hash. One GitHub profile can belong to one RecruitO account. No GitHub password or personal token is requested.

**Server setting (optional).** `GITHUB_TOKEN` in the backend environment raises the limit from about 60 to 5,000 requests per hour. Use a fine-grained token with public read-only access. The token is sent only to `api.github.com`. RecruitO works without it.

## Analysis

```text
queued job -> repository details -> file list -> changed files only -> static analysis
           -> your commits -> evidence, skills and search index in one transaction
```

- **Read:** many changed files are read from one archive in memory, and a few are read one by one. Nothing is written to disk.
- **Skipped:** `.env`, keys and credential files, dependencies, build output, generated or minified files, links, binary files, and files over 200 KB. At most 400 files and 8 MB are analyzed. Skipped counts are shown.
- **Incremental:** a file with an unchanged content hash is not read or parsed again.
- **Rate limits:** the job waits until GitHub's reset time and continues. Temporary errors are retried up to 4 attempts.
- **History:** the latest 20 analyses are kept, each with its commit.
- **Private repositories** are neither listed nor accepted.

## Levels of evidence

| Level | Meaning | Example |
|---|---|---|
| 1 | Mentioned in documentation | "planned to run on Kubernetes" |
| 2 | Declared as a dependency | `pyspark` in requirements |
| 3 | Imported only | `import torch` |
| 4 | Used in code | one library call |
| 5 | Implemented | a routed handler with validation and logic |
| 6 | Implemented with tests | the same, imported by a test |

Only levels 4 to 6 can support a skill. A README is never proof of a feature.

## Static analysis

| Input | Parser | Examples of findings |
|---|---|---|
| Python | `ast` | endpoints, training with a held-out split, baselines, cleaning, retrieval, error handling |
| JavaScript, TypeScript, Java | Tree-sitter | components with state, typed models, controllers and services |
| SQL, also inside Python strings | sqlglot | joins, CTEs, window functions, keys, upserts |
| Dockerfile, Compose, CI, Kubernetes, Terraform | structured rules and safe YAML | build steps, probes, pipelines |

The analyzer resolves imports to names, follows calls and assignments inside a file, and requires a combination of facts. Model evaluation, for example, needs a metric and separate evaluation data. It also reports functions, complexity, tests, declared but unused packages, possible secrets (location only) and likely leakage.

Tests in the repository are counted but not run.

## Contribution

Commits are matched by GitHub username. Files in the candidate's latest regular commits are attributed to them. Each finding is one of:

- **Changed in your commits**
- **You are the only visible contributor**
- **Authorship not established**, for forks and shared repositories without a matching commit

Merge commits are ignored. Commit counts are shown for context only and never affect a skill. Names and email addresses of other contributors are not stored.

## Skill evidence

Four things stay separate: what a candidate claims, assessment results, knowledge estimates and practical work. No source changes the figures of another source, and existing skill verification is unchanged.

The first rule that applies decides the label:

1. Practical work and a failed viva or assessment disagree: **Requires further verification**
2. Verified or partly verified by assessments: **Assessment-supported**
3. A tested, attributed implementation, a strong viva, or two independent partial results: **Demonstrated**
4. One attributed implementation, snippet or partly successful viva: **Partially demonstrated**
5. Code with unknown authorship: **Requires further verification**
6. Library use only: **Detected**
7. A claim only: **Self-reported**
8. Otherwise: **Insufficient evidence**

Repeated evidence counts once. Findings from one repository are one unit, a file copied to another repository has the same hash, and only the latest viva of a project counts. Every record keeps its method, date, file, lines, commit and limitation.

## API

Paths start with `/projects`.

| Path | Purpose |
|---|---|
| `GET /github`, `DELETE /github` | status, disconnect |
| `POST /github/challenge`, `POST /github/verify` | bio check |
| `GET /github/available` | up to 300 recent public repositories |
| `GET/POST /github/repositories`, `PATCH/DELETE .../{id}` | select, link, permissions, remove |
| `POST/GET/DELETE .../{id}/analysis`, `POST .../{id}/analyze`, `GET .../{id}/runs` | results and history |
| `GET /skills?project=` | combined evidence |

## Privacy and deletion

- Code excerpts are stored only when the candidate allows it for a repository. Otherwise only locations and findings are stored.
- Sending excerpts to an AI provider is a separate choice and is off by default.
- Values that look like secrets and email addresses are removed before storage.
- **Delete analysis**, **Remove** and **Disconnect** delete stored findings, excerpts, vectors and repository evidence. Submissions stay. Deleting the account deletes everything.

## Measurements

Run `tests/test_project_analysis.py -s`. Measured on 25 Dec 2026 with synthetic files.

| Set | Files | Expected labels | Precision | Recall | F1 | Traps wrongly flagged | Time |
|---|---|---|---|---|---|---|---|
| Tuned | 18 | 32 | 1.00 | 1.00 | 1.00 | 0 of 8 | 141 ms |
| Written after tuning | 13 | 16 | 1.00 | 1.00 | 1.00 | 0 of 4 | 8 ms |

The first run on the tuned set had precision 0.882, recall 0.968 and 2 of 8 traps flagged. The rules were then corrected. The time of the first set includes loading the parsers. **Both sets were written by the developer of the rules, so a perfect score is not evidence of accuracy on real repositories.** An independent labelled sample is still needed.

No real GitHub account or repository was used. The client was tested against a synthetic server that rejects any method other than GET.

## Limits

- Static analysis shows that code exists, not that it runs or is correct.
- A commit shows who committed a file, not who thought of it. AI-generated or copied code cannot be detected reliably.
- Commits made with an email address that is not linked to the GitHub account are not matched.
- Frameworks without rules are missed. Dynamic code and calls across files are followed only partly.
- Thresholds are design choices and are not calibrated for hiring decisions.

Possible next steps: GitHub App sign-in for private repositories, more languages and frameworks, analysis across files, and an independent evaluation set.

## Interview notes

**Why syntax trees instead of text search?** Text search counts comments, strings and unused imports. A tree separates a definition from a call and gives exact lines.

**Why not ask a language model to judge the repository?** It would cost more, vary between runs, follow instructions hidden in code and send private code away. Rules are repeatable and can be tested with precision and recall.

**Precision or recall?** Precision matters more here. A false claim of skill harms trust, while a missed one can be repaired with a snippet or viva.

**How is the incremental update built?** Git already hashes content. Comparing blob hashes tells which files changed, so a refresh costs only those files.

**How are server-side request forgery and archive attacks avoided?** The host is fixed, one redirect to GitHub's archive host is allowed, and archives are read in memory with size limits. Links and unsafe paths are ignored.

**Why check the bio instead of using OAuth?** It proves control of the profile without storing a token or registering an app. The limitation is that only public repositories are available.

**How do you prevent double counting?** Evidence is keyed by content, and labels count independent units instead of rows.
