# TALVO — Role and Permission Matrix

Source of truth: `backend/app/core/permissions.py` (`PERMISSIONS`, `ROLE_DEFS`, `ORG_WIDE_ROLES`, `require`,
`scoped_user_ids`, `ensure_can_view_user`, `ensure_can_manage_user`) and `backend/app/core/security.py`
(`CurrentUser.has`, `org_wide_for`). Built-in roles are seeded by `backend/app/services/bootstrap.py` **only when
the role does not exist yet**; afterwards an administrator can change a role's permissions under
*Settings → General → Roles* (`PUT /api/roles/{id}/permissions`, `roles.manage`, audited as `role.permissions`).
This document describes the **defaults**. Every user also holds `employee`; roles add up.

## 1. Roles and permissions (defaults)

### 1.1 Roles for daily use

| Role | Code | What the person does |
|---|---|---|
| System Owner | `super_admin` | Everything, including roles, settings and deleting |
| Examination Administrator | `assessment_manager` | Creates, automates and watches every internal examination, its results and its incidents. No system settings. Own employee pages only when marked as taking part in examinations |
| HR Administrator | `hr_manager` | Employees, onboarding and enrollment requests; hired candidates become employees |
| Recruiter | `recruiter` | Jobs, candidates, resumes, recruitment assessments, sign-in details |
| Department Manager | `department_head` | People, work, results and reviews of their own department |
| Reviewer / Proctor | `exam_reviewer` | Only the incidents and attempts assigned to them, with the evidence |
| Employee | `employee` | Own skills, examinations, results and learning |
| Candidate | none | One examination, through a sign-in issued for one application |

`org_admin`, `team_lead`, `hiring_manager` and `performance_reviewer` also exist, for finer division of the work.

### 1.2 Permission by role

Generated from `core/permissions.py` on 28 Dec 2026. ✔ = granted by default. The Super Administrator passes every check, whatever is stored.

| Permission | Meaning | Super Administrator | Administrator | HR Administrator | Recruiter | Hiring Manager | Examination Administrator | Department Head | Manager | Performance Reviewer | Reviewer / Proctor | External Candidate |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `org.manage` | Manage organization profile | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `settings.manage` | Manage system settings | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `departments.manage` | Create and edit departments | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `designations.manage` | Create and edit designations | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `employees.view` | View employees in scope | ✔ | ✔ | ✔ |  |  | ✔ | ✔ | ✔ | ✔ |  |  |
| `employees.manage` | Create, edit and deactivate employees | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |
| `employees.delete` | Delete people permanently (their results and history stay, anonymised) | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `registrations.approve` | Approve self-registrations | ✔ | ✔ | ✔ |  |  |  | ✔ |  |  |  |  |
| `onboarding.manage` | Upload employees' resumes, review what was read from them and send people for approval | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |
| `onboarding.approve` | Approve new employees, which creates their account and sends their sign-in details | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |
| `roles.manage` | Assign roles and configure permissions | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `skills.manage` | Manage the skill and competency framework | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `skills.rate` | Record manager skill ratings for employees in scope | ✔ |  |  |  |  |  | ✔ | ✔ | ✔ |  |  |
| `work.manage` | Assign and manage work items | ✔ |  |  |  |  |  | ✔ | ✔ |  |  |  |
| `work.verify` | Verify completed work and rate quality | ✔ |  |  |  |  |  | ✔ | ✔ |  |  |  |
| `goals.manage` | Assign and verify goals | ✔ |  |  |  |  |  | ✔ | ✔ |  |  |  |
| `questions.manage` | Manage the question bank | ✔ |  |  |  |  | ✔ |  |  |  |  |  |
| `modules.manage` | Manage and approve work modules and generate questions from them | ✔ |  |  |  |  | ✔ | ✔ | ✔ |  |  |  |
| `assessments.manage` | Create, publish and schedule assessments | ✔ |  |  |  |  | ✔ |  |  |  |  |  |
| `assessments.results` | View assessment results in scope | ✔ | ✔ |  |  |  | ✔ | ✔ | ✔ | ✔ | ✔ |  |
| `exams.review` | Review examinations, flags and adjust scores | ✔ |  |  |  |  | ✔ |  |  |  | ✔ |  |
| `evidence.view` | View proctoring evidence | ✔ |  |  |  |  | ✔ |  |  |  | ✔ |  |
| `performance.cycles` | Configure monthly review cycles and weights | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `performance.review` | Conduct manager monthly reviews | ✔ |  |  |  |  |  | ✔ |  | ✔ |  |  |
| `performance.approve` | Approve and publish monthly ratings | ✔ |  |  |  |  |  | ✔ |  |  |  |  |
| `development.manage` | Manage development plans | ✔ |  |  |  |  |  | ✔ | ✔ | ✔ |  |  |
| `reports.view` | View analytics and export reports | ✔ | ✔ | ✔ |  |  | ✔ | ✔ |  |  |  |  |
| `email.manage` | Configure SMTP and email templates | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `audit.view` | View audit history | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `integrity.view` | View exam integrity: security dashboard, live monitor, incidents and reports (in scope) | ✔ | ✔ |  |  |  | ✔ | ✔ | ✔ |  | ✔ |  |
| `integrity.manage` | Resolve and assign integrity incidents, force-submit attempts and edit integrity policies | ✔ | ✔ |  |  |  | ✔ |  |  |  |  |  |
| `recruitment.manage` | Manage job openings, candidates and the recruitment pipeline | ✔ | ✔ |  | ✔ |  |  |  |  |  |  |  |
| `recruitment.review` | View candidates and record review comments and recommendations | ✔ | ✔ |  | ✔ | ✔ |  |  |  |  |  |  |

