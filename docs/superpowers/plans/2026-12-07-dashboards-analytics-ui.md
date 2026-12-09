# Dashboards, analytics, flagged activity and premium UI — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Employee dashboard about personal marks and growth, admin dashboard about the organisation with filters and
drill-down, an employee performance profile, a flagged-activity centre with New → Under review → Reviewed → Resolved,
and a premium UI refresh — all on real, scoped data.

**Architecture:** Extend existing services. New backend modules `reports/personal.py`, `reports/activity.py`,
`reports/org_analytics.py`, `integrity/stages.py`; new endpoints beside the existing `/my/*`, `/dashboard/*`,
`/security/*`, `/employees/*`. Frontend: theme tokens + shared dashboard kit (`components/dashboard/*`), then rebuilt
dashboard pages using recharts.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, pytest (SQLite); React 18, TypeScript, TanStack Query, recharts 2,
Tailwind, vitest.

**Spec:** `docs/superpowers/specs/2026-12-07-dashboards-analytics-ui-design.md`

## Global Constraints

- No dummy, sample or hard-coded numbers or series anywhere; no data → empty state.
- Employees: `/my/*` reads only `cu.id`; marks only from attempts where `result_visible(att, inst)` is true.
- Managers/heads: `scoped_user_ids(db, cu, "reports.view")`; a filter for a person outside scope returns 403.
- Incidents: `integrity/scope.py` `Scope` decides visibility; employees never receive evidence, severity or notes.
- Wording: "recorded event"; only reviewer decision `confirmed` is shown as "Confirmed violation".
- Stage rules exactly as the spec table; `resolved_at` keeps meaning "classified"; new `closed_at`/`closed_by`.
- Caps: employee charts newest 500 attempts; admin per-skill aggregation 5 000 results; lists paged (`PageParams`).
- Dates bucket in the organisation time zone (`module_exams.service.org_tz`).
- Palette: sidebar `#0b1026`→`#141a3a`, workspace `#f6f5fd`, accent indigo `#4f46e5`, violet `#7c3aed`, positive teal
  `#0d9488`, warning amber `#d97706`, critical red `#dc2626`; card radius 16 px; dark mode keeps working.
- No new npm or pip dependencies.
- Not a git repo: no commits; progress goes in the ledger.

## Review Focus

1. Employee whose newest result is still hidden (results released later, or manual integrity review) — must be absent
   from marks chart, KPIs, skills and monthly counts, and appear once released.
2. Manager passing `user_id`/`department_id` outside their scope to `/dashboard/analytics` or `/dashboard/activity` —
   403, never data; department head's KPI "departments" counts only their departments.
3. Results with `max_score == 0` or `percentage is None` — skipped from averages, no division errors, no NaN points.
4. Activity paging when several items share a timestamp — order `(at desc, kind, id desc)`, no duplicates or gaps
   across pages.
5. Day/month boundaries in the organisation time zone (IST): a submission at 00:30 IST on 1 Dec counts in December.

---

### Task 1: Review stages, Close action, richer security overview

**Files:**
- Create: `backend/app/modules/integrity/stages.py`, `backend/migrations/versions/0016_incident_close.py`,
  `backend/tests/test_flagged_activity.py`
- Modify: `backend/app/models/assessments.py` (ProctoringEvent), `integrity/service.py` (`incidents_out`, `overview`,
  `list_incidents`), `integrity/router.py`, `integrity/schemas.py`

**Interfaces:**
- Produces: `stage_of(ev: ProctoringEvent, queue_assigned: bool) -> Literal["new","under_review","reviewed","resolved"]`;
  `OUTCOME = {"false_positive": "No issue", "technical_issue": "Technical problem", "confirmed": "Confirmed violation"}`;
  `queue_assigned_attempts(db, attempt_ids) -> set[int]`; incident rows gain `stage`, `outcome`, `closed_at`;
  `GET /security/overview` gains `stages: {new, under_review, reviewed, resolved}`, `total`, `high` and accepts
  `event_type, severity, assessment_id, user_id`; `GET /security/incidents?stage=` filter;
  `POST /security/incidents/{id}/close` (perms `integrity.manage` or `exams.review`, `_can_act`) → incident row.

- [ ] **Step 1: Write failing tests** (reuse `world` and `_ev` from `tests/test_integrity_api.py` by import)
  - `test_stage_new_then_under_review_on_assignment` — fresh tab_switch → `stage == "new"`; after `/assign` →
    `"under_review"`; escalated → `"under_review"`.
  - `test_queue_assignment_also_counts_as_under_review` — assign the attempt's ReviewQueueItem → `"under_review"`.
  - `test_classify_is_reviewed_and_close_is_resolved` — `/resolve` false_positive → `stage "reviewed"`, `outcome "No issue"`;
    `/close` → `"resolved"`, audit row `incident.close`; close on a pending incident → 409; employee → 403.
  - `test_overview_stage_counts_and_filters` — counts per stage sum to `total`; `event_type=tab_switch` and
    `severity=high` narrow counts; head of Alpha sees only Alpha's events.
  - `test_reviewer_closes_only_assigned_cases` — reviewer on unassigned case → 403/404.
