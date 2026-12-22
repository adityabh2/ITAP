# TALVO — Implementation checklist

> `TEST_RESULTS.md` and the other December reports named here were removed on 23 Dec 2026 and readable in Git history (`git show 97e0aea:<path>`).

Source: the owner's "TALVO — Final master build prompt" (9 Dec 2026). Status values: DONE (with evidence in
`docs/TEST_RESULTS.md`), EXISTS (already implemented before this brief; to be re-verified in Phase 4), TODO, DECISION
(needs the owner), BLOCKED (cannot be run in this environment).

## Audit summary (9 Dec 2026)

| Area in the brief | What the code does today | Status |
|---|---|---|
| Product name | Screens, e-mails, PDF header, API title and docs said "Merit" / "TALVO" | DONE — now TALVO (see Phase 1) |
| Technical identifiers | Database and role names, demo e-mail domain, browser storage keys, Docker names, `.env` values, the project folder | Renamed to `itap` in this folder on 9 Dec 2026 at the owner's request (see README section 5 for what that means for an existing database) |
| Roles and permissions | One permission system (`core/permissions.py`), enforced in routers and services; ten role accounts | EXISTS |
| Navigation | One list, no workspace switch (8 Dec). Hubs: Home, Organization & People, Modules & Exams, Results & Reviews, Security, Insights, System | DONE 9 Dec — nine admin and six employee sections; old addresses redirect |
| Admin dashboard | Real-data KPIs, trend, breakdown card, activity, action items (7–8 Dec) | TODO — the brief's eight KPIs, five charts and employee table (replaces the "Manage page" design of 8 Dec) |
| Employee dashboard | Real-data personal dashboard (7 Dec) | TODO — check each listed section, fill gaps |
| Modules: admin only | `POST /modules` and `PUT /modules/{id}` accept any signed-in user: employees can propose modules, which wait for manager approval (built 7 Dec) | DONE 9 Dec — administrator-only; existing rows kept |
| Question types | single, true/false, multiple select, scenario, situation — all objective. No essay or coding types exist | EXISTS |
| Question statuses | active, draft, blocked, archived, rejected, superseded | DONE 9 Dec — labels only, no data change; no separate author-only Draft state |
| Bulk selection and actions | Page and all-matching selection, approve/reject/archive/activate/deactivate/move/export (8 Dec) | EXISTS |
| Duplicate questions | Fingerprint of normalised title + options, 409 with an audited "allow duplicate" override | DONE 9 Dec — near-duplicate warning on save, audited override |
| One standard exam template | Nine system templates plus organisation and personal ones; a template library screen | DONE 9 Dec — `behavior.json`, Standard Examination is the default; old templates kept |
| Create Exam flow | Three-step builder and a nine-step studio | DONE 9 Dec — five steps; browser check NOT TESTED |
| Unique allocation | Backend allocation with row locks; PostgreSQL concurrency test exists (`test_allocation_concurrency.py`) | EXISTS |
| Timer, autosave, auto-submit, evaluation | Server-authoritative deadline, worker auto-submission, idempotent evaluation | EXISTS |
| Results and publication | Release control, reviewer workflow, audit of changes | EXISTS |
| Proctoring | Normal and proctored modes, consent, device checks, incident centre, encrypted evidence | EXISTS — real camera/microphone runs BLOCKED in the agent's browser |
| Notifications | PostgreSQL-backed worker, e-mail queue with retries and delivery status | EXISTS — real SMTP delivery BLOCKED (no credentials configured) |
| Reports and exports | CSV / XLSX / PDF | EXISTS — TALVO header: DONE for PDF; XLSX/CSV carry no product header |
| Docker | Compose stack defined; Docker Desktop failed to start on this machine on 3 Dec | BLOCKED until Docker runs |

## Phase 1 — Core correctness

- [x] Repository audit (table above)
- [x] TALVO name on sign-in, sidebar, browser title, favicon, loading title, e-mail templates and sender name, PDF
      report header, API title, README and docs; stored unedited e-mail templates refresh from "Merit"/"TALVO"
      (`tests/test_rename_templates.py`)
- [x] Modules are administrator-only (API + screens): `POST/PUT /modules` and material uploads need `modules.manage`;
      earlier employee proposals are kept and still approved by a manager (`tests/test_modules_admin_only.py`)
- [x] Question status labels (Approved / Pending review / Rejected / Deactivated / Archived / Older version);
      near-duplicate warning on save with an audited override (`tests/test_question_similar.py`).
      Not done: a separate author-only "Draft" state (today a saved question goes straight to Pending review or Approved)
- [x] `backend/app/modules/assessments/behavior.json` + schema (`behavior.py`), validated at start-up; the
      "Standard Examination" template (45 min, Normal mode, unique papers) is listed first and is the default in
      Create Exam (`tests/test_behavior_template.py`). The nine earlier templates remain available under "Change"
- [x] Five-step Create Exam flow: details, assign, questions, schedule, review & publish (`studio/steps.test.ts`).
      NOT TESTED in a browser yet (needs a signed-in session)
- [x] Navigation regrouped (nine admin items, six employee items); old addresses redirect (`app/navigation.test.ts`)
- [x] Permission tests: 8 roles x 223 protected operations called directly, plus anonymous access to all 324
      operations (`tests/test_role_matrix.py`). 90 operations need only a sign-in and rely on checks inside the
      service (own data, scope); those are covered by the feature tests, not by this matrix

- [ ] OPEN from the 9 Dec review: D-076 question access must consider everyone examined on a module (P1);
      D-077 scope question analytics (P2); D-078 near-duplicate check on import, bulk create and edit (P3)

## Phase 2 — Results and dashboards

- [x] Answer-exposure fixes D-076 and D-077 (tested)
- [x] Employee Performance Centre: master table, any-week view, weekly/monthly/quarterly score matrix, filters, sorting, server paging, CSV export (API tested; screens type-checked and built, not yet walked through in a browser)
- [x] Employee record: summary, weekly and monthly charts, module-wise scores, complete examination history, export
- [x] Admin dashboard: seven key figures with previous-period comparison, weekly and monthly trend, examination activity, score distribution, department performance, best scores, flagged activity (same caveat)
- [x] Employee dashboard: examinations by state, weekly and monthly performance (released results only)
- [x] Sidebar per the 9 Dec brief: ten administrator items, seven employee items incl. Help & Support
- [x] Sign-in: show/hide password, slow background motion; KPI tiles count up
- [ ] Browser walkthrough of all of the above (needs a signed-in person)
- [ ] Large-organisation timing of the centre (D-079)

## Phase 3 — Integrity and automation

- [ ] Integrity & Flags centre re-verified; mandatory review notes
- [ ] Notification types, delivery status screen, duplicate prevention re-verified
- [ ] Real-hardware proctoring runs (owner, at the machine)

## Phase 4 — Polish and acceptance

- [ ] Responsive and accessibility pass; browser walkthrough of workflows A–J on the isolated preview stack
- [ ] Full regression: backend suite, PostgreSQL tests, tsc, vitest, build; Docker if it runs
- [ ] Documents: README, IMPLEMENTATION_AUDIT, FEATURE_COMPLETION_REPORT, TEST_RESULTS, DEFECT_REGISTER,
      ROLE_PERMISSION_MATRIX, FINAL_ACCEPTANCE_REPORT, PROCTORING_TEST_REPORT, USER_GUIDE
