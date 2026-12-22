# TALVO — Security Acceptance Report

Date: 3 Dec 2026. Scope: findings S-001…S-015 of the security review, the authorisation defects D-003/D-008/D-009,
and the cross-cutting controls (evidence access, answer-key protection, upload safety, rate limiting).
Evidence abbreviations and test IDs as in `docs/TEST_RESULTS.md`; defect details in `docs/DEFECT_REGISTER.md`.

**Docker-level checks are BLOCKED**: Docker Desktop crashes on start on the test machine, so the nginx header
behaviour (S-002, S-003), the `127.0.0.1` port binding and the container image contents (S-014) were verified by
reading the configuration only, not in running containers.

Verification methods: **Live** = `security_live.py` against two API processes (:8002, :8003) sharing one PostgreSQL
database (gate stack, merged code) · **API** = manual/scripted HTTP calls on the gate stack · **Unit** = backend test
in `backend/tests/` (passed in the final full run, 293 passed) · **Code** = configuration/code read.

## 1. Findings

| ID | What was done | How verified | Result | Residual risk |
|---|---|---|---|---|
| S-001 Placeholder `SECRET_KEY` | Startup refuses the placeholder key (`backend/app/core/config.py`) | Manual start with placeholder and real key | PASS | None known |
| S-002 X-Forwarded-For / API exposure | nginx overwrites `X-Forwarded-For` with `$remote_addr`; API published on `127.0.0.1` only | Code | BLOCKED (not container-verified) | Until verified, a misconfigured proxy could let clients choose the IP used for throttling |
| S-003 Security headers | `frontend/security-headers.conf` (CSP, X-Frame-Options, …) included in every nginx location | Code | BLOCKED (not container-verified) | Headers unproven in a running container |
| S-004 Brute force / spraying | DB-backed throttle shared by all processes: 10/min per IP+e-mail; 30 failed/5 min per IP; 15-min account cool-down after 10 failures/15 min; uniform 429 + Retry-After; admin clear endpoint (audited `auth.lockout_clear`) | Live (2 processes), Unit (`test_ip_spraying_and_account_lockout`, `test_throttle_is_shared_between_processes`, `test_auth_endpoints_are_rate_limited`) | PASS | D-015: a noisy client behind a shared NAT address can block correct sign-ins from that address for the window (accepted trade-off unless the owner decides otherwise) |
| S-005 Encryption key | Explicit `ENCRYPTION_KEY` required for new installs and by `docker-compose.yml`; legacy derived key still works with a warning in `/system/attention`; `python -m app.cli rotate-encryption-key` (dry run unless `--apply`, all-or-nothing) | Unit (`test_fresh_install_without_key_refuses_to_start`, `test_attention_reports_the_key`, `test_rotate_encryption_key`); API (gate `/system/attention` reports explicit key); encryption_gate.py (values preserved across migration) | PASS | Rotation not exercised on real production-size data; the key must be backed up with every backup (`BACKUP_AND_RESTORE.md`) |
| S-006 Logout | `POST /auth/logout` bumps `token_version` | Live: same token 401 on both processes; Unit `test_logout_revokes_the_token` | PASS | Logout ends **all** sessions of that user (incl. an exam in another browser) — policy note. Token still kept in localStorage (XSS exposure mitigated by CSP, which is not container-verified) |
| S-007 Timing / audit | Dummy bcrypt for unknown e-mails; audit `auth.login_failed`, `auth.login`, `auth.logout`, `auth.activate` | Live: unknown 2462 ms vs known 2446 ms; 40 `auth.login_failed` rows without password; Unit `test_unknown_email_still_runs_bcrypt`, `test_login_audit_rows_never_store_the_password` | PASS | Timing measured on one machine only |
| S-008 Snapshot content type | Magic-byte check against declared image type | API: PNG 201; text-as-PNG 422; HTML-as-JPEG 422; Unit `test_snapshot_validation` | PASS | — |
| S-009 Evidence after close / foreign event | No evidence after close (409); `event_id` must belong to the attempt (422) | API (SEC-14, SEC-15) | PASS | — |
| S-010 Recording chunks | Continuous recording disabled (410) | API; Unit `test_no_continuous_recording` | PASS | Feature removed rather than limited |
| S-011 Cycles scope | `performance.cycles` list scoped for custom roles holding only `performance.review` | Unit `test_cycles_list_respects_scope_for_custom_roles` | PASS | — |
| S-012 Answer-key holders as candidates | Holders of `questions.manage` are never assigned; start → 403 | Unit `test_answer_key_holders_never_sit_exam_and_session_takeover` | PASS | — |
| S-013 API docs / password length / zip bomb | Docs off unless `ENABLE_API_DOCS=true`; passwords > 72 UTF-8 bytes refused (old hashes still verify); DOCX/PDF zip-bomb guards and path stripping | Live (docs 404 on both processes; > 72 bytes 422; exactly 72 bytes accepted); Unit `test_api_docs_disabled_by_default`, `test_password_byte_limit`, `test_docx_zip_bombs_and_bad_files_are_rejected` | PASS | — |
| S-014 `.dockerignore` | Excludes `.env.*` | Code | PASS (code) | Image build not run (Docker BLOCKED) |
| S-015 Pagination past the end | "Page N is past the end (T records)" | Unit (Vitest `pagination.test.tsx`) | PASS | — |
| D-003 Role matrix exposure | `/roles`, `/roles/{id}`, `/permissions` need `roles.manage` or `settings.manage`; `/roles/options` for pickers | API, 10 accounts (§ 3) | PASS | — |
| D-008 Assessment scope | Scoped assessment/instance lists, details, counts, adaptive plan, allocation; guessed ids 403 | API, 10 accounts (§ 3) | PASS | A nonexistent id returns 404 while an existing out-of-scope id returns 403 — existence of an id is distinguishable (no data exposed) |
| D-009 Reviewer scope | `exam_reviewer` = assessments.results + exams.review + evidence.view, assignment-scoped; assign/reassign/unassign audited | API + reviewer UI (REV-01…REV-06); Unit `test_reviewers_see_only_assigned_cases`, `test_reassignment_moves_access_and_is_audited` | PASS | Admin-side assignment UI not yet exercised (REV-07) |
| Evidence access | `evidence.view` + case in caller's review scope; every view audited `evidence.access` | API: 9 accounts on snapshot 1 (only super 200); after assignment only the assigned reviewer 200; audit trail complete | PASS | — |
| Answer-key protection | Exam payloads never contain `is_correct`; allocation papers endpoint without keys; keys to employees only after release when enabled | Unit `test_papers_endpoint_has_no_answer_keys`, `test_get_endpoints_never_leak_secrets`, exam engine tests | PASS (automated only) | — |
| Upload safety | Learning materials: type checks, zip-bomb guards, path stripping, encrypted at rest, never exposed raw; snapshots magic-byte checked | Unit `test_docx_zip_bombs_and_bad_files_are_rejected`, `test_material_storage_is_encrypted_and_never_exposed`, `test_snapshot_validation`; encryption_gate.py (ciphertext on disk) | PASS | — |
| Device enforcement (proctored) | Answers refused with 423 `devices_required` while camera/microphone reported lost beyond grace | Unit `test_camera_and_microphone_must_stay_on_to_answer`, `test_normal_exam_never_needs_devices` | PASS (automated only) | Relies on the browser reporting the loss; a modified client that never reports a loss is not caught (device check at start, snapshots and human review remain) |

