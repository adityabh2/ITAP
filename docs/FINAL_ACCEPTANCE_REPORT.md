# ITAP — Final Acceptance Report

> **Historical snapshot.** This report describes the application at Alembic migration 0009. The current head is **0024** (assignment snapshot 0022, recruitment 0023, application/assessment link 0024). Nothing below was re-executed against the current source; current results are in `docs/TEST_RESULTS.md`.

Date: 3 Dec 2026. Build: final merged code, Alembic head 0009. Prepared by Claude (automated agent) from the recorded
evidence only. Supporting documents: `TEST_RESULTS.md`, `DEFECT_REGISTER.md`, `SECURITY_ACCEPTANCE_REPORT.md`,
`PROCTORING_TEST_REPORT.md`, `IMPLEMENTATION_AUDIT.md`, `ROLE_PERMISSION_MATRIX.md`, `PAGINATION_STANDARD.md`
(all in `docs/`).

> Final run (gate stack restarted on the final backend, ~20:32 local, 3 Dec 2026): backend 293 passed / 0 failed /
> 1 skipped (PostgreSQL-only race, passed on PostgreSQL); frontend `tsc --noEmit` exit 0, Vitest 10 files / 79 tests
> passed, `vite build` OK (~18 s); no ESLint configured — strict TypeScript is the lint gate.
>
> **ZIP location: to be filled after the final run.**

## 1. Release decision

**Accepted for local use with the listed external items outstanding — not fully accepted.**

The backend, permissions, examination engine (Normal mode), reviewer isolation, security hardening and migration are
verified. Full acceptance is withheld because physical camera/microphone tests, Docker/container checks and the clean
ZIP start have not been run, and real AI generation and SMTP delivery could not be run in this environment. The UI
defects found during testing were fixed and retested in the browser, except D-014 (unit-tested only) and the D-006
login-label retest.

## 2. Gates

| Gate | Requirement | Status | Evidence |
|---|---|---|---|
| G1 | Features complete | PARTIAL — all specified features implemented; proctored-mode hardware verification (incl. device-enforcement UI) outstanding; AI/SMTP external | `IMPLEMENTATION_AUDIT.md`, `FEATURE_COMPLETION_REPORT.md` |
| G2 | D-001…D-009 fixed | MET except one retest: D-001…D-005, D-007…D-009 FIXED-VERIFIED; D-006 exam part verified, login-label part retest pending | `DEFECT_REGISTER.md` § 1; TEST_RESULTS DR-01…DR-10 |
| G3 | S-004…S-013 fixed | MET — all FIXED-VERIFIED (live 13/13 on two API processes + unit tests) | `SECURITY_ACCEPTANCE_REPORT.md` § 1–2 |
| G4 | Roles as specified | MET — permissions by code: 26/14/12/8/6/5/3/0; Assessment Reviewer exactly assessments.results, exams.review, evidence.view, assignment-scoped; `/roles` admin-only | MIG-09, DR-03; `ROLE_PERMISSION_MATRIX.md` § 5 |
| G5 | Two-reviewer isolation | MET — own case 200, other's 403, guessed id 403, reassignment revokes the same token at once, unassign, self-assign 403, audited | REV-01…REV-06 |
| G6 | Data restrictions per role | MET — employee isolation (pass 1), department scope, scoped assessment/instance lists and reports (D-008), evidence only for assigned reviewer + super | ROL-03, ROL-04, DR-09, ROL-11, REV-04 |
| G7 | Normal exam works without camera/microphone (owner decision: device rule applies to proctored exams only) | MET — both permissions denied, no device check, `getUserMedia` never called; automated `test_normal_exam_never_needs_devices` | EXM-06, AUT-09 |
| G8 | Proctored exam requires devices | MET at API and denied-device UI level — Start disabled; backend 412 on every bypass; 423 while a device is lost beyond grace (automated). Positive path with working devices NOT YET RUN (see G9) | PRO-01, PRO-02, PRO-08 |
| G9 | Physical camera/microphone tests | NOT YET RUN — test browser has camera/microphone denied; hardware exists | `PROCTORING_TEST_REPORT.md`; PRH-01…PRH-06 |
| G10 | Tab/device events, evidence and review workflow | PARTIAL — API-level events, policy, evidence checks, evidence access, reviewer decision flow and the corrected incident list (D-019) PASS; browser-generated events and device-enforcement UI with real devices NOT YET RUN | PRO-04…PRO-09, REV-04…REV-06, DR-20 |
| G11 | Server auto-submit with browser closed | MET — attempt 573 submitted at the deadline exactly (`time_expired`), scored, late answer 410, restart 409 | EXM-08, EXM-12 |
| G12 | Pagination | MET — server-side on all growing lists; 210-employee and 1,050-row walks; UI click-through on 605 questions PASS; past-the-end defect D-021 found and fixed centrally (verified) | `PAGINATION_STANDARD.md`; PAG-01…PAG-07, DR-21/22 |
| G13 | Every UI control works / accessible | MET with one retest pending — 119-tab sweep 0 issues; error-capturing sweep (super 51, employee 16, reviewer 17, head 32 page loads) 0 entries; D-010, D-011, D-012, D-016…D-019, D-021 retested PASS; D-014 fixed and unit-tested (not re-observed live); D-006 login labels retest pending | DR-11…DR-22, ROL-09, ROL-13 |
| G14 | All tests pass | MET — backend final full suite 293 passed / 0 failed / 1 skipped (SQLite; skip passed on PostgreSQL), PostgreSQL subset 42 passed; ruff clean; frontend tsc exit 0, Vitest 79/79 (10 files), vite build OK; no ESLint configured (strict TypeScript is the lint gate). Not run: `acceptance_e2e.py` | AUT-05, AUT-08, AUT-10…AUT-14 |
| G15 | Docker start-up and security headers | BLOCKED — Docker Desktop crashes on start on this machine; S-002/S-003/S-014 verified in configuration only | INF-01, SEC-02, SEC-03 |
| G16 | Documentation matches the build | MET for the evidence available on 3 Dec 2026 (this set); ZIP location to be added | this document set; `docs/archive/README.md` |
| G17 | Clean ZIP starts | BLOCKED / NOT YET RUN — needs Docker; ZIP not yet produced | INF-02 |