- [ ] **Step 2: Run** `pytest tests/test_flagged_activity.py -q` — Expected: FAIL (no `stage` key / 404 on `/close`).
- [ ] **Step 3: Implement** migration 0016 (`closed_at` timestamptz null, `closed_by` FK users null; back up DB first on
  deploy), model columns, `stages.py`, service/router changes. Close sets `closed_at/closed_by`, audits, commits.
- [ ] **Step 4: Run** the new file plus `tests/test_integrity_api.py tests/test_reviewer_scope.py` — Expected: PASS.

### Task 2: Personal performance endpoints and flag notices

**Files:**
- Create: `backend/app/modules/reports/personal.py`, `backend/tests/test_personal_dashboard.py`
- Modify: `backend/app/modules/reports/router.py`

**Interfaces:**
- Consumes: `result_visible` (evaluation/service.py), `stage_of`, `OUTCOME`, `engine.is_incident`.
- Produces:
  - `GET /my/performance/marks?start&end` → `{points:[{attempt_id, assessment_id, assessment, at, score, max_score,
    percent, passed, pass_percent}], average: float|None, best: float|None, change: float|None}` (oldest→newest;
    change = mean of newest half − mean of oldest half, None under 2 points).
  - `GET /my/performance/skills?start&end` → `[{skill_id, skill, latest, first, change, attempts,
    series:[{month, percent}]}]` sorted by latest desc.
  - `GET /my/performance/monthly?months=6` → `[{month, completed, passed, pass_rate}]` (months with zero included).
  - `GET /my/performance/summary` → `{total_assessments, average_marks, average_percent, highest_percent, passed,
    failed, pending_assessments, completed_modules, total_modules, skill_progress}`.
  - `GET /my/flags` → `[{attempt_id, assessment, at, events, stage, outcome_text|None, auto_submitted: bool}]`.

- [ ] **Step 1: Failing tests**
  - `test_marks_points_only_visible_results` — two attempts, second with `result_policy="manual"` unreleased → 1 point;
    release → 2 points; values equal `EvaluationResult.score/max_score/percentage`.
  - `test_marks_skip_zero_max_and_null_percent` — no NaN, average over valid points only.
  - `test_marks_date_filter_uses_org_timezone` — submission 2026-12-01 00:30 IST included with `start=2026-12-01`.
  - `test_skills_series_and_change` — first 0 %, latest 100 % → change 100, two monthly points.
  - `test_monthly_counts_include_empty_months` — 6 rows, zeros where nothing happened.
  - `test_summary_matches_points` — totals match marks endpoint; pending counts open instances not attempted.
  - `test_flags_notice_simple_and_own_only` — tab_switch during own attempt → one notice `stage "new"`, no `severity`,
    no `notes` keys; other employee sees `[]`; grace-only event not listed; after confirm + close →
    `outcome_text == "Reviewed — a policy issue was confirmed"`.
- [ ] **Step 2: Run** — Expected: FAIL (404).
- [ ] **Step 3: Implement** in `personal.py`; router entries with `get_current_user`.
- [ ] **Step 4: Run** new file + `tests/test_dashboards_v2.py` — Expected: PASS.

### Task 3: Activity feeds

**Files:**
- Create: `backend/app/modules/reports/activity.py`, `backend/tests/test_activity_feed.py`
- Modify: `backend/app/modules/reports/router.py`

**Interfaces:**
- Produces: `Item = {kind, at, title, subtitle, link, user_id?, user?}`; kinds: `module_assigned, material_updated,
  assessment_scheduled, attempt_started, attempt_submitted, auto_submitted, result_published, score_updated,
  module_started, module_completed, module_passed, feedback, incident_note`.
  - `GET /my/activity?page&page_size` → paged envelope, own items only, no `incident_note`.
  - `GET /dashboard/activity?start&end&department_id&designation_id&user_id&module_id&assessment_id&kind&page&page_size`
    → scoped; `incident_note` only within incident `Scope`.
  - Ordering `(at desc, kind, id desc)`; each source queried with `LIMIT offset+page_size` then merged.

- [ ] **Step 1: Failing tests**
  - `test_my_activity_shows_own_lifecycle` — assign module, schedule exam, start, submit, release → kinds in order newest
    first; another employee's events absent.
  - `test_my_activity_hides_incident_notes` — note added on own incident → not in `/my/activity`.
  - `test_org_activity_scoped_and_filtered` — head of Alpha sees only Alpha; `user_id` of Beta → 403; `kind` filter.
  - `test_activity_paging_stable_with_equal_timestamps` — 25 items same `at`, page_size 10 → 3 pages, 25 unique ids.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** `activity.py` (one function per source returning `Item` rows, merge + slice).
