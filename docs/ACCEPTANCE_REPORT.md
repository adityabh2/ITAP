# TALVO: Acceptance Report

## Examination Control Centre, review step, automation (28 Dec 2026)

On the local `main` branch, not on the live server. What was found and changed is in `IMPLEMENTATION_AUDIT.md`.

| What | Result |
|---|---|
| Examination Administrator: all rights over internal examinations, no system settings | Tested. Signed in with that role in the browser |
| Control centre: figures, live progress, decisions, charts | Tested. In the browser with one open examination that nobody was writing; progress while people write is covered by automated tests only |
| Quick Create with review, templates, saving a template | Tested. In the browser a weekly rule was made from the DevOps template; saving a template was not pressed there |
| Automation: preparing, missing questions, no duplicates | Tested. In the browser an examination that lacked 40 questions waited; a second run of the job prepared nothing twice |
| "Try again" for a failed run | Server part covered by automated tests; the button was not pressed in the browser |
| Question review dates | Tested, pressed in the browser |
| AI use and errors | Tested with a stand-in service. In the browser only the empty state was seen. **No real key was used, so it is not known whether the AI works** |
| Pages at 375 px | 36 administrator pages, 5 recruiter, 4 HR and 7 employee addresses: no error text and no sideways scrolling |
| Dark theme | Looked at on the control centre only |
| Migration 0034 on PostgreSQL 17 | Up, down and up again with rows present; every row kept; no difference between tables and models |
| Automated tests | PostgreSQL 869 passed, 5 skipped, those 5 passed separately; SQLite 867 passed, 6 skipped, 1 failed: a test that expected the old permissions. It was corrected and passes; it also passed in the PostgreSQL run. Frontend 315 passed; build, type check and lint clean |

Not tested: real camera and microphone, real e-mail, the real AI service, a screen reader, 1,000 people at once. The thirteen journeys of the
brief are covered by server and screen tests, not by Playwright: it is not part of the project.

**Going live.** Migration 0034 adds one table and one empty column, gives existing Assessment Managers four more permissions and renames three
built-in roles. The pipeline makes no database backup: make one first. **Going back:** deploy commit `05ddb1e` again after
`alembic downgrade 0033`, which removes only the AI call counts and review dates and restores the earlier names and permissions.

## Revoking for several people, Gemini key, campaigns, own questions (25 Dec 2026, evening)

| What | Result |
|---|---|
| Revoke an examination for several employees or candidates at once | Tested. In the browser three employees were revoked; the two who had started could not be ticked. The candidates' revoke was looked at in the browser but not pressed there |
| Enter, replace and remove the Gemini key | Tested with invented keys and a stand-in for Google. A real key was not tried |
| Campaigns: create while creating an examination, reuse, list, archive | Tested, and used in the browser |
| Write questions while creating an examination | Tested. In the browser two questions were written and the examination was published |
| Migration 0033 (new columns that may be empty, one new table) | Applied, undone and applied again on PostgreSQL |
| Automated tests | PostgreSQL 863 passed, 5 skipped, those 5 passed separately; SQLite 862 passed, 6 skipped; frontend 307 passed; build, type check and lint clean |

## Faster loading, simpler adding of candidates (25 Dec 2026, later)

| What | Result |
|---|---|
| Site files are sent compressed | Scripts and styles of the first visit: about 160 KB instead of 540 KB (worked out from the built files). The nginx settings could not be run on the test computer; the image build now checks them and stops if they are wrong |
| Code of the other menu pages is fetched while the browser is idle, or when the pointer reaches the entry | Built; type check and existing tests pass |
| A resume is read right after its upload, not at the worker's next turn | Tested. In the browser four short text resumes showed their match 0.5 to 1.5 seconds after the drop. Six readers at once on PostgreSQL: 40 files, each read once |
| One window to add candidates: drop resumes and see the match, or type details | Tested, and used in the browser in light and dark and at 375 px |
| Colours of dialogs, tiles, job cards and matches | Looked at in the browser on the recruitment pages |
| Automated tests | PostgreSQL 846 passed, 5 skipped, those 5 passed separately; SQLite 845 passed, 6 skipped; frontend 299 passed; build, type check and lint clean |