| Gate status | Count | Gates |
|---|---|---|
| MET | 12 | G2 (one retest pending), G3, G4, G5, G6, G7, G8 (enforcement level), G11, G12, G13 (retests pending for D-006 login, D-014 live), G14, G16 |
| PARTIAL | 2 | G1, G10 |
| NOT YET RUN | 1 | G9 |
| BLOCKED | 2 | G15, G17 |

## 3. Outstanding items

| # | Item | Type | Owner action |
|---|---|---|---|
| 1 | Physical camera/microphone tests (preview, mic meter, single-device denial + Retry, disconnect/reconnect, lens cover, 2-min silence, minimise/fullscreen with real devices, proctored browser-closed exam) | NOT YET RUN | A person with a real browser and devices follows `HUMAN_TESTING_GUIDE.md` Chapter 6; independent reviewer signs `PROCTORING_TEST_REPORT.md` |
| 2 | Docker Compose start-up, nginx headers (S-002, S-003), image contents (S-014), clean ZIP start | BLOCKED | Run on a machine where Docker Desktop starts |
| 3 | Real Claude AI question generation / AI review summary | BLOCKED (no API key) | Configure a key and run HUMAN_TESTING_GUIDE D2-06 |
| 4 | Real SMTP delivery | BLOCKED (no credentials) | Configure SMTP or Mailpit and run D1-12 |
| 5 | Retests D-006 (login labels) and D-014 (loading flash, fixed and unit-tested, not re-observed live) | FIXED-RETEST PENDING | Browser retest |
| 6 | D-015 per-IP spray window blocks correct sign-ins from a shared NAT address | OPEN (P3, design decision) | Owner decides: accept or change |
| 7 | Reports/exports rerun on merged code (pass 1 was pre-merge); admin reviewer-assignment UI; keyboard shortcuts in exam runner; `acceptance_e2e.py` | NOT YET RUN | Browser / script pass |
| 8 | Device-enforcement UI (overlay blocks keyboard answering, reconnect re-binds tracks, 423 handling, live mic bar) | Unit-tested helpers only; NOT YET RUN in a browser | Retest with real devices (item 1) |
| 9 | ZIP location | To be filled after the final run | Owner |

## 4. Known limitations (accepted, not defects)

- Owner decision: camera and microphone must stay on for the whole attempt of a **proctored** exam (backend 423
  `devices_required` + UI); Normal exams stay device-free.
- Device-loss enforcement relies on the browser reporting the loss; a modified client is not caught by that rule.
- Server-side logout revokes every session of the user, including an exam in another browser.
- A nonexistent id returns 404 while an existing out-of-scope id returns 403 (existence distinguishable, no data).
- Sign-in takes about 2.1–2.4 s on the test machine under load (bcrypt + throttle writes).
- Browser proctoring cannot detect second devices, people outside the frame, screen capture or VMs.

---

## Addendum — ITAP master brief status (9 Dec 2026)

