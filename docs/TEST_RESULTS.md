# TALVO — Test Results

Date of runs: 3 Dec 2026. Tester: Claude (automated agent) working with the product owner. Every result below is taken
from a recorded source; anything without a recorded result is **NOT YET RUN** or **BLOCKED** (with the reason).
Defects are described in `docs/DEFECT_REGISTER.md`.

Evidence abbreviations:

| Abbrev. | Source |
|---|---|
| N § … | `docs/archive/_browser_test_notes.md`, named section |
| RUN | Automated run output of 3 Dec 2026 on the final merged code (pytest / ruff / tsc console output, verified by the owner) |
| `test_x.py::name` | Backend test in `backend/tests/` (passed inside the RUN totals) |
| RUN (final) | Final run on the final merged code, gate stack restarted at ~20:32 local, 3 Dec 2026 (backend 293 passed; frontend tsc/vitest/build) |
| Coordinator retest report | Real-browser retests on the final UI (built-in pane, `http://[::1]:5175`) reported by the coordinating agent, 3 Dec 2026 evening |
| scratchpad scripts | `migration_gate.py`, `encryption_gate.py`, `security_live.py` (session scratchpad; not shipped) |

## 1. Environment

| Item | Value |
|---|---|
| OS | Windows 11 Pro |
| Python | 3.12 |
| Database | PostgreSQL 16.2 via `pgserver` (local server process); SQLite in-memory for the default pytest run |
| Gate stack (pass 2, merged code) | Database `itap_gate` (restored copy of the demo DB, upgraded 0007→0009), API processes on :8002 **and** :8003 (shared DB), one worker, Vite web on :5175; separate evidence directory; same keys as `.env` |
| Original demo stack (pass 1) | API :8001, Vite :5174, left running on the **old** (pre-merge) code |
| Browser | Claude desktop built-in Chromium 156 pane; **camera and microphone permission denied** (hardware exists on the machine but is not usable from the pane). Pass-2 test tab on origin `http://[::1]:5175` so its sign-in is not shared |
| Docker | Docker Desktop crashes on start (cannot create/remove its AF_UNIX socket files: "The file cannot be accessed by the system") → all container checks BLOCKED |
| External services | No Claude/AI API key, no SMTP credentials configured |
| Accounts | Ten role accounts listed in `docs/ROLE_PERMISSION_MATRIX.md` § 5 (passwords never recorded) |

