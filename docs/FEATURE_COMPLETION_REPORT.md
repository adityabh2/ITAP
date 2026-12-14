# ITAP — Feature Completion Report

> **Historical snapshot.** This report describes the application at Alembic migration 0009. The current head is **0024** (assignment snapshot 0022, recruitment 0023, application/assessment link 0024). Nothing below was re-executed against the current source; current results are in `docs/TEST_RESULTS.md`.

Date: 3 Dec 2026 (final merged code, Alembic head 0009). Detail and evidence: `docs/IMPLEMENTATION_AUDIT.md`,
`docs/TEST_RESULTS.md`, `docs/DEFECT_REGISTER.md`.

## Completed

| Feature group | Notes |
|---|---|
| Organisation, people, departments, designations, invitations, import | Server-side pagination on every list |
| Roles & permissions (8 built-in roles, configurable, scoped) | Assessment Reviewer = assessments.results + exams.review + evidence.view, assignment-scoped |
| Skills library and skill intelligence | Automated tests only for the computed values |
| Learning modules, materials, assignments, progress | DOCX/PDF zip-bomb guards; encrypted at rest |
| Question bank, quality analytics, employee flags | — |
| Hybrid builder, Assessment Studio (`/admin/assess/new`, 9 steps) | D-010 retested PASS; D-014 fixed, unit-tested |
| Lifecycle, publication ≤ opening on every path, recurrence, cancel | — |
| Zero-overlap allocation incl. PostgreSQL race | — |
| Automation center and worker | — |
| In-app notifications, e-mail queue/templates | Real SMTP delivery not run |
| Normal exam engine: timer, autosave, resume, takeover, server auto-submit, idempotent submit | Verified in browser |
| Evaluation, raw/credited score, skill/module breakdowns, reviewer workflow | — |
| Adaptive planning, monthly performance, development plans, department intelligence | Partly automated-only |
| Dashboards per role, 26 reports with CSV/XLSX/PDF, export audit | Final-code export rerun not yet run |
| Security hardening S-001…S-015 | S-002/S-003 not container-verified |

## Partial

| Feature | What is missing |
|---|---|
| Proctored mode | Physical camera/microphone tests NOT YET RUN; device-enforcement UI (overlay, reconnect, 423 handling, mic bar) built and unit-tested but not exercised in a browser with real devices. Proctoring UI texts D-016…D-019 retested PASS |
| UI retests | D-006 (login labels) and D-014 (loading flash, live) retest pending; all other UI defects incl. D-021 retested PASS |

Owner decision: the camera/microphone-must-stay-on rule applies to proctored exams only; Normal exams stay
device-free.

## Blocked by environment

| Feature | Reason |
|---|---|
| Docker Compose deployment, nginx headers, clean-ZIP start | Docker Desktop crashes on start on the test machine |
| Real Claude AI question generation / AI review summaries | No API key (template fallback works and is labelled as such) |
| Real SMTP delivery | No SMTP credentials |

## Excluded by design

| Item | Reason |
|---|---|
| Essay, free-text and coding questions | Objective question types only (single, multiple, true/false, scenario, situation) so scoring is automatic and zero-overlap allocation stays verifiable |
| Continuous audio/video recording | Disabled (410) after S-010; proctoring uses events + snapshots + human review |
| Automatic sanctions from AI/device signals | Signals are flags for human review only |

---

## Addendum — 9 Dec 2026 (ITAP master brief)

Full status by brief section, with evidence: `FINAL_ACCEPTANCE_REPORT.md`, "Addendum — ITAP master brief status".

Added on 9 Dec: ITAP branding throughout; administrator-only modules; near-duplicate question check with audited
override; one standard examination template (`behavior.json`); five-step Create Exam; ten-item administrator and
seven-item employee navigation with Help & Support; Employee Performance Centre (all employees, weekly, score matrix,
employee record with complete history, CSV exports); dashboard key figures with previous-period comparison, examination
activity, score distribution, weekly/monthly trends, flagged activity; employee weekly/monthly progress; role matrix test
over every protected operation; fixes D-071…D-077 and D-080…D-084.

New API operations: `GET /assessment-templates/behavior`, `GET /performance-centre/{employees, weekly, matrix, summary,
options}`, `GET /performance-centre/employees/{id}`, `GET /dashboard/me/progress`. Changed: `POST /modules` and module
management refuse non-administrators; `POST /questions` refuses near-duplicates (409) unless `allow_duplicate`;
`GET /question-analytics` needs `questions.manage`. No database migration was added on 9 Dec.
