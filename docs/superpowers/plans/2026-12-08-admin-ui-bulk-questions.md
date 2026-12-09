# Admin UI, Question Bank bulk actions and unified navigation — implementation plan

> Inline execution (owner chose "Build it here"). Spec: `docs/superpowers/specs/2026-12-08-admin-ui-bulk-questions-design.md`.

**Goal:** one unified sidebar, bulk select + bulk actions on the Question Bank, safer shorter admin forms, UI polish.
**Stack:** FastAPI/SQLAlchemy (pytest, SQLite), React + TS + TanStack Query (vitest), Tailwind tokens.

## Global constraints
- Bulk "Delete" = archive; never hard delete. Roles and permissions unchanged. All bulk writes audited.
- "All matching" re-resolves the filter on the server and must match `expected_total` (409 otherwise); cap 5,000.

## Review focus
1. Selecting "all matching", then the data changes → server refuses, nothing touched.
2. Mixed statuses in one batch → only qualifying rows change; skipped rows carry reasons.
3. A user with `assessments.manage` but not `questions.manage` → 403 on bulk and export.
4. Filter or search change clears selection (no stale ids outside the filters).
5. Leaving an edited form → "Discard changes?"; leaving an untouched form → no prompt.

## Tasks
1. **Bulk endpoint** — extract `question_query(filters)` from `list_questions`; `POST /questions/bulk-action`; tests
   `tests/test_question_bulk.py`: approve / reject / archive / activate / deactivate / assign_module by ids; by filter;
   count mismatch 409; cap 422; 403 without questions.manage; skipped reasons; audit rows; duplicate ids.
2. **Export** — `POST /questions/export` → CSV (same body); test columns + 403.
3. **Question Bank UI** — `features/questions/selection.ts` (+ test): page / all-matching / clear-on-filter-change;
   bulk bar, confirm for Delete, result summary, redesigned table, sort.
4. **Unified navigation** — `layouts/navModel.ts` (+ test): one list for every role, "Me" group for admins; remove
   SpaceSwitch and section headings; breadcrumb without Manage / My space.
5. **Form kit** — `MoreOptions`, `useUnsavedGuard` (+ test of `isDirty`), sticky dialog footer; apply to employee,
   department, designation, module, question editor, new exam first step; SearchSelect for org pickers.
6. **Chrome polish** — page header, top bar, toasts, confirm dialog, card borders.
7. **Checks** — full backend suite, ruff, tsc, vitest, build; opus final review; one fix pass; docs.
