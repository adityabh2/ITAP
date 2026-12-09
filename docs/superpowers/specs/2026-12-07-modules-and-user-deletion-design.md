# Simple modules workflow + deleting users — design

Date: 2026-12-07. Status: draft for approval.

## Intent

Administrators should be able to type a module name, drop in documents, save, and assign people. ITAP then
organises the content, shows it to the assigned employees, lets the administrator create an assessment from it, and
tracks learning and results over time — one connected flow instead of separate features. Separately, administrators
need to remove a person from the system.

The existing module code already stores encrypted files, extracts text, assigns modules, tracks some progress and
generates questions from material. It is hard to use (≈10 fields to create a module, files only after creation, no
assessment button) and dishonest in places (opening = read, "Mark complete" without reading). This work connects and
simplifies it.

## Goals

1. **Delete user (option A, chosen by the user):** administrators can delete a person. The account can never sign
   in again; personal data is wiped; results, answers and audit records stay, shown as "Deleted user #<id>".
2. One-screen module creation: name (required), description, files (drag-and-drop / browse, several at once),
   skills (optional). No topics required.
3. Per-file processing with an honest status (Waiting → Processing → Ready / Failed: reason), Retry and Replace.
4. Topics suggested from document headings; editable, removable, mappable to skills; learning objectives as a list.
5. Assign to departments / designations / people with a headcount shown before confirming; assignment changes keep
   history.
6. Employee in-app reader; progress measured from what was actually read; topics completed; module progress.
7. "Create assessment" on every module, opening the Exam Studio builder pre-filled (20 questions, 30 min, 70% pass).
8. Results feed module progress; result page shows skill scores, strong/weak areas, previous comparison and
   recommended topics; monthly history is kept; admins see employee-wise and department-wise progress.
9. Module cards with files / topics / skills / people assigned / approved questions / status, and actions Open,
   Add files, Edit, Assign, Create assessment.

## Non-goals

- No new course system; `WorkModule` stays the module (approach 1, chosen by the user).
- No AI requirement anywhere; AI stays optional (question generation only).
- No video/SCORM content, no new file types beyond PDF, DOCX, TXT, Markdown.
- No hard deletion of people with history (option B was declined).

## Anti-goals (failure even if it "works")

- A file shown as processed when no text came out of it, or invented content.
- Progress that rises because a file was uploaded or merely opened.
- An assessment created or published silently from an empty or insufficient question pool.
- Existing modules, assignments, progress, results or scheduled 15th/30th exams lost or changed in meaning.
- Correct answers reaching employees before submission; normal exams asking for camera/microphone.

## Constraints

- Preserve encrypted file storage (`integrations/storage/evidence.py`), material validation (type sniffing, 20 MB,
  zip-bomb guards), permissions and data scopes, unique question allocation and history rules, and the precheck from
  the exam-questions work.
- PostgreSQL in Docker; Alembic migrations; back up the database before migrating. Tests run on SQLite.
- Background processing uses the existing worker (`app/workers/worker.py`, 5 s tick) — no new services.

## Approaches considered

1. **Upgrade the existing modules in place (chosen).** Add the missing state to today's tables, move extraction to
   the worker, reuse the Exam Studio builder for assessments. Keeps all data; one system.
2. Same, with a separate module-only "Create assessment" dialog. Rejected: duplicates the precheck, picker and
   generation just built; they would drift.
3. New course system next to the old modules. Rejected: data migration, two systems, against "don't build a
   separate system".

## Design

### A. Delete user

- New permission `employees.delete` ("Delete people permanently; their records stay anonymised"), granted to
  Super Administrator and Administrator.
- `DELETE /employees/{id}` (body: `confirm_name`): refuses self-deletion, the last active holder of `super_admin`,
  and a name mismatch. Effects in one transaction: status `deleted`; `token_version` bumped; password hash, email
  (→ `deleted-<id>@deleted.invalid`), full name (→ `Deleted user #<id>`), phone, photo, employee code cleared;
  roles, open invitations, sessions, pending assignments-to-them removed; profile keeps department/designation for
  historical reports. Audit `employee.delete` with the old name/email hashed, not stored.