Employees hold no permission: everything they do goes through pages that check ownership.

### 1.3 Changed by migration 0034

- The built-in Assessment Manager is now called **Examination Administrator** and also holds `integrity.view`, `integrity.manage`, `exams.review` and `evidence.view`. People who already have the role get them too.
- Whoever holds `assessments.manage` may let a rule publish by itself. Before, only a holder of `settings.manage` could.
- HR Manager is now **HR Administrator**, Assessment Reviewer is **Reviewer / Proctor**. A role somebody renamed keeps its name.

Notable consequences of the defaults:
- **Reviewer / Proctor** is **assignment-scoped, not organisation-wide**: it sees only the review cases assigned to
  it (and their attempts/evidence), has no employee directory, skills matrix or organisation dashboard, and cannot
  assign cases to itself.
- **Administrator** cannot create questions or assessments, review exams or view evidence unless also given
  Examination Administrator or Reviewer / Proctor.
- **Employee** has no permissions: everything an employee does goes through self-service endpoints that check
  ownership (`user_id == current user`).
- **Manager** (`team_lead`) cannot approve monthly ratings and has no reports permission.

**Recruitment roles** (separate from the table above; Super Administrator holds everything):

| Permission | Meaning | Recruiter | Hiring Manager |
|---|---|---|---|
| `recruitment.manage` | Jobs, candidates, recruitment assessments, sign-in details, stage changes | ✔ | |
| `recruitment.review` | See candidates and results, add reviews, scorecards and interviews | ✔ | ✔ (only jobs they are the hiring manager of) |

**External candidates** hold no role with permissions. Their session is opened with the username and password issued for
one application, carries that examination's number, and is refused for every other examination, attempt and page
(`core/security.py`, `_candidate_instance`). It ends when new details are issued, when the application leaves the
process, or 15 minutes after the examination closes. Tests: `backend/tests/test_candidate_credentials.py`.

**Self-registration:** an account becomes active by itself only when the organisation allows automatic approval **and**
the person confirmed their e-mail address. Without a mail server, or with verification switched off, an administrator
approves. New installations start with automatic approval on; existing organisations keep their setting.

## 2. Scope rules (which people's records)