- [ ] **Step 4: Run** — Expected: PASS.

### Task 4: Organisation analytics

**Files:**
- Create: `backend/app/modules/reports/org_analytics.py`, `backend/tests/test_org_analytics.py`
- Modify: `backend/app/modules/reports/router.py`

**Interfaces:**
- Produces `GET /dashboard/analytics?start&end&department_id&designation_id&user_id&module_id&assessment_id`
  (perms as `/dashboard/overview`) →
  `{scope, filters, kpis:{employees, active_employees, departments, modules, scheduled, completed, average_percent,
  pending_reviews, new_flags}, trend:[{month, average_percent, pass_percent, attempts}], departments:[{id, name,
  average_percent, attempts, pass_rate}], employees:{top:[…], needs_improvement:[…]} (each {user_id, name,
  average_percent, attempts}), participation:[{month, invited, attempted, rate}], pass_fail:{passed, failed},
  modules:[{module_id, name, assigned, completed, rate}], skills:[{skill_id, skill, average_percent, results}],
  heatmap:[{date, count}], target_percent}`.
  - `module_id` narrows to assessments whose `settings.module_ids` include it and to that module's learners.

- [ ] **Step 1: Failing tests**
  - `test_analytics_numbers_match_records` — 3 employees, known scores → `average_percent`, `pass_fail`, department
    averages exact.
  - `test_analytics_filters_change_every_series` — `department_id` narrows kpis, trend, employees, skills.
  - `test_analytics_scope_for_department_head` — head sees only own department; `user_id` outside → 403.
  - `test_analytics_empty_is_empty` — new org → all lists `[]`, averages `None`, no fabricated months.
  - `test_analytics_module_filter` — only that module's assessments and learners.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** with SQL aggregates (`func.avg`, `group_by`) and Python for `per_skill` (cap 5 000).
- [ ] **Step 4: Run** new file + `tests/test_dashboard_kpis.py tests/test_dashboards_v2.py` — Expected: PASS.

### Task 5: Employee performance profile endpoint

**Files:**
- Create: `backend/tests/test_employee_performance.py`
- Modify: `backend/app/modules/reports/personal.py` (shared builders take `user_id`), `employees/router.py`

**Interfaces:**
- Produces `GET /employees/{id}/performance` (perm `reports.view` or `employees.view`, `ensure_can_manage_user`) →
  `{user, summary, marks, skills, monthly, modules:[{module_id, name, percent, status, passed}], activity:[…first 20],
  flags: [...]|None, feedback:[{at, by, text, source}]}`; `flags` only when the viewer has `integrity.view` and the
  person is in incident scope (full rows with stage/outcome/severity, no evidence). Admin view counts all evaluated
  results (not only released).
- [ ] **Step 1: Failing tests** — `test_profile_for_admin_has_all_sections`, `test_profile_out_of_scope_403`,
  `test_profile_flags_hidden_without_integrity_view`, `test_profile_counts_unreleased_for_admin`.
- [ ] **Step 2–4:** run (FAIL) → implement → run (PASS).

### Task 6: Theme and shared dashboard kit (frontend)

**Files:**
- Modify: `frontend/src/styles/index.css`, `frontend/tailwind.config.cjs`, `components/layout/*` (sidebar/shell),
  `components/ui` (Card, StatCard, Table header, PageHeader, EmptyState, Skeleton), `components/charts/index.tsx`
- Create: `frontend/src/components/dashboard/{KpiTile.tsx, ChartCard.tsx, FilterBar.tsx, RangeChips.tsx, csv.ts,
  csv.test.ts, useUrlFilters.ts, useUrlFilters.test.ts, MarksChart.tsx, DonutCard.tsx, SkillBars.tsx}`

**Interfaces:**
- `toCsv(rows: Record<string, unknown>[], columns?: string[]): string` (RFC 4180 quoting, `=+-@` prefixed with `'`);
  `downloadCsv(name, rows)`.
- `useUrlFilters<T extends Record<string,string|undefined>>(keys: (keyof T)[]): [T, (patch: Partial<T>) => void]`.
- `rangeFor(kind: "week"|"month"|"quarter"|"custom", today: Date, custom?) => {start: string, end: string}`.
- `<ChartCard title subtitle? actions? csv?={rows,name} loading? empty? emptyText?>`; `<KpiTile icon label value
  delta? tone href?>`; `<MarksChart points average onPointClick>` (line, dashed stepped target from `pass_percent`,
  dashed average, tooltip with assessment/date/marks/max/%).
