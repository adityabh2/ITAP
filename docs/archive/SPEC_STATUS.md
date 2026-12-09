# ITAP — status against the master build spec

Inspection date: 2 Dec 2026. "Done" means implemented **and** exercised by tests or a browser run on demo data.
"Partial" and "Missing" items are the work plan below.

| § | Area | Status | Notes |
|---|------|--------|-------|
| 3 | Departments, heads, deactivate | Done | Department history, heads, managers. |
| 3 | Employees: self-registration, admin create, e-mail invite, CSV/Excel import, activate/deactivate, managers | Done | Invitation/activation links; never plain-text passwords. |
| 3 | Designations with own skill requirements | Done | Designation competencies. |
| 3 | Roles: Super Admin, Administrator, Department Head, Manager, Assessment Reviewer, Employee; configurable permissions | Done | Display names Super Administrator, Administrator, Department Head, Manager (team_lead), Assessment Reviewer (exam_reviewer), Employee; Assessment Manager and Performance Reviewer kept as additional roles. Codes unchanged; migration 0006c renames only un-customised built-in names. Model documented in backend/README.md. |
| 4 | Skills library, categories, required level per dept/designation | Done | |
| 4 | Skill fields: target proficiency, difficulty, module/assessment mapping | Partial | Target proficiency, difficulty and module mapping missing on the skill itself. |
| 4 | Employee skill matrix: previous level, improvement %, last assessment date, recommended learning, next reassessment, history chart | Partial | Current/required/gap/evidence exist; previous level, improvement %, next reassessment and charts missing. |
| 5 | Learning modules: topics, documents, URLs, objectives, mapping to skills, assignment to dept/designation/person, employee progress, recommended next | Partial | "Work modules" exist (owner + topics + generated questions). Materials, assignments and learning progress missing. |
| 5 | Source-based AI generation from approved material | Missing | Generator uses module topics only. |
| 6 | Assessment types (daily, weekly, monthly, technical, onboarding, skill, training, custom) | Partial | weekly/monthly/one_time/custom kinds; add the rest as kinds. |
| 6 | Lifecycle: draft, validation, scheduled, published, active, completed, cancelled, archived | Partial | Assessment draft/published/archived + instance scheduled/cancelled/closed; derived lifecycle state missing. |
| 6 | Publication date separate from opening | Missing | Employees currently see an instance as soon as it is scheduled. |
| 7 | Manual question creation, preview, approval | Done | Versioned questions. |
| 7 | AI generation with dept/designation/skill/module/topic/difficulty/type inputs, validation, approval | Partial | Per-module generator with validation, duplicate skip and draft approval; skill/topic/type inputs and reject/regenerate missing. |
| 7 | Hybrid creation (bank + manual + AI, edit/approve/reject/replace/regenerate) | Partial | Blueprints mix any approved questions; explicit hybrid builder UI missing. |
| 7 | Objective types only | Done | single, true/false, multiple, scenario, situation. |
| 8 | Question bank search/filters, status, duplicate detection, blocking, replacement, audit history | Done | |
| 8 | Usage history, correct/incorrect stats, employee feedback, quality rating, high-failure detection | Partial | Question analytics endpoint exists; employee flags, quality rating and high-failure detection missing. |
| 9 | Zero-overlap allocation: fingerprints, option-order-independent, semantic similarity, DB constraint, transactions, verification, shortage blocking | Done | Tested on SQLite + PostgreSQL; per-person own-module papers. |
| 9 | Equal marks / difficulty / module / skill distribution per paper | Done | Blueprint conformance is part of verification. |
| 10 | Recurrence daily/weekly/monthly/custom, no duplicate instances, pause/cancel future | Done | |
| 10 | Prepare → validate → publish at publish time → open → close → results | Partial | Needs publish time (see §6). |
| 11 | Automation Center: status, history, last/next run, failure reason, retry, manual run | Partial | Worker jobs run persistently and idempotently; job history + attention view being added; Center UI, next-run and manual run missing. |
| 12 | SMTP config, templates, test, delivery log, retry, in-app notifications | Done | |
| 13–14 | Exam UI, backend timer, autosave, deadline, auto-submit without browser, idempotent scoring | Done | Covered by the exam engine tests. |
| 15 | Normal vs proctored, device check, consent, violation policies, evidence, review queue, AI signals not proof | Done | Camera/mic not tested with real hardware. |
| 16 | Objective scoring, negative marks, multi-select policy, partial credit, skill-wise % | Done | |
| 16 | Module-wise percentage | Missing | Questions now carry module_id. |
| 17 | Adaptive assessment planning (weak skills/topics → recommended coverage, reviewable) | Missing | |
| 18 | Employee skill intelligence dashboard | Partial | Radar + gaps; history, strongest/weakest and recommendations missing. |
| 19 | Monthly performance: configurable weights, N/A not zero, manager approval, history, disputes | Done | Recommended defaults assessments 35 / skills 25 / work 25 / goals 15 / learning 0 for new organizations; existing stored defaults are kept and an explicit "Reset to recommended" action applies them. |
| 19 | Previous-month comparison, improvement %, AI summary for approval | Done | Per-component and overall change and improvement %, areas requiring development, Claude or template summary draft that a manager edits and approves (employee sees only the approved text after publication). Tests: test_performance_v2.py. |
| 20 | Development plans, approval, progress | Done | Approving a monthly review drafts a recommended plan (skills to improve, mapped modules, target level, completion date, next assessment, milestones); hidden from the employee until a manager approves. |
| 21 | Department analytics and fair comparison | Done | Department Intelligence page: participation, difficulty-normalised assessment score (method in backend/README.md), ratings, strongest/weakest skills, gap distribution, trend, pending assessments, training needs. |
| 22 | Admin / department / employee / reviewer dashboards | Done | Department dashboard adds skill matrix, trends, gaps and plans; reviewer dashboard shows result reviews, answer-key disputes, question approvals, proctoring incidents, monthly approvals, plans and history. |
| 23 | Reports (15 listed) with CSV/Excel/PDF and filters | Done | 26 report types incl. individual assessment, monthly performance, department performance, weekly/monthly assessment, module-wise, correct/incorrect answers, difficulty analysis, improvement, allocation zero-overlap, automation execution, development progress. Filters: date, department, designation, employee, skill, module, assessment, month. CSV > 5000 rows streamed; PDF capped at 5000 rows. |
| 24 | Auth, hashing, RBAC, audit, rate limiting, answer-key protection, backups docs | Partial | Backup/restore (pg_dump/pg_restore via docker compose exec) documented in backend/README.md. |
| 25 | Premium restrained UI, design tokens, every control works, pagination/sort/filter | Partial | Work, goals and development plans now use server pagination with search/filter/sort in the URL. |
| 26–27 | Modular monolith, schemas, migrations, constraints | In progress | Backend restructure into core/database/api/modules/integrations/workers running. |
| 29 | Docker, .env.example, README, API docs, tests, separated seed data | Done | Demo loader is separate (`seed-demo --full`, `--reset-demo`). |
| 30 | End-to-end tests | Partial | Admin flows and module exams tested on demo data; full list to run after implementation. |