| Rule | Implementation |
|---|---|
| **Organisation-wide** roles: `super_admin`, `org_admin`, `hr_manager`, `assessment_manager`, `performance_reviewer` | `ORG_WIDE_ROLES`; `scoped_user_ids()` returns *None* = everyone |
| **Assignment-scoped** role: `exam_reviewer` (Assessment Reviewer) | `ASSIGNMENT_SCOPED_ROLES`: data scope = review-queue items assigned to the user (`assign`, `reassign`, `unassign`, single and bulk; tested with Super Admin assigning — a reviewer assigning itself gets 403); reassignment removes access at once, also for an already-open session; every assignment audited `review.assign` |
| Org-wide scope applies **only to permissions granted by an org-wide role** | `CurrentUser.org_wide_for(perm)`: a Manager who is also Assessment Manager sees every exam result (`assessments.results` comes from an org-wide role) but can still assign work only to their own team (`work.manage` comes from `team_lead`) |
| **Department scope** (Department Head, Manager) | Members of every department where the user is `head_user_id` or `manager_user_id` |
| **Team scope** | Direct and indirect reports through `EmployeeProfile.manager_id`, up to 5 levels |
| **Never self** | `scoped_user_ids` always removes the caller: managers never review, rate, verify or approve their own records (`can_review` also requires `r.user_id != cu.id`; work verification excludes own tasks) |
| **Own records** | `ensure_can_view_user`: the user themself is always allowed to *view* their own records; anyone else needs the permission **and** the person in scope. Exam attempts/results/proctoring uploads use `own_attempt` (only the attempt's owner). Notifications: owner only |
| **Answer keys** | Visible only with `questions.manage`, or `modules.manage` with the module owner in scope (never the owner themself). Exam payloads never contain `is_correct`; employee results show keys only after release and only if the assessment's `show_correct_answers` is on |
| **Evidence** | `evidence.view` + the attempt in the caller's `exams.review` scope (for an Assessment Reviewer: an assigned case); every view audited `evidence.access` |
| **Exam candidates** | Holders of answer keys (`questions.manage`) are never assigned an exam; start → 403 (S-012) |
| **Role grants** | You can only grant permissions you hold; only a Super Admin can grant Super Admin |
| **Reports** | Every report and dashboard is limited to the caller's people (`reports.service._people`); the automation report is org-wide only |

## 3. Sensitive endpoints

Examination Administrators (`assessment_manager`) also pass every row below that names `assessments.manage`,
`assessments.results`, `questions.manage`, `exams.review` or `evidence.view`, for the whole organisation.

"Guard" is the `require(...)` dependency (caller needs **any one** of the listed permissions); "in-service" means the
endpoint only requires sign-in and the service checks ownership/scope. Roles column = which of the six main roles
pass by default (SA = Super Admin, AD = Administrator, DH = Department Head, MG = Manager, AR = Assessment Reviewer,
EM = Employee).

| Endpoint | Guard | Roles (default) | Scope |
|---|---|---|---|
| `GET /api/roles`, `/roles/{id}`, `/permissions` | `roles.manage` or `settings.manage` (D-003, done) | SA, AD | — |
| `GET /api/roles/options` | `roles.manage` or `settings.manage` (names for pickers) | SA, AD | — |
| `PUT /api/roles/{id}/permissions` | `roles.manage` | SA, AD | grant only what you hold |
| `PUT /api/employees/{id}/roles` | `roles.manage` | SA, AD | Super Admin role: SA only |
| `GET /api/employees` | `employees.view` | SA, AD, DH, MG | scoped |
| `GET /api/employees/{id}` and `/skills`, `/skills/history`, `/skills/{sid}/evidence` | in-service `ensure_can_view_user` | self: all; others: SA, AD, DH, MG | scoped |
| `POST /api/employees/{id}/skills/{sid}/rating` | in-service (`skills.rate` for manager/official; self-rating only by the employee) | SA, DH, MG (+EM for own self-rating) | scoped, never self |
| `POST/PUT /api/employees`, `/employees/import`, `/employees/{id}/{action}` | `employees.manage` | SA, AD | — |
| `GET /api/employees/options` | sign-in; in-service scope | all (EM: self only) | scoped |
| `GET /api/questions`, `/questions/{id}` | `questions.manage` or `assessments.manage` | SA (+Assessment Mgr) | org |
| `POST/PUT /api/questions…`, `/questions/import`, `/duplicates`, `/quality` | `questions.manage` | SA (+Assessment Mgr) | org |
| `GET /api/questions/flags` | `questions.manage` or `exams.review` | SA, AR | org |
| `GET /api/assessments`, `/assessments/{id}` | `assessments.manage` or `assessments.results` | SA, AD, DH, MG, AR | scoped lists, details and counts (D-008); AR: assigned cases only (0 rows unassigned); out-of-scope id 403 |
| `POST/PUT /api/assessments…` (create, publish, schedules, archive, duplicate) | `assessments.manage` | SA (+Assessment Mgr) | — |
| `GET /api/instances`, `/instances/{id}`, `/allocation`, `/assignments`, `/allocation/papers/{uid}` | `assessments.manage` or `assessments.results` | SA, AD, DH, MG, AR | scoped (D-008); AR: assigned cases only |
| `POST /api/instances/{id}/assign`, `/cancel`, `/publish-now`, `/reschedule`, `/allocation…` | `assessments.manage` | SA (+Assessment Mgr) | — |
| `POST /api/instances/{id}/release-results`, `POST /api/assignments/{id}/grant-retake` | `assessments.manage` | SA (+Assessment Mgr) | — |
| `GET /api/audit-logs` | `audit.view` | SA, AD | org |
| `GET /api/reports`, `/api/reports/{kind}` | `reports.view` | SA, AD, DH | scoped |
| `GET /api/dashboard/organization` | `reports.view` or `employees.view` | SA, AD, DH, MG | scoped |
| `GET /api/review-queue`, `POST /review-queue/{id}/decision`, `GET /review-queue/{id}/history` | `exams.review` | SA, AR | AR: assigned cases only |
| `POST /api/review-queue/{id}/assign`, `POST /review-queue/assign` (bulk), `GET /review-queue/workload` | `exams.review` + not assignment-scoped | SA | reviewer self-assign 403; reviewer workload 403 |
| `GET /api/system/automation`, `/automation/history`, `/system/attention` | `settings.manage`, `email.manage` or `audit.view` | SA, AD | org |
| `POST /api/system/automation/jobs/{name}/run`, `/retry`, `/enabled` | `settings.manage` | SA, AD | org |
| `GET/PUT /api/email/settings`, `/email/templates`, `/email/jobs`, `POST /email/test-send` | `email.manage` | SA, AD | org |
| `GET /api/performance/cycles` | `performance.cycles`, `performance.review` or `performance.approve` | SA, AD, DH | — |
| `POST /api/performance/cycles`, `/{cid}/close`, `/{cid}/generate` | `performance.cycles` | SA, AD | org |
| `GET /api/performance/reviews/{id}` | in-service: own review, reviewer in scope, or `performance.cycles` | EM (own), SA, AD, DH | scoped, never self as reviewer |
| `GET/POST/PUT /api/development/plans…`, `/plans/{id}/approve` | `development.manage` | SA, DH, MG | scoped |
| `GET /api/my/development` | sign-in | EM (own, approved plans only) | own |
| `GET /api/skills/matrix` | `employees.view` | SA, AD, DH, MG | scoped |
| `GET /api/work-items`, `/work-items/{id}` | sign-in; in-service (own items, or `work.manage`/`work.verify` in scope) | all | scoped / own |
| `POST /api/work-items`, `PUT /work-items/{id}` | `work.manage` | SA, DH, MG | scoped |
| `POST /api/work-items/{id}/review` | `work.verify` | SA, DH, MG | scoped, never own |
| `POST /api/work-items/{id}/progress`, `/submit` | in-service: assignee only | EM (own) | own |
| `GET /api/goals`, `/goals/{id}`, `POST /goals/{id}/updates` | sign-in; in-service | all | own / scoped |
| `POST /api/goals`, `PUT /goals/{id}`, `POST /goals/{id}/verify` | `goals.manage` | SA, DH, MG | scoped |
| `GET /api/evidence/snapshots/{id}`, `/evidence/recordings/{id}` | `evidence.view` | SA, AR | AR: assigned case only; audited `evidence.access` |
| `POST /api/attempts/{id}/recordings` | own attempt | — | disabled: 410 "Continuous recording is disabled" (S-010) |

Public (no sign-in): `POST /api/auth/login`, `/register`, `/verify-email`, `/activate`, `/forgot-password`,
`GET /api/auth/registration-options`, `/api/health`, `/api/time`. `/api/docs`, `/api/redoc` and `/api/openapi.json`
return 404 unless `ENABLE_API_DOCS=true` (S-013). Sign-in throttling (S-004, DB-backed, shared by all API processes):
10 attempts per minute per IP + e-mail, 30 failed sign-ins per 5 minutes per IP, 15-minute account cool-down after 10
failures in 15 minutes; 429 + `Retry-After`; an administrator can clear a lockout (audited `auth.lockout_clear`).
`POST /api/auth/logout` revokes every session of the user.

## 4. How to check a live installation

The defaults above can be changed per installation. To see the real current permissions, sign in as Super Admin and
open *Settings → General → Roles*, or call `GET /api/roles` (and `GET /api/permissions`). Permission tests for testers
are in `docs/HUMAN_TESTING_GUIDE.md` (D1-13, D3-10, D4-03, D4-04, D4-05).

## 5. Test accounts and measured endpoint matrix (3 Dec 2026)

A record of one measurement, on demo data that no longer ships with TALVO: these accounts do not exist in an
installation.

| # | Account | Role(s) | Department | Permissions (count) |
|---|---|---|---|---|
| 1 | `admin@itap.local` | Super Administrator (+ Employee) | — | 26 |
| 2 | (test account) | Administrator (`org_admin`) + Employee | Support | 14 |
| 3 | (test account) | Department Head + Employee | DevOps | 12 |
| 4 | (test account) | Department Head + Employee | Security | 12 |
| 5 | (test account) | Manager (`team_lead`) + Employee | QA | 8 |
| 6 | (test account) | Assessment Reviewer 1 (`exam_reviewer`) + Employee | DevOps | 3 |
| 7 | (test account) | Assessment Reviewer 2 (`exam_reviewer`) + Employee | Platform | 3 |
| 8 | (test account) | Assessment Manager + Employee | Platform | 6 |
| 9 | (test account) | Performance Reviewer + Employee | Platform | 5 |
| 10 | (test account) | Employee (user id 28) | QA | 0 |

Before the merge all ten accounts signed in with the intended roles (reviewers then had 4 permissions); after
migration 0009 the counts above were measured by permission code.

Measured on the merged code (gate stack; status code or row count). Columns: super | admin | headDev | headSec |
lead | rev1 | rev2 | amgr | prev | emp. "—" = not measured for that account.

| Endpoint | super | admin | headDev | headSec | lead | rev1 | rev2 | amgr | prev | emp |
|---|---|---|---|---|---|---|---|---|---|---|
| `/roles`, `/roles/1`, `/permissions`, `/roles/options` | 200 | 200 | 403 | 403 | 403 | 403 | 403 | 403 | 403 | 403 |
| `/assessments` | 11 | 11 | 3 | 3 | 3 | 0 | 0 | 11 | 11 | 403 |
| `/instances` | 75 | 75 | 20 | 8 | 21 | 0 | 0 | 75 | 75 | 403 |
| `/assessments/7` | — | — | — | — | 403 | 403 | 403 | — | — | — |
| `/employees`, `/dashboard/organization`, `/skills/matrix`, `/review-queue/workload` | — | — | — | — | — | 403 | 403 | — | — | — |
| `/review-queue` before assignment | — | — | — | — | — | 0 | 0 | — | — | — |
| `/reports/question_quality` | 385 | 385 | 151 | 106 | 403 | … | … | … | … | … |
| `/docs`, `/openapi.json` | 404 | 404 | 404 | 404 | 404 | 404 | 404 | 404 | 404 | 404 |

After assigning one case to each reviewer: own case 200, the other reviewer's case 403, guessed attempt id 403;
reassigning a case removes the old reviewer's access at once (same token 403). Snapshot evidence: only Super Admin and
the assigned reviewer get 200; every other account (both heads, manager, administrator, assessment manager, the exam
taker, unassigned reviewer) 403. The pre-merge six-role baseline and the full evidence are in
the reports of 3 Dec 2026, removed on 23 Dec 2026 and readable in Git history (`git show 97e0aea:<path>`).

Home pages and navigation: all ten accounts load their landing page with 0 responses ≥ 400 and no permission toasts
(reviewers land on `/admin/reviewer`, the employee on `/my`, all others on `/admin`); a sweep of 119 hub tabs over
the ten accounts found 0 issues. The reviewer's Assessments hub shows only *Examination monitoring* and *Evaluation*.


## Update 2026-12-14 (current head: migration 0024)

The table above was measured at migration 0009 and has not been regenerated. What changed since, from
`backend/app/core/permissions.py`:

**Roles added**

| Role (code) | Permissions | Scope |
| --- | --- | --- |
| Recruiter (`recruiter`) | `recruitment.manage`, `recruitment.review` | All job openings, candidates and applications. No employee data. |
| Hiring Manager (`hiring_manager`) | `recruitment.review` | Only the job openings they are the hiring manager of; may add reviews, scorecards and interviews there. |
| External Candidate (`candidate`) | none | Their own recruitment examination only. The server refuses every other endpoint. Given automatically; not assigned by hand. |

**Permissions added:** `employees.delete`, `integrity.view`, `integrity.manage`, `recruitment.manage`,
`recruitment.review`. The Administrator role also holds the two recruitment permissions.

**Corrections:** the Assessment Reviewer (`exam_reviewer`) is limited to the cases assigned to them; it is not an
organisation-wide role. Roles and permissions are edited under Settings → Roles & permissions. A role that holds
`questions.manage` or `assessments.manage` can see answer keys, so its people are never given an examination.

**Modules:** an employee may add a module for themselves (it waits for approval); only a Super Administrator can
delete (archive) a module.

## Added 24 Dec 2026: onboarding

| Permission | Meaning | Default roles |
|---|---|---|
| `onboarding.manage` | Upload resumes, import lists, review skills, submit, resend invitations | Super Administrator, Administrator, HR Manager |
| `onboarding.approve` | Approve, send back or reject a new employee | Super Administrator, Administrator, HR Manager |

**HR Manager** (`hr_manager`) is a new built-in role: `employees.view`, `employees.manage`, `registrations.approve`,
`onboarding.manage`, `onboarding.approve`, `reports.view`, for the whole organisation. It cannot open the question bank,
create examinations or see recruitment. With "A second person must approve" switched on, whoever submitted a record cannot approve it.

Resumes of candidates need `recruitment.manage`; a hiring manager (`recruitment.review`) can read them only for their own jobs.
Assessment rules need `assessments.manage`; the switches in the Automation Control Centre need `settings.manage`.

## Added 24 Dec 2026: two workspaces and access requests

The Internal and Recruitment workspaces are menus, not permissions: every page and API call still checks the permissions above. Somebody
with rights in one workspace only sees no switch.

`registrations.approve` opens Access requests (`/api/registrations*`), limited to the approver's departments. When no mail server is set
up, the approval answer contains the temporary password once, only for approvers who also have `employees.manage`, and it is audited as
`employee.temp_password_view`. `POST /api/attempts/{id}/heartbeat` is for the person taking that attempt only.

## Added 25 Dec 2026: enrollment, candidate sign-in, hiring

| Action | Who |
|---|---|
| Employee Enrollment (`/api/auth/enroll/*`) | anyone with an employee code; the account is made only after approval, or automatically if HR switched that on and the person is on the records |
| How candidates sign in (`PUT /api/recruitment/access-policy`) | `recruitment.manage` |
| Make a hired candidate an employee (`POST /api/recruitment/applications/{id}/employee`) | `employees.manage`; a recruiter without it does not see the button |
| Being examined | employees; people with an administrative role only when named or marked as taking part |
