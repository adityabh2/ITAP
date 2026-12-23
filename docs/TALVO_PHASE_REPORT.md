# TALVO — Phase Report (22 Dec 2026)

This is the state of the live version. The newer work is in `ACCEPTANCE_REPORT.md`.

Status words: **Tested** = an automated test or a measurement ran and passed. **Not fully tested** = built, with the
missing check named. **Not implemented** and **Blocked** say what is needed.

## Test runs

| Check | Result |
|---|---|
| Backend suite (23 Dec, after the demo loader was removed) | 694 tests: 688 passed, 0 failed, 6 skipped because they need PostgreSQL; those 6 passed on PostgreSQL earlier the same day |
| Frontend (23 Dec) | type check 0 errors, 248 tests passed, production build succeeded |
| New screens | 8 render tests against recorded API answers: both workspaces and the switch, Exams, Pipeline, job page, new sign-in details, candidate sign-in, candidate isolation |
| Browser (23 Dec) | On a throwaway PostgreSQL database: 60 pages opened as Super Administrator at desktop and phone width, no failed request; one candidate took a whole examination, with a reload half way, and the recruiter side showed the result. Other roles were not opened, and the sign-in form itself was not used |
| Migrations | the whole chain on an empty PostgreSQL 17 here and 16 in CI; tables and indexes match the models (now a test); 0027 up, down and up |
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

PostgreSQL, 500 candidates who all sat it, 100 at any moment without a pause between their requests (23 Dec, same
laptop, one server process): **all 500 finished, no errors**, 191 s in total.

| Measure | Median | 95 % of requests |
|---|---|---|
| Candidate signs in | 3.1 s | 6.6 s |
| Start | 7.4 s | 11.1 s |
| Save an answer | 1.7 s | 4.5 s |
| Submit | 4.7 s | 7.2 s |

The same run on GitHub (PostgreSQL 16, commit `97e0aea`): 500 of 500 finished, no errors, 138 s; saving an answer 1.2 s median and
3.4 s for 95 %, start 5.6 s and 8.4 s.

So the 500 ms target for saving an answer is **not** met when 100 people act in the same instant; people who read
between answers load the server far less. More server processes would shorten this. Before the fix (T-010), 100
people at once produced errors. The live server was not measured.

## By phase

| Phase | Item | Status |
|---|---|---|
| 1 | Audit with severity | Done: `DEFECT_REGISTER.md`, T-001 to T-014 |
| 2 | Name TALVO everywhere people see it | Tested (technical names stay `itap`, see README) |
| 2 | Two workspaces, simple menus | Tested by render tests and opened signed in (Super Administrator) |
| 3 | Skill catalogue for new installations | Tested |
| 3 | One duplicate check on every way a question arrives | Tested; two simultaneous saves on PostgreSQL not tested |
| 4 | Internal examinations: own selection per person, no repeats, one exam per click | Tested |
| 5 | Recruitment: jobs, CSV with reasons per line, exams, pipeline, comparison, notes, export | Tested |
| 5 | Own username and password per candidate, one examination only, replace and revoke | Tested |
| 5 | Sending the e-mails | Not fully tested: a simulated mail server was used. **Blocked** on the live server until SMTP is set up |
| 5 | "Delivered" or "read" status | Not implemented: needs a mail provider that reports back. "Sent" means the mail server accepted it |
| 6 | Admin, recruiter and employee home; weekly and monthly tracking | Tested by unit and API tests; opened signed in with little data |
| 7 | Camera, microphone, fullscreen checks | Not fully tested: devices were simulated. Needs a person with real hardware |
| 7 | Monitoring: export, mail status, retry | Tested |
| 8 | 500 at once | Tested on a laptop: no errors, slower than the target (see Speed). Not tested on the live server |
| 8 | Progress count while publishing | Not implemented (T-008) |
| 8 | WCAG 2.1 AA | Not fully tested: labels and keyboard names are covered by tests; no full audit |
| 8 | Restoring a backup | Not tested. Steps: `BACKUP_AND_RESTORE.md` |
| — | Several separate organisations in one installation | Not implemented (R-011): one installation serves one organisation |

Older open items: D-015, D-049, D-062, D-070, D-079.

## Changes to know about

- **Removed (23 Dec):** the demo-data loader (`seed-demo`, including `--reset-demo`, which removed demo data again) and
  the test reports of early December. Both stay in Git history. The scripts `backend/scripts/qa/setup_*` and
  `run_scheduling_api_tests.py` relied on demo accounts and need people with the same roles before they can run.
- **Database:** migration 0025 updates the name in shipped texts; 0026 adds `candidate_credentials` and
  `idempotency_keys`; 0027 adds three missing indexes. Nothing is removed. Going back below 0026 deletes issued candidate credentials.
- **API, new:** `POST /auth/candidate-login`, `POST /recruitment/applications/{id}/credentials`,
  `GET /recruitment/assessments`, `GET /instances/{id}/export`, `POST /instances/{id}/retry-emails`. Existing
  addresses still work, including candidate links already sent.
- **Behaviour:** new examinations share the question bank between people by default; the strict setting stays
  available. A near-duplicate question is refused on every path unless allowed.
- **Kept as they were:** sign-in lock after 10 attempts, five e-mail retries.
- **Release:** ready for review. Take a database backup before deploying.
