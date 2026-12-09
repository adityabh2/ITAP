# Manage page: user-wise analytics, flagged activity and full-system test — design

Date: 8 Dec 2026. Source: the owner's brief "ITAP – New build: complete UI redesign, Manage page, analytics & full
system testing". Builds on the 7 Dec dashboards (`2026-12-07-dashboards-analytics-ui-design.md`) and the 8 Dec admin UI /
bulk questions work (`2026-12-08-admin-ui-bulk-questions-design.md`).

## Intent

The administrator's home ("Manage") becomes the one place to see how people are doing and what needs review: figures,
charts, a user-wise marks table and flagged activity, all driven by the same filters and real records. No separate
analytics page. Everything else in the brief is verified end to end, defects fixed, and the results recorded honestly.

## What already exists (verify, do not rebuild)

Unified navigation (no My Space / Manage switch); Question Bank select-all and bulk actions; simplified forms with
More details, searchable pickers, inline validation and the unsaved-changes guard; real-data admin and employee
dashboards; employee profile Performance tab; flagged-activity centre with New → Under review → Reviewed → Resolved,
evidence viewer, notes, assign and close.

## Decisions (owner)

- "Manage" is the admin Dashboard at `/admin` (the landing page); its nav label becomes **Manage**.
- Layout **B**: header and shared filters, KPI row, then three tabs — **Overview** (charts) · **People** (user-wise
  table) · **Flagged activity** (inline review table). Filters and KPIs apply to all three tabs; the active tab and
  filters live in the URL so a link reproduces the view.
- Proctored-mode checks with a real camera and microphone are BLOCKED in the agent's browser (devices denied) and are
  left for the owner. Destructive tests run only on the isolated preview database (`.superpowers/preview/`).

## 1. KPI row (7 cards)

Total employees · Active employees · Average marks (avg %, with obtained marks as hint) · Assessments completed ·
Pending assessments (assigned, window not closed, no submitted attempt) · Total flags · New flags. Flag cards only with
`integrity.view`. Each card shows the value, a short label and the change against the previous period of equal length
(`▲ 4.2 pts` / `▼ 3`), or nothing when there is no previous data. Clicking a card opens the matching tab and filter:
employees/active → People; average/completed/pending → People sorted or filtered accordingly; flags → Flagged
activity (new → stage=new).

## 2. Overview tab — four charts (two columns ≥ lg, one column below)

1. **User-wise performance** — horizontal bars of employees' average, switch Marks | %, Highest | Lowest; a "Compare"
   picker (up to 5 employees) switches to a line chart of their results over time.
2. **Assessment performance** — average % and completed count over time, Weekly | Monthly switch (combo: bars =
   completed, line = average).
3. **Flagged activity** — stacked bars by stage (New, Under review, Reviewed, Resolved) per department, a "By employee"
   switch (top 10), and a high-severity count; hidden without `integrity.view`.
4. **Department performance** — department average bars with pass/fail split and completion rate (completed ÷
   assigned) in the tooltip; clicking opens the department.

Tooltips, legends and CSV on each; clicking an employee bar opens the employee profile.

## 3. People tab — user-wise table (server-side)

`GET /dashboard/people` (new): one row per employee in scope with employee (name, code), department, assessments
(completed / assigned), average marks (obtained of max), average %, latest score, flags (total / new; null without
`integrity.view`), progress (modules completed / assigned), last activity. Search (name, code, e-mail), filters
(department, designation, assessment, date range), sort (name, avg marks, avg %, latest, flags, progress, last
activity), server pagination (25/50/100), CSV export of the filtered set (`format=csv`, cap 5,000). Row → employee
profile Performance tab.

## 4. Flagged activity tab

Inline table reusing `GET /security/incidents` (employee, assessment, event type, severity, time, stage, reviewer),
filtered by the shared filters; stage chips New / Under review / Reviewed / Resolved. A row opens a side drawer with
the existing case view (evidence for those allowed, notes, decision, assign, close). Wording stays neutral: events are
"flagged activity", never "cheating".

## 5. Backend

- Extend `/dashboard/analytics` with `previous` KPIs, `total_flags`, `pending_assessments`, `trend` granularity
  (`week|month`), `flags` breakdown (by stage, by department, by employee top 10, high severity) — only with
  `integrity.view`, and department completion rate.
- New `/dashboard/people` (JSON page or CSV) and `/dashboard/compare?user_ids=` (per-employee result series, ≤ 5).
- Same scope rules as today: department heads/managers see their team; employees get 403; out-of-scope filters 403.
- No correct answers or restricted evidence in any of these responses. Indexed queries, aggregated in SQL where
  practical.

## 6. Employee detail and employee dashboard

Already present; gaps to close if found during testing: assessment history with marks, reviewer comments, flag review
history and recent activity on the profile; highest score, passed vs pending and completed modules on the employee
dashboard.

## 7. Testing and reports

Backend tests for every new figure (numbers match records, filters, scope, 403, previous period, CSV, pagination);
frontend unit tests for helpers; full suites, tsc, build; browser walkthrough on the preview stack for every area in
the brief that can run there. Reports: `TEST_RESULTS.md`, `DEFECT_REGISTER.md`, `SECURITY_ACCEPTANCE_REPORT.md`,
`USER_ANALYTICS_TEST_REPORT.md` (new), `ROLE_PERMISSION_MATRIX.md`; PASS / FAIL / BLOCKED only from executed runs.

## Non-goals

No new roles or permissions; no hard delete; no change to the proctoring policy; no production database changes.

## Left to the builder

Chart library choices within recharts, exact colours from the existing tokens, query shapes, and test file layout.
