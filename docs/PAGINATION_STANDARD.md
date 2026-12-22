# Pagination standard

Every growing collection is paginated **in the database** (`OFFSET`/`LIMIT` plus a `COUNT`), never in React. Small fixed configuration lists (proficiency levels, roles, permissions, weights, e-mail templates, report catalogue) are not paginated.

## Backend

Shared helper: `backend/app/utils/pagination.py`.

| Parameter | Meaning |
|---|---|
| `page` | 1-based page number. **Opt-in** for most endpoints: without it, a list endpoint keeps its original array shape but is still capped server-side (no unbounded responses; e.g. `/questions/flags` max 500 rows). **Exception: `GET /api/questions` is always paged** (`page` defaults to 1) and always returns the envelope. |
| `page_size` | Rows per page. Defaults to 50 when omitted; clamped to `1..200` (`MAX_PAGE_SIZE`). The UI offers 25 / 50 / 100. |
| `q` | Free-text search (where the list has one). |
| `sort` | Sort key; a leading `-` means descending, e.g. `sort=-created_at`. Unknown keys fall back to the default order. |
| other filters | `department_id`, `designation_id`, `user_id`, `status`, `skill_id`, `module_id`, `assessment_id`, `start`/`end` (dates)… Filters combine with AND. |

Response when `page` is given:

```json
{ "items": [...], "total": 1245, "page": 2, "page_size": 25, "total_pages": 50 }
```

- `PageParams(page, page_size, cap)` → `fetch(db, stmt, p)` → `envelope(items, total, p)`. Pydantic responses use `Page[T]` from `app/schemas/common.py`, which computes `total_pages`.
- A page past the end returns `items: []` with the real `total` (never a 4xx), so the UI can step back.
- Every paginated query has a **deterministic order** that ends in the primary key, so rows are never skipped or duplicated across pages.
- Authorisation scope is applied in the `WHERE` clause **before** counting, so totals never reveal out-of-scope rows.

## Frontend

- `DataPagination` (`@/components/ui`): "Showing 26–50 of 1,245 records", first / previous / next / last, page-size selector. The only pagination bar; `Pager` and `Pagination` in `components/shared` are thin aliases to it.
- `useListParams()` (`@/hooks/useListParams`): page, page size, search, sort and filters live in the URL, e.g. `/admin/people/employees?page=2&page_size=50&q=rahul&status=active`.
  - `lp.query` → pass to `qs()` and use as the TanStack Query key.
  - `lp.set({...})` → any change other than `page` resets to page 1.
  - `lp.pager(total)` → props for `<DataPagination>`.
  - `useSearchParam(lp)` → search box debounced 300 ms before it reaches the URL and the server.
- Use `placeholderData: keepPreviousData` on list queries so the table does not flash empty between pages.
- A page past the end shows "Page N is past the end (T records)" with a way back (S-015; previously "Showing 30–30 of
  30").
- Pages past the end are corrected centrally (D-021): `services/api-client.ts` detects an empty page past the end of
  any paged response and fires an event; `useListParams` then moves the URL to the last real page. List pages must not
  hide the pagination bar behind an empty state when `total > 0`.
- Sorting uses a shared sort helper on the server; unknown sort keys fall back to the default order (never an error).

## Endpoint coverage (final merged code, 3 Dec 2026)

Server-side pagination (envelope + `DataPagination` + URL state) is in place for:

| Area | Lists |
|---|---|
| People & organisation | employees, registrations, departments, designations, notifications, audit logs, automation history, e-mail queue / delivery logs |
| Skills & learning | skills, skill evidence, learning modules, module assignments, learners (computed in SQL, with summary), materials |
| Assessments | assessments, instances, instance assignments, results (admin list), my results, question bank (`/questions`, always paged), question flags, review queue, cycle reviews, allocation papers |
| Performance | work items, goals, development plans |

## Test results

| Test | Scope | Result | Evidence |
|---|---|---|---|
| 210-employee walk (`backend/tests/test_people_pagination.py`) | 212 rows walked page by page under 7 sort orders: no skipped or duplicated ids; past-the-end page → `items: []`, real total, `total_pages` 9; invalid sort → default order; `page_size=500` clamped to 200; filters combined; `q=%` matches literally; Department Head totals count only in-scope rows; filtering by another department returns total 0 | PASS | Final full suite, 3 Dec 2026 (293 passed) |
| 1,050-question walk (`backend/tests/test_assess_pagination.py::test_thousand_questions_walk_all_pages`) | 21 pages, 1,050 unique ids, none skipped or duplicated | PASS | Same run |
| Assessments, instances, assignments, results, review queue, flags, cycle reviews (`test_assess_pagination.py`) | Paged, filtered, sorted; scope applied before counting | PASS | Same run |
| Opt-in behaviour (`test_api_hardening.py::test_list_endpoints_page_only_when_asked`) | Array without `page`, envelope with it | PASS | Same run |
| Frontend (`pagination.test.tsx`, `useListParams.test.tsx`) | Bar text incl. past-the-end, URL state, reset to page 1, past-the-end redirect | PASS | Final Vitest run: 10 files, 79 tests passed (hook tests 20 passed) |
| UI sweep (119 hub tabs, ten role accounts) | Every paged list loads with no response ≥ 400 or error text | PASS | `TEST_RESULTS.md` (Git history) ROL-09 / PAG-05 |
| UI click-through, question bank (605 questions, page size 100) | "Showing 1–100 of 605"; Next → 101–200 (`?page_size=100&page=2`); Last → "Showing 601–605 of 605", Page 7 of 7, 5 rows, Next/Last disabled; Previous → 501–600; reload on page 6 keeps page 6; search "Kubernetes" → page 1, "Showing 1–28 of 28" | PASS | `TEST_RESULTS.md` (Git history) PAG-06 |
| Page past the end in the UI (D-021) | Questions `?page=40` → page 7 of 7 (601–605); employees `?page=9` → page 3 of 3 (51–51) | PASS after fix | `TEST_RESULTS.md` (Git history) DR-21/DR-22, PAG-07 |