Prepared from recorded evidence only (`TEST_RESULTS.md` sections "ITAP rebrand", "ITAP Phase 1" and "Performance Centre,
dashboards and navigation"; `DEFECT_REGISTER.md` D-071…D-084). Test run: backend 572 passed, 0 failed, 1 skipped (PostgreSQL-only); frontend type check clean, 207 unit tests passed, production build OK; backend lint clean.

**Decision: accepted for local use and owner testing; not fully accepted.** The rules that can be proved by automated
tests are proved. The screens added or changed on 9 Dec have been type-checked, unit-tested and built, but nobody signed
in has walked through them in a browser, and the hardware, e-mail and Docker checks below are still outstanding.

### Completed and tested (automated)

| Brief section | Evidence |
|---|---|
| §3 Branding in the application, e-mails, exports and documents | IT-01…IT-06; export file names now `itap-…` |
| §6 Roles on the server: 8 roles x every protected operation; anonymous refused everywhere except 11 public operations | P1-10, P1-11, PC-13 |
| §6, §11 Only administrators create, edit, assign or run modules; nobody examined on a module reaches its questions | P1-01…P1-03, PC-01 |
| §12 Question bank: exact and near-duplicate refusal with audited override; bulk actions; blocked questions never selected | P1-04, P1-05, earlier bulk tests |
| §12 Question types are all option-based and marked automatically (single choice, multiple choice, true/false, scenario, situation); there is no long-answer type | `QUESTION_TYPES` in the models; evaluation tests in the full run |
| §13 One standard template from `behavior.json` (45 min, unique papers, no grace, auto-submit, Normal) | P1-06, P1-07 |
| §15 Unique paper per employee; publication blocked when the bank is too small | `test_allocation*.py`, `test_lifecycle_publish.py` (full run) |
| §16–§18 Server timer, deadline, autosave, idempotent submit, automatic submission, evaluation | `test_exam_engine.py`, `test_assessment_lifecycle.py`, `test_session_idle.py` (full run) |
| §19 Performance Centre: master table, any week, score matrix, employee record and complete history, filters, sorting, paging, exports, accuracy rules | PC-03…PC-09, PC-19…PC-21 |
| §8, §9 Dashboard figures: key figures with the previous period, activity, distribution, trends, departments, flags; employee's own weekly/monthly progress with unreleased results hidden | PC-10, PC-11 |
| §21 Proctoring rules on the server: Normal never asks for devices, consent, events, human review, evidence access logged | `test_proctoring_*.py`, `test_integrity_*.py`, `test_flagged_activity.py` (full run) |
| §22 Notification queue, templates, truthful delivery status, no duplicates | `test_automation.py`, `test_rename_templates.py` (full run) |

### Implemented, not fully tested

| Item | What is missing |
|---|---|
| Performance Centre screens, employee record, new dashboard sections, ten-item sidebar, Help & Support, five-step Create Exam, read-only My Modules | A signed-in browser walkthrough at desktop, tablet and mobile widths (PC-16, P1-14). D-081 (view switch crash) and D-084 are fixed but only type-checked and built |
| Sign-in page | Seen in the browser (PC-15); sign-in itself not performed by the agent |
| Performance Centre on a large organisation | Not timed (D-079) |

### Partially implemented

| Brief item | State |
|---|---|
| §4.2 Animations everywhere | Page, card, table-row, chart, counter, modal, tab and toast motion exist as CSS and respect reduced-motion. Framer Motion was not added: the existing motion system already covers these and a second system would add weight. Not every screen was reviewed for motion |
| §4.4 Redesign of every screen | Design system and admin screens were redesigned on 8 Dec; this round added the Performance Centre, dashboards and sign-in touches. Employee/department management, the examination screen, proctoring review, notifications and settings were not redesigned again |
| §22 "Examination starting" e-mail | Covered by the reminder message; there is no separate template |
| §12 Near-duplicate check on import, bulk create and edit | Open (D-078) |

### Not done / blocked

| Item | Reason |
|---|---|
| Real camera and microphone runs | Needs a person at the machine; synthetic runs are not a PASS |
| Real e-mail delivery | No SMTP server configured in this environment |
| Docker build and compose run | Docker was not run in this environment |
| Migration 0016 on the real database | Not applied; back up first (`BACKUP_AND_RESTORE.md`) |
| Workflows A–J end to end in a browser | Needs a signed-in person |

### Open defects

D-078 (P3), D-079 (P3) and the earlier open items listed in `DEFECT_REGISTER.md`. Fixed, retest pending in a browser: D-081, D-084.
