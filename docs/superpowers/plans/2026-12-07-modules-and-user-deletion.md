# Simple modules workflow + deleting users — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Administrators can delete people (records kept, anonymised) and run modules as one simple flow: create with a name + files → processed topics → assign → honest learning progress → assessment → results and monthly history.

**Architecture:** Upgrade the existing `WorkModule` / `LearningMaterial` / `ModuleAssignment` / `LearningProgress` tables in place (one Alembic migration `0015`), move text extraction into the existing worker, and reuse the Exam Studio builder for module assessments. New backend code lives in `backend/app/modules/learning_modules/` (new files `processing.py`, `reading.py`, `outcomes.py`) and `backend/app/modules/employees/deletion.py`; frontend in `frontend/src/features/modules/` and `frontend/src/features/learning/`.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, pypdf 5.1, python-docx 1.1, pytest (SQLite); React 18 + TS, TanStack Query, Tailwind, vitest.

**Spec:** `docs/superpowers/specs/2026-12-07-modules-and-user-deletion-design.md` (including "Calls made after the builder check").

## Global Constraints

- No AI required for any module operation; AI only for optional question generation.
- Supported files: PDF, DOCX, TXT, Markdown; existing 20 MB limit, type sniffing and zip-bomb guards stay.
- Files stay encrypted (`integrations/storage/evidence.py`); never store plaintext files.
- A material with 0 extracted characters is `failed`, never `ready`.
- Progress never rises from upload or merely opening; "Mark module complete" only at 100%.
- Existing `completed` progress rows keep `completed` and show 100%.
- Nothing creates or publishes an assessment without the administrator pressing a button; "Questions needed" precheck rules unchanged.
- Module assessment defaults: 20 questions, 30 minutes, 70% pass, normal mode.
- Deleted users: status `deleted`, cannot sign in, name `Deleted user #<id>`, email `deleted-<id>@deleted.invalid`; results/answers/audit kept.
- Back up the PostgreSQL database before running migration 0015 in Docker.
- Wording is plain English, no jargon ("Processing", "Ready", "Couldn't read this file: <reason>").

## Review Focus

1. A deleted user's old JWT, refresh token or activation link — must all be refused (token_version bump + link invalidation).
2. A PDF with images only, an encrypted PDF, a renamed `.exe` as `.pdf`, a DOCX with no `word/document.xml` — each must end `failed` with its own reason, never `ready`.
3. Worker crashes mid-file (status stuck at `processing`) — items in `processing` longer than 10 minutes are re-queued.
4. Removing then re-adding an assignment, and an employee removed from a module mid-way — access stops, progress and results stay.
5. A module exam evaluated for someone with no `LearningProgress` row (assigned through department after exam creation) — outcome must create the row, not crash.

---

### Task 1: Migration 0015 and model fields

**Files:**
- Create: `backend/migrations/versions/0015_modules_workflow.py` (revision `"0015"`, down `"0014"`)
- Modify: `backend/app/models/learning.py`, `backend/app/models/modules.py`
- Test: `backend/tests/test_modules_workflow.py` (new file, used by Tasks 1–8)

**Interfaces:**
- Produces columns: `learning_materials.status` (String 16, default `"queued"`), `.error` (Text), `.headings` (JSON), `.sections` (JSON), `.processed_at`, `.processing_started_at`; `work_modules.topic_skills` (JSON), `.objectives_list` (JSON); `module_assignments.removed_at`, `.removed_by`; `learning_progress.material_progress` (JSON), `.topic_completed` (JSON), `.passed_at`, `.assessment` (JSON); new table `learning_snapshots` (id, user_id FK CASCADE, module_id FK CASCADE, month String(7), learning_percent Int, best_score Float null, passed Bool, created_at; unique (user_id, module_id, month)) with model `LearningSnapshot`.
- Data migration: existing materials → `ready` when `text_chars > 0` (sections built lazily), file materials with 0 chars → `failed` / "No text was extracted from this file", url → `ready`.

