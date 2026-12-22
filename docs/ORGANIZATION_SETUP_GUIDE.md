# Organisation setup guide

How a new administrator sets up TALVO: organisation, departments, designations and people, on as few screens
as possible. Everything below is backed by the real API and permission checks; every change is audited.

## Screens

| Path | What it is | Who sees it |
|---|---|---|
| `/admin/setup` | **Quick setup** — one page: organisation name, departments (+ their designations), add employees, Done | `org.manage` or `settings.manage` |
| `/admin/people/employees` | Employee list, Add employee, Bulk import tab, Registrations tab | `employees.view` / `employees.manage` |
| `/admin/people/structure` | Read-only tree: Organisation → Department → Designations → employee count (expand to names); head / manager select per department | `employees.view` (scoped); selects need `departments.manage` |
| `/admin/employees/:id` | Employee profile (existing page): modules, exams, results, skills; resend / cancel invitation, deactivate / reactivate | `employees.view` (scoped) |
| `/admin` | Dashboard. While departments, people, heads, skills or assessments are missing, a setup checklist links to `/admin/setup` (skills / assessments link to their own pages). An empty organisation shows only the checklist. | dashboard users with a setup permission |

## Quick setup (`/admin/setup`)

1. **Organisation** — only the name is required. Time zone (default `Asia/Kolkata`) is under *More details*.
   Saved with `PUT /organization` (`org.manage`). The API also accepts optional `date_format`, `time_format`,
   `working_days`, `contact_email`, `contact_phone`, `website`, `address` (migration `0010`), not shown during setup.
2. **Departments** — type a *Department name*, press Enter or *Add Department*. Each department has *Edit*
   (rename) and *Deactivate* (members and history are kept). Under each department, type a designation and press
   Enter to add it there. Department names are unique (case-insensitive, `409`).
3. **Employees** — the Add employee form (below) and a short *Recently added* list. *Bulk import from a
   spreadsheet* links to the Import tab.
4. **Done** — records the finish (`POST /organization/setup-complete`, `org.manage`, audited; needs at least one
   department) and opens the dashboard. You can come back at any time.

Progress is derived from data (`GET /organization/setup-status`): counts, departments without a head, people without
department / designation / manager, role distribution, whether outgoing e-mail is configured.

## Designations

Designations belong to the organisation and are linked to one or more departments.
`POST /departments/{id}/designations {name}` (`designations.manage`) creates the designation, or links the existing
designation of that name to the department; `409` if the department already has it; `422` for an inactive
department. The full designation editor (description, competencies) stays at `/admin/people/designations`.

## Add employee (setup page and People page)

Required: **Employee code, Employee name, Email ID, Department, Designation**. The designation dropdown lists only the
selected department's designations and has **+ New designation** inline. Role is *Employee*. *More details*: joining
date, manager, phone, extra roles (only for `roles.manage`; Super Administrator only for a Super Administrator) and
*Send invitation e-mail* (on by default when SMTP is configured).

Server checks (`POST /employees`, `employees.manage`): duplicate e-mail → `409` (shown as "E-mail already registered"
or "Already invited" — a second account is never created), duplicate code → `409` ("Code already in use"), a newly
chosen designation not linked to the department → `422`, unknown manager or a circular reporting line → `422`.

## Employee list and invitations

Columns: Employee code · Name · Email · Department · Designation · Status, with search, department and designation
filters, sorting and server pagination in the URL. Click a row for the profile. Status: *Invited* (open activation
link), *Pending activation* (no open link: not sent, expired or cancelled), *Active*, *Deactivated*.
Endpoints: `POST /employees/{id}/resend-invite`, `/cancel-invite` (new), `/deactivate`, `/reactivate` — all
`employees.manage`, audited.

## Bulk import

Import tab: download the template (`GET /employees/import/template`), upload CSV/XLSX, **Check file**
(`POST /employees/import?dry_run=true`, writes nothing), then **Import N ready rows** (`dry_run=false`) and download
the created / failed report. Columns: `full_name, email, employee_code, department, designation, manager_email,
joining_date, roles`. Per-row checks: required name / valid e-mail, duplicate e-mail or code (in file or existing),
unknown or inactive department / designation (name or code), date not `YYYY-MM-DD`, unknown role or a role you may not
grant, manager neither an existing user nor a row in the file, reporting to oneself, circular manager chains in the
file. Managers in the file are created before their reports. Max 2,000 rows.

## Department heads, managers and reporting lines

Head and manager: selects on `/admin/people/structure` (`PUT /departments/{id}/leadership`, `departments.manage`;
must be an active or invited account). Reporting manager: employee profile or More details. A reporting line that
loops back is rejected with `422 Circular reporting line: …`. A department's parent (optional, API / Departments tab)
cannot be itself or a sub-department (`422`). Department and designation codes are optional, unique, upper-cased.

`POST /employees/{id}/move/preview` and `/move` (backend only, `employees.manage`, audited as `employee.move`) show and
apply a department / designation / manager change without altering past results; the UI no longer exposes them.

## Scope rules (unchanged)

Department heads and managers see only their departments and reports (also in the structure view). Assessment
Reviewers have no directory access (D-009): `/organization/structure` and `/employees` return `403`.
