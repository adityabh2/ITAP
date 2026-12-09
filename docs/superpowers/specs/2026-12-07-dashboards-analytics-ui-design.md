# Dashboards, analytics, flagged activity and premium UI — design

Date: 7 Dec 2026. Owner's specs: "Complete module workflow, performance dashboard & UI improvement" and "New build: premium
UI, advanced charts & dashboard redesign", plus a reference screenshot (navy sidebar, lavender workspace, coloured KPI
tiles, performance line with target line, skill bars, learning doughnut, recent activity, results bars).

## Intent

ITAP becomes one connected learning → assessment → performance product that looks like a premium SaaS tool.
Employees open a dashboard about **their own marks and growth**; administrators open a dashboard about **the organisation
and flagged activity**. Every number and chart comes from real records, respects who may see what, and clicks through
to the record behind it.

## Goals

1. **Employee dashboard (personal marks and growth)** — KPI tiles; marks-per-assessment line chart (marks, max marks,
   %, average and target reference lines, week / month / custom range, click → result); skill-wise horizontal bars with
   strongest/weakest and change over time; learning doughnut (assigned / in progress / completed) with pending topics;
   monthly completion + pass-rate chart; recent activity; upcoming assessments; a simple flag notice.
2. **Admin dashboard (organisation)** — KPI tiles (employees, active employees, departments, modules, scheduled,
   completed, organisation average, pending reviews, new flagged activities); one filter bar (date range, department,
   designation, employee, module, assessment) driving every chart: organisation trend, department comparison,
   employee comparison (top performers / needs improvement), monthly participation, pass/fail doughnut, module
   completion, skill distribution, assessment activity heatmap. Cards and data points drill down.
3. **Employee performance profile** — on the existing employee page, a "Performance" section: assessment history
   (marks, %, pass, link to result), score trend, skill-wise performance, month-vs-month, modules and learning
   progress, recent activity, flagged history and reviewer feedback (only for viewers allowed to review incidents).
4. **Activity & flagged activity centre** — one screen for authorised admins/reviewers: counts (total, new, under
   review, reviewed, resolved, high severity), filters (employee, department, assessment, event type, severity, status,
   date), table with event type / employee / assessment / date / severity / stage, open → existing incident case with
   evidence, notes, decision and history. Plus an organisation activity feed (scheduled, started, submitted, results,
   module assigned/completed, progress) with the same filters.
5. **Premium UI refresh across all roles** — palette, sidebar, page headers, cards, tables, filters, dialogs, toasts,
   skeleton loaders, empty states, chart styling, responsive at mobile / tablet / desktop.

## Non-goals

- No new analytics database or warehouse; no new charting library (recharts is already in use).
- No gamification that isn't backed by data (the screenshot's "Achievements" and "Level up" promo are not copied).
- No change to scoring, proctoring detection, exam runner behaviour or the incident decision rules.
- Sections 1–3 of the first spec (module creation, workflow, assessment defaults) shipped in the previous round; only
  gaps found while building dashboards are fixed.

## Anti-goals (failure even if it "works")

- Any dummy, sample or hard-coded number or series. Empty data shows an empty state, never a placeholder chart.
- An employee seeing another person's data, evidence, reviewer notes or severity; a manager seeing outside their scope;
  a reviewer seeing cases not assigned to them.
- A detected event presented as cheating. Wording is always "recorded event"; only a reviewer's "confirmed" decision
  is called a policy violation.
- Breaking existing screens, exports or tests while restyling.

## Constraints

- Existing permissions are the source of truth: `scoped_user_ids(db, cu, "reports.view")` for analytics,
  `integrity/scope.py` for incidents, `/my/*` endpoints only ever read `cu.id`.
- Marks only count results visible to the employee (`result_visible`) on employee screens; admins see all evaluated.
- Historical results are kept regardless of module or assignment changes (they are read from attempts/results).
- Large histories: server-side pagination (page + page_size, existing `PageParams`) for activity and incident lists;
  chart endpoints aggregate in SQL and cap series length.
- Dark mode exists and must keep working.

## Approaches considered

1. **Extend the existing services (chosen).** Keep `/dashboard/*`, `/security/*`, `/my/*`; add focused endpoints and a
   shared filter set. Least rewrite, reuses tested scope and score logic.
2. New `/analytics` layer with one query object for every chart. Cleaner long term but duplicates tested logic and
   creates two places where numbers can disagree.

Activity feed: **built on read from existing records (chosen)** — shows history from day one, no new writes, paged by
time — versus a new activity table (empty for the past, every writer must remember to log).

Visual refresh: **token-first (chosen)** — move the palette into CSS variables / Tailwind tokens and restyle shared
components (shell, Card, StatCard, Table, filters, charts) so every page shifts together; individual hard-coded
colours are converted on the pages being rebuilt, not all ~550 at once.

## Decisions taken with the owner

- Employees get a **simple flag notice** only: "N events were recorded during <assessment> — <stage>". No evidence,
  no severity, no reviewer notes. Once reviewed the notice says "Reviewed — no action needed" or
  "Reviewed — a policy issue was confirmed" (outcome only).
- Reference look: the owner's screenshot (navy sidebar, lavender workspace, tinted KPI tiles, trend line with dashed
  target, skill bars, learning doughnut, recent activity, results bars), without its "Achievements" / "Level up" promo.
- Order of work: employee dashboard → admin dashboard + employee profile → flagged-activity centre → UI refresh
  (shell and shared components first; the refresh is applied to each new screen as it is built).

## Design