- [ ] **Step 1: Failing vitest** — csv quoting + formula guard; `rangeFor` week/month boundaries; `useUrlFilters`
  reads and writes search params (pure helper `parseFilters/serializeFilters` tested).
- [ ] **Step 2: Run** `npx vitest run src/components/dashboard` — Expected: FAIL.
- [ ] **Step 3: Implement** tokens (palette from Global Constraints; light + dark), sidebar gradient and grouped nav
  styling, card radius/shadow, skeletons, kit components.
- [ ] **Step 4: Run** vitest + `npx tsc --noEmit -p .` — Expected: PASS / clean.

### Task 7: Employee dashboard

**Files:** Modify `frontend/src/features/dashboard/EmployeeDashboard.tsx`; Create
`frontend/src/features/dashboard/personal.ts` (+ `personal.test.ts`)

**Interfaces:** `personalApi` for Task 2/3 endpoints; `trendLabel(change: number|null): string`;
`flagNoticeText(n): string` ("2 events were recorded during Weekly check — under review").
- Layout per spec: greeting + RangeChips; 7 KpiTiles; MarksChart (click → `/my/results/:attemptId`) + SkillBars
  (strongest/weakest chips); learning DonutCard (assigned/in progress/completed, pending topics), monthly completion &
  pass-rate bars, upcoming assessments; recent activity list (Load more) + flag notices.
- [ ] Steps: failing vitest for helpers → implement → vitest + tsc pass.

### Task 8: Admin dashboard

**Files:** Modify `frontend/src/features/dashboard/AdminDashboard.tsx` (KpiBoard kept only if still used elsewhere);
Create `frontend/src/features/dashboard/orgAnalytics.ts` (+ test)
- FilterBar (date range, department, designation, employee, module, assessment) synced to URL; 9 KpiTiles linking to
  their lists (employees, modules, schedule, results, review desk, flagged-activity centre with `stage=new`); charts:
  trend line (avg + pass % + target), department bars (click → `/admin/departments/:id`), employee top/needs-improvement
  bars (click → `/admin/employees/:id?tab=performance`), participation area, pass/fail doughnut, module completion bars
  (click → module page), skill horizontal bars, `ActivityHeatmap`; each ChartCard exports CSV.
- [ ] Steps: failing vitest for `orgAnalytics.ts` (query-string builder, top/bottom split guard) → implement → pass.

### Task 9: Employee profile performance section

**Files:** Modify `frontend/src/features/employees/EmployeeDetail.tsx`; Create
`frontend/src/features/employees/PerformanceSection.tsx`
- Tabs "Profile | Performance" (`?tab=performance`); Performance: KPIs, MarksChart (click → `/admin/attempts/:id`),
  skills, month-vs-month, modules, activity, flags table (if returned, rows link to incident), feedback.
- [ ] Steps: tsc + vitest pass; existing employee tests unaffected.

### Task 10: Flagged-activity centre

**Files:** Modify `frontend/src/features/security/Incidents.tsx`, `SecurityDashboard.tsx`, `IncidentCase.tsx`,
`features/security/api.ts`, `helpers.ts` (+ `helpers.test.ts`); `features/dashboard/ReviewerDashboard.tsx` (link)
- Stage tabs (All / New / Under review / Reviewed / Resolved) with counts; KpiTiles (total, new, under review,
  resolved, high severity); filters incl. event type; table columns event type, employee, assessment, date, severity,
  stage, outcome; "Close" button on reviewed cases in IncidentCase; "Activity" tab with `/dashboard/activity`.
- `stageLabel(stage)`, `stageTone(stage)` helpers tested.
- [ ] Steps: failing helper tests → implement → vitest + tsc pass.

### Task 11: UI refresh on shared screens and responsiveness

**Files:** shared components touched in Task 6 plus pages with the heaviest hard-coded colours on the main journeys
(module cards, assessment pages, tables, filters, empty/loading states, toasts).
- Convert hard-coded emerald → teal tokens and status colours to semantic tokens on touched pages; check 375 / 768 /
  1280 px layouts (grid collapse, sidebar drawer, table horizontal scroll).
- [ ] Steps: tsc + full vitest + `npm run build` pass.

### Task 12: Verification, review, docs

- [ ] Full backend suite in background; ruff; tsc; vitest; `npm run build`.
- [ ] Final whole-change review (fresh reviewer, most capable model) with this plan's Review Focus; one fix pass with
  RED→GREEN tests.
- [ ] Browser check only if the owner approves deploying (backup DB → docker build/up incl. migration 0016 → walk
  employee, admin, head, reviewer views at desktop/tablet/mobile); otherwise record as not run.
- [ ] Update `docs/TEST_RESULTS.md` (section "Dashboards, analytics, flagged activity and UI") and
  `docs/DEFECT_REGISTER.md` with real results.