Not tested: large scanned or many-page PDF files, reading with the real AI service, and the speed of the live site after release.

## Ultimate final product (25 Dec 2026)

The work is on the local `main` branch. It is not on the live server. What was found and changed is in `IMPLEMENTATION_AUDIT.md`.

**Tested** = built, and automated tests or a walk through the browser passed. **Partly tested** = built; the missing check is named.

### 1. Status by section of the brief

| Section | Item | Status |
|---|---|---|
| 2 | Audit | Done |
| 3, 4 | Roles, two workspaces, administrators not examined by default | Tested |
| 5, 6 | Employee enrollment: code, proven e-mail, profile, skills, HR decision | Partly tested: automated from start to first sign-in; in the browser the first page and HR's list were opened |
| 7 to 9 | HR uploads resumes, confirms each name and address, candidates never register | Tested, four invented people confirmed in the browser |
| 10, 11 | Sign-in that works once; the candidate sees only their examination | Tested, one examination taken in the browser from sign-in to reference number |
| 12 | Hired candidate to employee in one controlled step | Partly tested: automated; in the browser the dialog was opened, not sent |
| 13 | Quick Create in three steps | Tested |
| 14 | Weekly, two-week and monthly schedules; six dates, skip, pause, edit, end | Tested; a two-week rule was made and one date skipped in the browser |
| 15 to 17 | AI optional, generated questions reviewed by a person | Existing tests pass; the real AI service was not called |
| 18 | Proctoring | Partly tested: automated only in this release. No real camera or microphone |
| 19 | Dashboards by role with real figures and charts | Tested for administrator, recruiter, employee and proctoring |
| 20 | Animated look with depth, light and dark, phone, reduced motion | Partly tested: 14 administrator pages have no sideways scrolling at 375 px; four dark pages looked at; the reduced-motion rule is loaded but was not switched on in a browser |
| 21 | E-mails | Automated with a stand-in mail server; no real delivery |
| 22, 23 | No double work by background jobs, security | Tested |
| 24 | End-to-end tests | The server flows are covered by automated tests; there is no Playwright run |

### 2. Automated tests

| Check | Result |
|---|---|
| Backend, SQLite | 841 passed, 0 failed, 6 skipped (they need PostgreSQL) |
| Backend, PostgreSQL 17 | 842 passed, 0 failed, 5 skipped; those 5 need an empty database and passed separately |
| Two tests added after those runs began (draft rule, e-mail figures) | their files passed on both databases |
| Frontend | 296 passed, type check 0 errors, production build succeeded. One sentence was added to the examination page afterwards; type check, that area's tests and the build were repeated |
| Backend lint | clean |
| Migration 0032 on PostgreSQL 17 | up, down and up again with rows present: every existing row kept; no difference between tables and models |

### 3. Found by the browser check and fixed

My Home failed to open for employees (new in this work, never live). The candidate's Start button came up to 30 seconds late. A banner figure was cut
off on phones. Two dashboards showed their title twice.

### 4. Not tested

Real camera and microphone, real e-mail delivery, the real AI service, 1,000 people at once, a screen-reader audit, Playwright runs.

### 5. Going live

Migration 0032 adds empty columns and one table and changes no existing record. The pipeline makes no database backup: make one first.
The old registration form is gone; `/enroll` replaces it. New candidate sign-ins work once; tell recruiters.

---

# Earlier: Final product redesign (24 Dec 2026, live)

Status words: **Tested** = built, and automated tests or a walk through the browser passed. **Partly tested** = built; the missing
check is named.

### 1. Status by section of the brief

