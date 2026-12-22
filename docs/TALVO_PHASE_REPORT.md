# TALVO — Phase Report (22 Dec 2026)

Status words: **Tested** = an automated test or a measurement ran and passed. **Not fully tested** = built, with the
missing check named. **Not implemented** and **Blocked** say what is needed.

## Test runs

| Check | Result |
|---|---|
| Backend suite, SQLite, 4 parallel parts | 690 tests: 684 passed, 5 skipped (need PostgreSQL), 1 failed. The failure was test setup that saved a near-duplicate question, which is now refused; the setup now allows it explicitly and the file passes. After that run one fix was made (T-007) and the credentials, recruitment and campaign tests were run again: 0 failures. The whole suite was not repeated after it |
| Frontend | type check 0 errors, 245 tests passed, production build succeeded |
| New screens | 8 render tests against recorded API answers: both workspaces and the switch, Exams, Pipeline, job page, new sign-in details, candidate sign-in, candidate isolation |
| Browser | Employee and candidate sign-in pages: desktop; candidate page also at phone width. No signed-in page was opened |
| Migrations 0025 and 0026 | up, down and up again on SQLite; tables match the models. PostgreSQL: in CI, not yet run |
| Lint | clean |

## Speed

Setup: one Windows laptop (8 cores), SQLite, one request at a time, no network, 500 candidates, 60 of whom sat the
examination with 10 answers each. `backend/scripts/qa/measure_volume.py` repeats it.

| Measure | Target | 95 % of requests |
|---|---|---|
| Save an answer (600 saves) | under 500 ms | 26 ms |
| Candidate sign-in / start / submit | — | 60 / 136 / 93 ms |
| Candidates page, recruitment home, exams list | under 1 s | 33 / 62 / 51 ms |
| Compare 500 candidates | under 1 s | 162 ms |
| Monitoring header (500 people) | under 1 s | 494 ms |
| Import 500 candidates | — | 0.9 s (one run) |
| Create and publish for 500, with 500 usernames and passwords | visible progress | 12 s (one run); no progress count |

These figures do **not** show 500 people at once. A CI job (`500 candidates on PostgreSQL`) with 100 requests in
parallel is ready and has not run yet.

## By phase

| Phase | Item | Status |
|---|---|---|
| 1 | Audit with severity | Done: `DEFECT_REGISTER.md`, T-001 to T-009 |
| 2 | Name TALVO everywhere people see it | Tested (technical names stay `itap`, see README) |
| 2 | Two workspaces, simple menus | Tested by render tests; not fully tested: signed-in browser walkthrough |
| 3 | Skill catalogue for new installations | Tested |
| 3 | One duplicate check on every way a question arrives | Tested; two simultaneous saves on PostgreSQL not tested |
| 4 | Internal examinations: own selection per person, no repeats, one exam per click | Tested |
| 5 | Recruitment: jobs, CSV with reasons per line, exams, pipeline, comparison, notes, export | Tested |
| 5 | Own username and password per candidate, one examination only, replace and revoke | Tested |
| 5 | Sending the e-mails | Not fully tested: a simulated mail server was used. **Blocked** on the live server until SMTP is set up |
| 5 | "Delivered" or "read" status | Not implemented: needs a mail provider that reports back. "Sent" means the mail server accepted it |
| 6 | Admin, recruiter and employee home; weekly and monthly tracking | Tested by unit and API tests; not seen signed in |
| 7 | Camera, microphone, fullscreen checks | Not fully tested: devices were simulated. Needs a person with real hardware |
| 7 | Monitoring: export, mail status, retry | Tested |
| 8 | 500 at once | Not fully tested: see Speed |
| 8 | Progress count while publishing | Not implemented (T-008) |
| 8 | WCAG 2.1 AA | Not fully tested: labels and keyboard names are covered by tests; no full audit |
| 8 | Restoring a backup | Blocked here: no PostgreSQL or Docker running on this computer. Steps: `BACKUP_AND_RESTORE.md` |
| — | Several separate organisations in one installation | Not implemented (R-011): one installation serves one organisation |

Older open items: D-015, D-049, D-062, D-070, D-079.

## Changes to know about

- **Database:** migration 0025 updates the name in shipped texts; 0026 adds `candidate_credentials` and
  `idempotency_keys`. Nothing is removed. Going back below 0026 deletes issued candidate credentials.
- **API, new:** `POST /auth/candidate-login`, `POST /recruitment/applications/{id}/credentials`,
  `GET /recruitment/assessments`, `GET /instances/{id}/export`, `POST /instances/{id}/retry-emails`. Existing
  addresses still work, including candidate links already sent.
- **Behaviour:** new examinations share the question bank between people by default; the strict setting stays
  available. A near-duplicate question is refused on every path unless allowed.
- **Kept as they were:** sign-in lock after 10 attempts, five e-mail retries.
- **Release:** ready for review and a PostgreSQL CI run. Take a database backup before deploying.