## 2. Live security script — 13/13 checks (gate stack, two API processes)

| # | Check | Result |
|---|---|---|
| 1 | S-006 logout → same token 401 on :8002 and :8003 | PASS |
| 2 | S-007 timing: unknown 2462 ms vs known 2446 ms | PASS |
| 3 | S-007 40 `auth.login_failed` rows, no password stored | PASS |
| 4 | S-004 account limit: 429 after 10 alternating attempts across both processes | PASS |
| 5 | S-004 correct password then refused on both processes | PASS |
| 6 | S-004 employee cannot clear lockout (403) | PASS |
| 7 | S-004 admin clear 200 + `auth.lockout_clear` audit | PASS |
| 8 | S-004 sign-in works after clear | PASS |
| 9 | S-004 spray from 36 addresses blocked from attempt 16 | PASS |
| 10 | S-004 already signed-in sessions unaffected (200) | PASS |
| 11 | S-013 `/docs`, `/redoc`, `/openapi.json` 404 on both processes | PASS |
| 12 | S-013 > 72-byte password 422 "Password is too long: at most 72 bytes"; session intact | PASS |
| 13 | S-013d exactly 72 bytes: change 200; sign-in on process B 200; 71-byte prefix 401; old token 401; restore 200 | PASS (separate run — T-002) |