| Section | Item | Status |
|---|---|---|
| 3, 4 | Internal Employees and Recruitment workspaces, own menus and dashboards, last choice remembered, shared Administration | Tested, also with a recruiter who sees Recruitment only |
| 5, 17 | Dashboards for administrator, recruiter, employee and proctoring, with real figures only. HR uses the administrator's dashboard with its onboarding figures | Tested; the HR view by automated tests only |
| 6 | Examination Creation: internal in 5 steps, recruitment in 7 | Tested, both published in the browser |
| 7 | Sign-in: animated scene, e-mail or username, show password, forgot password, access request, candidate sign-in | Tested. The screenshot named in the brief was not attached, so the layout follows the written description |
| 8 | Access requests reach People & Onboarding and the dashboard; approve, ask, reject | Tested. A code that belongs to somebody else is refused |
| 9 | HR: onboarding, resumes, approvals | Unchanged from the last release apart from access requests |
| 10 | Resume Management and Resume Analysis | Tested with invented text resumes |
| 11 | Recruitment assessment from job and resume skills; publishing locked when approved questions are missing | Tested |
| 12, 13, 14 | Six skill sources kept apart, internal campaigns, scheduling and notices | Existing tests pass. Real e-mail delivery is not tested |
| 15 | Examination page | Tested from start to submission |
| 16 | Proctoring: devices checked before the start; stopped, frozen or muted devices pause the page; silence of 90 seconds goes to review | Partly tested: automated and with a synthetic camera in the browser. No real camera or microphone was used |
| 18, 19 | Look and wording, light and dark, phone and tablet | Partly tested: ten main pages have no sideways scrolling at 375 px; not every page was looked at in dark or tablet size |
| 20, 21 | Background jobs, permissions, audit | Tested |

### 2. Automated tests

| Check | Result |
|---|---|
| Backend, SQLite | full run: 816 passed, 4 failed, 6 skipped. The 4 tests started an examination without a camera check and were corrected; their file and the changed areas then passed. The full run was not repeated |
| Backend, PostgreSQL 17 | full run: 823 passed, 0 failed; the 5 skipped tests need an empty database and passed separately. Access approval was changed while three of the four parts were running, so its tests were run again afterwards |
| Frontend | 282 tests passed, type check 0 errors, production build succeeded |
| Backend lint | clean |
| Migration 0031 on PostgreSQL 17 | up, down to 0030 and up again; no difference between tables and models |

### 3. Found by the browser check and fixed

Approval without a mail server claimed the details were sent (F-002). Start could wait forever for fullscreen (F-003). Both are in
`DEFECT_REGISTER.md`.

### 4. Not tested

Real camera and microphone, real e-mail delivery, the real AI service, 1,000 people at once, a screen-reader audit, Playwright runs.

### 5. Going live

Migration 0031 adds one empty column (`attempts.heartbeat_at`) and changes no existing record. The pipeline makes no database backup:
make one first. Existing examinations keep their mode; only new ones start as proctored.
For candidates, a proctoring violation never submits the test by itself; it is flagged and a person decides.

---

# Earlier: Product automation (24 Dec 2026, live)

Status words: **Tested** = built, and automated tests or a walk through the browser passed. **Partly tested** = built; the missing
check is named. **Not built** = not there.

### 1. Status by section of the brief

| Section | Item | Status |
|---|---|---|
| 2 | Resume, extraction, review, approval, account, invitation, sign-in, examination, result | Tested: automated, and once from start to finish in the browser |
| 3 | People & Onboarding: upload many, import a list, add one, review, bulk correct, submit and approve, failed and completed lists | Tested. Bulk correction and list import by automated tests only |
| 4 | Resume reading with evidence and certainty, encrypted storage, manual entry, retry | Tested with PDF, DOCX and TXT made for the tests. Not measured on a large set of real resumes. Scanned pictures cannot be read; they go to manual entry |
| 5 | One account per person, temporary password, resend, optional second approver | Tested |
| 6 | My Home and My Skills, with resume skills marked as checked by HR or not | Tested |
| 7 | One catalogue, five separate sources, unmatched skills decided by a person | Tested |
| 8, 10 | Weekly, monthly and joining rules; approval before publishing; shortage per skill | Tested |
| 9 | Draft questions for a shortage, always reviewed | Tested with a simulated AI service; works without a key |
| 11 | Portal and e-mail notices, sent once; failures listed with retry | Tested with a local mail receiver. Real delivery is not tested |
| 12 | Candidate resumes per job, match with its calculation, no automatic decision | Tested |
| 13, 14, 15 | Dashboards: onboarding steps, figures that open their lists, employee home | Tested |
| 16 | Sign-in with e-mail or employee code, show password, request access, candidate sign-in | Tested. The screenshot named in the brief was not attached, so the layout follows the written description |
| 17, 18 | Automation Control Centre: switches, last run, failures, retry, history; background tasks that never run twice | Tested |
| 19 | One look, light and dark, phone width | Partly tested: see 3 |
| 20 | Permissions, private resumes, audit, AI off unless switched on | Tested |
| 21 | Examination rules | Unchanged; the existing tests pass |

