# TALVO — Human Testing Guide

A step-by-step script for a tester who does not write code. Work through it over five "days" (each day is one role's
point of view; you can do several days in one sitting). For every test, fill in **Actual result**, **Pass/Fail** and
**Evidence** (screenshot file name, exported file name, or a short note). Copy this file (or print it) and write in
the copy.

- Pass = what you saw matches **Expected result** exactly.
- Fail = anything different, an error message you did not expect, a blank page, or a spinner that never stops. Write
  down what you clicked, what you saw, and the time.
- Never paste real passwords into this document or into screenshots.

---

## 0. Before you start

### 0.1 Start the application

Ask the developer which way the app is run for you. The full command list is in `docs/RUNNING_AND_TESTING.md`.

**Option A — Docker (recommended).** In PowerShell, in the TALVO folder:

```powershell
docker compose --profile bundled-db --profile mail up -d --build
docker compose ps
```

Wait until `backend`, `worker` and `frontend` show **healthy**. Then open:

| What | Address |
|---|---|
| TALVO | http://localhost:8080 |
| Mailpit (every e-mail the app sends) | http://localhost:8025 |
| API documentation (for the developer) | http://localhost:8000/api/docs — **only if `ENABLE_API_DOCS=true`** in `.env`; otherwise 404 (default, S-013). The API port is bound to `127.0.0.1` only |

For e-mail to arrive in Mailpit, `.env` must contain `SMTP_HOST=mailpit`, `SMTP_PORT=1025`, `SMTP_ENCRYPTION=none`,
`SMTP_SENDER_EMAIL=noreply@itap.local` before the first start (or the same values entered under
*Settings → E-mail & notifications*, see test D1-12).

**Option B — local development.** The developer starts the API (`uvicorn`), the **worker** (`python -m app.worker`)
and the web app (`npm run dev`); the web address is then http://localhost:5173 (or the port they tell you). Without
the worker, timers still end exams when you are on the page, but e-mails, reminders, scheduled sessions and
auto-submission of abandoned exams do not happen.

### 0.2 Prepare the test organisation

TALVO no longer ships demo data. Use an installation made for testing, never the live one, and create the records
yourself as the Super Administrator (`SEED_ADMIN_EMAIL`, password from `SEED_ADMIN_PASSWORD` in `.env`):

1. The departments in 0.4, then a few people per department with the roles in 0.3. *People → Employees → Import* takes
   them from a CSV or Excel file.
2. Skills, approved questions and assessments, in the numbers of 0.4.

**Where a test says "demo", it means the records you made here.** Exact counts and history in the tests (for example
"23 demo skills" or three months of results) came from the old demo data: compare with what you created, and record
tests that need months of history as NOT RUN.

### 0.3 Test people

The names are examples; the tests below refer to them. Use your own test mailbox addresses in place of
these names, and the password each person chose when activating the account.

| Person | Name used in the tests | Department | Roles | Use for |
|---|---|---|---|---|
| Vikram Malhotra | `vikram.malhotra` | — (Director of Engineering) | Administrator, Examination Administrator, Reviewer / Proctor, Department Head (+ Employee) | Administrator, assessment manager, reviewer days |
| Ananya Iyer | `ananya.iyer` | DevOps (head) | Department Head | Department manager (DevOps) |
| Rahul Verma | `rahul.verma` | DevOps (lead) | Manager (team lead) | Line manager |
| Priya Nair, Arjun Menon, Sneha Kulkarni, Karan Mehta, Divya Pillai, Aditya Joshi, Neha Gupta, Siddharth Rao | `priya.nair` … | DevOps | Employee | Employees |
| Pooja Desai | `pooja.desai` | Support (head) | Department Head | Department manager (Support) — isolation tests |
| Manish Agarwal | `manish.agarwal` | Support (lead) | Manager | |
| Kavya Krishnan, Nikhil Bansal, Ritu Saxena, Amit Chauhan, Shreya Banerjee, Varun Kapoor, Meera Subramanian | | Support | Employee | |
| Harsh Singh | `harsh.singh` | Support | Employee — **deactivated (leaver)** | Sign-in must fail |
| Ishita Chatterjee / Gaurav Patil | | QA head / lead | Department Head / Manager | |
| Lakshmi Venkatesh, Sandeep Yadav, Tanvi Shah, Abhishek Mishra, Nandini Hegde, Rajat Arora | | QA | Employee | |
| Swati Deshpande / Kunal Bhatt | | Platform head / lead | Department Head / Manager | |
| Aishwarya Ramesh, Deepak Thakur, Pallavi Jain, Yash Trivedi, Bhavna Choudhary, Mohit Sethi | | Platform | Employee (unique-paper weekly exam) | |
| Anjali Mukherjee / Rakesh Pandey | | Security head / lead | Department Head / Manager | |
| Sonal Kothari, Vivek Goyal, Shruti Naidu, Prakash Shetty, Ankita Srivastava | | Security | Employee (monthly **proctored** exam) | |
| Tarun Kohli (Support), Rashmi Gowda (QA) | | | **Invited, not activated** (no password) | Invitation tests |
| System Administrator | `SEED_ADMIN_EMAIL` | — | **Super Administrator** | Roles, settings |

**Assessment Reviewer is assignment-scoped** (since migration 0009): the role has exactly `assessments.results`,
`exams.review` and `evidence.view`, sees **only the review cases assigned to it**, and has no employee directory,
skills matrix or organisation dashboard. Before any reviewer test, sign in as the Super Administrator and assign the
case(s) to the reviewer (Review desk / Evaluation → Assign). An unassigned reviewer sees an empty queue — that is
correct, not a defect. People holding Assessment Manager (answer keys) are never assigned exams themselves (S-012).
The ten accounts used for the 3 Dec 2026 acceptance run are recorded in `docs/ROLE_PERMISSION_MATRIX.md` § 5.

### 0.4 What to create

| Record | At least |
|---|---|
| Departments | 3 (the tests name DevOps, Support, QA, Platform and Security) |
| Designations | 3 |
| Employees | 10, two of them invited but not activated and one deactivated |
| Skills | 10, with a required level per department |
| Learning modules | 3, approved |
| Approved questions | 50, of every type: single, multiple, true/false, scenario, situation |
| Assessments | 2: one normal and one proctored |
| Roles | every role in 0.3, plus Performance Reviewer (D1-03) |

### 0.5 Main pages (addresses)

Administration (left menu "Manage"): Dashboard `/admin` · Review desk `/admin/reviewer` · Automation Center
`/admin/automation` · People `/admin/people/employees`, `/departments`, `/designations`, `/organization`,
`/department-intelligence` · Skills & learning `/admin/growth/skills`, `/admin/growth/modules` · Assessments
`/admin/assess/assessments`, `/questions`, `/generator` (AI generator), `/allocation`, `/calendar`, `/proctoring`
(Examination monitoring), `/review` (Evaluation) · **New assessment (Assessment Studio, 9-step wizard)
`/admin/assess/new`** (a saved draft reopens with `/admin/assess/new?id=<assessment id>`) · Performance
`/admin/performance/monthly`, `/development`, `/goals`, `/work` · Reports `/admin/insights/reports`,
`/admin/insights/audit` · Settings `/admin/system/settings`, `/admin/system/email`.

Employee ("My" menu): `/my` · `/my/skills` · `/my/learning` · `/my/exams` (My assessments) · `/my/results` ·
`/my/progress/performance` · `/my/progress/goals` · `/my/progress/work` · `/my/development` · `/my/profile` ·
`/notifications`. Exam screen: `/exam/<session id>`. (Old addresses `/my/exams/upcoming` and `/my/exams/results`
redirect to `/my/exams` and `/my/results`.) Reviewers land on the Review desk `/admin/reviewer`.

