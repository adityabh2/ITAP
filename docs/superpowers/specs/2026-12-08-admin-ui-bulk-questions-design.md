# Admin UI redesign, Question Bank bulk actions and simplified navigation — design

Date: 8 Dec 2026. Source: the owner's brief "ITAP – Premium Admin UI Redesign, Question Bulk Selection & Simplified
Navigation". Builds on the 7 Dec dashboards and theme work (`2026-12-07-dashboards-analytics-ui-design.md`).

## Intent

Administrators should work in one calm workspace, manage hundreds of questions at once, and fill in forms that are
short and safe. Nothing that works today is removed; roles and permissions are unchanged.

## Decisions (owner)

- Bulk "Delete" **archives** the questions: they leave the bank and every list but can be restored; past exams and
  results keep their own copies. Nothing is permanently deleted.
- Build here, inline (as before).

## 1. Navigation

- Administrators (anyone who today sees the "Manage | My space" switch) get **one list, no switch, no section
  headings**: Dashboard, Review desk, People, Assessments, Results, Security, Insights, System — each only if the
  role allows it, in that order.
- The admin's own pages (My overview, learning, exams, progress, profile) collapse into one **"Me"** item at the
  bottom of the list; it opens automatically while one of those pages is shown, closed otherwise. The breadcrumb no
  longer says "Manage" / "My space".
- Only the current page is highlighted (the existing sliding highlight). Compact (icon-only) sidebar keeps working;
  in compact mode "Me" is one icon that opens `/my`.
- Department heads, managers, reviewers and employees: unchanged entries; the "Manage | My space" switch disappears
  for them too (they get the same unified list), headings removed.

## 2. Question Bank bulk selection and actions

**Selection (frontend)**
- A checkbox per row and a master checkbox in the header (current page; indeterminate when some are picked).
- When the whole page is selected, a bar offers "Select all N matching questions" (N = filtered total). The bar always
  says which scope applies: "12 selected" or "All 312 matching questions selected", with **Deselect all**.
- Selected ids survive paging. Changing a filter or the search clears the selection (so nothing outside the filters
  can stay selected).

**Endpoint** `POST /questions/bulk-action` (requires `questions.manage`)
- Body: `{action, ids?: number[], filter?: {…same keys as GET /questions}, expected_total?: number, module_id?: number}`.
  Exactly one of `ids` / `filter`. With `filter`, the server re-runs the list query and refuses (409) when the count
  differs from `expected_total`; at most 5,000 questions per call (422 above).
- Actions and rules (per question; a question that does not qualify is skipped with a reason, never an error for
  the whole batch):
  - `approve`: draft or blocked/flagged → active, using the existing quality "approve" rules (options must be valid,
    open flags resolved).
  - `reject`: draft → rejected (existing generator rule); others skipped.
  - `archive` (shown as **Delete**, with a confirmation): active/draft/blocked → archived.
  - `activate` (archived/blocked → active) and `deactivate` (active → blocked).
  - `assign_module`: sets `module_id` to an existing module (null to clear).
  - Superseded and rejected questions are always skipped.
- Each change is audited like the single-question action (`question.<action>`, `bulk: true`).
- Response: `{done: n, skipped: [{id, reason}], total}`; the UI shows "48 done, 2 skipped" with the reasons.
- Duplicate ids are de-duplicated; one call per click (button disabled while running).

**Export**: `GET`-style CSV built in the browser from the selected rows already loaded is not enough for "all matching",
so `POST /questions/export` with the same body returns a CSV (text, options, correct answers only for users with
`questions.manage`, type, difficulty, skill, module, status, created).

**List redesign**: columns — select, question (two-line clamp, type and difficulty chips), skill / module, status
badge (Draft = amber "Needs approval"), created date, row actions menu. Sort by created / difficulty / status;
search and filters as today; page sizes 25 / 50 / 100.

## 3. Forms

Shared form pieces, then applied to the main admin forms (employee add/edit, department, designation, module,
question editor, exam creation first step):
- `SearchSelect` for departments, designations, employees and modules everywhere in those forms.
- Inline validation on blur and on submit, message under the field; the submit button stays enabled and focuses
  the first error.
- `MoreOptions` disclosure for optional fields (e.g. employee phone, code, joining date; question explanation,
  negative marks, tags).
- `useUnsavedGuard(dirty)`: closing a dialog or leaving the page with edits asks "Discard changes?".
- Primary action bottom-right of each dialog, always visible (sticky footer on long dialogs).

## 4. Chrome and polish

Lighter page headers (title, one-line description, actions on the right), fewer borders inside cards, consistent
8 / 12 / 16 / 24 spacing, toasts and confirm dialogs restyled with the theme tokens, subtle transitions only (and none
under reduced motion). Dashboards were rebuilt on 7 Dec; only small polish here.

## Non-goals

No hard delete; no new roles or permissions; no new modules/topics model (questions belong to a module, there is no
separate topic entity on questions); no rewrite of every form in the app in one go.

## Testing

Backend: bulk action per action (ids and filter), filter count mismatch → 409, cap → 422, permission → 403,
skipped reasons, audit rows, export columns and answer-key rule. Frontend: selection model helpers (page / all
matching / clear on filter change), nav grouping for admin vs employee, unsaved-guard helper. Full suites, tsc,
build. Browser and responsive checks only if the owner approves a local deploy.