### 2. Automated tests

| Check | Result |
|---|---|
| Backend, SQLite, final code | 803 passed, 0 failed, 6 skipped because they need PostgreSQL (798 in one full run; 5 written afterwards) |
| Backend, PostgreSQL 17 | full run: 793 passed, 4 failed. After the fixes those 4 and the changed areas (100 tests) passed; the full run was not repeated. The tests that need PostgreSQL passed too |
| Frontend | 273 tests passed, type check 0 errors, production build succeeded |
| Backend lint | clean |
| Migration 0030 on PostgreSQL 17 | up, down to 0029 and up again; no difference between tables and models |

This was the first time the whole suite ran on PostgreSQL, the database of the live server. It found two faults that SQLite hides
(P-010 and P-011 in `DEFECT_REGISTER.md`). Both are fixed.

### 3. Checked by hand in a browser (separate test database, invented people)

- Seven resumes were uploaded and read. Four people were approved. The accounts were created and the messages reached a local mail receiver.
  Two people signed in with the password from their message and chose their own (through the API, not by typing in the form).
- One more person was selected and approved on the screen: nine seconds later the invitation had been sent.
- A good file, the same file under another name, a broken PDF and an EXE were uploaded together. Each got the right answer, and the
  broken PDF was offered for manual entry.
- A monthly rule prepared an examination for four people from their own skills. After approval an employee opened it, answered eight
  questions, submitted, and saw 6 of 8 (75%) on My Home. It did not ask for a camera or microphone. Its opening time was moved forward in
  the test database.
- Four resumes for a job were listed by match, with the calculation and the sentences behind it.
- Five new or changed pages at 375 px: none is wider than the screen. Three pages in the dark theme. Tablet width was not checked.

Sessions were opened by a local helper, so the sign-in form itself was only covered by automated tests.

### 4. Not tested