### Review stages (flagged activity)

Existing incident statuses stay as stored. Note: `ProctoringEvent.resolved_at/resolved_by` and
`POST /security/incidents/{id}/resolve` already exist and mean "classified". A displayed **stage** is derived, plus one
new step (builder-check answers, my calls):

| Stage | Rule |
|---|---|
| New | status `pending`, and neither the event (`assigned_to`) nor its attempt's review-queue item is assigned |
| Under review | status `pending` and either of those is assigned, or status `escalated` |
| Reviewed | classified (`false_positive` / `technical_issue` / `confirmed`; existing `resolved_at` set), not closed |
| Resolved | **closed**: new nullable `closed_at` + `closed_by` (migration 0016), set by `POST /security/incidents/{id}/close` |

"Close" is a reviewer action on a reviewed incident (audited; follow-up done). Reopening is not in scope.

**Grain** (my call): the centre's counts, tabs and table are per event (as stored today). The employee notice is per
attempt: its stage is the least advanced stage among that attempt's events; its outcome, once every event is
classified, is "a policy issue was confirmed" if any event is confirmed, otherwise "no action needed".

**What employees are told about** (my call): only events that count as incidents (`engine.is_incident`, so not grace-
period or info-only rows), from the moment they are recorded ("recorded — under review"). Auto-submission by a
security rule is always shown. Outcome labels: false positive → "No issue",
technical issue → "Technical problem", confirmed → "Confirmed violation". Auto-submit by a security rule appears as its
own row type ("Submitted automatically by a security rule") from `Attempt.submit_reason = "violation"`.

### New / extended endpoints

- `GET /my/performance/marks?start&end` — one point per evaluated, visible attempt: attempt id, assessment, date,
  score, max, %, passed; plus average and the target (the assessment's pass %, or 70 when mixed).
- `GET /my/performance/skills?start&end` — per skill: latest %, first %, change, attempts counted; series per month.
- `GET /my/performance/monthly?months=6` — completed and passed per month.
- `GET /my/activity?page` — the employee's own feed.
- `GET /my/flags` — the simple notices.
- `GET /dashboard/analytics?start&end&department_id&designation_id&user_id&module_id&assessment_id` — KPIs and all admin
  series in one response, scope applied first.
- `GET /dashboard/activity?…filters…&page` — organisation feed (scoped).
- `GET /security/overview` gains counts per stage + high severity, and the same filters as the list.
- `GET /employees/{id}/performance` — the profile section (scoped; flags only with incident permission).
- `POST /security/incidents/{id}/close` (new; the existing `/resolve` keeps meaning "classify").

Activity sources: module assignment (assigned), learning material uploaded/replaced (only modules the viewer can
read), assessment instance published/opened (scheduled), attempt started / submitted / auto-submitted, result released
or adjusted, module milestones only (started reading, completed, passed — never each section reached), reviewer
feedback. Employees' feedback items are performance-review comments already shared with them — never incident notes.
The organisation feed (admins/reviewers) also includes incident notes within the viewer's incident scope. Each item:
type, at, title, link.

**Visible results in charts** (my call): employee charts filter in Python with `result_visible()` over a date-bounded
set capped at the newest 500 attempts; admin charts read all evaluated results and aggregate in SQL where possible
(per-skill data from the `per_skill` JSON is aggregated in Python over the filtered, capped set of 5 000 results).

**Target line** (my call): employee chart draws each point's own pass % as a stepped dashed line, plus the average
line; the organisation trend uses the average pass % of the assessments in the filtered range.

**Who gets which dashboard** (my call): employees → employee dashboard; admins, department heads and managers → the
admin dashboard, scoped (`scoped_user_ids`; KPIs such as departments and pending reviews count only within scope);
the existing reviewer dashboard stays and links to the flagged-activity centre, which shows only their assigned cases.

### Screens

- **Employee dashboard** (`EmployeeDashboard.tsx`, rebuilt): greeting + date-range chips; 7 KPI tiles; row 1 marks line
  chart (2/3) + skill bars (1/3); row 2 learning doughnut, monthly completion/pass chart, upcoming assessments; row 3
  recent activity + flag notices. Every tile/point links to its page.
- **Admin dashboard** (`AdminDashboard.tsx`, rebuilt): sticky filter bar with URL-synced filters; 9 KPI tiles; grid of
  charts listed in Goals; each chart card has title, subtitle, legend, empty state and "Export CSV".
- **Employee profile**: new "Performance" tab/section on `EmployeeDetail.tsx`.
- **Flagged activity centre**: rebuild `SecurityDashboard`/`Incidents` list into one page with stage tabs, KPI tiles,
  filter bar incl. event type, and an "Activity" tab for the organisation feed.

### Visual system

Midnight navy sidebar (`#0b1026`→`#141a3a` gradient), soft lavender workspace (`#f6f5fd`), white cards with 16 px
radius and soft shadow, indigo `#4f46e5` / violet `#7c3aed` accents, teal `#0d9488` positive, amber `#d97706` warning,
red `#dc2626` critical. KPI tiles: tinted icon square + value + delta chip. Charts: shared tooltip card, gradient area
fills, dashed reference lines, rounded bars, consistent series colours (`--c1…`). Skeleton loaders replace spinners on
dashboards; empty states explain what will appear and why. Typography stays Inter / Plus Jakarta Sans.

## Left to the builder

Exact component split, chart heights, which existing chart helpers to reuse or extend, CSV export implementation
(client-side from the data already loaded), query shapes, and test layout — following the project's existing patterns.