Source: `docs/archive/_browser_test_notes.md` § Security / fixes, pass 2. An earlier run was cut off (checks 1–8 PASS);
a second run was INVALID (per-IP window from the first run still active) and is not counted.

## 3. Role × endpoint matrix (measured)

### 3a. Post-merge, ten accounts (gate stack)

Columns: super | admin | headDev | headSec | lead (manager) | rev1 | rev2 | amgr (assessment manager) | prev (performance reviewer) | emp.
Values are HTTP status or row counts.

| Endpoint | super | admin | headDev | headSec | lead | rev1 | rev2 | amgr | prev | emp |
|---|---|---|---|---|---|---|---|---|---|---|
| `/roles`, `/roles/1`, `/permissions`, `/roles/options` | 200 | 200 | 403 | 403 | 403 | 403 | 403 | 403 | 403 | 403 |
| `/assessments` (rows) | 11 | 11 | 3 | 3 | 3 | 0 | 0 | 11 | 11 | 403 |
| `/instances` (rows) | 75 | 75 | 20 | 8 | 21 | 0 | 0 | 75 | 75 | 403 |
| `/assessments/7` | — | — | — | — | 403 | 403 | 403 | — | — | — |
| `/reports/question_quality` (rows) | 385 | 385 | 151 | 106 | 403 | … ² | … ² | … ² | … ² | … ² |
| `/employees`, `/dashboard/organization`, `/skills/matrix`, `/review-queue/workload` | — | — | — | — | — | 403 | 403 | — | — | — |
| `/review-queue` (before assignment) | — | — | — | — | — | 0 rows | 0 rows | — | — | — |
| `/docs`, `/openapi.json` | 404 | 404 | 404 | 404 | 404 | 404 | 404 | 404 | 404 | 404 |

"—" = not recorded for that account in the log. ² The log records "403…" from the manager column on without listing
each remaining account individually. Performance reviewer is
org-wide by role definition (50 employees, 11 assessments, 75 instances, 208 plans).

### 3b. Baseline, six roles (pass 1, code before the merge)

Order super | admin | head | manager | reviewer | employee (status or rows).

| Endpoint | super | admin | head | manager | reviewer | employee |
|---|---|---|---|---|---|---|
| `/roles` | 200 | 200 | 200 | 200 | 200 | 200 (D-003) |
| `/permissions` | 200 | 200 | 403 | 403 | 403 | 403 |
| `/employees` | 50 | 50 | 9 | 8 | 50 | 403 |
| `/employees/28` (QA) | 200 | 200 | 403 | 200 | 200 | 200 (own) |
| `/questions` | 605 | 403 | 403 | 403 | 403 | 403 |
| `/assessments` | 11 | 11 | 11 | 11 | 11 | 403 (D-008) |
| `/instances` | 75 | 75 | 75 | 75 | 75 | 403 (D-008) |
| `/audit-logs` | 200 | 200 | 403 | 403 | 403 | 403 |
| `/reports/employees` | 47 | 47 | 9 | 403 | 403 | 403 |
| `/dashboard/organization` | 200 | 200 | 200 | 200 | 200 | 403 |
| `/review-queue` | 3 | 403 | 403 | 403 | 3 | 403 |
| `/system/automation`, `/email/settings` | 200 | 200 | 403 | 403 | 403 | 403 |
| `/performance/cycles` | 200 | 200 | 200 | 403 | 403 | 403 |
| `/development/plans` | 208 | 403 | 50 | 30 | 403 | 403 |
| `/skills/matrix` | 200 | 200 | 200 | 200 | 200 | 403 |
| `/work-items` (rows) | 582 | 15 | 127 | 93 | 14 | 13 |
| `/goals` (rows) | 263 | 7 | 54 | 42 | 7 | 7 |

Defects found from this baseline: D-003, D-008, D-009 (all FIXED-VERIFIED, § 3a).

## 4. Outstanding security items

| Item | Status |
|---|---|
| S-002 / S-003 / S-014 container verification | BLOCKED — Docker Desktop does not start on this machine |
| D-015 per-IP spray window vs shared NAT | OPEN (P3, design decision) |
| Device enforcement depends on honest browser reports | Known limitation (documented) |
| Real SMTP (credentials at rest already encryption-tested) | NOT RUN — no SMTP credentials |