You only see menu items your role allows. A page you are not allowed to open shows a permission message or sends you
back to your home page — that is expected and is itself tested on Day 4.

### 0.6 Test record format

Each test lists: **ID · Role · Start page · Login · Data needed · Steps · Expected result**, followed by blanks for
**Actual result · Pass/Fail · Evidence · Notes**.

---

## Day 1 — Administrator: organisation, people, skills, learning, settings

Login for Day 1 unless stated: **Vikram Malhotra** (Administrator) or the **Super Administrator** where noted.

### D1-01 Sign in and sign out
| | |
|---|---|
| Role | Administrator |
| Start page | http://localhost:8080/login |
| Login | Vikram Malhotra / own password |
| Data needed | Demo data loaded |
| Steps | 1. Enter e-mail and a **wrong** password, click Sign in. 2. Enter the correct password, sign in. 3. Note the landing page. 4. Sign out from the user menu. 5. Press the browser Back button. |
| Expected result | 1. "Incorrect e-mail or password", no hint whether the e-mail exists. 2–3. Admin dashboard `/admin` with figures. 4–5. Back to login; Back does not show admin data. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-02 Deactivated and invited accounts cannot sign in
| | |
|---|---|
| Role | — |
| Start page | `/login` |
| Login | Harsh Singh (leaver), then Tarun Kohli (invited) |
| Data needed | Demo data |
| Steps | Try each sign-in. |
| Expected result | Both refused (leaver: account not active; invited: incorrect e-mail or password / not activated). No dashboard opens. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-03 Assign the Performance Reviewer role (fills a demo gap)
| | |
|---|---|
| Role | Super Administrator (or Administrator with roles permission) |
| Start page | `/admin/people/employees` |
| Login | `SEED_ADMIN_EMAIL` |
| Data needed | — |
| Steps | 1. Search "Meera". 2. Open Meera Subramanian. 3. Edit roles, add **Performance Reviewer**, save. 4. Open *Reports → Audit logs* `/admin/insights/audit`, filter by the action `employee.roles`. |
| Expected result | Role saved and visible on the employee. Audit entry shows who changed it, old and new roles, and the time. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-04 Organisation profile and time zone
| | |
|---|---|
| Role | Administrator |
| Start page | `/admin/people/organization` |
| Login | Vikram |
| Data needed | — |
| Steps | 1. Note the current name and time zone. 2. Change the organisation name (e.g. add " Test"), save. 3. Reload the page. 4. Change it back. |
| Expected result | Changes persist after reload; an `organization.update` row appears in the audit log. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-05 Departments and designations
| | |
|---|---|
| Role | Administrator |
| Start page | `/admin/people/departments`, then `/admin/people/designations` |
| Login | Vikram |
| Data needed | — |
| Steps | 1. Confirm the 5 demo departments are listed. 2. Create department **"Test Dept"** with a head (e.g. Rahul Verma). 3. Try to create another department called "Test Dept". 4. Create designation **"Test Analyst"** linked to Test Dept with 2 required skills (e.g. Linux level 3, Networking level 2). 5. Open DevOps department detail. |
| Expected result | 1. 5 departments. 2. Created. 3. Refused as a duplicate (clear message, no crash). 4. Designation saved with its skill requirements. 5. Detail shows head, members, required skills. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-06 Create and invite an employee (e-mail via Mailpit)
| | |
|---|---|
| Role | Administrator |
| Start page | `/admin/people/employees` |
| Login | Vikram |
| Data needed | Mailpit running and SMTP configured (D1-12) — for example `tester1@example.test` |
| Steps | 1. Add employee "Test One", `tester1@example.test`, department Test Dept, designation Test Analyst, manager Rahul Verma. 2. Save. 3. Within a minute open Mailpit http://localhost:8025. 4. Open the invitation, click the activation link, set a password (10+ chars, an uppercase letter and a digit). 5. Try a weak password first (e.g. `password`). 6. Sign in as tester1. |
| Expected result | Employee created with status "invited". Invitation e-mail arrives in Mailpit with a working link. Weak password rejected with the rule shown. Strong password accepted; tester1 lands on `/my`. Using the same link again fails. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | Keep tester1 — used on Day 3. |

### D1-07 Skills library and proficiency levels
| | |
|---|---|
| Role | Administrator |
| Start page | `/admin/growth/skills` |
| Login | Vikram |
| Data needed | — |
| Steps | 1. Count skills (expect 23 demo skills). 2. Create skill "Test Skill" in category Technical, default required level 3. 3. Try to create "test skill" (different case). 4. Open the skill matrix / employee skill view and pick Priya Nair. |
| Expected result | 2. Created. 3. Refused as duplicate. 4. Priya's required vs current levels show, with gaps highlighted. Levels use the five-level framework. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-08 Learning module: create, approve, map to skill
| | |
|---|---|
| Role | Administrator (has Assessment Manager rights) |
| Start page | `/admin/growth/modules` |
| Login | Vikram |
| Data needed | — |
| Steps | 1. Confirm demo modules are listed with status "active" and question counts. 2. Create module "Linux Basics for Test" for Test One, skill Linux, topics "Users and groups", "File permissions", "Processes". 3. Save. |
| Expected result | Module created and active immediately (created by a manager). Skill mapping shown. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-09 Learning materials: upload rules
| | |
|---|---|
| Role | Administrator |
| Start page | The module from D1-08 |
| Login | Vikram |
| Data needed | Files: a small PDF, a `.txt`, a `.docx`, a `.png` image renamed to `fake.pdf`, an `.exe` or `.zip`, a file larger than 20 MB |
| Steps | 1. Upload the PDF, the TXT and the DOCX. 2. Upload `fake.pdf`. 3. Upload the `.exe`/`.zip`. 4. Upload the >20 MB file. 5. Add a URL material `https://example.com/linux`. 6. Try a URL `javascript:alert(1)` or `ftp://x`. 7. Download the PDF. |
| Expected result | 1. Accepted; each shows size and whether text was extracted. 2. "This file is not a valid PDF". 3. "Only PDF, TXT, MD and DOCX files can be uploaded". 4. Refused as too large (20 MB limit). 5. Accepted. 6. "Enter a full http(s) URL". 7. Downloads with the original name. Audit log shows `module.material_upload` / `module.material_download`. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-10 Assign a module to a department and see it as an employee
| | |
|---|---|
| Role | Administrator, then Employee |
| Start page | Module detail → assignments |
| Login | Vikram, then tester1 |
| Data needed | D1-08, D1-09 |
| Steps | 1. Assign "Linux Basics for Test" to department Test Dept. 2. Sign in as tester1, open `/my/learning`. 3. Open the module, view materials, mark progress. |
| Expected result | Module appears in tester1's learning with materials (download works) and **no questions or answers**. Progress is saved. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-11 Employees cannot create modules (administrator-only)
| | |
|---|---|
| Role | Employee, then Department Head |
| Start page | `/my/learning` |
| Login | `priya.nair`, then `ananya.iyer` |
| Data needed | — |
| Steps | 1. As Priya, open `/my/learning`: there is no "Add module" button and no edit button on any module. 2. As Ananya (DevOps head), open Modules, create "Priya test module" with 2 topics for Priya. 3. As Priya, reload `/my/learning`. |
| Expected result | Priya cannot create or edit modules anywhere. The module Ananya created is active at once and appears for Priya under "Modules you are examined on", read-only. Priya can never see its questions or answers. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-12 E-mail settings and test e-mail
| | |
|---|---|
| Role | Administrator |
| Start page | `/admin/system/email` |
| Login | Vikram |
| Data needed | Mailpit running |
| Steps | 1. Set host `mailpit`, port `1025`, encryption none, sender `noreply@itap.local` (Docker); save. 2. Send a test e-mail to `tester-admin@example.test`. 3. Open Mailpit. 4. Look at the e-mail queue on the same page. |
| Expected result | Settings saved (any password field is never shown back in clear text). Test e-mail visible in Mailpit. Queue shows sent/failed/cancelled jobs; demo addresses show "cancelled". |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D1-13 Roles and permissions
| | |
|---|---|
| Role | Super Administrator |
| Start page | `/admin/system/settings` (Roles) |
| Login | `SEED_ADMIN_EMAIL` |
| Data needed | — |
| Steps | 1. Open the role list. 2. Open "Manager" and view its permissions. 3. Sign in as Vikram (Administrator) and try to grant the Super Administrator role to someone. |
| Expected result | Role names: Super Administrator, Administrator, Department Head, Manager, Assessment Reviewer, Employee, Assessment Manager, Performance Reviewer. Step 3 refused ("Only a Super Admin can grant Super Admin"). |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