- [ ] **Step 1: Failing test** `test_existing_material_states_after_migration` (create materials via factory with/without text, run the backfill function `backfill_material_status(db)` exported from the migration's helper in `processing.py`) — Expected FAIL (import error).
- [ ] **Step 2–4:** add columns/model, `backfill_material_status`, migration calling the same SQL; run test — PASS; `pytest tests/test_learning*.py -q` — PASS.

### Task 2: Delete user (backend)

**Files:**
- Create: `backend/app/modules/employees/deletion.py`
- Modify: `backend/app/core/permissions.py` (add `employees.delete`, grant to `org_admin`; `super_admin` gets all), `backend/app/modules/employees/router.py` (route), `backend/app/modules/employees/service.py` (directory list excludes `deleted` unless `status=deleted`)
- Test: `backend/tests/test_user_deletion.py`

**Interfaces:**
- Produces: `delete_employee(db, cu, user_id: int, confirm_name: str, ip: str | None) -> dict` → `{"id", "status": "deleted", "name"}`; route `DELETE /employees/{user_id}` body `{"confirm_name": str}` requiring `employees.delete`.

- [ ] **Step 1: Write the failing tests** — `test_admin_deletes_user_and_records_stay` (emp sits an exam; delete; GET /employees/{id} shows `Deleted user #id`, status deleted; attempt + result rows still exist and result lists show the placeholder), `test_deleted_user_cannot_sign_in_or_use_old_token` (old access token → 401; login with old password → 401), `test_cannot_delete_self_or_last_super_admin` (400 each), `test_wrong_confirm_name_refused` (422), `test_delete_needs_permission` (manager without `employees.delete` → 403), `test_deleted_hidden_from_directory_and_audiences` (GET /employees list lacks them; `audience_ids` excludes them; module assignment targeting them gets `removed_at`), `test_email_reusable_after_delete` (POST /employees with the old email → 201).
- [ ] **Step 2: Run** `pytest tests/test_user_deletion.py -q` — Expected: FAIL (405/404 on DELETE).
- [ ] **Step 3: Implement** per spec §A and call 8: wipe `password_hash`, `full_name`, `email`, profile `phone`, `employee_code`, photo fields; bump `token_version`; delete `UserRole` rows and open `EmployeeInvitation` links (`used_at = now`); mark `ModuleAssignment(target_type="user", target_id=id).removed_at` (column from Task 1); remove id from `targets.user_ids` of assessments with no opened instance; audit `employee.delete` with sha256 of old email.
- [ ] **Step 4: Run** the test file — Expected: PASS; then `pytest tests/test_employees*.py -q` — Expected: PASS.

### Task 3: Honest extraction with headings and sections

**Files:**
- Create: `backend/app/modules/learning_modules/processing.py`
- Modify: `backend/app/modules/learning_modules/materials.py` (`extract_text` keeps signature for old callers; new `extract(filename, data) -> Extracted`)
- Test: `backend/tests/test_modules_workflow.py`

**Interfaces:**
- Produces: `@dataclass Extracted(text: str, headings: list[dict], error: str | None)`; `extract(filename, data) -> Extracted` raising nothing; `split_sections(text: str, headings: list[dict], topics: list[str]) -> list[dict]` → `[{"index", "heading", "topic", "start", "end"}]` (topic = case-insensitive match of heading to a topic name, else `"General"`); `process_material(db, material) -> None` (decrypts, extracts, sets status/error/headings/sections/text, commits); `process_queue(db) -> int` (worker job: up to 5 queued + re-queue `processing` older than 10 min).
- Error texts (exact): scanned/empty PDF → `"No selectable text — this looks like a scanned PDF"`; encrypted PDF → `"This PDF is password-protected"`; broken DOCX/PDF → `"The file is damaged or not a real <EXT> file"`; empty TXT/MD → `"The file is empty"`; size guard hits → `"The document is too large to read safely"`.
- Headings: Markdown `^#{1,3} `; DOCX paragraphs with style name `Heading 1..3` (and `Title` as level 1); PDF outline (`reader.outline`) titles, falling back to none.

- [ ] **Step 1: Failing tests** `test_extract_markdown_headings`, `test_extract_docx_headings` (build a DOCX with python-docx in-test), `test_scanned_pdf_fails_with_reason` (pypdf blank page PDF), `test_encrypted_pdf_fails`, `test_fake_pdf_fails`, `test_split_sections_matches_topics`, `test_process_queue_sets_ready_and_requeues_stuck`.
- [ ] **Step 2: Run** — FAIL (import). **Step 3: Implement.** **Step 4: Run** — PASS; existing `tests/test_learning*.py` — PASS (they may assert `extracted_text` right after upload: upload now queues — see Task 4, run processing synchronously in tests via `process_queue`).

### Task 4: Upload, retry, replace, topic suggestions, module create without topics

**Files:**
- Modify: `learning_modules/learning.py` (`upload_material` stores encrypted file, `status="queued"`, returns at once), `router.py`, `schemas.py` (`ModuleIn.topics` min_length 0; `ModuleUpdate` gains `topic_skills: dict[str, list[int]] | None`, `objectives_list: list[str] | None` (≤20 items, ≤200 chars)), `workers/jobs.py` (add `("process_materials", process_queue)` to `FAST_JOBS`)
- Test: `backend/tests/test_modules_workflow.py`

**Interfaces:**
- Produces: `POST /modules/{mid}/materials/{id}/retry` → material out (status queued); `PUT /modules/{mid}/materials/{id}/file` (multipart, same validation) → queued; `GET /modules/{mid}/topic-suggestions` → `[{"text", "from": [material titles]}]` (level ≤ 2 headings from ready materials, de-duplicated case-insensitively, excluding existing topics, max 30); `material_out` adds `status`, `error`, `heading_count`, `section_count`, `preview` (first 600 chars).
- Consumes: Task 3 `process_queue`.

- [ ] Steps: failing tests `test_create_module_with_name_only`, `test_upload_returns_queued_then_ready_after_job`, `test_retry_and_replace_requeue`, `test_topic_suggestions_from_headings`, `test_topic_skills_and_objectives_saved`, `test_validation_rejects_exe_renamed_pdf` (422 at upload, unchanged) → implement → PASS; update existing learning tests that read text right after upload to call `process_queue(db)` first (ledger the change).

### Task 5: Assignment preview, soft removal, reactivation

**Files:** `learning_modules/learning.py`, `router.py`; Test: `test_modules_workflow.py`

**Interfaces:**
- Produces: `GET /modules/{mid}/assignments/preview?department_ids=&designation_ids=&user_ids=` → `{"people": int, "new_people": int}`; `unassign` sets `removed_at/removed_by` (audited); `assign` reactivates a removed row; every reader of assignments (`assignments_for_user`, `learners`, `module_audience`, `list_assignments`) ignores removed rows; `list_assignments?include_removed=1` shows them.

- [ ] Steps: failing tests `test_preview_counts_people_before_assigning`, `test_unassign_keeps_history_and_progress`, `test_reassign_reactivates_row`, `test_removed_assignment_stops_access` → implement → PASS.

### Task 6: Reader and honest progress

**Files:**
- Create: `backend/app/modules/learning_modules/reading.py`
- Modify: `learning.py` (`effective_percent` → delegate to `reading.learning_percent`; fix admin view to use same function; `update_my_progress` refuses `completed` below 100%), `router.py`
- Test: `test_modules_workflow.py`

**Interfaces:**
- Produces: `GET /my/learning/{mid}/reader` → `{"module": {...}, "topics": [{"name", "completed_at", "sections": [{"material_id", "index"}]}], "materials": [{"id", "title", "sections": [{"index", "heading", "topic", "text", "reached"}]}], "progress": progress_out}` (only `ready` file materials; text sliced by section); `POST /my/learning/{mid}/sections/reached` body `{"material_id", "index"}`; `POST /my/learning/{mid}/topics/complete` body `{"topic"}` (409 unless all its sections reached, or — for topics with no sections — all ready materials completed); `learning_percent(module, progress, materials) -> int` per spec §F + calls 1–3 (legacy completed → 100).
- `progress_out` adds `topics_done`, `topics_total`, `materials_done`, `materials_total`, `passed`, `assessment`.

- [ ] Steps: failing tests `test_opening_is_viewed_not_completed`, `test_reaching_all_sections_completes_material_and_topic`, `test_topic_without_sections_completes_after_all_materials`, `test_mark_complete_refused_below_100`, `test_legacy_completed_stays_100`, `test_admin_and_employee_see_same_percent`, `test_unassigned_user_cannot_read` → implement → PASS.

### Task 7: Module assessment link and results → progress → monthly history

**Files:**
- Create: `backend/app/modules/learning_modules/outcomes.py`
- Modify: `assessments/templates.py` (`module_completion` system template: 20 q / 30 min / 70% — via `_sys` and `_OLD_SYSTEM_MIX`-style upgrade only when uncustomised; `QuickCreateIn.module_ids: list[int] | None` stored in `settings["module_ids"]`), `evaluation/service.py` (after a result is stored call `outcomes.record_result(db, attempt, result)`), `workers/jobs.py` (`("learning_snapshots", monthly_snapshots)` in `SLOW_JOBS`), `learning_modules/router.py`
- Test: `test_modules_workflow.py`

**Interfaces:**
- Produces: `record_result(db, attempt, result) -> None` (for each `module_ids`: upsert `LearningProgress`, set `assessment={attempt_id, percent, passed, at}`, `passed_at` when passed, write/update this month's `LearningSnapshot` best score); `monthly_snapshots(db) -> int` (one row per (user, module) per month, never updates past months); `GET /modules/{mid}/progress` → `{"people": [{"user_id", "name", "department", "learning_percent", "topics_done", "topics_total", "last_score", "passed"}], "departments": [{"department", "people", "avg_learning", "pass_rate"}]}`; `GET /my/learning/{mid}/history` → snapshots by month.

- [ ] Steps: failing tests `test_module_completion_template_defaults`, `test_quick_create_stores_module_ids`, `test_passing_module_exam_marks_passed`, `test_failing_keeps_learning_status`, `test_result_for_person_without_progress_row`, `test_snapshot_kept_per_month_not_overwritten`, `test_module_progress_department_rollup` → implement → PASS; then `pytest tests/test_module_exams.py tests/test_exam_templates.py tests/test_exam_questions.py -q` — PASS.

### Task 8: Result page insights (backend)

**Files:** `evaluation/service.py` or the result-detail builder used by `ResultDetail.tsx` (`GET /results/{id}` or equivalent — find with `grep -n "skill_wise" backend/app`); Test: `test_modules_workflow.py`

**Interfaces:**
- Produces in result detail: `strong_areas: [skill names ≥75%]`, `weak_areas: [<50%]`, `previous: {"percent", "at"} | null` (same person, same assessment, earlier evaluated attempt), `recommended_topics: [{"module_id", "module", "topic"}]` (topics whose `topic_skills` include a weak skill, from modules the person can read).

- [ ] Steps: failing tests `test_result_has_strong_weak_and_previous`, `test_recommended_topics_from_weak_skills`, `test_employee_result_still_hides_answers_before_release` → implement → PASS.

### Task 9: Frontend — create screen, module page, cards, assign

**Files:**
- Create: `frontend/src/features/modules/CreateModuleDialog.tsx`, `ModulePage.tsx`, `FileDrop.tsx`, `AssignDialog.tsx`
- Modify: `ModulesAdmin.tsx` (cards + actions), `components.tsx` (replace `ModuleDialog` usage for create; keep edit under "More options"), `api.ts`, router file for `/admin/assess/modules/:id`, notification link fix (`backend/.../service.py:352` → `/my/learning`)
- Test: `frontend/src/features/modules/modules.test.ts` (pure helpers: `statusLabel`, `fileProblem(file)`, `cardCounts(module)`)

- [ ] Steps: failing vitest for helpers → implement helpers → PASS; build components: create dialog (name*, description, FileDrop, skills; collapsed "More options"); module page sections Overview / Files (status chips, reason, Retry / Replace / Remove, extracted preview, polling every 3 s while any queued/processing) / Topics & skills (suggestions Add/Add all/Dismiss, rename, remove, skill chips per topic, objectives list) / People (AssignDialog with live preview count; removed rows greyed under "Show removed") / Assessments ("Create assessment" → `/admin/assess/create?template=module_completion&module_id=<id>`; list of exams with `module_ids` containing it) / Progress (people table + department rollup). Cards: name, status, files ready/total, topics, skills, people, approved questions; actions Open, Add files, Edit, Assign, Create assessment, More (Pause/Resume, Archive; Approve/Reject for pending). `npx tsc --noEmit -p .` clean.

### Task 10: Frontend — builder module prefill, employee reader, result insights, delete user

**Files:**
- Modify: `studio/ExamBuilder.tsx` (read `module_id`: set `module_ids`, skills via existing `chooseModules`, audience from module's active assignment targets, send `module_ids` in submit body), `studio/api.ts` if needed
- Create: `frontend/src/features/learning/ModuleReader.tsx` (route `/my/learning/:id`), modify `MyLearning.tsx` (Open → reader, progress bars from new fields, "Passed" chip, history)
- Modify: result detail page (strong/weak, previous, recommended topics)
- Modify: `employees/EmployeeDetail.tsx` (danger zone "Delete user" with type-the-name dialog, shown with `employees.delete`)
- Test: `frontend/src/features/learning/reader.test.ts` (helper `nextUnreached(sections)`, `percentLabel(p)`)

- [ ] Steps: failing vitest → helpers → PASS; reader marks a section reached when its end scrolls into view (IntersectionObserver sentinel per section), "Mark topic complete" enabled per API rule; tsc clean; vitest all pass.

### Task 11: Verify, review, deploy, browser test, docs

- [ ] Full backend suite in background (log to `.superpowers/sdd/<plan>/full.log`), ruff, `npx tsc --noEmit -p .`, `npx vitest run`, `npm run build`.
- [ ] Fresh whole-change review (most capable model) with this plan's Review Focus; one fix pass.
- [ ] Back up DB (`docker compose exec db pg_dump …` to `backups/`), `docker compose build migrate frontend`, `docker compose up -d --force-recreate migrate backend worker frontend`.
- [ ] Browser walkthrough as System Administrator (user signs in): workflow steps 1–13 from the spec's Testing section; delete a throwaway test user created for the purpose; clean up test data.
- [ ] Record results in `docs/TEST_RESULTS.md` (section "Modules workflow + user deletion") and defects in `docs/DEFECT_REGISTER.md` (from D-050).