- Real e-mail delivery, the real AI service, and a real camera and microphone.
- How accurately real resumes are read. Every skill is shown with its sentence so that a person can check it.
- Hundreds of resumes at once, and 1,000 people in an examination at once.
- A screen-reader audit, and repeatable browser tests (Playwright needs a download, so it waits for the owner's decision).

### 5. Needed from outside

A mail server for invitations. Without one the account is created and the record says that the message could not be sent. An AI key only
if AI drafts are wanted.

### 6. Known limits

- Resumes are read by rules, not by understanding. Unusual layouts need more correction by hand.
- Before this change: one organisation per installation (R-011), D-015, D-062, D-079, T-009, T-014.

### 7. Database and going live

Migration **0030** only adds tables; no existing row changes. Going back to 0029 deletes the onboarding records, resumes, their skills
and the assessment rules. No new package is needed. All rules start switched off because none exist until somebody makes one.
"Add new employees to open examinations" keeps its present behaviour (on) and can be switched off.

Take a database backup first: the deployment itself does not make one.

---

# Earlier: Product restructuring

This work was merged in pull request #3 and is on the live server.

### 1. What changed

| Area | Change |
|---|---|
| Navigation | Eight administrator sections, six employee pages, five recruiter pages. Candidates keep their own restricted page. Old addresses still work. |
| Dashboard | Six figures, charts that do not repeat them, one to-do list and an employee table. Employees only; every filter reaches every figure. |
| Employee home | What to do now, examinations, released results, score by month, skills, notifications, activity. |
| First sign-in | Password, then the skills a role needs come first in one short page, with a level for each skill. |
| Employees | Active, Pending activation and Inactive with counts from the server. |
| Skills | Skill Catalogue, Department Skills and Designation Skills are separate pages over the existing tables. |
| Question Bank | Module and usage columns, sorting, exact bulk selection, module pools refilled after bulk actions. |
| Internal campaigns | Opens on the campaign list. Five steps; scoring, behaviour and security are "More Options" on step 3. |
| Recruitment | Shorter dashboard, job page, candidate list and pipeline. Candidate actions are in the candidate's own window. |
| Wording and look | Simple business terms, one page header, fewer cards, no decorative gradients in the working pages. |

Defects fixed: `DEFECT_REGISTER.md`, N-001 to N-012.

### 2. Checked by automated tests

| Check | Result |
|---|---|
| Backend suite (SQLite) | 752 passed, 0 failed, 6 skipped because they need PostgreSQL |
| PostgreSQL 17 | those 6 passed; 45 more tests on the changed areas (question bank, integrity, activity, dashboard, employee lists) passed there too |
| Frontend | 263 tests passed, type check 0 errors, production build succeeded |
| Backend lint | clean |
| Migration 0029 on PostgreSQL 17 | up, down to 0028 and up again; no difference between tables and models |

These cover, among others: papers without a shared question, concurrent allocation, late answers refused, submitting twice, access by
role, candidate isolation, credentials replaced, imports checked before saving, and bulk actions on the question bank.

### 3. Checked by hand in a browser (test database, invented people)

- **Campaign for two departments:** DevOps and Networking chosen together, 16 people counted once. With too few questions the page
  named the missing number for each skill and did not offer a silent repeat. After questions were added it was published:
  16 papers, 32 questions, 32 different ones.
- **Employee:** opened that examination, answered, submitted, saw the result, and it appeared on My Home with a notification.
- **First sign-in:** the skills page offered the role's skills first, saved, and led to My Home.
- **Candidate:** saw only their own assessment; administrator pages and six administrator and employee addresses refused them. Answered
  three questions, left the page, came back to the same three answers with the clock still running, and submitted. The recruiter's
  dashboard counted the result.
- **Page widths:** 51 administrator pages at 375, 768, 1024, 1440 and 1920 px (255 views). No page is wider than the screen, every field
  and button has a name, and each page has one main heading. One page (an employee's record at 1024 px) was 5 px too wide; it was
  corrected and measured again. 13 employee pages were checked at 375 px.

The person's session was opened by a local test helper. The sign-in forms were not typed into; automated tests cover them.

### 4. Not tested

- Camera, microphone, screen sharing and recording with real hardware. Automated tests simulate them.
- Real e-mail delivery: no mail server is set up here.
- AI question generation against the real service.
- 1,000 people taking an examination at once. The last load test (PR #2) had 500 people, 100 at a time: all finished, but saving an
  answer took a median of 1.0 s against a target of 0.5 s.
- A full accessibility audit with a screen reader. Labels, headings and page width were checked by script only.
- Repeatable browser tests kept in the project (Playwright): they need a new package, so they wait for the owner's decision.

### 5. Needs something from outside

A mail server, an AI key if AI drafts are wanted, and one person with a real camera and microphone.

### 6. Known limits

- One organisation for each installation (R-011).
- The Performance Centre adds up in the application; not measured with tens of thousands of assignments (D-079).
- `npm audit` reports faults in react-router 6 and zod 3. The fixes are major upgrades and should be a separate change (T-014).
- Several people behind one internet address can lock each other out of sign-in for a while (D-015, kept on purpose).

### 7. Database and API

Migration **0029** adds `user_topics.level` (empty for everyone; no row is changed). Going back to 0028 removes only that column.

| Address | Change |
|---|---|
| `GET /employees` | new filter `account=active, pending or inactive`; the answer includes `counts` |
| `GET /departments/{id}/skills`, `GET /designations/{id}/skills` | new: the skills each requires |
| `GET /dashboard/home` | new: `sections`, `designation_id`, `skill_id`, and a `summary` part |
| `GET /questions` | sorts by `module`, `skill`, `status`, `difficulty`; rows include `module_name` |
| bulk question actions | `exclude_ids` with "all matching" |
| `PUT /me/expertise`, onboarding | optional `levels` |
| `GET /security/overview` | the attempt figures follow `assessment_id` and `user_id`; dates are days in the organisation's time zone |

### 8. Before going live

Take a database backup, run the migration, and try one Proctored examination with a real camera.

---

# Earlier: Final Master Brief (23 Dec 2026)

Status words: **Tested** = built, and an automated test, a measurement or a walk through the browser passed.
**Partly tested** = built; the missing check is named. **Blocked** = needs something only the owner can supply.
**Not implemented** = not built.

This work was merged in pull request #2 and is on the live server.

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