---

## Day 2 — Assessment manager: question bank, generation, assessments, allocation, scheduling

Login: **Vikram Malhotra** (Assessment Manager) unless stated.

### D2-01 Question bank browse and pagination
| | |
|---|---|
| Role | Examination Administrator |
| Start page | `/admin/assess/questions` |
| Login | Vikram |
| Data needed | Demo data (358+ questions) |
| Steps | 1. Note the range text at the bottom (e.g. "Showing 1–25 of N records"). 2. Next page, Last page, First page. 3. Change Rows to 100. 4. Filter by skill "Linux"; check the page resets to 1. 5. Copy the address bar, open it in a new tab. |
| Expected result | Range text correct on each page; First/Previous disabled on page 1, Next/Last disabled on the last page. Changing rows or filters returns to page 1. The copied address shows the same filtered page (state is in the URL). |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-02 Create one question of every objective type
| | |
|---|---|
| Role | Examination Administrator |
| Start page | `/admin/assess/questions` → New question |
| Login | Vikram |
| Data needed | — |
| Steps | Create, all with skill "Test Skill": 1. **Single choice** (4 options, 1 correct). 2. **Multiple choice** (4 options, 2 correct). 3. **True/False**. 4. **Scenario** (scenario text + question, 1 correct). 5. **Situation** (situation text + question). Then try invalid ones: 6. single choice with 2 correct options; 7. multiple choice with no correct option; 8. true/false with 3 options. |
| Expected result | 1–5 saved and listed with the right type labels. 6–8 rejected with a clear validation message. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-03 Duplicate and reordered-option detection
| | |
|---|---|
| Role | Examination Administrator |
| Start page | New question |
| Login | Vikram |
| Data needed | D2-02 question 1 |
| Steps | 1. Create a question with exactly the same text and options as D2-02 #1. 2. Same text, same options **in a different order**. 3. Same text with different capitalisation/extra spaces. 4. Open the duplicates / quality view of the bank. |
| Expected result | 1–3 each refused: "Duplicate of active question #…" (option order, case and spacing do not matter). Unless "allow duplicate" is ticked deliberately. 4. Lists exact/near duplicates from the bank. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-04 Question import (CSV/XLSX)
| | |
|---|---|
| Role | Examination Administrator |
| Start page | Question bank → Import |
| Login | Vikram |
| Data needed | Download the template from the import dialog; add 3 valid rows and 1 row with no correct answer |
| Steps | Import the file. |
| Expected result | 3 imported, the bad row reported with its row number and reason; audit `question.import`. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-05 Question generation — no AI key (fallback)
| | |
|---|---|
| Role | Examination Administrator |
| Start page | `/admin/growth/modules` → "Linux Basics for Test" → Generate questions |
| Login | Vikram |
| Data needed | `ANTHROPIC_API_KEY` **empty** in `.env` (ask the developer) |
| Steps | 1. Open the generator; read the status line. 2. Generate 6 questions. 3. Review the drafts: approve 4, reject/leave 2. |
| Expected result | Status says AI is not available / template generator in use — no error. 6 draft questions created from the module topics, with answer keys visible to you. Approved ones become active; drafts stay out of assessments. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-06 Question generation — with AI key (optional)
| | |
|---|---|
| Role | Examination Administrator |
| Start page | As D2-05 |
| Login | Vikram |
| Data needed | A valid `ANTHROPIC_API_KEY` configured by the developer; module with an uploaded PDF/TXT (D1-09) |
| Steps | Generate 5 questions from the module (source material). |
| Expected result | Status shows the AI model. Drafts are based on the material; all start as drafts; none appear to employees until approved. If the AI call fails, the app falls back to templates and says so. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | Skip if no key; write "Not tested". |