## 2. Automated suites

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| AUT-01 | Backend full suite (first run on merged code) | — | SQLite | `python -m pytest` | All pass | 288 passed, 1 failed, 1 skipped | FAIL | N § Pass 2 continued | Failure caused by a config change (`api_docs_enabled`), not product logic; fixed, see AUT-02/AUT-03 |
| AUT-02 | Auth / hardening / demo / reviewer scope rerun | — | SQLite | `test_auth_security`, `test_api_hardening`, `test_demo`, `test_reviewer_scope` | All pass | 33 passed, exit 0 | PASS | N § Pass 2 continued; RUN | — |
| AUT-03 | Backend full suite (final merged code) | — | SQLite | `python -m pytest` | All pass | 291 passed, 0 failed, 1 skipped, exit 0 (10–13 min) | PASS | RUN | Skip = `test_allocation_concurrency.py::test_parallel_threads_on_postgres` (needs PostgreSQL; passed in AUT-05). Superseded by the final run AUT-14 |
| AUT-04 | PostgreSQL concurrency (before test fix) | — | PostgreSQL 16 | `test_interleaved_allocators_never_overlap` on PostgreSQL | Completes | Hung ~20 min (test simulated allocator B inside A's thread while A held `SELECT … FOR UPDATE`) | FAIL | N § Security / fixes, pass 2 | Test-design self-deadlock that proves the row lock works → defect T-001 (fixed) |
| AUT-05 | PostgreSQL subset (after T-001 fix) | — | PostgreSQL 16, DB `itap_pytest` | test_allocation_concurrency, test_allocation, test_reviewer_scope, test_auth_security, test_proctoring_policy, test_lifecycle_publish | All pass, none skipped | 42 passed, 0 skipped, exit 0 | PASS | RUN | Includes `test_parallel_threads_on_postgres` (real-thread race) PASS |
| AUT-06 | Proctoring + exam engine | — | SQLite | `test_proctoring_policy.py`, `test_exam_engine.py` | All pass | 43 passed | PASS | N § Security / fixes, pass 2 | After D-020 fix |
| AUT-07 | S-011 cycles scope | — | SQLite | `test_performance_v2.py::test_cycles_list_respects_scope_for_custom_roles` | Pass | 1 passed | PASS | N § Security / fixes, pass 2 | — |
| AUT-08 | Lint | — | — | `ruff check app tests` | Clean | All checks passed | PASS | RUN | — |
| AUT-09 | Device enforcement (423 rule) | — | SQLite | `test_camera_and_microphone_must_stay_on_to_answer`, `test_normal_exam_never_needs_devices` | Pass | 2 passed; ruff clean | PASS | N § Owner request | Included in the final full run AUT-14 |
| AUT-10 | Frontend type check (final) | — | Node | `npx tsc --noEmit -p .` | No errors | Exit 0 | PASS | RUN (final) | No ESLint is configured in the project; strict TypeScript is the lint gate |
| AUT-11 | Frontend unit tests (Vitest, final) | — | Node | `npx vitest run` | All pass | Test Files 10 passed, Tests 79 passed | PASS | RUN (final) | Earlier run before the final UI pass: 54 passed (6 files) |
| AUT-12 | Frontend production build (final) | — | Node | `npx vite build` | Builds | Built in ~18 s | PASS | RUN (final) | — |
| AUT-13 | API end-to-end script | — | Running stack | `backend/scripts/acceptance_e2e.py` | All checks PASS | — | NOT YET RUN | — | Not executed in this session |
| AUT-14 | Backend full suite — FINAL | — | SQLite | `python -m pytest` on the final backend (incl. device-enforcement tests and the auto_submit briefing change) | All pass | 293 passed, 0 failed, 1 skipped, exit 0 | PASS | RUN (final, ~20:32) | Skip = PostgreSQL-only race, passed on PostgreSQL (AUT-05) |

## 3. Migration and data

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| MIG-01 | Alembic graph | — | Code | List heads / revision ids | One head, no duplicate ids | Single head 0009 (merges 0008a people/skills/learning/auth_throttle and 0008b assessments/results/reviewer scope; 0007 merged the 0006 branches) | PASS | N § Pass 2 (merged code); migration_gate.py | — |
| MIG-02 | Upgrade on a copy | — | PostgreSQL, restored copy | pg_dump (13 MB) → restore → `alembic upgrade head` | Upgrade succeeds | OK (0008a, 0008b, 0009) | PASS | N § Pass 2 (merged code); migration_gate.py | Never run on the live demo DB first |
| MIG-03 | Model/DB drift | — | Gate DB | `alembic check` | Clean | Clean | PASS | N § Pass 2 (merged code) | — |
| MIG-04 | Data preservation (counts) | — | Gate DB | Compare per-table counts before/after | Only intended changes | Tables 81→82 (new empty `auth_throttle`); rows 85,962→85,961; only change `role_permissions` 75→74 (exam_reviewer loses `employees.view`) | PASS | N § Gate follow-ups (A) | — |
| MIG-05 | Encryption preservation (demo copy) | — | Gate DB | Decrypt stored values after upgrade | Identical | Demo DB has no stored SMTP password / evidence files → check vacuous | BLOCKED | N § Pass 2 (merged code) | Superseded by MIG-06 |
| MIG-06 | Encryption preservation (fresh copy) | — | `itap_enc` + separate evidence dir | Write SMTP password, evidence snapshot, learning material at 0007 → upgrade → read at 0009 (raw SQL + ORM) | Identical plaintext; files ciphertext on disk; key fingerprint unchanged | As expected; startup key policy accepts the key | PASS | N § Gate follow-ups (B); encryption_gate.py | — |
| MIG-07 | Stack isolation | — | Gate stack | Separate DB, evidence dir, API/worker/web ports | Old stack untouched | Demo stack :8001 still on old code (/api/docs 200 vs gate 404); gate logs 0 tracebacks, 0 HTTP 500; `alembic current` 0009 | PASS | N § Gate follow-ups | Same PostgreSQL server process, different database; not a separate Compose project (Docker unavailable) |
| MIG-08 | Worker health | — | Gate stack | Automation Center / `/system/attention` | Heartbeat fresh, no failing jobs | Heartbeat 4 s old, 10 jobs, none failing; attention reports explicit encryption key | PASS | N § Gate follow-ups | — |
| MIG-09 | Permissions by code after migration | — | Gate DB | Read role permissions | super 26, admin 14, head 12, manager 8, assessment mgr 6, perf. reviewer 5, reviewer 3, employee 0 | Exactly as expected; reviewer = assessments.results, evidence.view, exams.review | PASS | N § Pass 2 (merged code) | — |

## 4. Security (S-…)

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| SEC-01 | S-001 placeholder SECRET_KEY | — | Local | Start with placeholder key, then real key | Placeholder refused | Refused; real key accepted | PASS | N § Security review findings | — |
| SEC-02 | S-002 X-Forwarded-For / API bind | — | Docker | Check nginx header overwrite and `127.0.0.1` port bind in a container | Header overwritten; API not on all interfaces | — | BLOCKED | `frontend/nginx.conf`, `docker-compose.yml` (code read only) | Docker Desktop does not start |
| SEC-03 | S-003 CSP / X-Frame-Options | — | Docker | Request every nginx location, inspect headers | Headers on every location | — | BLOCKED | `frontend/security-headers.conf` (code read only) | Docker Desktop does not start |
| SEC-04 | S-004 account throttle (first live run) | Employee + Admin | Gate, 2 API processes | Alternate wrong passwords on :8002/:8003 | 429 at attempt 10 on both | 429 at attempt 10; correct password then 429 on both | PASS | N § Pass 2 continued; security_live.py | Second run INVALID (per-IP window from run 1 still active) — not counted |
| SEC-05 | S-004/S-006/S-007/S-013 clean live run | Several | Gate, 2 API processes | security_live.py full run | 13 checks pass | 12/13 PASS; S-013d not runnable (T-002) | PASS | N § Security / fixes, pass 2; security_live.py | 13th check in SEC-12 |
| SEC-06 | S-004 lockout clear | Employee, Admin | Gate | Employee clears lockout; admin clears | Employee 403; admin 200 + audit | 403; 200 + `auth.lockout_clear`; sign-in works after | PASS | N § Security / fixes, pass 2 | — |
| SEC-07 | S-004 IP spray | — | Gate | 36 addresses × wrong passwords | Blocked; existing sessions unaffected | Blocked from attempt 16; signed-in sessions 200 | PASS | N § Security / fixes, pass 2 | Side effect recorded as D-015 |
| SEC-08 | S-004 throttle shared between processes / unit | — | SQLite | `test_ip_spraying_and_account_lockout`, `test_throttle_is_shared_between_processes` | Pass | Passed in RUN | PASS | RUN | — |
| SEC-09 | S-005 encryption key policy | — | SQLite / gate | `test_fresh_install_without_key_refuses_to_start`, `test_attention_reports_the_key`, `test_rotate_encryption_key`; gate `/system/attention` | Pass | Passed; gate reports explicit key | PASS | RUN; N § Gate follow-ups | Rotation command not run against real data (unit test only) |
| SEC-10 | S-006 server-side logout | Employee | Gate, 2 processes | Logout, reuse token on both processes | 401 on both | 401 on both | PASS | N § Security / fixes, pass 2 | Revokes all sessions of that user (policy note) |
| SEC-11 | S-007 timing + failed-login audit | — | Gate | Unknown vs known e-mail timing; audit rows | Similar timing; audit without password | 2462 ms vs 2446 ms; 40 `auth.login_failed` rows, no password | PASS | N § Security / fixes, pass 2 | Login ~2.1–2.4 s on this machine |
| SEC-12 | S-013 docs / password length | — | Gate, 2 processes | /docs, /redoc, /openapi.json; 73+ byte password; exactly 72 bytes | 404; 422; 72 accepted | 404 on both; 422 "Password is too long: at most 72 bytes", session intact; 72-byte change 200, sign-in on B 200, 71-byte prefix 401, old token 401, restore 200 | PASS | N § Security / fixes, pass 2 (S-013d separate run) | Live total 13/13 |
| SEC-13 | S-013 zip-bomb guard | — | SQLite | `test_docx_zip_bombs_and_bad_files_are_rejected` | Rejected | Passed in RUN | PASS | RUN | — |
| SEC-14 | S-008 snapshot content type | Employee | Gate (API) | Valid PNG; text as PNG; HTML as JPEG; foreign event_id | 201; 422; 422; 422 | As expected | PASS | N § Proctored mode — pass 2 | — |
| SEC-15 | S-009 evidence after close | Employee | Gate (API) | Snapshot after submit | 409 | 409 "The attempt is closed; no further evidence is accepted" | PASS | N § Proctored mode — pass 2 | Events after close: D-020 |
| SEC-16 | S-010 recording chunks | Employee | Gate (API) | Upload recording chunk | Refused | 410 "Continuous recording is disabled" | PASS | N § Proctored mode — pass 2 | Resolved by removing recordings |
| SEC-17 | S-011 cycles scope | Custom role | SQLite | AUT-07 | Scoped | Passed | PASS | N § Security / fixes, pass 2 | — |
| SEC-18 | S-012 answer-key holders | Assessment Mgr | SQLite | `test_answer_key_holders_never_sit_exam_and_session_takeover` | Not assigned; start 403 | Passed | PASS | N § Security / fixes, pass 2 | — |
| SEC-19 | S-014 `.dockerignore` | — | Code | Read `.dockerignore` | Excludes `.env.*` | Excludes `.env.*` | PASS | N § Security review findings | Image build not run (Docker BLOCKED) |
| SEC-20 | S-015 past-the-end text | — | Vitest | `pagination.test.tsx` | "Page N is past the end (T records)" | Passed | PASS | N § Security review findings; RUN | — |
| SEC-21 | Secrets never leak from GET endpoints | — | SQLite | `test_get_endpoints_never_leak_secrets` | Pass | Passed in RUN | PASS | RUN | — |

## 5. Defect retests (D-…)

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| DR-01 | D-001 review desk count | Super | Pass 1 demo | Open Review desk | Real count | 170 (was capped at 100) | PASS | N § Defects seen in pass 1 | Fixed during pass 1 |
| DR-02 | D-002 adaptive picker | Super | Pass 1 demo | Adaptive plan tab employee picker | All targeted employees | 34 listed (was 20); B1-04 PASS after fix | PASS | N § Pass 1 (B1-04) | — |
| DR-03 | D-003 /roles | 10 accounts | Gate | GET /roles, /roles/1, /permissions, /roles/options | 200 for SA/AD only | 200\|200\|403×8 | PASS | N § Pass 2 (merged code) | — |
| DR-04 | D-004 countdown wording | Employee | Gate UI | My assessments | Days for long waits | "Opens in 20 days / 13 days / 6 days / 1:40" | PASS | N § Pass 2 continued | — |
| DR-05 | D-005 resume wording | Employee | Gate UI | Reload mid-exam | "Resume examination" + remaining time | "Your examination is in progress… 01:43 left… Resume examination" | PASS | N § Pass 2 continued | — |
| DR-06 | D-006 accessible names (exam) | Employee | Gate UI | Inspect option controls | Named radios | Radios named "Option A: …" | PASS | N § Pass 2 continued | — |
| DR-07 | D-006 accessible names (login) | Anonymous | Gate UI (built-in browser, http://localhost:5175/login) | Read the accessibility tree of the login form | Inputs have accessible names | `textbox "E-mail"`, `textbox "Password"` | PASS | Browser find on /login during the security pass, 3 Dec 2026 | Label association via the shared `Field` component |
| DR-08 | D-007 negative score display | Employee | Gate UI + SQLite | Result page; `test_negative_total_raw_vs_credited` | Raw vs credited explained | Scoring rules text (negative marking, multi-select, raw vs credited) shown; test passed | PASS | N § Pass 2 continued; RUN | — |
| DR-09 | D-008 scoped lists | 10 accounts | Gate | /assessments, /instances, /assessments/7 | Scoped counts; guessed id 403 | 11\|11\|3\|3\|3\|0\|0\|11\|11\|403 and 75\|75\|20\|8\|21\|0\|0\|75\|75\|403; lead/reviewer on /assessments/7 → 403 | PASS | N § Pass 2 (merged code) | API level |
| DR-10 | D-009 reviewer scope | Reviewers | Gate | /employees, /dashboard/organization, /skills/matrix, /review-queue, workload | 403/403/403/0 rows/403 | As expected | PASS | N § Pass 2 (merged code) | See also REV-* |
| DR-11 | D-010 Studio a11y | Super | Gate UI (final) | Inspect step-1 type cards / name field | Accessible names | 1 radiogroup, 11 radios named "Daily – …" with aria-checked; Name input labelled; 0 unnamed buttons; 0 failed calls | PASS | Coordinator retest report, 3 Dec 2026 (final UI) | — |
| DR-12 | D-011 Upcoming sort | Employee | Gate UI (final) | My assessments order | Soonest first | Upcoming sorted 6, 13, 20 days | PASS | Coordinator retest report | DR-04 observation was before the fix |
| DR-13 | D-012 Start appears at opening | Employee | Gate UI (final) | Wait for opening on My assessments | Start without refresh | Session opened 15:08:00Z; card moved to "Available now" with Start at 15:08:02.7Z, no reload | PASS | Coordinator retest report | — |
| DR-14 | D-013 CountUp tiles | Employee | Gate UI | Result page in a background tab | Real values | Tiles show 2 / 2 (API 2/2) | PASS | N § New defects found in pass 2 | — |
| DR-15 | D-014 picker loading text (live) | Super | Gate UI | Studio step 2 while loading | No "Nothing to choose from" flash | Loading flash not re-observed live | NOT YET RUN | Coordinator retest report | Fix shipped with unit tests (Vitest, AUT-11) |
| DR-16 | D-016 consent checkbox name | Employee | Gate UI (final, devices denied) | Inspect consent checkbox | Accessible name | "I have read the notice and consent to proctoring for this examination." | PASS | Coordinator retest report | — |
| DR-18 | D-017 Retry label | Employee | Gate UI (final, devices denied) | Run device check twice | Button says Retry | "Retry device check" after first attempt; Start stays disabled | PASS | Coordinator retest report | — |
| DR-19 | D-018 policy text vs auto_submit | Employee | Gate UI (final) | Read briefing / start screen | Text matches auto_submit=false | Briefing returns `security.auto_submit=false`, `max_tab_switches`; start screen: "tab switching: Warning → Final warning (flagged for review). This assessment is never submitted automatically for a violation" | PASS | Coordinator retest report | — |
| DR-20 | D-019 incident list | Reviewer | Gate UI (final) | Review desk incidents | No recovery/informational events | Tile 5 = 5 listed rows; no recovery or logged-only events | PASS | Coordinator retest report | — |
| DR-21 | D-021 page past the end (found) | Super | Gate UI (final) | Open question bank `?page=40` | Way back to real pages | Empty state "No questions match – adjust the filters", pagination bar hidden, no way back (same pattern on ~20 list pages) | FAIL | Coordinator retest report | New defect D-021 |
| DR-22 | D-021 retest | Super | Gate UI (final) | Questions `?page=40`; employees `?page=9` | Moves to last real page | Questions → page 7 of 7 (601–605); employees → page 3 of 3 (51–51); tsc clean; hook tests 20 passed | PASS | Coordinator retest report | Central fix in `services/api-client.ts` + `hooks/useListParams.ts` |
| DR-17 | D-020 events after close | Employee | SQLite | `test_no_events_after_the_attempt_is_closed` | `recorded:false` | Passed (AUT-06) | PASS | N § Security / fixes, pass 2 | Live recheck not run |

## 6. Role and page sweeps

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| ROL-01 | Pages (pass 1) | Super | Pass 1 demo | Open all 35 pages | No JS errors / failed calls | None | PASS | N § Pass 1 (B1-01) | Pre-merge code |
| ROL-02 | Sign-in (pass 1) | Employee | Pass 1 demo | Wrong password; correct sign-in | Error text; /my with own data | "Incorrect e-mail or password"; /my own data | PASS | N § Pass 1 (B1-05, B1-06) | — |
| ROL-03 | Employee isolation (pass 1) | Employee | Pass 1 demo | Call admin endpoints | 403; own rows only | 403 on 14 endpoints; /work-items, /goals own rows | PASS | N § Pass 1 (B1-07) | — |
| ROL-04 | Department head scope (pass 1) | Dept head DevOps | Pass 1 demo | Employees, other-dept employee, dashboards | DevOps only | 9 DevOps rows; QA employee 403; admin endpoints 403 | PASS | N § Pass 1 (B1-12) | — |
| ROL-05 | Baseline role × endpoint matrix (pass 1) | 6 roles | Pass 1 demo | 20 endpoints × 6 roles | Least privilege | /roles open to all (D-003); all assessments/instances visible to scoped roles (D-008); reviewer org-wide on employees (D-009) | FAIL | N § Baseline role × endpoint matrix | Defects fixed; see DR-03, DR-09, DR-10 |
| ROL-06 | Account validation (pre-merge) | 10 accounts | Pass 1 demo | Sign in; read roles | Roles as intended | All 10 OK | PASS | N § Account validation | — |
| ROL-07 | Home page per role (pass 2) | 10 accounts | Gate UI | Sign in, load landing page | 0 responses ≥ 400, no toasts | 0 / none; landing reviewers /admin/reviewer, employee /my, others /admin | PASS | N § Gate follow-ups | — |
| ROL-08 | Menu sweep (pass 2) | 6 accounts | Gate UI | Every sidebar page | No ≥ 400 / error text | super 18, admin 17, DevOps head 15, manager 26, reviewer 11, assessment mgr 15 pages — 0 issues | PASS | N § Gate follow-ups | Perf. reviewer and employee covered by ROL-09 tab sweep only |
| ROL-09 | Hub tab sweep (pass 2) | 10 accounts | Gate UI | Every permitted hub sub-tab | No ≥ 400 / error text | 119 tabs, 0 issues; reviewer Assessments hub = Examination monitoring + Evaluation only | PASS | N § Pass 2 continued | — |
| ROL-10 | JS console errors per page (pass 2) | 10 accounts | Gate UI | Console capture during the 119-tab sweep | 0 errors | Not captured (console buffer overflowed) | NOT YET RUN | N § Pass 2 continued (gap) | Gap closed by ROL-13 |
| ROL-13 | Error-capturing page sweep (final) | Super, Employee, Reviewer, Dept head | Gate UI (final) | In-app capture of window errors, unhandled rejections, console.error and API responses ≥ 400 per page, persisted to localStorage | 0 entries | Super 51 page loads, employee 16, reviewer 17, department head 32 — 0 entries of any kind | PASS | Coordinator retest report | Other six accounts covered by ROL-07/ROL-09 without console capture |
| ROL-11 | question_quality report scope | 4 roles | Gate | GET /reports/question_quality | Scoped | 385\|385\|151\|106\|403… | PASS | N § Pass 2 (merged code) | Also `test_question_reports_respect_department_scope` |
| ROL-12 | Performance reviewer scope | Perf. reviewer | Gate | Lists | Org-wide by role definition | 50 employees, 11 assessments, 75 instances, 208 plans | PASS | N § Pass 2 (merged code) | Recorded as by design |

## 7. Assessment Studio and scheduling

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| STU-01 | Template question generation (pass 1) | Super | Pass 1 demo | Generate 10 for a module; approve one | Drafts 2→12; 11 after approval | As expected | PASS | N § Pass 1 (B1-03) | No AI key: template path |
| STU-02 | Hybrid builder / adaptive tabs (pass 1) | Super | Pass 1 demo | Open tabs on assessment detail | Real data | Loaded (after D-002 fix) | PASS | N § Pass 1 (B1-04) | — |
| STU-03 | Assessment Studio end-to-end | Super | Gate UI | `/admin/assess/new` steps 1–9, publish | Published version | Draft #12 → "Published version 1" → `/admin/assessments/12` | PASS | N § Pass 2 continued | — |
| STU-04 | Studio draft recovery | Super | Gate UI | Save draft, reload `?id=12` | Reopens at step 3 with data | As expected | PASS | N § Pass 2 continued | — |
| STU-05 | Studio capacity check (step 5) | Super | Gate UI | Save and validate | Ready / shortage message | "Ready: 4 question(s) per attempt for 2 eligible employee(s)" | PASS | N § Pass 2 continued | Shortage case not tried in UI (covered by allocation tests) |
| STU-06 | Studio publication vs opening (step 8) | Super | Gate UI | Publication after opening | Refused | "Publication must be on or before the opening time" | PASS | N § Pass 2 continued | — |
| STU-07 | Publication rule (API) | Super | Gate | Schedule publish_at > once_at; valid schedule | 422; 201 | 422 message; 201, instance 76 scheduled | PASS | N § Pass 2 continued | — |
| STU-08 | Visibility before/after publication | Employee | Gate | List and start before and after publish minute | Hidden / 403; then visible / 409 not open | As expected + notification "Assessment published: …" | PASS | N § Pass 2 continued | — |
| STU-09 | Publication rule on every path | — | SQLite + PostgreSQL | `test_lifecycle_publish.py` (create, edit, reschedule, recurrence, direct API) | Refused when publish > open | Passed (RUN, AUT-05) | PASS | RUN | — |
| STU-10 | Lifecycle / cancel states | — | SQLite | `test_assessment_lifecycle.py` | Pass | Passed in RUN | PASS | RUN | — |
| STU-11 | Zero-overlap allocation under race | — | PostgreSQL | `test_parallel_threads_on_postgres`, `test_interleaved_allocators_never_overlap`, idempotent re-allocation | Disjoint papers; 409 on race | Passed | PASS | RUN (AUT-05) | — |
| STU-12 | AI generation fallback labelling | — | SQLite | `test_template_fallback_says_ai_not_configured`, `test_material_text_reaches_prompt_and_relevance_filters` | Honest label; relevance filter | Passed in RUN | PASS | RUN | Uses a stubbed model |
| STU-13 | Real Claude generation from material | Super | — | Generate with an API key | Questions with source_ref | — | BLOCKED | — | No AI API key in this environment |

## 8. Examination (Normal, resume, auto-submit, takeover, scoring)

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| EXM-01 | Runner header / deadline (pass 1) | Employee | Pass 1 demo | Open exam | Deadline = min(start+duration, close) | "ends 6:30:00 pm (window close)"; palette; "All answers saved" | PASS | N § Pass 1 (B1-08) | — |
| EXM-02 | Refresh mid-exam (pass 1) | Employee | Pass 1 demo | Reload, Start | Answers restored | Restored after pressing Start | PASS | N § Pass 1 (B1-09) | Wording defect D-005 |
| EXM-03 | Late answer / restart (pass 1) | Employee | Pass 1 demo | PUT after deadline; start again | 410; 409 | 410 "deadline has passed"; 409 "No attempts remaining" | PASS | N § Pass 1 (B1-10) | — |
| EXM-04 | Breakdown sums (pass 1) | Employee | Pass 1 demo | Result 572 | Module and skill sums = total | Both sum to −0.25/11; % clamped to 0 | PASS | N § Pass 1 (B1-11) | Led to D-007 |
| EXM-05 | Browser-closed auto-submit (pass 1) | Employee | Pass 1 demo | — | — | Not exercised (submitted by hand) | NOT YET RUN | N § Pass 1 (B1-13) | Done in pass 2 (EXM-08) |
| EXM-06 | Normal exam with devices denied (pass 2) | Employee | Gate UI | Start Normal exam, camera+mic denied | No device check; works | No device check; getUserMedia called 0 times; timer, palette, "All saved" | PASS | N § Pass 2 continued | — |
| EXM-07 | Resume (pass 2) | Employee | Gate UI | Reload mid-exam | Resume, clock kept running | See DR-05 | PASS | N § Pass 2 continued | — |
| EXM-08 | Browser-closed auto-submit (pass 2) | Employee (abhishek) | Gate, worker | 2 answers, 1 marked, close tab, wait past deadline | Server submits at deadline | Attempt 573 evaluated, `time_expired`, submitted_at = deadline exactly; raw 1 / credited 1 / max 4 / 25 %; late answer 410; restart 409; "You have already submitted"; score stable on re-read | PASS | N § Pass 2 continued | Release blocker cleared |
| EXM-09 | Two-tab takeover | Employee (divya) | Gate UI, 2 tabs | Resume in tab B; act in tab A | A stops with 409, no logout, no timer reset | Attempt 574: B resumes (01:56→01:43); A 409 on navigate, dialog "open in another tab…", still signed in, same attempt | PASS | N § Pass 2 continued | — |
| EXM-10 | Submit dialog + idempotent submit | Employee | Gate UI | Submit with unanswered; POST submit again | Lists unanswered; same result | Answered 2 / Unanswered 2 (Q3, Q4); "Recorded by the server at 8:04:11 pm"; duplicate 200 unchanged | PASS | N § Pass 2 continued | — |
| EXM-11 | Result page | Employee | Gate UI | Open result | Scoring rules, skill/module breakdown, per-question answers | 0/4; rules text; Linux 0/4; module 0/4; explanations; Dispute/Flag | PASS | N § Pass 2 continued | — |
| EXM-12 | Worker auto-submit / resume (unit) | — | SQLite | `test_worker_auto_submits_and_scores_without_submit`, `test_resume_keeps_deadline_and_supersedes_old_session` | Pass | Passed in RUN | PASS | RUN | — |
| EXM-13 | Breakdown from mapped questions only | — | SQLite | `test_full_breakdown_and_unmapped_questions_excluded` | Pass | Passed in RUN | PASS | RUN | — |
| EXM-14 | Keyboard shortcuts, per-question save/failed state | Employee | — | Use shortcuts; force a failed save | Works; failed shown | — | NOT YET RUN | — | No recorded browser evidence |

## 9. Proctoring

### 9a. API level and browser pane (no usable hardware)

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| PRO-01 | Device check, both denied | Employee | Gate UI (pane, devices denied) | Open proctored exam (assessment 13, instance 77) | Both Failed with guidance; Start disabled | Browser Passed; Camera Failed + "Permission was denied… press Retry"; Microphone Failed; Start disabled before and after consent | PASS | N § Proctored mode — pass 2 | Both-denied case only |
| PRO-02 | Backend refuses bypass | Employee | Gate (API) | Start without check; forged mode; camera_ok=false; microphone_ok=false; consent=false | 412 each; no attempt | 412 ×5; 0 attempts created | PASS | N § Proctored mode — pass 2 | — |
| PRO-03 | Consent refusal not an incident | Employee | Gate (API) | Refuse consent | Review queue unchanged | 3 → 3 | PASS | N § Proctored mode — pass 2 | Also `test_consent_refusal_records_no_incident` |
| PRO-04 | Event set and policy | Employee | Gate (API), attempt 575 | Post tab/fullscreen/camera/mic/network events | Warn → final_warn; recoveries logged, not violations; fields stored | As expected; events carry occurrence, severity, action_taken, duration_ms, review_status; unknown type 422 | PASS | N § Proctored mode — pass 2 | Device check attested through the API — not hardware evidence |
| PRO-05 | auto_submit = false | Employee | Gate (API) | 3rd and 4th tab_hidden | final_warn, not submitted | Attempt stayed in_progress | PASS | N § Proctored mode — pass 2 | Start-screen wording contradicts (D-018) |
| PRO-06 | Events after close | Employee | Gate (API) | Post event after submit | Not recorded | Accepted with 200 | FAIL | N § Proctored mode — pass 2 | D-020; fixed and retested in DR-17 |
| PRO-07 | Policy, grace, recording (unit) | — | SQLite | `test_proctoring_policy.py` (mode enforcement, grace, auto-submit only when configured, no recording, no events after close) | Pass | Passed (AUT-05/06) | PASS | RUN | — |
| PRO-08 | Devices must stay on (423) | — | SQLite | AUT-09 | Answers refused with 423 `devices_required` after grace; restore lifts; Normal unaffected | Passed; also in final full run (AUT-14) | PASS | N § Owner request | Owner decision: applies to proctored exams for the whole attempt; Normal exams stay device-free |
| PRO-09 | Device-enforcement UI (overlay blocks keyboard answering, reconnect re-binds tracks, 423 handling, live mic bar) | Employee | Browser pane | — | Works with real devices | Helpers unit-tested only (Vitest); not runnable in the pane (camera/microphone denied) | NOT YET RUN | Coordinator retest report | Part of the hardware checklist (PRH-03) |

### 9b. Physical hardware (real camera and microphone)

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| PRH-01 | Live preview / mic meter | Employee | Real browser + devices | Move, speak, stay silent | Preview moves; meter rises/falls | — | NOT YET RUN | — | Pane has camera/mic denied |
| PRH-02 | Single-device denial + Retry | Employee | Real browser + devices | Deny one device, allow, Retry | Clear message; Passed after Retry | — | NOT YET RUN | — | Same reason |
| PRH-03 | Disconnect / reconnect camera and mic | Employee | Real devices | Unplug/replug during exam | lost/restored events; deadline unchanged; 423 block then release | — | NOT YET RUN | — | Same reason |
| PRH-04 | Lens cover, 2-minute silence | Employee | Real devices | Cover lens; stay silent | Flag only / no violation | — | NOT YET RUN | — | Same reason |
| PRH-05 | Tab switch, minimise, fullscreen exit/return with real devices | Employee + Reviewer | Real devices | HUMAN_TESTING_GUIDE Test 8 | Warnings and events; reviewer sees them | — | NOT YET RUN | — | API-level equivalent PASS (PRO-04) |
| PRH-06 | Refresh with device re-check; proctored browser-closed 2-min exam; streams released after submit | Employee | Real devices | Tests 9, 10 | As guide | — | NOT YET RUN | — | Normal-mode auto-submit PASS (EXM-08) |

## 10. Reviewer workflow

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| REV-01 | Assignment isolation | Reviewer 1, 2 | Gate (API) | Assign item 1 (attempt 58) to R1, item 7 (attempt 439) to R2 | Own case 200; other's 403; guessed 403; employee/DevOps head 403 | As expected | PASS | N § Pass 2 (merged code) | — |
| REV-02 | Reassign / unassign | Reviewer 1, 2 | Gate (API) | Reassign A to R2; unassign | R1 403 at once with same token; then both 403 | As expected | PASS | N § Pass 2 (merged code) | — |
| REV-03 | Self-assign, workload, history | Reviewer | Gate (API) | Self-assign; read workload and history | 403; counts match; `review.assign` audit | As expected | PASS | N § Pass 2 (merged code) | — |
| REV-04 | Evidence access matrix | 9 accounts | Gate (API) | Open snapshot 1 | Super 200; all unassigned 403; audited | Super 200; R1, R2, both heads, manager, taker, admin, assessment mgr 403; `evidence.access` 0→1 | PASS | N § Proctored mode — pass 2 | — |
| REV-05 | Evidence after assignment + classify | Reviewer 2, Reviewer 1, Employee | Gate (API) | Assign case 10 to R2; view; classify | R2 200; R1 403; employee 403; audited | As expected; audit review.assign, evidence.access ×2, exam.review_view, proctoring.classify | PASS | N § Proctored mode — pass 2 | — |
| REV-06 | Reviewer UI decision | Reviewer 2 | Gate UI | Review desk → attempt 575 → decision | Only assigned cases; note required; resolved | 2 cases; empty note refused; "Decision recorded"; history and workload (completed 1, pending 1) correct | PASS | N § Proctored mode — pass 2 | — |
| REV-07 | Admin assign / reassign / bulk in UI | Super | Gate UI | Assign cases from the UI | Works | — | NOT YET RUN | N § Pass 2 (merged code) ("UI still to check") | API level PASS |
| REV-08 | Reviewer scope (unit) | — | SQLite | `test_reviewer_scope.py` | Pass | Passed (AUT-02/05) | PASS | RUN | — |

## 11. Reports and exports

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| RPT-01 | All reports + exports (pass 1) | Super | Pass 1 demo | 26 reports; CSV/XLSX/PDF each | Rows; 200 | All rows; all 200 | PASS | N § Pass 1 (B1-02) | Pre-merge code |
| RPT-02 | All reports + exports (final code) | Super | — | Repeat RPT-01 on merged code | Same | — | NOT YET RUN | — | — |
| RPT-03 | Report scope + export audit (unit) | — | SQLite | `test_question_reports_respect_department_scope`, `test_reports_v2.py` | Scoped; `report.export` audited | Passed in RUN | PASS | RUN | — |

## 12. Pagination

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| PAG-01 | 210-employee walk | Super, Dept head | SQLite | `test_people_pagination.py` (7 sorts; past end; clamp; scope before count) | No skipped/duplicated rows; scoped totals | Passed in RUN | PASS | RUN | — |
| PAG-02 | 1,050-question walk | Super | SQLite | `test_thousand_questions_walk_all_pages` | 21 pages, 1,050 unique ids | Passed in RUN | PASS | RUN | — |
| PAG-03 | Assessments, instances, results, review queue, cycle reviews | Super | SQLite | `test_assess_pagination.py` | Paged, filtered, scoped before count | Passed in RUN | PASS | RUN | — |
| PAG-04 | Frontend bar and URL state | — | Vitest | `pagination.test.tsx`, `useListParams.test.tsx` | Pass | Passed (AUT-11) | PASS | RUN | — |
| PAG-05 | Paged lists load in UI | 10 accounts | Gate UI | Tab sweep (ROL-09) | No errors | 0 issues | PASS | N § Pass 2 continued | Loading only |
| PAG-06 | UI click-through, question bank (605 questions, page size 100) | Super | Gate UI (final) | First, Next, Last, Previous, reload, search | Correct ranges, URL state, reset on search | "Showing 1–100 of 605"; Next → 101–200 (`?page_size=100&page=2`); Last → 601–605, Page 7 of 7, 5 rows, Next/Last disabled; Previous → 501–600; reload on page 6 keeps page 6; search "Kubernetes" → page 1, "Showing 1–28 of 28" | PASS | Coordinator retest report | — |
| PAG-07 | Page past the end in UI | Super | Gate UI (final) | See DR-21/DR-22 | Moves to last real page | FAIL before fix (D-021), PASS after | PASS | DR-22 | — |

## 13. Infrastructure

| Test ID | Area | Role | Environment | Steps (short) | Expected | Actual | Result | Evidence | Notes |
|---|---|---|---|---|---|---|---|---|---|
| INF-01 | Docker Compose start-up | — | Docker Desktop | `docker compose up -d --build` | Services healthy | Docker Desktop crashes on start | BLOCKED | Session observation | AF_UNIX socket files cannot be created/removed |
| INF-02 | Clean ZIP starts | — | Fresh folder | Unzip, configure, start | Starts | — | BLOCKED | — | Needs Docker; ZIP not yet produced |
| INF-03 | Two API processes + worker without Docker | — | Gate stack | Run :8002, :8003, worker on one DB | Shared state (throttle, logout) | Works (SEC-04…SEC-12) | PASS | N § Pass 2 continued | — |
| INF-04 | pg_dump / restore | — | PostgreSQL | Dump demo DB, restore to new DB | Restores | 13 MB dump restored | PASS | N § Pass 2 (merged code) | Docker-based procedure in BACKUP_AND_RESTORE.md not run |
| INF-05 | Real SMTP delivery | Super | — | Test-send via real SMTP | Delivered | — | BLOCKED | — | No SMTP credentials |

## 14. Summary

| Result | Count |
|---|---|
| PASS | 117 |
| FAIL | 5 |
| BLOCKED | 7 |
| NOT YET RUN | 15 |
| **Total rows** | **144** |

The five FAIL rows (AUT-01, AUT-04, ROL-05, PRO-06, DR-21) are historical runs whose defects were fixed and retested in
later rows (AUT-02/AUT-03/AUT-14, AUT-05, DR-03/DR-09/DR-10, DR-17, DR-22).

## Exam integrity, question security, exam deletion and UI restructure (4 Dec 2026)

| ID | Check | Result | Evidence |
|---|---|---|---|
| INT-01 | Full backend suite (SQLite) incl. new test_integrity_api (9), test_integrity_hardening (9), test_integrity_policy (6), test_question_security (9), test_assessment_delete (3), test_session_idle | PASS | `380 passed, 1 skipped in 876.77s` |
| INT-02 | Frontend typecheck / unit tests / production build | PASS | tsc exit 0; vitest 15 files, 124 tests passed; vite build OK |
| INT-03 | Migrations 0011 (integrity), 0012 (session idle), 0013 (merge) on a scratch PostgreSQL DB: upgrade from empty, `alembic check`, downgrade to 0010 and upgrade again | PASS | 16 upgrades; "No new upgrade operations detected"; current 0013 (head) |
| INT-04 | Docker stack upgraded in place (backup taken first: pg_dump -Fc, 164 table-data entries) | PASS | migrate log: 0010→0012, 0010→0011, 0011+0012→0013; `alembic current` = 0013 |
| INT-05 | Browser sweep of 25 routes (admin, Security 8 tabs, employee) on the Docker build, signed in as super admin | PASS | no crashes, no failed API calls, no console errors |
| INT-06 | Results hidden while manual review is required and the attempt needs review; released once incidents are classified | PASS | test_integrity_policy::test_risk_threshold_and_manual_review_route_to_review |
| INT-07 | Delete exam: never-attempted → removed; attempted → retired (hidden, sessions cancelled, results kept); in progress → 409; name confirmation; 403 for employees | PASS | tests/test_assessment_delete.py (3) |
| INT-08 | Real camera/microphone hardware with the new device policy and AI indicators | NOT YET RUN | needs a person at a machine with a camera and microphone (HUMAN_TESTING_GUIDE) |
| INT-09 | New concurrency branch of question allocation on PostgreSQL (FOR NO KEY UPDATE on users) | NOT YET RUN | SQLite only so far |

## Exam Studio, smart templates and the three-step builder (4 Dec 2026)

Spec checklist numbers (§12 of the Exam Studio brief) are in brackets.

| ID | Check | Result | Evidence |
|---|---|---|---|
| STU-01 | Nine system templates seeded; library lists system / organization / personal, filters by scope, category, text [3, 4] | PASS | test_exam_templates::test_templates_and_skill_pool, ::test_versions_duplicate_personal_scope_and_exam_snapshot |
| STU-02 | Custom templates created, edited (versioned), reused, duplicated; built-ins cannot be deleted, can be restored; used customs archive instead of delete; archived ones cannot be used and can be restored [5, 6] | PASS | ::test_custom_templates_create_select_edit_delete, ::test_edit_and_reset_template_and_security_toggles |
| STU-03 | Exams keep their own settings snapshot: editing the template afterwards leaves the exam unchanged; settings.template records key + version; usage history lists it [7] | PASS | ::test_versions_duplicate_personal_scope_and_exam_snapshot |
| STU-04 | Create from scratch (Custom Assessment) and from a template with default skills; per-exam overrides never saved to the template [8] | PASS | ::test_custom_templates_create_select_edit_delete, ::test_quick_create_publishes_and_chooses_questions_by_skill |
| STU-05 | Question types in blueprints (scenario/situation) for shared and unique papers; pool counts by type; pool preview never includes answers [9, 10] | PASS | ::test_question_types_and_recurring_schedules |
| STU-06 | Insufficient pool blocks creation with "Questions needed" and leaves nothing behind [11] | PASS | ::test_quick_create_blocks_when_questions_are_short_and_keeps_nothing, ::test_question_types_and_recurring_schedules |
| STU-07 | Save as draft (nothing published or scheduled); schedule needs an opening time; closing after opening and at least the exam length [12, 13] | PASS | ::test_question_types_and_recurring_schedules |
| STU-08 | Recurring: weekly (weekday + time) and 15th & 30th monthly; February's session on the 28th [13, 14] | PASS | ::test_question_types_and_recurring_schedules (occurrence_dates Feb 2027 → 15, 28) |
| STU-09 | Audience count excludes answer-key holders; employees get 403 on every template endpoint; personal templates invisible (404) to other managers [15, 16] | PASS | ::test_audience_count_leaves_out_answer_key_holders, ::test_versions_duplicate_personal_scope_and_exam_snapshot |
| STU-10 | Builder draft autosave and recovery (browser storage), corrupt drafts ignored; config helpers match the server's rounding [12] | PASS | frontend studio.test.ts (6 tests) |
| STU-11 | Frontend typecheck and unit tests | PASS | tsc exit 0; vitest 16 files, 130 tests passed |
| STU-12 | Migration 0014 on a scratch PostgreSQL DB: upgrade, `alembic check`, downgrade to 0013, upgrade again; then the Docker stack upgraded in place after a pg_dump backup | PASS | "No new upgrade operations detected"; live `alembic current` = 0014 (head) |
| STU-13 | New routes live on the Docker build: API answers 401 without a session; /admin/assess/create and /admin/assess/templates served | PASS | curl: 401 / 200 |
| STU-14 | Browser walk-through: Exam Creation Home, template preview/customize, builder steps, schedule, save draft, delete; template library; desktop and mobile layouts [1, 2, 17, 18] | PASS | Signed in as admin. Home: hero + Create Exam above the template cards. Preview and Customize dialogs open. Builder step 1 validation, pool 10/10, audience 1; step 2 "Questions needed" at 20; step 3 Schedule → 15th & 30th monthly with the February note and reminders. "Save draft" created exam 10 with template usage counted; deleted through the type-to-confirm dialog. Template library tabs incl. empty Archived. Mobile 375 px: no horizontal overflow; header fixed (D-037); a failed step check and a step change both scroll correctly (D-036). Publish now / Schedule exam were not pressed, to avoid notifying the test employee; quick_create publish paths are covered by test_exam_templates |
| STU-15 | AI question generation from the builder (links to the existing AI generator) [9] | NOT YET RUN | depends on an AI provider being configured |
| STU-16 | Backend full suite after the studio work (SQLite) | PASS | 390 passed, 1 skipped, exit 0 (skip = PostgreSQL-only race test) |

### Proctored exam: camera and microphone (browser, 4 Dec 2026)

Candidate admin@gmail.com, exam "TEST camera check (delete me)", instance 13. The browser pane blocks camera and microphone, so CAM-02 onwards used a synthetic stream injected into the page (a drawn canvas plus a 220 Hz tone). These rows prove the software flow only; a physical webcam and microphone are still NOT YET RUN.

| ID | Check | Result | Evidence |
|---|---|---|---|
| CAM-01 | Permission blocked: device check explains how to allow camera and microphone, Start stays disabled | PASS | Camera "Failed — Permission was denied…", Microphone the same, Retry offered |
| CAM-02 | Device check with working devices: live preview, camera passed, microphone level meter, consent required before Start | PASS (synthetic) | Preview playing 640 px; Start enabled only after the consent tick |
| CAM-03 | Start refused by the server is shown to the candidate | PASS after fix (D-039) | Before: two 409s, nothing on screen. After: "Questions needed: … 5 questions excluded because people already saw them." under the consent box |
| CAM-04 | Exam runs with the camera live; answers save | PASS (synthetic) | attempt 6: answers 200, navigate 200, self-view playing |
| CAM-05 | Proctoring events and snapshots recorded | PASS | 10 events: tab_hidden ×3 (warn → final_warn, no auto-submit, as configured), tab_visible ×3, window_blur/focus, voice_detected (the tone), face_not_visible (drawn circle); 2 snapshots stored |
| CAM-06 | Camera and microphone released after submitting | PASS | Both tracks "ended"; no video element left |
| CAM-07 | Real webcam and microphone on a physical machine | NOT YET RUN | needs a normal browser with camera access |

Test-data note: the bank holds 5 easy + 5 medium "General knowledge" questions and the candidate had seen all 5 easy ones, so `allow_repeats: true` was set on assessment 8 / version 8 only, to let the test start. Afterwards the exam was deleted from the admin screen (as System Administrator); the dialog kept the 1 attempt and its proctoring evidence for audit, as designed.

### Exam questions: level, hand-picked questions, AI generation, "Questions needed" fixes (4 Dec 2026)

Spec `docs/superpowers/specs/2026-12-04-exam-questions-design.md`. Signed in as System Administrator on the Docker build (localhost:8081).

| ID | Check | Result | Evidence |
|---|---|---|---|
| EQ-01 | Backend: levels, designation profile, precheck + fixes, hand-picked questions, seen endpoint, review fixes | PASS | `tests/test_exam_questions.py` 30 tests; exam/allocation files 54 passed |
| EQ-02 | Backend full suite (SQLite) | PASS | 420 passed, 1 skipped, 0 failed; ruff clean |
| EQ-03 | Frontend type check + unit tests | PASS | tsc clean; vitest assessments 19 passed (level helpers, shortfall split, old drafts) |
| EQ-04 | Template cards show level chip, "Best for" line, default-skill count | PASS | Browser: Weekly Knowledge "Foundation · Easy", Monthly "Intermediate · Balanced", Technical "Advanced · Challenging · Proctored" |
| EQ-05 | Step 2 level picker (4 levels) drives the difficulty mix | PASS | Browser: Foundation → 60/30/10, 6/3/1 questions |
| EQ-06 | Designation suggestion | PARTIAL | Designation "abcd" has no competencies → no suggestion shown (correct). Suggestion with competencies covered by API tests only; no such designation in this database |
| EQ-07 | "Questions needed" box: message, rows, fix buttons | PASS | "Questions needed: 10 more questions. 10 were skipped because Test Employee already saw them." with per-difficulty rows and Generate 10 / Allow repeats / Choose questions yourself; "Lower" correctly absent (nothing fits) |
| EQ-08 | "Allow repeats" fix resolves the shortfall | PASS | Badge → "Enough questions" (wording fixed to say questions may repeat, D-044) |
| EQ-09 | Question picker: approved questions, filters, "Seen by" badges, select → numbered list, remove, allow-repeats toggle | PASS | 3 chosen, 2 flagged "Seen by 1"; opened on "All skills" instead of the exam's skill (D-043, fixed) |
| EQ-10 | Generate dialog (AI not connected → template generator), prefill from level, review in place: approve / regenerate / reject | PASS | 2 drafts generated; one regenerated; both rejected; status line "AI not connected — …" |
| EQ-11 | Save hand-picked exam as draft | PASS | Assessment 15 created as draft, then deleted via type-to-confirm |
| EQ-12 | Real AI generation (Claude) | NOT YET RUN | no API key configured on the server |
| EQ-13 | Publish / schedule with hand-picked questions in the browser | NOT YET RUN | not pressed, to avoid notifying the test employee; covered by API tests |

Test-data note: the walkthrough left 3 rejected generated questions (2 generated + 1 regenerated replacement) in the bank; rejected questions are never allocated.

## Modules workflow and user deletion (7 Dec 2026)

Spec `docs/superpowers/specs/2026-12-07-modules-and-user-deletion-design.md`, plan `docs/superpowers/plans/2026-12-07-modules-and-user-deletion.md`. Checks only: at the owner's request nothing was deployed (no Docker rebuild, migration 0015 not applied to the running database, no browser walkthrough). A database backup was taken anyway: `backups/itap-before-modules-20261207-1305.dump` (85 tables, at revision 0014).

| ID | Check | Result | Evidence |
|---|---|---|---|
| MW-01 | Delete user: name/e-mail/phone wiped, "Deleted user #id", sign-in and old tokens refused, records kept, no reactivate/edit afterwards, queued mail cancelled, audit values scrubbed, self/last super admin refused | PASS | `tests/test_user_deletion.py` |
| MW-02 | File processing: Waiting → Reading → Ready / Failed with the reason (scanned, encrypted, empty, damaged, too large), Retry, Replace, stuck files re-taken, one bad file does not stop others, replace during reading never saves the old text | PASS | `tests/test_modules_workflow.py` (extraction and worker tests) |
| MW-03 | Topics suggested from headings (Markdown, DOCX styles, PDF outline), topic → skills, objectives | PASS | same file |
| MW-04 | Assignment preview counts, removal keeps history, re-assign, due-date changes audited, removed assignment stops access | PASS | same file |
| MW-05 | Honest progress: opening ≠ reading; sections reached complete files and topics; self-reported % ignored; "completed" refused below 100 %; replaced file resets what was read; files from before the upgrade become readable | PASS | same file |
| MW-06 | Module assessment (20 q / 30 min / 70 %), pass marks the module passed, monthly snapshots never overwrite past months, department roll-up limited to the manager's people | PASS | same file |
| MW-07 | Result insights: strong / weak areas, previous attempt (hidden earlier results never revealed), recommended topics | PASS | same file |
| MW-08 | Backend full suite (SQLite) | PASS | 482 passed, 1 skipped, 0 failed; ruff clean |
| MW-09 | Frontend type check, unit tests, production build | PASS | tsc clean; vitest 144/145 — the one failure is the pre-existing 5 s timeout in `studio.test.ts` under full parallel load (12/12 when run alone); `npm run build` succeeds |
| MW-10 | Independent code review of the whole change | DONE | 1 critical + 9 important findings fixed with tests (see DEFECT_REGISTER D-053…D-054 and the plan ledger); 4 minors deferred |
| MW-11 | Migration 0015 on the real PostgreSQL database | NOT YET RUN | not deployed, by request |
| MW-12 | Browser walkthrough (create module, drag-drop upload, reader, assessment, delete user) | NOT YET RUN | not deployed, by request |

## Dashboards, analytics, flagged activity and UI (7 Dec 2026)

Spec `docs/superpowers/specs/2026-12-07-dashboards-analytics-ui-design.md`, plan `docs/superpowers/plans/2026-12-07-dashboards-analytics-ui.md`. Checks only: nothing was deployed (migration 0016 not applied to the running database, no browser walkthrough).

| ID | Check | Result | Evidence |
|---|---|---|---|
| DA-01 | Review stages New → Under review → Reviewed → Resolved; Close only for classified, open cases (409 otherwise); a closed case cannot be re-decided; audit entry on close | PASS | `tests/test_flagged_activity.py` |
| DA-02 | Employee dashboard data: only own, released results; max 0 skipped; org time-zone dates; skills over time; monthly results; summary; simple flag notices (count, stage, outcome only — no evidence, severity or notes; never "cheating") | PASS | `tests/test_personal_dashboard.py`; `features/dashboard/personal.test.ts` |
| DA-03 | Activity feeds: own lifecycle, incident notes hidden from employees, scoped organisation feed with 403 for out-of-scope filters, stable paging on equal times, reviewer limited to assigned cases | PASS | `tests/test_activity_feed.py` |
| DA-04 | Organisation analytics: figures match records, every filter changes every series, department-head scope and 403, empty is empty, module filter, scope follows the permission held, target never null | PASS | `tests/test_org_analytics.py`; `features/dashboard/orgAnalytics.test.ts` |
| DA-05 | Employee performance profile: all sections, out of scope 403, flags only with integrity rights (no evidence), unreleased results counted for admins | PASS | `tests/test_employee_performance.py` |
| DA-06 | Dashboard kit: CSV quoting and formula guard, date ranges (incl. a week crossing a month), URL filters; review-stage labels and tones | PASS | `components/dashboard/*.test.ts`; `features/security/helpers.test.ts` |
| DA-07 | Backend full suite (SQLite) | PASS | 511 passed, 1 skipped, 0 failed; ruff clean |
| DA-08 | Frontend type check, unit tests, production build | PASS | tsc clean; vitest 169/170 — the one failure is the pre-existing 5 s timeout in `studio.test.ts` under full parallel load (12/12 when run alone); `npm run build` succeeds |
| DA-09 | Independent code review of the whole change | DONE | 0 critical; 4 important and 4 re-graded minors fixed (DEFECT_REGISTER D-055…D-061); 7 minors deferred (D-062) |
| DA-10 | Responsive layout at 375 / 768 / 1280 px and dark mode | NOT YET RUN | checked in code only (grids collapse, tables scroll, drawer under lg); needs a signed-in browser |
| DA-11 | Migration 0016 on the real PostgreSQL database | NOT YET RUN | not deployed, by request |
| DA-12 | Browser walkthrough (employee dashboard, admin dashboard with filters and CSV, profile Performance tab, flagged-activity centre and Close) | NOT YET RUN | not deployed, by request |

## Admin UI redesign, Question Bank bulk actions and simplified navigation (8 Dec 2026)

Spec `docs/superpowers/specs/2026-12-08-admin-ui-bulk-questions-design.md`, plan `docs/superpowers/plans/2026-12-08-admin-ui-bulk-questions.md`. Includes the shorter admin home dashboard (Breakdown card). A local preview runs on throwaway SQLite demo data (`.superpowers/preview/`); the real database was not touched and migration 0016 is still not applied.

| ID | Check | Result | Evidence |
|---|---|---|---|
| AQ-01 | Bulk approve / reject / archive ("Delete") / activate / deactivate / move to module: per-row rules, skip reasons, duplicates once, never hard-deleted, approve clears flags on active questions | PASS | `tests/test_question_bulk.py` |
| AQ-02 | "All matching" by filter: count re-checked in one read (409, nothing touched), 5,000 cap (422); picked ids re-checked against the list filters | PASS | `tests/test_question_bulk.py` |
| AQ-03 | Permission: 403 without `questions.manage` on bulk and export; malformed bodies 422 (not 500); every change audited with `bulk: true` | PASS | `tests/test_question_bulk.py` |
| AQ-04 | CSV export: columns, answer keys, formula guard incl. tab / CR, UTF-8 BOM | PASS | `tests/test_question_bulk.py` |
| AQ-05 | Selection model (page, all matching, clear on filter change, ids sent with filter) | PASS | `features/questions/selection.test.ts` |
| AQ-06 | Unified navigation (one list, "Me" group for admins, none for employees, look-alike paths) | PASS | `layouts/navModel.test.ts` |
| AQ-07 | Form kit: unsaved-changes prompt only when dirty, no stale prompt, order-insensitive ticks, "More details" never collapses under the cursor | PASS | `components/ui/form-kit.test.tsx` |
| AQ-08 | Backend full suite (SQLite) | PASS | 523 passed, 1 skipped, 0 failed; ruff clean |
| AQ-09 | Frontend type check, unit tests, production build | PASS | tsc clean; vitest 186/186 (the known `studio.test.ts` 5 s timeout recurred once under load while the backend suite ran; 12/12 alone); `npm run build` succeeds |
| AQ-10 | Independent code review of the whole change | DONE | 0 critical; 4 important and 9 re-graded minors fixed with tests (DEFECT_REGISTER D-063…D-069); deferred items in D-070 |
| AQ-11 | Browser walkthrough (bulk select across pages, 409 refresh, forms' discard prompt, nav "Me", new home dashboard) | NOT YET RUN | local preview started on port 5180; waiting for the owner to sign in |
| AQ-12 | Responsive layout at 375 / 768 / 1280 px and dark mode | NOT YET RUN | needs a signed-in browser |

## TALVO rebrand (9 Dec 2026)

Product renamed to TALVO — Talent Assessment & Development Platform in everything users see. Technical identifiers (database
names, `itap.local` demo addresses, browser storage keys, Docker names) are unchanged on purpose.

| ID | Check | Result | Evidence |
|---|---|---|---|
| IT-01 | Unedited stored e-mail templates and the default sender name refresh from "Merit" and from "SkillOrbit"; customised templates kept; no default template carries an old name | PASS | `tests/test_rename_templates.py` (3 passed) |
| IT-02 | No "Merit" / "TALVO" left in `frontend/src`, `frontend/index.html` or `backend/app` (except the list of old names used by IT-01) | PASS | grep, 9 Dec |
| IT-03 | Sign-in screen shows the TALVO logo, full name, tagline and footer; browser title "TALVO — Talent Assessment & Development Platform" | PASS | local preview, port 5180, screenshot 9 Dec |
| IT-04 | Frontend type check, unit tests, production build | PASS | tsc clean; vitest 186/186; `npm run build` succeeds |
| IT-05 | Backend full suite after the rename | PASS | 525 passed, 1 skipped (`full3.log`, 9 Dec) |
| IT-06 | Sidebar, dashboards, exam screens, e-mail actually delivered, PDF export opened | NOT TESTED | needs a signed-in browser; SMTP not configured |

## TALVO Phase 1 — core correctness (9 Dec 2026)

| ID | Check | Result | Evidence |
|---|---|---|---|
| P1-01 | An employee cannot create a module, edit one (even an earlier proposal of their own), archive, approve, attach material or assign — called directly against the API | PASS | `tests/test_modules_admin_only.py` (6 passed in total) |
| P1-02 | A manager who adds a module for themselves gets it pending; they cannot approve, edit, add material, pause, archive, assign, generate, read or approve its questions (13 direct API refusals); an administrator above them does. An organisation-wide administrator still generates questions for a library module they created | PASS | `tests/test_modules_admin_only.py` (6 passed); D-071, D-074 |
| P1-03 | Earlier employee proposals are kept and can still be approved by a manager; demo data now has heads create modules | PASS | `tests/test_modules.py`, `tests/test_learning.py`, `tests/test_demo.py` (32 passed with P1-01) |
| P1-04 | Saving a question that is nearly the same as an existing one is refused (409) naming the question; "Allow duplicate" saves it and writes `question.duplicate_override` to the audit log; a negated stem and archived questions are not flagged | PASS | `tests/test_question_similar.py` (5 passed, incl. D-075) |
| P1-05 | Question status names shown as Approved / Pending review / Rejected / Deactivated / Archived / Older version, in the filter and the table | PASS | `components/shared/questionStatus.test.ts` (3 passed) |
| P1-06 | `behavior.json` is valid and holds 45 min, Normal mode, unique papers, no late grace, automatic submission; eight kinds of invalid file are refused | PASS | `tests/test_behavior_template.py` (9 of 12) |
| P1-07 | "Standard Examination" is listed first and marked; `/assessment-templates/behavior` is refused to employees; an exam created from it is 45 minutes, Normal mode | PASS | same file (3 of 12) |
| P1-08 | Create Exam has five steps; errors send the admin to the right step; drafts saved by the three-step builder reopen on the matching step | PASS | `studio/steps.test.ts` (6 passed) |
| P1-09 | Sidebar: nine admin sections and six employee sections in the brief's order; every earlier screen still reachable; old addresses redirect, with no redirect chains | PASS | `app/navigation.test.ts` (4 passed) |
| P1-10 | Every role against every protected operation: a role without the permission gets 403 before anything else; a role with it is never refused by the permission check; no 5xx | PASS | `tests/test_role_matrix.py`: 8 roles x 223 operations |
| P1-11 | Only 11 operations need no sign-in (login, registration, activation, password reset, health, time, signed evidence link); the other 313 return 401 to an anonymous caller | PASS | same file |
| P1-12 | Frontend: type check, 199 unit tests, production build; backend lint | PASS | tsc clean; vitest 199/199; `build5.log`; ruff clean |
| P1-13 | Backend full suite after Phase 1 | FIXED | `full6.log`: 556 passed, 2 failed, 1 skipped. Both failures were older tests that created a module as an employee (D-080); corrected and rerun green. Whole-suite rerun: see PC-12 |
| P1-14 | Browser walkthrough of the new sidebar, read-only My Modules and the five-step Create Exam | NOT TESTED | the local preview needs a person to sign in |
| P1-15 | Independent review of the permission changes (read-only, 9 Dec) | FIXED / OPEN | Findings on today's change fixed (D-071, D-074, D-075). Pre-existing findings D-076 and D-077 fixed later the same day (PC-01, PC-02); D-078 open. Earlier text: D-076 (P1), D-077 (P2), D-078 (P3) |

## Performance Centre, dashboards and navigation (9 Dec 2026)

Backend tests are `backend/tests/test_performance_centre.py` (12 tests) and `test_modules_admin_only.py` unless stated; each was written first and seen failing.

| ID | What was checked | Result | Evidence |
|---|---|---|---|
| PC-01 | D-076: a manager examined on a module through a department assignment cannot read, generate or approve its questions; an administrator still can | PASS | `test_modules_admin_only.py` (8 tests) |
| PC-02 | D-077: question analytics refuses report-only access | PASS | same file |
| PC-03 | Master employee table: totals, completed, pending, missed, average, highest, lowest, this week, last week, this month, trend, status; pending and missed are never counted as zero; an employee with no examinations has no score | PASS | `test_master_table_counts_scores_and_trend` |
| PC-04 | Filters (search, department, date range, status, score range, trend), sorting, server paging, invalid sort refused | PASS | `test_master_table_filters_sorting_and_paging` |
| PC-05 | Employees are refused; a department head sees only their department and gets 404 for anyone else | PASS | `test_scope_and_permissions` |
| PC-06 | Weekly view for any week: Monday–Sunday in the organisation time zone, marks, average, previous week and change; previous/next week | PASS | `test_weekly_view_for_any_week` |
| PC-07 | Score matrix: weeks of a month, months of a year, quarters; period average and count per cell | PASS | `test_score_matrix_weekly_monthly_quarterly` |
| PC-08 | Employee record: summary, 12 weeks, 12 months, complete history newest first with marks, percentage, time taken and result | PASS | `test_employee_profile_and_complete_history` |
| PC-09 | CSV exports (employees, weekly, matrix, one employee's history) carry the TALVO heading and exactly the filtered rows; refused for employees | PASS | `test_exports_match_the_filters` |
| PC-10 | Dashboard summary: seven key figures, comparison with the equally long period before, examination activity, score distribution, weekly/monthly trend, departments, flagged activity; filters and scope | PASS | `test_dashboard_summary_kpis_activity_and_comparison` |
| PC-11 | Employee's own progress: counts by state, weekly and monthly averages; a result not yet released to the employee carries no score for them but does for the administrator | PASS | `test_my_weekly_performance_is_my_own_and_hides_unreleased_results` (written before the code, not run red first) |
| PC-12 | Backend full suite on the final code (after the review fixes) | PASS | `full8.log`: 572 passed, 0 failed, 1 skipped (PostgreSQL-only test) |
| PC-13 | Role matrix (8 roles x every protected operation) including the six new operations | PASS | `test_role_matrix.py`, rerun with the new routes |
| PC-14 | Frontend: type check, unit tests, production build | PASS | tsc clean; vitest 207/207 (new: centre helpers 4, dashboard comparison and counters 3, navigation 5); build OK |
| PC-15 | Sign-in page in the browser: TALVO branding, show/hide password, forgot password | PASS | local preview, screenshot 9 Dec |
| PC-16 | Browser walkthrough of the Performance Centre, employee record, new dashboards, ten-item sidebar and Help page | NOT TESTED | the local preview needs a person to sign in |
| PC-17 | Performance Centre response time on a large organisation | NOT TESTED | D-079 |
| PC-18 | Independent read-only review of the Performance Centre (9 Dec): 7 findings, all fixed (D-081…D-084) | FIXED | backend findings covered by PC-19…PC-21; the three screen fixes are type-checked and built, not exercised in a browser |
| PC-19 | Scope follows the permission the caller holds: a performance reviewer sees everyone; a case-assigned assessment reviewer is refused on every centre operation | PASS | `test_results_only_roles_get_the_scope_of_the_permission_they_hold` |
| PC-20 | A result with no marks available is a completed examination, not a 0 % score | PASS | `test_a_result_with_no_marks_available_is_not_a_zero` |
| PC-21 | Filter lists show the modules and examinations assigned to people in the caller's scope | PASS | `test_filter_options_list_modules_and_examinations_in_scope` |

PC-19…PC-21 were written before their fixes but not run red first.

---

## The `itap` folder: rename, database and checks (9 Dec 2026)

| # | Check | Result | Evidence |
|---|---|---|---|
| IF-01 | Old product name in code and configuration | PASS | Text search of the folder (excluding packages, build output, `qa-evidence`, `archive`): found only in the four files that remove the old names from stored data (README section 5) |
| IF-02 | Backend lint | PASS | `python -m ruff check app tests scripts migrations`: all checks passed |
| IF-03 | Frontend type check, unit tests, production build | PASS | `tsc` clean; 209 of 209 tests; build OK |
| IF-04 | Backend full suite in this folder, with this folder's Python environment | PASS | `docs/qa-evidence/backend-full-2026-12-09.log`: 572 passed, 0 failed, 1 skipped (PostgreSQL-only test) |
| IF-05 | `itap` database created (PostgreSQL 16, `pgdata`, port 5433) and backup of 7 Dec 2026 restored | PASS | `pg_restore` exit 0, no errors; 85 tables; 3 users, 1 department, 44 questions, 7 examinations, 7 attempts, 7 results, 283 audit rows |
| IF-06 | Restored database upgraded 0014 -> 0017; audit function renamed | PASS | `alembic upgrade head` exit 0; `alembic_version` = 0017; `pg_proc` has `itap_audit_immutable` |
| IF-07 | Bootstrap on the restored database: stored e-mail templates and sender name refreshed | PASS | Templates containing an old name: 5 before, 0 after; sender name `TALVO`; user count unchanged (3) |
| IF-08 | Application starts against the `itap` database | PASS | `GET /api/health` -> 200 through the application with `DATABASE_URL` on port 5433 |
| IF-09 | `start-db.ps1`, `backup-db.ps1` | PASS | Ran both; `backups/itap-20261209-1442.dump` written |
| IF-10 | Sign-in and screens against the restored database in a browser | NOT TESTED | Needs a person to sign in |
| IF-11 | Migration 0017 on a database that still has the old function name, downgrade path | PARTIAL | Upgrade exercised by IF-06 on real restored data; downgrade not run |

Not restored: anything entered after the 7 Dec 2026 backup. The database the backup came from was not reachable from
this machine (Docker is not running; the Windows PostgreSQL service on port 5432 refused the stored credentials), so the
backup file is the only copy that could be used.

---

## Green theme and compact dashboard (9 Dec 2026)

| # | Check | Result | Evidence |
|---|---|---|---|
| GT-01 | Type check, unit tests, production build after the theme change | PASS | `tsc` clean; 209 of 209 tests; build OK |
| GT-02 | Sign-in page in the browser with the new theme | PASS | Seen at `localhost:5180/login` against the demo database: green brand, dark panel, new font |
| GT-03 | Dashboard hero, compact key figures (seven in one row at 1440 px), charts, leaderboard medals and bars; Results & Performance; Settings | PASS (visual, light theme) | Seen signed in as a demo administrator on the demo database at 1440 px and at about 800 px with the menu drawer open |
| GT-03b | Every other signed-in screen, the examination screen | NOT TESTED | They take the new colours from the shared settings; not opened one by one |
| GT-04 | Dark mode, tablet and mobile widths, colour contrast of the new palette | NOT TESTED | |

### Reference (blue) theme and sign-in page — later on 9 Dec 2026

The green theme above was replaced the same day by the owner's reference design: royal blue, white sidebar, serif titles and figures.

| # | Check | Result | Evidence |
|---|---|---|---|
| RT-01 | Type check, unit tests, production build | PASS | `tsc` clean; 209 of 209 tests; build OK |
| RT-02 | Sign-in page against the reference | PASS (visual) | Seen at 1440 px: light blue panel with grid, serif headline, four staggered feature cards, form card with the blue top bar. The reference's sample figures were not copied: they are not live data |
| RT-03 | Dashboard, white sidebar, Employees, Examinations, Proctoring incidents, employee dashboard in the blue theme | PASS (visual, light theme, 1440 px) | Seen signed in as a demo administrator on the demo database; no new console errors |
| RT-03b | Remaining screens and the examination screen | NOT TESTED | Not opened one by one |
| RT-04 | Dark mode, tablet and mobile widths, contrast | NOT TESTED | |
| RT-05 | Serif typeface | PASS | `@fontsource/instrument-serif` installed and bundled; the browser reports the font loaded and titles and figures render in it; 209 of 209 tests, build OK |

## First sign-in password, new logo, animated sign-in, navy dashboard banner (2026-12-09)

| ID | Check | Result | Evidence |
|---|---|---|---|
| FP-01 | An account still on the password it was created with is asked to choose its own; changing it clears the flag; the new password must differ | PASS | `backend/tests/test_first_signin_password.py`, 6 tests, each seen failing before the code existed |
| FP-02 | Migration 0018 on the itap database | PASS | Backup `backups/itap-20261209-1856.dump` taken first; `0017 -> 0018` applied |
| FP-03 | "Choose your password" screen replaces the application while the flag is set | PASS (visual) | Seen in the preview on the demo database with the flag set by hand; the form was not submitted in the browser |
| FP-04 | Submitting the form in a browser, end to end | NOT TESTED | Passwords are not typed by the assistant; covered at API level by FP-01 |
| FP-05 | New logo, animated sign-in panel, headline spacing | PASS (visual, 1440 px) | Seen in the preview; reduced-motion and mobile widths not viewed |
| FP-06 | Dashboard banner in dark navy | PASS (visual, light theme) | Seen in the preview |
| FP-07 | Frontend type check, tests, build | PASS | 213 of 213 tests; build OK |
| FP-08 | Full backend suite after this change | PASS | 576 passed, 0 failed, 1 skipped (`qa-evidence/backend-full-2026-12-09b.log`). The run began before the last bootstrap change and its two tests; those were run on their own (FP-01) |

## Dark mode and phone width (2026-12-09)

| ID | Check | Result | Evidence |
|---|---|---|---|
| DM-01 | Sign-in page, dark mode, desktop and 375 px | PASS (visual) | Page background was near-black instead of navy (body rule overridden); fixed |
| DM-02 | Dashboard, Employees, Examinations, Proctoring, employee dashboard, Departments, Modules, Question Bank, Results, Notifications, Settings at 375 px in dark mode | PASS (visual) | No sideways scrolling; pill tabs were light grey in dark mode, fixed; a lone last tile now spans the row and tile labels wrap |
| DM-03 | Dashboard at 375 px, light theme | PASS (visual) | |
| DM-04 | Desktop width (1280 px), dark mode: 13 screens scanned for light surfaces and overflow | PASS (scripted scan) | Template tag chips were light, fixed. Screenshots at this width were cropped by the narrow preview pane, so only the left 375 px was seen by eye |
| DM-05 | Dialogs and menus in dark mode: New department, Add employee, account menu, search palette, exam builder page | PASS (visual, 1280 px) | The highlighted row in the search palette was blue on blue; fixed |
| DM-07 | Examination-taking screen in dark mode | NOT TESTED (code review only) | An administrator cannot sit an examination, and the assistant does not sign in as an employee. From the code: deep-toned notice text, the timer chip and the current-question ring were near-black on navy; rules added, not seen in a browser. A demo examination (instance 76) is open for a demo employee for this check |
| DM-08 | Tablet widths; confirm and delete dialogs; date pickers | NOT TESTED | |
| DM-06 | Frontend type check, tests, build | PASS | 213 of 213 tests; build OK |

## Full-page dimensions, finish, new build, CI file (2026-12-09)

| ID | Check | Result | Evidence |
|---|---|---|---|
| FD-01 | Page width on a 1920 px screen: dashboard, Employees, Examinations | PASS (visual, light theme) | Content frame is 1600 px (was 1360 px); no sideways scrolling |
| FD-02 | Page width at 2300 px and above (frame 1840 px); dark mode at 1920 px | NOT TESTED | Rule written, not viewed |
| FD-03 | Frontend type check, tests, production build | PASS | 213 of 213 tests; `frontend/dist` rebuilt |
| FD-04 | Backend lint | PASS | ruff clean; backend tests not re-run (no backend change since 576 passed) |
| FD-05 | `.github/workflows/ci.yml` | NOT CONFIRMED | Pushed to GitHub in commit `cca0a7b`; the run result on GitHub has not been seen |
| FD-06 | Git repository initialised in the itap folder | DONE | Branch `main`, commit `cca0a7b` pushed to `origin`; `.env`, `backups/`, `pgdata/`, `.superpowers/` are ignored |

## Gemini as an AI provider (2026-12-10)

| ID | What was checked | Result | Evidence / notes |
|---|---|---|---|
| GM-01 | Provider choice: no key, Gemini key only, both keys with `AI_PROVIDER` | PASS | `tests/test_gemini_provider.py` (13 tests, written first and seen failing) |
| GM-02 | Request shape for the Interactions API (URL, key in header only, `store: false`, JSON schema) | PASS | Same file; the HTTP call is replaced by a stand-in, no request left the machine |
| GM-03 | Question generation, question review and monthly summary go through Gemini; any failure falls back | PASS | Same file |
| GM-04 | A real call to Gemini with a real key | NOT TESTED | No key is set in `.env` (`GEMINI_API_KEY` is empty). The request format and the model id `gemini-3.8-flash` come from Google's documentation, not from a live reply |
| GM-05 | Full backend suite | PASS | 591 passed, 0 failed, 1 skipped (counted from `docs/qa-evidence/backend-full-2026-12-10.log`; the log has no summary line); ruff clean |
| GM-06 | Frontend type check, tests, build | PASS | tsc clean; 213/213; `frontend/dist` rebuilt |
| GM-07 | Screens in the browser after this change | NOT TESTED | The preview signed itself out after inactivity; nobody signed in again |

## Dashboard speed and layout (2026-12-10)

Measured by `backend/tests/test_dashboard_queries.py` (SQLite test database; `DASHBOARD_QUERY_REPORT=1` prints the
table). Each endpoint is called with a small organisation (5 people, 1 examination) and again after 9 more people sat a
second examination. The figure is the number of SQL statements for one request.

| Endpoint | Before: small → larger | After: small → larger |
| --- | --- | --- |
| `GET /dashboard/overview` | 168 → 314 | 31 → 33 |
| `GET /my/assessments` | 8 → 12 | 8 → 8 |
| `GET /dashboard/analytics` | 18 → 18 | unchanged |
| `GET /dashboard/activity` | 16 → 16 | unchanged |
| `GET /performance-centre/summary` | 11 → 11 | unchanged |
| `GET /dashboard/home` (new: the four above in one request) | not available | 65 → 67 |
| `GET /my/performance/*`, `/my/flags`, `/my/activity`, `/dashboard/me/progress` | 5 to 23 each, not growing | unchanged |

| ID | Check | Result |
| --- | --- | --- |
| DS-01 | The admin overview no longer runs a skill matrix per person; skill gaps for everyone match the per-person matrix exactly (department, designation, individual requirement, inactive skill) | PASS |
| DS-02 | No dashboard endpoint runs more statements when the organisation grows (allowance: 3) | PASS |
| DS-03 | `GET /dashboard/home` returns exactly what the four separate requests return; an employee gets 403; a department head gets their team | PASS |
| DS-04 | The "Employees" tile (`/performance-centre/summary`) leaves out deactivated, rejected and deleted accounts (seen failing first: 5 instead of 2) | PASS |
| DS-05 | Admin dashboard first screen: 4 data requests became 1 (the filter option lists and the setup status are unchanged) | PASS (code and type check; not watched in a browser) |
| DS-06 | Response times, Core Web Vitals (LCP, INP, CLS), PostgreSQL query plans, large data volume and concurrent users | NOT TESTED |
| DS-07 | New admin and employee dashboard layouts looked at in a browser, desktop and mobile | NOT TESTED (needs a signed-in session) |

The millisecond figures the measurement prints come from an in-memory SQLite database on a busy development machine and
are not evidence of production response times; only the statement counts are reported here.

## Sign-in after registering, and the new look (2026-12-10)

| ID | Check | Result |
| --- | --- | --- |
| RG-01 | With no mail delivery configured, a registration goes straight to "waiting for approval" and no verification e-mail is queued (seen failing first) | PASS |
| RG-02 | With mail delivery configured, the address is still verified first | PASS |
| RG-03 | An administrator can approve a person whose verification e-mail never arrived, and that person can then sign in (seen failing first: 409) | PASS |
| UI-01 | Timeline, fact chips, card highlight and the Examinations workspace: type check, 220 frontend tests, production build | PASS |
| UI-02 | The new dashboard and Examinations page looked at in a browser (light, dark, mobile, reduced motion) | NOT TESTED (needs a signed-in session) |

## One examination for many departments and people (2026-12-10)

Audit findings (what existed, what was missing) and what this change adds. Tests: `backend/tests/test_campaign.py`
(SQLite test database, real rows through the API).

| ID | Check | Result |
| --- | --- | --- |
| CP-01 | Audience: entire organisation, several departments, added individuals and a leave-out list; each person once; inactive people never included | PASS |
| CP-02 | Audience preview: totals, department/designation breakdown, each person's topics, incomplete profiles named with what is missing; employees cannot call it | PASS |
| CP-03 | Personal papers (`scope: "own_topics"`): each person's questions come from department + designation skills and their own expertise topics; same count for all; no question given to two people; one examination and one session, four assignments | PASS |
| CP-04 | A person with no topics blocks publishing, is named, and no version is created | PASS |
| CP-05 | Too few questions for a topic blocks publishing with the exact numbers | PASS |
| CP-06 | The assignment records department, designation and topics at assignment; a later move does not change that examination's paper or record | PASS |
| CP-07 | Publishing twice (double click, repeated request) keeps one version and one assignment each; a real change still makes a new version | PASS |
| CP-08 | One request from the builder creates, publishes and allocates; same difficulty mix for everyone; the left-out person gets nothing; an employee cannot read another person's paper | PASS |
| CP-09 | The same request keeps nothing when it is blocked | PASS |
| CP-10 | Monitoring: filter by department and designation, average and evaluated count, reminder sent once per person and not repeated within the hour | PASS |
| CP-11 | Two administrators publishing at the same moment on PostgreSQL (the second gets a clear conflict) | NOT TESTED (handled in code; no concurrent test yet) |
| CP-12 | Worker restart in the middle of allocation; 100-person and larger campaigns; e-mail provider failure during a campaign | NOT TESTED in this change (allocation is all-or-nothing per session and e-mail retry already has tests) |
| CP-13 | New screens (audience breakdown, personal papers switch, monitoring filters and Remind) in a browser | NOT TESTED (needs a signed-in session) |
| CP-14 | Mandatory "Tell us what you work on" onboarding; automatic activation policy for invited accounts; campaign state names from the brief; background allocation job with progress | NOT BUILT yet |

Known limits: an expertise topic counts for questions only when a skill with the same name exists (topics have no
questions of their own); semantic duplicate detection is the existing identity check (same root, normalised text,
near-identical wording), not a new model-based one.


## Recruitment, department skills and audit fixes (2026-12-14)

Backend tests run on SQLite locally and on PostgreSQL 16 in the pipeline. Browser checks were not possible (no
signed-in session), so every screen below is "type check, unit tests and build" only.

| ID | Check | Result |
| --- | --- | --- |
| DS2-01 | Several skills added to a department at once (existing by id, new by name), still there when read again, repeat adds nothing, no duplicate skill | PASS |
| DS2-02 | One requirement edited or removed; the skill stays in the catalogue | PASS |
| DS2-03 | Designation skills take precedence over the department's for the same skill | PASS |
| RC-01 | Recruiter creates a job from the existing skill catalogue; employees are refused; a recruiter cannot open the employee directory | PASS |
| RC-02 | Candidates added once; one person can apply to several jobs; repeat adds nobody | PASS |
| RC-03 | Candidates never appear in employee counts, the directory or pickers | PASS |
| RC-04 | Pipeline moves in order, final stages are final, every move recorded with who made it | PASS |
| RC-05 | One assessment for all applicants from the job's required skills; equal split; different papers; second request refused | PASS |
| RC-06 | Too few questions: refused with exact numbers; nothing kept | PASS |
| RC-07 | Candidate enters only by personal link; six employee endpoints and module creation answer 403; no password sign-in | PASS |
| RC-08 | Sitting the examination moves the application to evaluated; recruiter sees score and per-skill result; candidate sees no score | PASS |
| RC-09 | Hiring manager limited to own jobs; cannot review a closed application; hiring manager must be able to review | PASS (seen failing first) |
| RC-10 | Unexpected failure while publishing leaves no assessment and no candidate accounts | PASS (seen failing first) |
| RC-11 | Results use a fixed number of SQL statements: 13 with 3 candidates; was 25 with 9, now within 16 | PASS (seen failing first) |
| RC-12 | Job skill suggestions from department and designation | PASS (seen failing first) |
| NAV-01 | Employee lands on own dashboard; reviewer on Review desk; recruiter on Recruitment; no redirect to a page they cannot open | PASS |
| NAV-02 | Every Create exam action opens the standard builder | PASS (seen failing first) |
| E2E-01 | Browser journeys A to H of the brief (organisation setup, onboarding, internal campaign, recruitment, question bank, performance, proctoring with real hardware, reliability) | NOT TESTED |
| VOL-01 | 500 employees and 1,000 candidate applications; concurrent publishing on PostgreSQL; worker restart | NOT TESTED |

RC-01 to RC-08 and DS2-01 to DS2-03 were written before the code but first run after it, so they were not seen failing.

## Restructure and fixes (2026-12-22)

| ID | Check | Result |
| --- | --- | --- |
| RS-01 | With "Entire organisation", the live check counts everyone and respects people left out; a question someone already had is refused | PASS (seen failing first) |
| RS-02 | An unexpected failure while publishing from the builder leaves no examination | PASS (seen failing first) |
| RS-03 | Recruitment results use the same number of SQL statements for one finished candidate as for three | PASS (seen failing first) |
| RS-04 | The stylesheet split into seven files builds to exactly the same CSS as before (same checksum) | PASS |
| RS-05 | `test_reviewer_scope` failed on unchanged code from 2026-12-22 on: it simulates 20 December but row creation times came from the real clock. In tests, new rows now follow the simulated clock | PASS (seen failing first) |
| RS-06 | The reorganised screens looked at in a browser | NOT TESTED (needs a signed-in session) |
