# TALVO: Acceptance Report for the Final Master Brief (23 Dec 2026)

Status words: **Tested** = built, and an automated test, a measurement or a walk through the browser passed.
**Partly tested** = built; the missing check is named. **Blocked** = needs something only the owner can supply.
**Not implemented** = not built.

The work is on the branch `talvo-master-brief`. It is not on the live server.

## 1. What was found and fixed

See `DEFECT_REGISTER.md`, section "Final master brief", M-001 to M-013.

## 2. Status by section of the brief

| Section | Item | Status |
|---|---|---|
| 1, 3 | Two operations, separate menus per role, switch only for people with both | Tested |
| 4 | One design system, phone width | Partly tested: 18 administrator pages do not overflow at 375 px; no full accessibility audit |
| 5 | Department required skills, one Add skills action, 11 starter categories | Tested |
| 6 | Registration, confirmation, onboarding form that does not come back | Tested with a simulated mail server. Real e-mail: Blocked |
| 6 | Onboarding suggests the department's skills and the whole skill list | Tested |
| 7 | One standard builder, templates, audience, personal papers, Normal by default, publish review | Tested |
| 8 | No question given twice (default, organisation setting), exact shortage, link to the generator | Tested |
| 8 | Large campaigns in the background, progress, recovery | Tested: an interruption was simulated in a test; the worker process was not killed by hand |
| 9 | Jobs with weights, checked import, preview that creates nothing, one campaign per click | Tested |
| 10 | Own username and password, only the hash kept, replacement cancels the old one | Tested by automated tests. In the browser the candidate's session was opened by a test helper, so the sign-in form was not typed into |
| 10 | Real delivery of invitations | Blocked: no mail server is set up |
| 11 | Pipeline, reminders, notes, interviews, scorecard per skill, comparison | Tested. Bulk reminders and hiring decisions by automated tests only |
| 12 | Question bank, approval, duplicate check on every path, AI drafts | Tested, unchanged in this work. AI generation was not run against the real service |
| 13 | Server clock, saved only when confirmed, resume, automatic submission | Tested |
| 13 | Camera and microphone checks | Partly tested: devices are simulated in tests. A person with real hardware is needed |
| 14 | Dashboards for administrator, recruiter, employee; separate counts | Tested |
| 16 | Roles and organisation scope | Tested for one organisation. Several separate organisations in one installation: Not implemented (R-011) |
| 17 | 500 employees, 1,000 candidates | Tested for creating papers (below). 1,000 people sitting at once: not tested |
| 17 | Playwright tests kept in the project | Not implemented: needs a package and browser download. The journeys were walked through in a real browser instead |
| 18 | Backup and restore | Tested on a small test database: 98 tables, same number of rows in each. Evidence files were not part of it |

## 3. Test runs (23 Dec 2026)

| Check | Result |
|---|---|
| Backend suite | 731 tests: 725 passed, 0 failed, 6 skipped because they need PostgreSQL |
| Tests that need PostgreSQL | those 6 passed on PostgreSQL 17; the campaign, internal campaign, recruitment review and parallel allocation tests passed there too |
| Frontend | type check 0 errors, 258 tests passed, production build succeeded |
| Lint | clean |
| Migration 0028 on PostgreSQL 17 | up, down to 0027 and up again; no difference between tables and models |

## 4. Speed (one Windows laptop, PostgreSQL 17, 20 questions each, no question given twice)

| Campaign | Before | After |
|---|---|---|
| Internal, about 100 people | 125 s, page waiting (computer busy with other work) | 9 s |
| Internal, 500 people | did not finish | answer after 11.4 s, all papers ready 28.8 s later |
| Recruitment, 1,000 candidates | 191.5 s, page waiting (computer busy with other work) | answer after 14.8 s, everything ready 143 s later, with progress shown |

Each run was made once, so the figures are a guide. After each one, every paper was counted and no question had been
given to two people. The target of 500 ms for saving an answer when 100 people act in the same instant is still not met
(see `TALVO_PHASE_REPORT.md`).

## 5. Browser walk-through (test database, no real people)

- Administrator: builder from start to finish for six people in two departments, incomplete profiles named, a shortage
  shown and corrected, a double click on Publish made one examination, 108 questions given out, none twice.
- Employee: onboarding, dashboard, whole examination with a reload half way.
- Recruiter: job with weights 3 and 1 gave 15 and 5 questions; import refused a repeated address, an employee and a line
  without an address; preview created nothing; a double click made one campaign; scorecard, interview, comparison, reports.
- Candidate: whole examination; employees, questions, jobs, another person's examination and attempt were all refused.
- Hiring manager: dashboard only.

## 6. Database and API changes

Migration **0028** adds `campaigns`, `candidate_interviews`, `candidate_skill_ratings`, one link on
`candidate_applications` and the setting `organization_settings.unique_papers_default`. It changes no existing row. Going back
to 0027 deletes interviews, ratings and campaign progress.

New addresses under `/api`:

| Address | Purpose |
|---|---|
| `GET /campaigns`, `GET /campaigns/{id}`, `POST /campaigns/{id}/retry`, `POST /campaigns/{id}/credentials` | progress, retry, sign-in details shown once |
| `POST /recruitment/jobs/{id}/candidates/check` | check an import without saving |
| `POST /recruitment/jobs/{id}/assessment/preview` | preview without saving |
| `POST /recruitment/assessments/{id}/remind` | remind everyone who has not started |
| `PUT /recruitment/applications/{id}/scorecard` | one reviewer's ratings per skill |
| `POST /recruitment/applications/{id}/interviews`, `PUT /recruitment/interviews/{id}` | interviews |
| `GET /recruitment/hiring-managers`, `GET /recruitment/report` | picker and report |
| `GET /assessments?internal=true` | leaves out recruitment assessments |

Creating an examination for 101 people or more now answers `{"status": "queued", "campaign_id": …}` instead of the finished
examination. Existing addresses still work.

## 7. Behaviour that changes for users

- New examinations are **Normal** unless Proctored is chosen. Choosing Proctored switches every check on, with two
  warnings before the examination ends.
- No question is given to two people unless the organisation or the examination allows it, so a larger question bank is needed.
- Menus follow the brief.

## 8. Release readiness

Ready for review. Before the live site: take a database backup, set up the mail server, and have one person try a
Proctored examination with a real camera and microphone.