### D2-07 Hybrid assessment (bank + inline + generated)
| | |
|---|---|
| Role | Examination Administrator |
| Start page | `/admin/assess/assessments` → **New assessment** (opens the Assessment Studio `/admin/assess/new`; questions are chosen at step 4). The Hybrid builder tab is on the assessment's detail page `/admin/assessments/<id>` |
| Login | Vikram |
| Data needed | D2-02, D2-05 |
| Steps | 1. Create "Hybrid Test", normal mode, duration 10 min, pass 50%. 2. In the **Hybrid builder** tab add 3 bank questions, write 1 question inline, add 2 approved generated questions. 3. Save and publish. |
| Expected result | The paper lists 6 questions with their origin (bank / inline / generated). Unapproved drafts cannot be added. Publishing locks the paper (editing creates a new version). |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-08 Zero-overlap (unique paper) allocation
| | |
|---|---|
| Role | Examination Administrator |
| Start page | `/admin/assess/allocation` |
| Login | Vikram |
| Data needed | Demo "Platform Weekly Unique Paper" |
| Steps | 1. Select the Platform weekly assessment's next session. 2. Read the capacity figures (people × questions vs pool). 3. Open an allocated session's report. |
| Expected result | Each person has a different paper; the report confirms **no question appears in two papers** of the session. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-09 Allocation with an insufficient pool
| | |
|---|---|
| Role | Examination Administrator |
| Start page | New assessment |
| Login | Vikram |
| Data needed | Skill "Test Skill" has only ~5–10 questions |
| Steps | 1. Create a unique-paper assessment: blueprint 5 questions of "Test Skill", target department DevOps (10 people). 2. Check capacity; try to schedule/allocate. |
| Expected result | Capacity warning before scheduling (needs 50, has ~10); allocation refused or reported as a shortage with a clear message; managers notified (`allocation.shortage` in audit). No partial overlapping papers are issued. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-10 Publication time vs opening time
| | |
|---|---|
| Role | Assessment Manager → Employee |
| Start page | Assessment "Hybrid Test" → Schedule |
| Login | Vikram, then tester1 |
| Data needed | D2-07 |
| Steps | 1. Schedule once: **publish at** now + 5 min, **opens at** now + 10 min, window 60 min, target Test Dept. 2. Try publish-at later than opens-at. 3. As tester1 check `/my/exams` immediately, after 5 min, after 10 min. (The Studio's step 8 enforces the same rule: "Publication must be on or before the opening time".) |
| Expected result | 2. Refused (publish must be at or before opening). 3. Before publish: not listed. After publish: listed but **Start disabled** with the opening time. After opening: Start enabled. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-11 Invitation and reminder e-mails
| | |
|---|---|
| Role | Examination Administrator |
| Start page | Mailpit |
| Login | — |
| Data needed | D2-10 with tester1 (real address), worker running |
| Steps | Watch Mailpit around publish time and before opening. |
| Expected result | tester1 receives the assessment notice (and reminders per the assessment's reminder settings). No e-mail goes to demo addresses. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-12 Assessment calendar
| | |
|---|---|
| Role | Examination Administrator |
| Start page | `/admin/assess/calendar` |
| Login | Vikram |
| Data needed | Demo schedules |
| Steps | Browse this month and next; open a session; reschedule one future session by 1 hour. |
| Expected result | Weekly/monthly demo sessions shown in Asia/Kolkata time; reschedule saved and audited (`instance.reschedule`). |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

---

### D2-13 Examination Control Centre
| | |
|---|---|
| Role | Examination Administrator |
| Start page | `/admin` |
| Data needed | One examination open now, one for tomorrow |
| Steps | Sign in with only this role. Compare the figures with *Examination Campaigns*. Start the open examination as an employee in another browser and wait 20 seconds. Open *People*, then go back. |
| Expected result | The employee appears as writing without a reload. An alert links to the live monitor. The menu shows no *My Skills* or *My Examinations* unless this person takes part in examinations, and no system settings. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-14 Quick Create with the review step
| | |
|---|---|
| Role | Examination Administrator |
| Start page | `/admin/exams/create` |
| Data needed | A department with people and enough approved questions |
| Steps | Choose a template, then audience, skills and *One time*. On *Review*, press *Change* beside *When*, pick another date and go back. Save as a template, then publish. |
| Expected result | The review shows the right people, questions, proctoring and date. Nothing is sent before *Publish*. The new template can be chosen next time and holds no people or dates. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-15 A repeating test that lacks questions
| | |
|---|---|
| Role | Examination Administrator |
| Start page | `/admin/assess/quick?often=weekly` |
| Data needed | A skill with too few approved questions |
| Steps | Start a weekly automation for tomorrow and wait for the worker. Open *Automation*, *Prepared for you*. Add the missing questions and check again. |
| Expected result | It says how many questions are missing and nobody is invited. After the questions are added it can be approved. Only one examination exists for each date, also after the worker is restarted. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-16 Question review dates and AI use
| | |
|---|---|
| Role | Examination Administrator |
| Start page | `/admin/bank/questions` |
| Data needed | An approved question; a Gemini key for the last part |
| Steps | Open *History*, press *Mark as reviewed*. As System Owner open *AI Settings*, draft a question, and look at *Use and errors* after a minute. |
| Expected result | The question shows today's review date. The request appears with its time; with a wrong key it is counted as failed with a reason. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-17 Close, archive and delete a job
| | |
|---|---|
| Role | Recruiter, then Super Administrator |
| Steps | 1. Recruitment > Jobs: press **Close job**, then **Archive**. 2. Set the status filter to **Archived** and press **Restore**. 3. As Super Administrator press **Delete** on a closed job and type its title. |
| Expected result | An archived job leaves the list and the job choices, and keeps its candidates and results. A job with candidates shows **Delete** only to a Super Administrator. A job with an examination or a hire is refused, with the advice to archive it. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-18 Remarks after the exam and the interview
| | |
|---|---|
| Role | Recruiter or Hiring Manager |
| Steps | 1. Open a candidate who handed in the exam and press **Add a remark** under the result. 2. Mark an interview as Completed and add a remark under it. 3. Open Candidate Evaluation. |
| Expected result | Each remark shows the writer, the time and the recommendation. **Remark missing** disappears once one is written. Nobody is moved in the pipeline. No remark can be added before the exam is handed in or the interview is completed. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D2-19 The Candidates page: steps, cards and list
| | |
|---|---|
| Role | Recruiter |
| Steps | 1. Open Candidates and press one of the blocks, then press it again. 2. Press **Move** on a card, choose a step. 3. Press **Move** on another card and then **Back**. 4. Switch to **List** and reload the page. |
| Expected result | The height of a block follows the number of people at that step. Pressing it shows only those people; pressing it again shows everyone. The card turns over, offers only allowed steps, turns back after the move, and the blocks change. **Back** moves nobody. The list view is remembered. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

---

## Day 3 — Employees: taking exams

### D3-01 Employee home and visibility
| | |
|---|---|
| Role | Employee |
| Start page | `/my` |
| Login | `priya.nair` |
| Data needed | Demo |
| Steps | Visit Overview, My skills, My learning, My assessments, My results, Monthly performance, Goals, Work, Development plan, Profile, Notifications. |
| Expected result | Each page loads with Priya's own data only. No "Manage" menu. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D3-02 Timer and auto-submit (3-minute exam)
| | |
|---|---|
| Role | Assessment Manager → Employee |
| Start page | Vikram: new assessment (`/admin/assess/new`); tester1: `/my/exams` |
| Login | Vikram, then tester1 |
| Data needed | — |
| Steps | 1. As Vikram create "Three Minute Test": normal mode, **duration 3 minutes**, 5 bank questions, result immediate; schedule once opening now, window 30 min, target tester1 (or Test Dept). 2. As tester1 start it at a noted time. 3. Answer 2 questions, wait for "Saved". 4. Refresh the page once (timer must continue, not restart). 5. Do nothing until the timer reaches 0. |
| Expected result | Countdown starts at 3:00 and continues after refresh. At 0:00 the exam closes by itself, status "time expired", answers saved before the deadline are scored, the result shows (2 answered, 3 unanswered). Submitted time = start + exactly 3 minutes. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D3-03 Auto-submit when the browser is closed
| | |
|---|---|
| Role | Employee |
| Start page | Another 3-minute session (reschedule or duplicate D3-02) |
| Login | tester1 |
| Data needed | Worker running |
| Steps | Start, answer 1 question, **close the browser tab**. Wait 4 minutes. Sign in again, open My results. |
| Expected result | Attempt was submitted by the server at the deadline with the saved answer scored. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D3-04 Window closes before the duration ends
| | |
|---|---|
| Role | Employee |
| Start page | Session with window ending 5 min from now, duration 30 min |
| Login | tester1 |
| Data needed | Schedule prepared by Vikram |
| Steps | Start the exam. Note the timer. |
| Expected result | Timer shows ~5 minutes (the window close), not 30. Reason on result: window closed. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D3-05 Normal exam — demo "Incident Response Readiness Drill" (open now)
| | |
|---|---|
| Role | Employee |
| Start page | `/my/exams` |
| Login | `priya.nair` (DevOps) |
| Data needed | Demo |
| Steps | Open the drill briefing, start, answer all, submit with the confirmation dialog. Try to start it again. |
| Expected result | Briefing shows duration, number of questions, pass mark. "Saved" after each answer. After submit the result follows the assessment's policy. A second start is refused (max attempts 1). |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D3-06 Same exam in two tabs
| | |
|---|---|
| Role | Employee |
| Start page | An open exam |
| Login | tester1 |
| Data needed | An open session |
| Steps | Start the exam in tab A; open the same exam in tab B; go back to tab A and change an answer. |
| Expected result | Tab B shows "Resume examination", restores the answers and continues the same clock (no reset). Tab A's next action is refused and it shows "This examination is open in another tab … this tab has stopped saving answers"; tab A stays signed in (no logout) and sends no further saves. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D3-07 Proctored mode
| | |
|---|---|
| Role | Employee |
| Start page | `/my/exams` → a proctored session (Security monthly, or create a proctored 5-minute test for tester1) |
| Login | A Security employee (e.g. `sonal.kothari`) or tester1 |
| Data needed | Webcam; browser at `http://localhost` (camera is blocked on plain http elsewhere) |
| Steps | 1. Open the briefing; read the consent; run the device check. 2. Deny camera permission once. 3. Allow camera, start. 4. Switch to another tab once, come back. 5. Leave full screen. 6. Switch tab two more times. |
| Expected result | 2. Cannot start without the camera **and** the microphone (Start stays disabled; the server also refuses a start without a device check from the last 15 minutes). 4. Warning shown. 5. Warning. 6. Final warning; the exam is submitted automatically **only if the assessment's proctoring policy has auto-submit switched on** (default off: then a final warning and a review flag only). Events are recorded; returning to the tab / fullscreen is logged as a recovery, not a violation. Copy/paste and right-click blocked (deterrent). While the camera or microphone is off for longer than the grace period, answers are refused ("Your camera must be on to continue…", the clock keeps running) until the device is back. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D3-08 Sequential navigation
| | |
|---|---|
| Role | Employee |
| Start page | Security monthly (sequential) or a test assessment with navigation "Sequential" |
| Login | Security employee or tester1 |
| Data needed | — |
| Steps | Try to go back to a previous question. |
| Expected result | Not allowed; the server rejects jumping back. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D3-09 Results, answer key and disputes
| | |
|---|---|
| Role | Employee |
| Start page | `/my/results` |
| Login | tester1 |
| Data needed | D3-02 result |
| Steps | 1. Open the result. 2. Flag one question as "unclear". 3. Raise a dispute on another. 4. Open an "Engineering Monthly Fundamentals" session result before it closes (results after close). |
| Expected result | 1. Score, pass/fail, per-skill breakdown; correct answers shown only because the assessment allows it. 2–3. Recorded, appear in the reviewer queue. 4. "Submitted – results after close": no score and **no correct answers** until the session closes. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D3-10 Employee data isolation
| | |
|---|---|
| Role | Employee |
| Start page | Address bar |
| Login | `priya.nair` |
| Data needed | Ask the tester admin for: an attempt id of another employee (from `/admin/assess/review` or results list), a review id of another employee |
| Steps | Type: 1. `/admin` 2. `/admin/people/employees` 3. `/my/results/<other person's attempt id>` 4. `/my/performance/<other person's review id>` 5. `/admin/employees/<another user id>` |
| Expected result | 1–2, 5: no admin data (redirect or permission message). 3: "Not your attempt". 4: "You cannot access this review". Never another person's data. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D3-11 Goals, work and learning progress
| | |
|---|---|
| Role | Employee |
| Start page | `/my/progress/work`, `/my/progress/goals` |
| Login | `priya.nair` |
| Data needed | Demo work items/goals |
| Steps | Update progress on an open task with a note; submit it for verification with an evidence link `https://example.com/pr/1`; update a goal's progress. Try evidence `javascript:alert(1)`. |
| Expected result | Saved; task shows "submitted". Non-http(s) evidence rejected. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

---

## Day 4 — Reviewer and department manager

### D4-01 Review desk
| | |
|---|---|
| Role | Reviewer / Proctor |
| Start page | `/admin/reviewer` |
| Login | Vikram |
| Data needed | D3-09 flags/disputes, demo proctoring incidents. **First, as the Super Administrator, assign the relevant review cases to Vikram** (the Assessment Reviewer role only sees assigned cases) |
| Steps | Open each queue (result reviews, answer-key disputes, incidents, approvals). Then sign in as a second reviewer (e.g. `aishwarya.ramesh`, Assessment Reviewer) who has no cases assigned. |
| Expected result | Items assigned to Vikram present, each with employee, assessment, reason. The unassigned reviewer sees an empty queue and gets a refusal when opening Vikram's case by address. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D4-02 Evaluation edge cases
| | |
|---|---|
| Role | Reviewer / Proctor |
| Start page | `/admin/assess/review` and the attempt review page `/admin/attempts/<id>` |
| Login | Vikram |
| Data needed | Attempts from Day 3; a QA weekly attempt (multi-select partial marking) |
| Steps | Check on attempts: 1. Negative marking (−0.25 per wrong single choice). 2. Unanswered = 0, no penalty. 3. True/false has no negative marks (demo). 4. QA weekly: partially correct multi-select gets partial credit; in an "exact" assessment it gets 0. 5. Adjust one score with a reason. 6. Resolve the D3-09 dispute (accept → the question is corrected/re-scored). |
| Expected result | Arithmetic matches. With negative marking the **raw** score may be below 0; the **credited** score and the percentage never are, and the result page explains raw vs credited in its scoring-rules text. Adjustment stores original score, new score, reviewer, reason, time (`exam.score_adjust` in audit) and the employee sees the new score. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D4-03 Proctoring evidence access
| | |
|---|---|
| Role | Reviewer / Proctor |
| Start page | `/admin/assess/proctoring` |
| Login | Vikram |
| Data needed | D3-07 attempt or demo Security attempts, **assigned to Vikram** by the Super Administrator |
| Steps | 1. Open a flagged attempt, view a snapshot. 2. Classify the event (e.g. "no issue") — a note is required. 3. Check audit for `evidence.access` and `proctoring.classify`. 4. Sign in as Ananya Iyer (DevOps head, no evidence permission) and open `/admin/assess/proctoring`. 5. As an Assessment Reviewer **not** assigned to this case, open the same attempt / snapshot. |
| Expected result | 1. Image shows. 2. Empty note refused ("A note explaining the decision is required"). 3. One audit row per viewed snapshot with the viewer. 4. Page not available. 5. Refused. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D4-04 Department manager sees only own department
| | |
|---|---|
| Role | Department Head |
| Start page | `/admin/people/employees` |
| Login | `pooja.desai` (Support head) |
| Data needed | User id of a DevOps employee (e.g. Priya Nair) from Vikram's view |
| Steps | 1. List employees. 2. Search "Priya". 3. Open `/admin/employees/<Priya's id>`. 4. Open the department dashboard / department intelligence and reports; check which departments appear. 5. Results list `/admin/assess/review` or results — filter by DevOps. |
| Expected result | 1–2. Only Support people (and her reports). 3. "You cannot access this employee's records". 4–5. Only Support figures; DevOps data absent. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D4-05 Manager cannot review themself
| | |
|---|---|
| Role | Department Head |
| Start page | `/admin/performance/monthly` |
| Login | `ananya.iyer` |
| Data needed | Open review cycle |
| Steps | Look for Ananya's own review in her review list; try opening it via `/admin/performance/reviews/<her review id>`. |
| Expected result | Her own review is not in her queue; she only sees it as the employee (self-review), never as reviewer. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D4-06 Skill rating by a manager
| | |
|---|---|
| Role | Manager |
| Start page | Employee detail → Skills |
| Login | `rahul.verma` |
| Data needed | Priya Nair reports to Rahul (or to Ananya) |
| Steps | 1. Record a manager rating for Priya on AWS without a reason. 2. With a reason. 3. Try rating a Support employee. |
| Expected result | 1. Reason required. 2. Saved; history shows rater/time. 3. Refused (outside scope). |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D4-07 Skill intelligence
| | |
|---|---|
| Role | Department Head / Administrator |
| Start page | `/admin/growth/skills` (matrix), employee skill history, `/admin/people/department-intelligence` |
| Login | `ananya.iyer`, then Vikram |
| Data needed | Demo history |
| Steps | 1. Open Priya's skill history: official levels and assessment scores over time, strongest/weakest skills. 2. Department comparison over the last 90 days. |
| Expected result | Charts show data points; difficulty-adjusted scores present; Ananya sees DevOps only, Vikram sees all departments. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D4-08 Monthly performance review incl. N/A handling
| | |
|---|---|
| Role | Department Head (+ Performance Reviewer from D1-03) |
| Start page | `/admin/performance/monthly` |
| Login | `ananya.iyer`; also `meera.subramanian` |
| Data needed | Current open cycle; **tester1** (no work, goals or skills evidence) |
| Steps | 1. Open a DevOps employee's review: components assessments / skills / work / goals / learning, each with a score or **N/A**. 2. Open tester1's review (Vikram, Test Dept) — most components N/A. 3. Enter manager scores, draft the summary, submit. 4. Approve and publish. 5. As the employee, view and acknowledge. 6. As Meera (Performance Reviewer), open a review in any department. |
| Expected result | N/A components are excluded and the remaining weights re-normalised (the weights shown add to 100% of the components with evidence). If **all** components are N/A, no score is invented. Before publication the employee does not see the manager rating. Comparison with the previous month shows change %. 6. Allowed (org-wide). Support's own weights (work 40) apply to Support reviews. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D4-09 Development plan
| | |
|---|---|
| Role | Department Head → Employee |
| Start page | `/admin/performance/development` |
| Login | `ananya.iyer`, then the employee |
| Data needed | A review approved in D4-08 with skill gaps |
| Steps | 1. Find the recommended plan created from the approval. 2. As the employee, check `/my/development` before approval. 3. Approve the plan. 4. As the employee, mark an activity complete. |
| Expected result | Plan shows gaps, target levels, suggested module, deadlines. Hidden from the employee until approved. Completing an activity records evidence but does **not** raise the official skill level by itself. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D4-10 Work verification
| | |
|---|---|
| Role | Manager |
| Start page | `/admin/performance/work` |
| Login | `rahul.verma` |
| Data needed | D3-11 submitted task |
| Steps | Verify the task with a quality rating; try verifying a task assigned to yourself (if any). |
| Expected result | Verified; counts in the work component. Own task cannot be verified. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

---

## Day 5 — Administrator: reports, automation, audit, final checks

Login: **Vikram Malhotra** unless stated.

### D5-01 Reports and exports
| | |
|---|---|
| Role | Administrator |
| Start page | `/admin/insights/reports` |
| Login | Vikram |
| Data needed | Demo |
| Steps | 1. Run 3 different reports with a date range and a department filter. 2. Export each as CSV, Excel and PDF. 3. Open the files. 4. Repeat one export as `pooja.desai`. |
| Expected result | Files open; columns match the on-screen table; filters applied. Pooja's export contains Support only. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D5-02 Dashboards
| | |
|---|---|
| Role | Administrator, Department Head, Employee |
| Start page | `/admin`, `/my` |
| Login | Vikram, Ananya, Priya |
| Data needed | Demo |
| Steps | Open each person's dashboard; click 3 tiles/links each. |
| Expected result | Numbers consistent with the lists they link to; no errors; each person sees only their scope. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D5-03 Automation Center
| | |
|---|---|
| Role | Administrator |
| Start page | `/admin/automation` |
| Login | Vikram |
| Data needed | Worker running |
| Steps | Check worker heartbeat; view job history and failures; retry a failed e-mail; run a job now. |
| Expected result | Heartbeat recent (< 1–2 minutes). Retry/run-now audited (`automation.retry`, `automation.run_now`, `email.retry`). |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | Stop the worker (developer: `docker compose stop worker`) and reload: an attention warning should appear. Start it again afterwards. |

### D5-04 Audit log
| | |
|---|---|
| Role | Administrator |
| Start page | `/admin/insights/audit` |
| Login | Vikram |
| Data needed | Days 1–4 actions |
| Steps | Filter by your actions of the week: role change, employee create, question create/import, assessment publish, score adjust, evidence access, review approve. Try to find an edit/delete option for an audit row. |
| Expected result | Each action present with actor, time, old/new values; passwords and tokens never shown. Audit rows cannot be edited or deleted. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | Since the security fixes, failed sign-ins (`auth.login_failed`, never with the password), sign-in/sign-out (`auth.login`, `auth.logout`) and every CSV/Excel/PDF export (`report.export`) are also audited — check that they appear. |

### D5-05 Pagination edge cases
| | |
|---|---|
| Role | Administrator |
| Start page | `/admin/people/employees` (and the question bank) |
| Login | Vikram |
| Data needed | ≥ 26 rows |
| Steps | 1. Rows = 25; go to page 2; check "Showing 26–50 of N". 2. Edit the address bar: `?page=999`. 3. `?page_size=7`. 4. `?page=0` and `?page=abc`. 5. Filter so there are 0 results. 6. Delete/deactivate is not needed — just check the last page. |
| Expected result | 1. Correct range. 2. "Page 999 is past the end (N records)" and a way back. 3. Falls back to 25 rows. 4. Page 1. 5. "No records", all buttons disabled. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | The former past-the-end defect (S-015, "Showing N–N of N") is fixed and covered by unit tests. |

### D5-06 Sign-in protection
| | |
|---|---|
| Role | — |
| Start page | `/login` |
| Login | Any demo e-mail |
| Data needed | — |
| Steps | 1. Enter a wrong password 11 times for the same account. 2. Enter the correct password. 3. As the Super Administrator clear the lockout for that account; sign in again with the correct password. |
| Expected result | 1. From the 10th failure: "Too many attempts. Please wait and try again." 2. Still refused: after 10 failures within 15 minutes the account has a 15-minute cool-down. 3. After the administrator clears it the correct password works; audit shows `auth.lockout_clear`. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | Throttling is stored in the database and shared by all API processes. Also: more than 30 failed sign-ins from one IP address in 5 minutes block **every** sign-in from that address for the window (also correct passwords — known trade-off D-015); do not run this test from a shared office address during working hours. Signing out revokes all of that user's sessions. |

### D5-07 Password change and forgotten password
| | |
|---|---|
| Role | Employee |
| Start page | `/my/profile`, `/forgot-password` |
| Login | tester1 |
| Data needed | Mailpit |
| Steps | 1. Change password (old + new). 2. Sign out, use Forgot password for `tester1@example.test`, open the e-mail in Mailpit, reset. 3. Forgot password for `nobody@example.test`. |
| Expected result | 1. Other sessions signed out. 2. Reset link works once, expires in 2 hours. 3. Same "check your e-mail" message (does not reveal that the account does not exist); no e-mail sent. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D5-08 Error handling
| | |
|---|---|
| Role | Any |
| Start page | Any |
| Login | Vikram |
| Data needed | — |
| Steps | Open `/admin/assessments/99999999` and `/admin/employees/99999999`. |
| Expected result | Friendly "not found" message. No technical error text, stack trace or file paths. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

### D5-09 Self-registration (if enabled)
| | |
|---|---|
| Role | Visitor → Administrator |
| Start page | `/register` |
| Login | — then Vikram |
| Data needed | Mailpit |
| Steps | Register `tester2@example.test`; verify e-mail from Mailpit; as Vikram approve the registration. |
| Expected result | Cannot sign in before approval; can after. Audit `registration.approve`. |
| Actual result | |
| Pass/Fail | |
| Evidence | |
| Notes | |

---

## Final checklist

| # | Check | Pass/Fail | Notes |
|---|---|---|---|
| 1 | All roles signed in successfully (Super Admin, Administrator, Examination Administrator, Reviewer / Proctor, Department Head, Manager, Performance Reviewer, Employee) | | |
| 2 | Deactivated and invited accounts could not sign in | | |
| 3 | Every objective question type created; duplicates and reordered duplicates refused | | |
| 4 | Question generation works without an AI key (template fallback) | | |
| 5 | Hybrid assessment built and published | | |
| 6 | Unique papers have zero overlap; insufficient pool reported before an exam starts | | |
| 7 | Publication and opening times respected | | |
| 8 | E-mails visible in Mailpit (invitation, assessment notice, reset); none to demo addresses | | |
| 9 | 3-minute exam auto-submitted on time, also with the browser closed | | |
| 10 | Proctored exam: consent, camera check, warnings, auto-submit, evidence viewable and audited | | |
| 11 | Scores correct incl. negative marking, unanswered, partial multi-select; adjustments audited | | |
| 12 | Answer keys never visible to employees before results are released | | |
| 13 | Monthly review: N/A components excluded, weights re-normalised, publish/acknowledge flow | | |
| 14 | Development plan hidden until approved | | |
| 15 | Reports export to CSV, Excel, PDF and respect scope | | |
| 16 | Pagination edge cases | | |
| 17 | Department head cannot see other departments; employee cannot see other employees | | |
| 18 | Audit log complete and read-only | | |
| 19 | No page showed a technical error or stack trace | | |
| 20 | Worker heartbeat and Automation Center healthy | | |

Tester name: ____________________  Dates: ____________________  Build/version: ____________________

---

## Chapter 6 — Camera, microphone and proctoring (real hardware)

This chapter must be run by a person sitting at a real computer. Record results here and in
`docs/PROCTORING_TEST_REPORT.md`.

### 6.0 Rules for evidence

- **Only real hardware counts.** A physical webcam and a physical microphone must be used. Results obtained with
  mocked/fake media streams (browser flags such as "fake UI for media stream", virtual cameras showing a test pattern,
  automated test tools) or with only the browser's permission popup seen are **not acceptable evidence**. A test passes
  only when you saw the live picture move with you and the microphone meter move with your voice.
- **Signals are not proof of cheating.** Silence, a single focus loss, a single tab switch, a face briefly out of
  frame or a camera dropping out can all have innocent causes (notification, cable, other app stealing the camera).
  TALVO records events for a **human reviewer**; it never sanctions anyone automatically. Testers must not mark an
  employee as "cheating" based on one event.
- **What a browser cannot detect** (do not report these as defects): a second device (phone, second laptop), another
  person in the room outside the camera view or speaking quietly, screenshots or screen recording, a second monitor
  (only window focus loss is visible), OS-level app switching that does not take focus from the browser window,
  virtual machines or remote desktop, someone reading questions over the shoulder, notes on the desk out of frame.
  Copy/paste and right-click blocking are deterrents only. Face detection runs only where the browser supports it
  (Chrome/Edge "FaceDetector"); elsewhere only an obstruction check runs.

### 6.1 Preparation

| Step | What to do | Record |
|---|---|---|
| P1 | Use a computer with a **physical webcam and microphone** (built-in or USB). Close Teams/Zoom/Camera apps that may hold the camera. | Device model(s) |
| P2 | Use **Google Chrome or Microsoft Edge** (current version) and open TALVO on **http://localhost** (8080 for Docker, or the dev port). Browsers block camera/microphone on plain `http://` addresses other than localhost. | Browser + version (`chrome://version` / `edge://version`) |
| P3 | Reset site permissions before each permission test: click the icon left of the address bar → *Site settings* → *Reset permissions* (or `chrome://settings/content/camera` and `/microphone`, remove `localhost`). Reload the page. | — |
| P4 | Check Windows privacy: *Settings → Privacy & security → Camera / Microphone* → allowed for desktop apps and the browser. | OS + version (`winver`) |
| P5 | Ask the administrator for: a **proctored** assessment open now (e.g. duration 10 min, tab-switch policy warn → final warn → submit **with "auto-submit" switched on in the proctoring policy** — it is off by default, and then the third switch is only a final warning + review flag — fullscreen required), a **normal** assessment open now, and a **2-minute proctored** assessment for Test 10, all assigned to your tester account. The worker must be running. | Assessment names, session ids |
| P6 | Have a second person available for the reviewer steps (Assessment Reviewer role, e.g. Vikram). After each test attempt, the **Super Administrator assigns that attempt's review case to the reviewer** — the Assessment Reviewer role only sees assigned cases. | Reviewer account |

### Test 1 — Normal assessment with camera and microphone blocked

| | |
|---|---|
| Role / login | Employee (tester1) |
| Start page | `/my/exams` → the **normal** assessment |
| Steps | 1. In site settings set Camera = Block and Microphone = Block for localhost. 2. Reload. 3. Open the briefing and start the exam. 4. Answer one question, submit. |
| Expected result | No device check and no permission request at all; the exam starts and submits normally. Normal assessments never use camera or microphone. |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | |
| Notes | |

### Test 2 — Proctored assessment with real hardware

| | |
|---|---|
| Role / login | Employee |
| Start page | Proctored assessment → *Continue to device check* |
| Steps | 1. Allow camera and microphone when asked. 2. Watch the live preview while you move your head and hand. 3. Speak normally, then stay silent for 5 seconds; watch the level meter. 4. Read the privacy notice and tick consent (recording consent is optional and separate). 5. Check that camera and microphone both show **Passed** before Start is possible. 6. Start. |
| Expected result | Preview shows you live and changes as you move (not a frozen image). Meter rises when you speak and falls back near zero when silent. Start stays disabled until camera passed, microphone passed and consent ticked. After Start the exam opens (fullscreen if required) and the small camera preview keeps running. |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | Screenshot of the device check with both Passed; short phone video of preview moving is ideal |
| Notes | |

### Test 3 — Camera denied, then Retry

| | |
|---|---|
| Steps | 1. Reset permissions (P3). 2. Open the device check; in the browser popup **Block** the camera (allow the microphone if asked separately). 3. Read the message. 4. Change site settings to Allow camera, then press **Retry** (or reload if no Retry is offered — record which). |
| Expected result | 3. Clear message that the camera is blocked and how to allow it; Start disabled; nothing crashes. 4. After Retry the preview appears and camera shows Passed. |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | |
| Notes | |

### Test 4 — Microphone denied, then Retry

| | |
|---|---|
| Steps | As Test 3 but block the **microphone** and allow the camera. |
| Expected result | Clear microphone message; Start disabled; after allowing and Retry the meter moves with your voice and shows Passed. |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | |
| Notes | |

### Test 5 — No device present

| | |
|---|---|
| Steps | Unplug the USB webcam (or disable it in Device Manager), reload the device check. Repeat with the microphone disabled. |
| Expected result | Message says no camera / no microphone was found (not "permission denied"); Start disabled; no crash. Reconnecting + Retry recovers. |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | |
| Notes | |

### Test 6 — Camera interruption and recovery during the exam

| | |
|---|---|
| Steps | 1. Start a proctored exam. 2. Unplug the webcam (or cover it fully with your hand for 15 s, then separately open the Windows Camera app to steal it). 3. Observe. 4. Plug it back / release it, follow the on-screen instruction. 5. Note the time of each step. |
| Expected result | Unplug: a blocking notice that the camera was lost; event `camera_lost` recorded (warning count increases per policy). Covering: possibly `camera_obstructed` / `face_not_visible` flag after several seconds (flag only). On reconnect the preview returns and `camera_restored` is recorded; the exam continues with the **same deadline** (the timer never paused). While the camera is lost for longer than the grace period, answers are refused ("Your camera must be on to continue… the clock keeps running") and the answer is kept as not saved; after reconnecting it saves again and you stay signed in. |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | |
| Notes | |

### Test 7 — Microphone interruption and recovery

| | |
|---|---|
| Steps | During a proctored exam unplug/disable the microphone, wait 10 s, reconnect. Then stay silent for 2 minutes. |
| Expected result | Disconnect: `microphone_lost` notice and event; reconnect: `microphone_restored`. **Silence alone must not create a violation or warning.** |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | |
| Notes | |

### Test 8 — Tab switch, minimise, fullscreen exit, return; reviewer verification

| | |
|---|---|
| Steps | During a proctored exam, note times: 1. Switch to another tab for 5 s, return. 2. Minimise the browser 5 s, restore. 3. Press Esc to leave fullscreen; use *Return to fullscreen*. 4. Switch tab a second and third time. 5. Reviewer (P6) opens *Assessments → Examination monitoring* `/admin/assess/proctoring` and the attempt. |
| Expected result | Each action gives a visible warning and one event (`tab_hidden`, `window_blur`, `fullscreen_exit`) with the correct time; each return is logged as a recovery (`tab_visible`, `window_focus`, `fullscreen_enter`, with duration) and is never a violation. With policy warn → final warn → submit **and auto-submit switched on**, the third tab switch auto-submits the attempt (reason shown); with auto-submit off it is a final warning and a review flag only. Reviewer sees every event in order with times matching your notes, and a snapshot where configured. |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | |
| Notes | |

### Test 9 — Refresh and resume

| | |
|---|---|
| Steps | During a proctored exam note the remaining time and answer 2 questions. Press F5. |
| Expected result | The **same attempt** resumes with the **same deadline** (remaining time continued, not reset), saved answers kept, and the **device check runs again** (camera + microphone must pass again) before you can continue. A `page_reload` event is recorded. |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | |
| Notes | |

### Test 10 — Browser closed: server auto-submit (2-minute exam)

| | |
|---|---|
| Steps | 1. Start the 2-minute proctored exam at a noted time, answer 1 question, wait for "Saved". 2. Close the whole browser. 3. Wait 3 minutes. 4. Sign in again, open My results; reviewer opens the attempt. |
| Expected result | Attempt submitted by the server at exactly start + 2 minutes (reason time expired), the saved answer scored. `page_close` may be recorded. Requires the worker. |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | |
| Notes | |

### Test 11 — Reviewer incident workflow and employee refusal

| | |
|---|---|
| Steps | 1. Reviewer opens an attempt from Tests 6–8, views a snapshot, classifies each event (e.g. "no issue" / "needs follow-up") with a note. 2. Check the audit log for `evidence.access` and `proctoring.classify`. 3. Sign in as a **Department Head without evidence permission** (e.g. Ananya Iyer) and as the **employee** and try `/admin/assess/proctoring` and the evidence image URL copied by the reviewer. 4. As the employee, open a proctored exam and **do not tick consent** (refusal). |
| Expected result | 1–2. Classification saved; one audit row per evidence view. 3. Both refused (no evidence shown). 4. The employee cannot start the proctored exam without consent; nothing is recorded; the refusal is not treated as a violation. |
| Actual result | |
| Pass/Fail/Blocked | |
| Evidence | |
| Notes | |

### 6.2 Camera checks (CAM)

| ID | Check | Expected | Actual | Pass / Fail / Blocked | Evidence |
|---|---|---|---|---|---|
| CAM-01 | Permission prompt appears only for proctored exams | No prompt for normal exams | | | |
| CAM-02 | Live preview in device check | Moves with you in real time | | | |
| CAM-03 | Camera Passed indicator | Only after a live frame is received | | | |
| CAM-04 | Camera blocked | Clear message, Start disabled | | | |
| CAM-05 | Retry after allowing | Preview appears without signing out | | | |
| CAM-06 | No camera connected | "Not found" message, Start disabled | | | |
| CAM-07 | Camera in use by another app | Clear message (in use / cannot start) | | | |
| CAM-08 | Unplug during exam | Blocking notice + `camera_lost` event | | | |
| CAM-09 | Reconnect during exam | Preview back + `camera_restored`; deadline unchanged | | | |
| CAM-10 | Lens covered ~15 s | Flag only (`camera_obstructed`/`face_not_visible`), no automatic sanction | | | |
| CAM-11 | Snapshot on configured event | Reviewer can open it; view audited | | | |
| CAM-12 | Camera light turns off after submit | Stream released when the exam ends | | | |

### 6.3 Microphone checks (MIC)

| ID | Check | Expected | Actual | Pass / Fail / Blocked | Evidence |
|---|---|---|---|---|---|
| MIC-01 | Permission prompt only for proctored exams | No prompt for normal exams | | | |
| MIC-02 | Meter rises when speaking | Visible movement | | | |
| MIC-03 | Meter falls when silent | Returns near zero | | | |
| MIC-04 | Microphone Passed indicator | Only after sound was detected | | | |
| MIC-05 | Microphone blocked | Clear message, Start disabled | | | |
| MIC-06 | Retry after allowing | Meter works without signing out | | | |
| MIC-07 | No microphone connected | "Not found" message, Start disabled | | | |
| MIC-08 | Unplug during exam | Notice + `microphone_lost` event | | | |
| MIC-09 | Reconnect during exam | `microphone_restored`; deadline unchanged | | | |
| MIC-10 | 2 minutes of silence | No warning, no violation | | | |

### 6.4 Tab, window and fullscreen checks (TAB)

| ID | Check | Expected | Actual | Pass / Fail / Blocked | Evidence |
|---|---|---|---|---|---|
| TAB-01 | Fullscreen entered on start (if required) | Exam in fullscreen | | | |
| TAB-02 | Esc leaves fullscreen | Notice + *Return to fullscreen* + `fullscreen_exit` | | | |
| TAB-03 | Return to fullscreen | Notice disappears | | | |
| TAB-04 | First tab switch | Warning + event | | | |
| TAB-05 | Second tab switch | Final warning + event | | | |
| TAB-06 | Third tab switch | Auto-submit with reason shown **only if the policy's auto-submit is on** (default off: final warning + review flag) | | | |
| TAB-07 | Minimise browser | `window_blur` / `tab_hidden` event; on restore `window_focus` / `tab_visible` (recovery, not a violation) | | | |
| TAB-08 | Click into another window (second monitor) | `window_blur` event only — second monitor itself not detectable | | | |
| TAB-09 | Copy / paste / right-click | Blocked, event recorded | | | |
| TAB-10 | Refresh (F5) | Same attempt and deadline; device re-check; `page_reload` | | | |
| TAB-11 | Second tab opens same exam | Old tab can no longer save ("This examination is open in another tab…"), stays signed in; server answers the old tab with 409 `session_superseded` | | | |
| TAB-12 | Event times in reviewer view | Match the tester's notes (± a few seconds) | | | |

### 6.5 Final results tracker

| # | Test | Result (Pass / Fail / Blocked / Not run) | Tester | Date | Evidence ref |
|---|---|---|---|---|---|
| 1 | Preparation complete (devices, browser, OS recorded) | | | | |
| 2 | Test 1 Normal assessment, devices blocked | | | | |
| 3 | Test 2 Proctored with real hardware | | | | |
| 4 | Test 3 Camera denied + Retry | | | | |
| 5 | Test 4 Microphone denied + Retry | | | | |
| 6 | Test 5 No device | | | | |
| 7 | Test 6 Camera interruption / recovery | | | | |
| 8 | Test 7 Microphone interruption / recovery | | | | |
| 9 | Test 8 Tab / minimise / fullscreen + reviewer verification | | | | |
| 10 | Test 9 Refresh and resume | | | | |
| 11 | Test 10 Browser closed, server auto-submit | | | | |
| 12 | Test 11 Reviewer incident workflow + employee refusal | | | | |
| 13 | CAM / MIC / TAB tables complete | | | | |
| 14 | `docs/PROCTORING_TEST_REPORT.md` filled in and signed off | | | | |