- Deleted people are hidden from directory lists, pickers, audiences and eligibility; results and reports show the
  placeholder name. Cannot be reactivated; the email can be reused for a new account.
- UI: "Delete user" in the employee page's danger zone, type-the-name dialog explaining what is kept.

### B. Create module (one screen)

- Dialog fields: Name*, Description, a drop zone ("Drop files here or Browse", multiple), Skills (multi-picker).
  "More options" (collapsed): owner, objectives, questions-on-approval. Topics are not required (backend
  `topics` min length 1 → 0).
- Save creates the module, then uploads each file with its own progress bar; the dialog closes into the new module's
  page where processing continues. Managers' modules are active at once (unchanged); self-proposed stay pending.

### C. File processing

- `LearningMaterial` gains `status` (`queued | processing | ready | failed`), `error` (text), `headings` (JSON list
  of `{level, text}`), `processed_at`. Upload stores the encrypted file and returns `queued` immediately; a worker
  job `process_materials` extracts text and headings (PDF outline + large-font lines via the existing PDF library;
  DOCX `Heading n` styles; Markdown `#`; TXT: none) and sets `ready`, or `failed` with the real reason
  ("Scanned PDF — no selectable text", "File is password-protected", "Unreadable DOCX"). Zero extracted characters
  is `failed`, never `ready`. `extract_text` stops swallowing exceptions.
- Endpoints: `POST /modules/{mid}/materials/{id}/retry`, `PUT /modules/{mid}/materials/{id}/file` (replace;
  re-queues). Existing materials are migrated as `ready` when they have text, else `failed` ("No text was
  extracted").
- UI shows each file with its status chip, reason, Retry / Replace / Remove, and a text preview of what was
  extracted.

### D. Topics, skills, objectives

- Topics stay in `work_modules.topics` (list of strings, used by question generation). New
  `work_modules.topic_skills` (JSON `{topic: [skill_id]}`) and `objectives_list` (JSON list of strings; the old free
  text `objectives` is shown as the first item when the list is empty).
- When materials become ready, their level-1/2 headings become **suggestions** (`GET /modules/{mid}/topic-suggestions`),
  never auto-applied. The Topics section shows "Suggested from your files: …" with Add / Add all / Dismiss; topics
  can be renamed, removed and given skills.
- Material text is split into sections by heading; a section belongs to the topic whose name matches its heading
  (case-insensitive), otherwise to "General". Stored per material as `sections` JSON `{heading, topic, start, end}`.

### E. Assignment

- One Assign dialog (used by the card and the module page): departments, designations, people, optional due date;
  live "N people will receive this module" from a new `GET /modules/{mid}/assignments/preview`.
- Removing an assignment sets `removed_at`/`removed_by` instead of deleting; due-date changes are audited with the
  old value. Progress and results are never deleted. Removed assignments no longer grant access.

### F. Employee learning and honest progress

- `GET /my/learning/{mid}/reader` returns the module's ready materials as extracted text split into sections, plus
  the employee's progress. Download remains (audited). In-app reader: topic list on the left, section text on the
  right.
- `LearningProgress` gains `material_progress` JSON `{material_id: {viewed_at, completed_at}}` and
  `topic_completed` JSON `{topic: completed_at}`. "Viewed" = opened in the reader or downloaded. "Completed" = the
  reader reports the end of that material was reached (`POST …/materials/{id}/reached-end`). A topic can be marked
  complete only when every section of it has been reached. Learning % = completed topics ÷ topics (or completed
  materials ÷ materials when the module has no topics). Self-reported % is dropped from the calculation (kept for
  old records). "Mark module complete" is allowed only at 100%. Fixes the admin-view bug (admins saw a different %).

### G. Assessment from a module

- "Create assessment" opens `/admin/assess/create?template=module_completion&module_id=<id>`: the builder pre-fills
  the module, its skills and audience (the module's assigned people), 20 questions, 30 minutes, 70% pass, normal
  mode, mix by level. Generation, picker and "Questions needed" work as built. `module_completion` template defaults
  become 20/30/70.
- Exam settings store `module_ids`; nothing is created without the admin pressing publish/schedule/draft.

### H. Results and progress

- When an attempt for an exam with `module_ids` is evaluated, each module's progress for that person records
  `assessment` = {attempt id, score %, passed, at}; passing marks the module **Passed** (status `completed` +
  `passed_at`), failing keeps learning status and shows "Retake recommended".
- Result page adds: strong areas (skills ≥ 75%), weak areas (< 50%), change vs the person's previous attempt of the
  same assessment, recommended topics = topics mapped to weak skills (plus modules recommended today).
- New table `learning_snapshots` (user, module, month `YYYY-MM`, learning %, best score, passed) written by a monthly
  worker job and on each result; never overwritten for past months.
- Module page "Progress" section: per-employee table (learning %, topics, last score, passed) and a department
  rollup (people, average learning %, pass rate).

### I. Module management screen

- Card shows name, status, files (ready/total), topics, skills, people assigned, approved questions, and actions
  Open, Add files, Edit, Assign, Create assessment (More: Pause/Resume, Archive). Pending proposals get
  Approve / Reject.
- Module page: one scrolling page with sections Overview, Files, Topics & skills, People, Assessments, Progress.
- Fix the broken `/my/modules` notification link.

## Testing

TDD for every backend change. End-to-end: create with name only; upload several files incl. a scanned PDF and a
fake `.pdf`; topic suggestions; skills; assign with preview; employee reader and progress; create, generate, approve,
publish and sit an assessment; scoring, module progress, monthly snapshot; permissions; deleted user hidden and
unable to sign in; existing 15th/30th schedules and proctoring still work. Backend suite, vitest, tsc, production
build; results in `docs/TEST_RESULTS.md`, defects in `docs/DEFECT_REGISTER.md`.

## Left to the builder

Exact PDF heading heuristics; component structure; migration numbering; wording of status chips within the spirit
above.

## Calls made after the builder check (designer's calls, not the user's)

1. **Reading is tracked per section.** The reader reports each section reached (`POST /my/learning/{mid}/sections/reached`
   with `{material_id, index}`); `material_progress[id]` stores `reached` section indexes. A material is completed when
   all its sections are reached; a topic when all sections assigned to it are reached.
2. **Topics with no matching section** (hand-typed, old modules) complete once every ready material of the module is
   completed. A module with no ready materials cannot reach 100% by reading (passing its assessment still marks it
   Passed).
3. **Existing progress keeps its meaning.** Rows already `completed` (and verified) stay completed and show 100%;
   the new calculation applies to everything not yet completed. No migration recalculates history.
4. **Finished vs passed are separate.** `status = completed` means learning finished; new `passed_at` / `assessment`
   fields mean the assessment was passed. Cards and reports show "Passed" when `passed_at` is set, even below 100%
   reading; snapshots store both.
5. **Modules owned by a deleted person stay** with the owner shown as "Deleted user #id"; the owner can be changed
   in Edit. Deleted people are excluded from every audience and eligibility, so their own-modules exams stop. A
   module created from the new screen is owned by its creator (unchanged behaviour); administrators already never sit
   exams (answer-key holders).
6. **Assessment audience is live.** "Create assessment" pre-fills the builder's departments / designations / people
   from the module's active assignment targets; those targets are evaluated at each session (existing behaviour).
7. **Re-assigning a removed target reactivates its row** (`removed_at` cleared, audited); the unique constraint stays.
8. **On delete:** module assignments that target the person are marked removed; the person is dropped from
   `user_ids` targets of exams that have not opened yet; open work items stay (shown with the placeholder name). Past
   attempts, results and sessions are untouched.
