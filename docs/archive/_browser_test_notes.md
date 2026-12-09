# Browser test notes (working file — folded into TEST_RESULTS.md / DEFECT_REGISTER.md at the end)

## Pass 1 — 3 Dec 2026, demo stack (PostgreSQL, API :8001, Vite :5174), code before the gap-closure merge

| ID | Role | Test | Result |
|---|---|---|---|
| B1-01 | Admin | All 35 pages load, no JS errors, no failed API calls | PASS |
| B1-02 | Admin | 26 reports return rows; CSV/XLSX/PDF export 200 for each | PASS |
| B1-03 | Admin | Generate 10 template questions for a module → drafts 2→12; approve one → 11 | PASS |
| B1-04 | Admin | Assessment detail: Hybrid builder and Adaptive plan tabs load real data | PASS (after fix D-002) |
| B1-05 | Employee | Wrong password → "Incorrect e-mail or password", stays on /login | PASS |
| B1-06 | Employee (abhishek.mishra, QA) | Sign in → /my overview with own data | PASS |
| B1-07 | Employee | API isolation: /employees, /questions, /assessments, /audit-logs, /reports/*, /dashboard/organization, /review-queue, /system/automation, /email/settings, /performance/cycles, /development/plans, /instances, /skills/matrix → 403; /work-items and /goals return only own rows | PASS |
| B1-08 | Employee | Exam runner: header shows "ends 6:30:00 pm (window close)" (deadline = min(start+duration, window close)); palette states; "All answers saved" | PASS |
| B1-09 | Employee | Refresh mid-exam → answers and palette restored after pressing Start | PASS (UX defect D-005) |
| B1-10 | Employee | PUT answer after deadline → 410 "deadline has passed"; POST start again → 409 "No attempts remaining" | PASS |
| B1-11 | Employee | Result 572: module breakdown (0+1+0−1.25) and skill breakdown (−0.5−0.25−0.25−0.25+1) both sum to total −0.25/11; percentage clamped to 0 | PASS |
| B1-12 | Dept head (ananya.iyer, DevOps) | /employees → 9 rows, all DevOps; /employees/28 (QA) → 403; plans, work, skills matrix, org dashboard, department comparison all DevOps only; /questions, /audit-logs, /email/settings, /system/automation → 403 | PASS |
| B1-13 | Employee | Server auto-submit with browser closed | NOT EXERCISED in pass 1 (attempt was submitted by hand in the pane); covered by acceptance_e2e.py; repeat in pass 2 |

## Defects seen in pass 1
- D-001 (P2, fixed) Review desk "Plans to approve" capped at 100 (real 170).
- D-002 (P2, fixed) Adaptive plan employee picker listed only directly targeted users (20 of 34).
- D-003 (P3) `/roles` (role + permission matrix) readable by any signed-in employee.
- D-004 (P3) "Opens in 496:01:57" — long countdowns shown in hours; should read "in 20 days".
- D-005 (P2) Exam start screen shows "Start examination" when an attempt is already in progress; should say "Resume examination" and show remaining time for that attempt.
- D-006 (P2, a11y) Exam option buttons and login inputs have no accessible name (label not associated).
- D-007 (P3) Total score can be negative (−0.25/11) with negative marking; percentage is clamped to 0 but the raw score is shown as is.
- D-008 (P3) Department head sees names of all assessments (other departments') in /assessments; question_quality report is org-wide for scoped managers (titles and stats only, no answer keys).

## Security review findings (3 Dec 2026) and status
- S-001 (P1, fixed, verified) App started with placeholder SECRET_KEY outside Docker → `core/config.py` now refuses to start (checked: placeholder refused, real key accepted).
- S-002 (P2, fixed, NOT verified in a container — Docker Desktop will not start on this machine) nginx appended client X-Forwarded-For and API port was published on all interfaces → nginx overwrites the header with $remote_addr; API port bound to 127.0.0.1.
- S-003 (P2, fixed, not container-verified) No CSP / X-Frame-Options; nested nginx locations dropped security headers → `frontend/security-headers.conf` included in every location.
- S-004 (P2, open) Rate limit keyed on IP+e-mail only (password spraying), counters per process.
- S-005 (P2, open) Empty ENCRYPTION_KEY silently derives from SECRET_KEY.
- S-006 (P2, open) No server-side logout; token in localStorage.
- S-007..S-013 (P3, open) login timing/failed-login audit; snapshot content-type and post-close snapshots, unlimited recording chunks; performance.cycles scope for custom roles; question managers as exam takers; public /api/docs; password max length (bcrypt 72 bytes); DOCX/PDF zip-bomb guard.
- S-014 (P3, fixed) `.dockerignore` now excludes `.env.*`.
- S-015 (P3, fixed, unit-tested) Pagination bar showed "Showing 30–30 of 30" on a page past the end.

## Six-role accounts (demo data; all use the demo password, never written here)
Super Administrator admin@skillorbit.local · Administrator amit.chauhan@demo… (org_admin) · Department Head ananya.iyer@demo… (DevOps), anjali.mukherjee@demo… (second department) · Manager gaurav.patil@demo… (team_lead, QA) · Assessment Reviewer aditya.joshi@demo… (exam_reviewer only) · Employee abhishek.mishra@demo… (QA, id 28).

## Baseline role × endpoint matrix (pass 1, code before merge) — status:rows
order: super | admin | head | manager | reviewer | employee
/roles 200 for all six (D-003) · /permissions 200|200|403|403|403|403 · /employees 50|50|9|8|50|403 · /employees/28 (QA) 200|200|403|200|200|200(own) · /questions 605|403|403|403|403|403 · /assessments 11 for the first five (D-008) |403 · /instances 75 for the first five (D-008) |403 · /audit-logs 200|200|403|403|403|403 · /reports/employees 47|47|9|403|403|403 · /dashboard/organization 200 for first five |403 · /review-queue 3|403|403|403|3|403 · /system/automation, /email/settings 200|200|403×4 · /performance/cycles 200|200|200|403|403|403 · /development/plans 208|403|50|30|403|403 · /skills/matrix 200×5|403 · /work-items 582|15|127|93|14|13 · /goals 263|7|54|42|7|7
Observations: Administrator (org_admin) has no questions/review/development permissions by design (see ROLE_PERMISSION_MATRIX.md). Assessment Reviewer holds employees.view + assessments.results org-wide by role definition, so it sees the employee directory, skills matrix and organisation dashboard — to be confirmed as intended (D-009, P3).

## Additional role accounts (set up 3 Dec 2026 by role assignment on demo employees)
Assessment Reviewer 2: aishwarya.ramesh@demo… (Platform) · Assessment Manager: bhavna.choudhary@demo… (Platform) · Performance Reviewer: deepak.thakur@demo… (Platform) · Reviewer 1 aditya.joshi is in DevOps · Department heads: DevOps ananya.iyer, Security anjali.mukherjee, QA ishita.chatterjee, Support pooja.desai, Platform swati.deshpande.
Decision recorded: D-009 — reviewers restricted to assigned cases (product owner, 3 Dec 2026). Old status docs to be archived under docs/archive/, not deleted.

## Account validation (3 Dec 2026, before merge) — sign-in OK for all 10; roles exactly as intended
super_admin: employee+super_admin (26 permissions) · org_admin: employee+org_admin (14) · department_head ×2 (DevOps, Security): department_head+employee (12) · team_lead: employee+team_lead (8) · exam_reviewer ×2: employee+exam_reviewer (4 today; must be 3 after D-009 removes employees.view) · assessment_manager: assessment_manager+employee (6) · performance_reviewer: employee+performance_reviewer (5) · employee: employee (0).
To re-validate on the merged build, plus: Reviewer 1 assigned DevOps cases, Reviewer 2 Platform cases.

## Extra acceptance controls (owner, 3 Dec 2026)
- Reviewer assignment: assign / reassign (old loses access at once, also with an open session) / unassign / guessed id / two departments / workload counts / audited history.
- publish_at <= opens_at enforced by the backend on create, edit, reschedule, recurrence and direct API.
- Every role's home page: zero 403 responses, no permission toasts, figures match authorised lists, navigation shows only permitted items.

## Merge gate (owner, 3 Dec 2026)
- Post-merge permission check per role by CODE, not just count: super 26 · admin 14 · department head 12 · manager 8 · assessment manager 6 · performance reviewer 5 · assessment reviewer 3 · employee 0.
- Migrations: no duplicate ids, single Alembic head, upgrade tested on a COPY of the demo database first, data and encrypted values preserved, recovery steps noted.
- Release blockers: reviewer cross-department access, unauthorised evidence access, failed server-side auto-submit, broken examination permissions.
- No new feature cycle after merge unless testing finds a genuine requirement gap.

## Pass 2 (merged code, isolated gate stack: copy of demo DB upgraded 0007→0009, API :8002, web :5175) — 3 Dec 2026
Migration gate: pg_dump 13 MB → restore OK → `alembic upgrade head` OK (0008a, 0008b, merge 0009; single head) → `alembic check` clean → tables 81→82 (auth_throttle), rows 85,962→85,961 (only change: role_permissions 75→74 = exam_reviewer loses employees.view). Encrypted-value check vacuous (demo DB has no stored SMTP password / evidence files) — NOT proven.
Permissions by code after migration: super 26, org_admin 14, department_head 12 (×2), team_lead 8, assessment_manager 6, performance_reviewer 5, exam_reviewer 3 = assessments.results, evidence.view, exams.review (×2), employee 0. PASS.
Role × endpoint (super|admin|headDev|headSec|lead|rev1|rev2|amgr|prev|emp):
- /roles, /roles/1, /permissions, /roles/options: 200|200|403×8 → D-003 PASS.
- /assessments: 11|11|3|3|3|0|0|11|11|403; /instances: 75|75|20|8|21|0|0|75|75|403; /assessments/7 lead/rev 403 → D-008 PASS (API).
- reviewers: /employees 403, /dashboard/organization 403, /skills/matrix 403, /review-queue 0 until assigned, /review-queue/workload 403 → D-009 PASS (API).
- /reports/question_quality: 385|385|151|106|403… (scoped) ; /docs, /openapi.json 404 for all (S-013 PASS).
- Note: performance_reviewer is org-wide by role definition (sees 50 employees, 11 assessments, 75 instances, 208 plans).
Reviewer assignment (items 1→attempt 58, 7→attempt 439; R1=10, R2=33): assign → each reviewer sees only own case (200/200), other's case 403/403, guessed attempt 403, employee 403, DevOps head 403; reassign A to R2 → R1 with the SAME token 403 at once, R2 200; unassign → both 403; reviewer self-assign 403; workload counts match; history shows review.assign audit rows. PASS (API level; UI still to check).

### Gate follow-ups (owner controls A/B, isolation) — 3 Dec 2026
- A: one-row difference = role_permissions 75→74 only (exam_reviewer loses employees.view); all other table counts unchanged; new empty table auth_throttle. PASS.
- B: Encryption preservation across migration on a FRESH pre-migration copy (skillorbit_enc, separate evidence dir): test SMTP password, evidence snapshot and learning material written at revision 0007, read back identical before, `alembic upgrade head`, read back identical at 0009 (raw SQL + ORM), files on disk are ciphertext, key fingerprint unchanged, startup key policy accepts the key. PASS. (script: scratchpad/encryption_gate.py)
- Isolation: gate stack = separate database skillorbit_gate (same local PostgreSQL server process, different database), separate evidence dir, own API :8002 + worker (pid differs) + web :5175, same keys as .env; original demo stack :8001/:5174 still answers on OLD code (serves /api/docs 200 while gate returns 404). Not a separate Compose project — Docker is unavailable on this machine. Gate logs: 0 tracebacks, 0 HTTP 500. alembic current 0009, one head. Worker heartbeat 4 s old, 10 jobs, none failing; /system/attention reports explicit encryption key.
- Dashboard authorisation: home page of all 10 accounts loads with 0 responses ≥400, no toasts; landing: reviewers /admin/reviewer, employee /my, others /admin. PASS.
- Menu sweep (every sidebar page per role, API responses ≥400 or error text): super 18 pages, admin 17, DevOps head 15, manager 26, reviewer 11, assessment manager 15 — 0 issues. (performance reviewer, employee in progress; hub sub-tabs swept separately.)

## Pass 2 continued — final merged code, gate stack restarted with TWO API processes (:8002, :8003) + worker, web :5175 (test tab on the separate origin http://[::1]:5175 so its sign-in is not shared with other tabs)
Automated: full backend suite on merged code 288 passed / 1 failed / 1 skipped → failure was my own config change (api_docs_enabled); fixed; rerun of test_auth_security + test_api_hardening + test_demo + test_reviewer_scope = 33 passed, exit 0. Full-suite rerun and PostgreSQL race run: see TEST_RESULTS. Frontend: tsc clean.
Tab sweep (hub sub-tabs, API ≥400 or error text): super 26, admin 15, DevOps head 15, Security head 15, manager 12, reviewer1 5, reviewer2 5, assessment manager 14, performance reviewer 9, employee 3 = 119 tabs, 0 issues. Reviewer Assessments hub = Examination monitoring + Evaluation only. Gap: JS console errors not captured per page in that sweep (buffer overflow) — to repeat with in-page error capture.
Live security, first (cut-off) run, 2 processes: S-006 logout → same token 401 on both processes PASS; S-007 timing unknown 2365 ms vs known 2419 ms PASS; failed-login audit rows without password PASS; S-004 account throttle alternating A/B → 429 at attempt 10, correct password then 429 on both PASS; employee cannot clear (403), admin clear 200 + audit `auth.lockout_clear` PASS; sign-in works after clear PASS. Second run INVALID (per-IP spray window from run 1 still active → every login 429). Spray/72-byte/docs checks still to run cleanly.
Observation: login takes ~2.1–2.4 s on this machine under load (bcrypt + throttle writes).
Observation (policy): server-side logout revokes ALL of that user's sessions (token_version), so signing out in one browser ends an exam session in another.
Assessment Studio (super admin, UI): step 1 name/type → step 2 audience (2 employees) → step 3 skill → save draft = Draft #12, URL ?id=12 → reload reopens at step 3 with data (draft recovery PASS) → step 4 add 4 bank questions (Selected 4 questions · 4 marks) → step 5 Save and validate: "Ready: 4 question(s) per attempt for 2 eligible employee(s)" → step 6 duration 2 → step 7 Normal → step 8 → step 9 review lists every section, warning "No schedule yet" → Publish dialog → "Published version 1", lands on /admin/assessments/12. PASS. Step-8 form: publication after opening shows "Publication must be on or before the opening time". PASS.
Publication rule via API: schedule with publish_at > once_at → 422 "The publication time must be on or before the opening time"; valid → 201, instance 76 lifecycle scheduled. Before publish: employee list does not contain it, start → 403 "not assigned". After publish minute: visible (phase upcoming), notification "Assessment published: …", lifecycle published, start → 409 "not open yet". PASS.
D-004 My assessments: "Opens in 20 days / 13 days / 6 days / 1:40" PASS.
Normal exam, camera+mic permissions both DENIED in this browser: start screen has no device check; getUserMedia called 0 times; options are radios named "Option A: …"; timer + "ends 8:02:30 pm"; palette states; "All saved". PASS (D-006 exam part PASS).
D-005: reload mid-exam → "Your examination is in progress. The clock kept running: 01:43 left (ends 8:02:30 pm)… Resume examination". PASS.
Browser-closed auto-submit (attempt 573, employee abhishek): 2 answers saved, 1 marked, tab CLOSED, no app page open; after deadline: status evaluated, submit_reason time_expired, submitted_at = deadline 14:32:30.698Z exactly; result raw 1 / credited 1 / max 4 / 25 %, correct 1, wrong 1, unanswered 2; late answer 410 "deadline has passed"; restart 409 "No attempts remaining"; start screen "You have already submitted"; score identical on re-read. PASS.
Two-tab takeover (attempt 574, employee divya): tab B "Resume examination" → Q1 restored, saves OK, timer continues (01:56 → 01:43, no reset); tab A next action → 409 /attempts/574/navigate (not 401), dialog "This examination is open in another tab … this tab has stopped saving answers", user still signed in, no further save requests, same attempt id. PASS.
Submit dialog: Answered 2 / Unanswered 2 / Marked 0, lists questions 3, 4, time remaining; Submit → "Examination submitted … Recorded by the server at 8:04:11 pm"; duplicate POST submit 200 with unchanged result. Result page: score 0/4, scoring rules text (negative marking, multi-select, raw vs credited), By skill Linux 0/4, By module Linux build hosts 0/4, per-question answers with explanation, Dispute/Flag buttons. PASS.

## New defects found in pass 2
- D-010 (P2 a11y, open) Assessment Studio step 1: type cards are buttons without accessible names; name field's accessible name is its placeholder.
- D-011 (P3, FIXED) My assessments "Upcoming" sorted latest-first → now soonest first.
- D-012 (P2, FIXED, to retest) At opening time the card said "Open now" but stayed under Upcoming with no Start until refresh (list polled every 30 s) → countdown now triggers a refetch when it ends.
- D-013 (P2, FIXED, retested) Stat tiles (CountUp) showed 0 in a background tab / when animation frames are paused (seen: result page "Wrong 0, Unanswered 0" vs API 2/2) → real value is now the initial and fallback value. Retest: tiles show 2 / 2 in a background tab.
- D-014 (P3, open) Pickers in Studio step 2 flash "Nothing to choose from" while loading.
- D-015 (P3, note) Per-IP spray limit (30 failed logins / 5 min) also blocks correct-password sign-ins from that IP for the window — an office behind one NAT address can be locked out by one noisy client.

### Proctored mode — pass 2 (assessment 13, instance 77). Environment: built-in browser pane, camera AND microphone permission = denied (hardware not usable here)
Configured policy before the tests: tab_switch warn → final_warn → submit; window_blur same; fullscreen_exit warn, warn, final_warn; camera_lost / microphone_lost warn → final_warn → submit with grace 15 s; auto_submit = false; require_fullscreen true; copy/paste + right-click blocked (deterrent).
- UI, both devices denied: start screen explains proctoring and that copy/paste blocking is a deterrent; device check shows Browser Passed, Camera Failed + "Permission was denied. Allow the camera for this site… then press Retry", Microphone Failed (same); Start disabled before and after ticking consent. PASS (both-denied case only; single-device denial + Retry-after-grant need a real browser with devices → NOT YET RUN).
- Backend enforcement (API as employee): start without device check 412; start with forged {mode: normal, camera_ok…} 412; device-check camera_ok=false 412; microphone_ok=false 412; consent_given=false 412 "Consent is required"; 0 attempts created; review queue unchanged (3 → 3) = consent refusal records no incident. PASS.
- API-driven attempt 575 (device check attested through the API — NOT hardware evidence): tab_hidden#1 warn, tab_visible logged (info, duration 4000 ms), fullscreen_exit#1 warn, fullscreen_enter logged, tab_hidden#2 final_warn, camera_lost within_grace then camera_restored logged (duration 5000 on the loss), microphone_lost within_grace / restored, network_lost/restored logged, unknown event type 422; third and fourth tab_hidden = final_warn (NOT submitted because auto_submit=false) — attempt stayed in_progress. Events carry occurrence, severity (medium/high/low/info), action_taken, duration_ms, review_status. PASS.
- S-008: valid PNG snapshot 201; text declared as image/png 422 "does not match the declared image type"; HTML declared as image/jpeg 422; snapshot with another attempt's event_id 422. PASS. S-010: recording chunk upload 410 "Continuous recording is disabled" (recordings removed rather than capped). PASS. S-009: after submit, snapshot 409 "The attempt is closed; no further evidence is accepted". PASS. (Observation: a proctoring EVENT posted after submit was still accepted with 200 → D-020.)
- Evidence access: snapshot 1 → super 200; reviewer1/reviewer2 (unassigned), both department heads, manager, the exam taker, administrator, assessment manager → 403; audit `evidence.access` rows 0 → 1. After assigning case 10 to reviewer 2: reviewer2 events 200, snapshot 200, review 200; reviewer1 snapshot 403; classify by reviewer2 200 (false_positive), by reviewer1 403, by employee 403. Audit trail: review.assign, evidence.access ×2, exam.review_view, proctoring.classify. PASS.
- Reviewer UI (reviewer 2): lands on Review desk; sees only the 2 cases assigned; opens /admin/attempts/575; empty note refused ("A note explaining the decision is required"); decision False positive + note → toast "Decision recorded", item resolved, all pending events of the attempt false_positive, history: review.assign by System Administrator, review.false_positive by Aishwarya Ramesh; workload reviewer 2: completed 1, pending 1. PASS.

### More defects (pass 2)
- D-016 (P2 a11y, open) Proctoring consent checkbox has no accessible name (reads "on").
- D-017 (P3, open) Device check says "press Retry" but the button stays labelled "Allow camera and microphone".
- D-018 (P2, open) Start screen says "tab switching: Warn → Final Warn → Submit" although auto_submit is off for the assessment (third switch is only a final warning + review flag).
- D-019 (P3, open) Review desk "Proctoring incidents" lists recovery / informational events (tab_visible, *_restored, network_*) as awaiting a decision.
- D-020 (P3, open) Proctoring events are still accepted after the attempt is submitted.

### Security / fixes, pass 2 (3 Dec 2026, ~20:15–20:30)
- Live security script, clean run on two API processes (:8002/:8003, shared DB): 12 of 13 PASS — S-006 logout 401 on both processes; S-007 timing unknown 2462 ms vs known 2446 ms, 40 auth.login_failed rows with no password; S-004 account limit 429 after 10 alternating attempts, correct password then refused on both, employee clear 403, admin clear 200 + `auth.lockout_clear` audit, sign-in works after clear, spray of 36 addresses blocked from attempt 16, signed-in sessions unaffected (200); S-013 docs/redoc/openapi 404 on both, >72-byte password 422 "Password is too long: at most 72 bytes", session intact after refusal. S-013d (exactly 72 bytes) NOT RUN in that pass — blocked by the per-IP spray window the script itself had just triggered (script ordering); re-run separately (see below).
- S-011: new test `test_cycles_list_respects_scope_for_custom_roles` — custom role with only performance.review: no cycles while nobody reports to it; after one report, only the organization cycle, status count 1, department cycle hidden, reviews list = that one person. 1 passed.
- S-012: covered by `test_answer_key_holders_never_sit_exam_and_session_takeover` (assessment manager listed as a target is not assigned; start → 403).
- D-020 FIXED: proctoring events after the attempt is closed are no longer recorded ({"action":"none","recorded":false}, 200 so a late page_close beacon is harmless). New test `test_no_events_after_the_attempt_is_closed`; proctoring + exam engine files 43 passed.
- PostgreSQL concurrency: the real-thread race `test_parallel_threads_on_postgres` PASSES on PostgreSQL alone. The earlier 20-minute hang was the preceding test `test_interleaved_allocators_never_overlap`, which simulates allocator B inside allocator A's thread; on PostgreSQL A's `SELECT … FOR UPDATE` makes B wait for A forever (self-deadlock in the test, which is the row lock working). Test made dialect-aware: on PostgreSQL B gets a 1.5 s lock_timeout and must be refused by the lock, A then completes; on SQLite the unique-constraint path is unchanged. Re-run on PostgreSQL in progress.
- Observation: a guessed nonexistent attempt id returns 404 while an existing out-of-scope id returns 403 (existence of an id is distinguishable; no data is exposed).
- S-013d PASS (separate run after the spray window): change to exactly 72 bytes 200; sign-in with it on process B 200; 71-byte prefix 401; old token after change 401; password restored 200. Live security total 13/13.

### Owner request (3 Dec 2026): camera and microphone must stay on during the exam
Scope decision: applies to PROCTORED exams for the whole attempt; Normal exams stay device-free (earlier owner requirement: Normal must never request camera/microphone).
Already present: streams kept for the whole attempt, self-view with camera/mic status, blocking overlay when a track ends/mutes, devicechange + permission-change monitoring, camera_lost/restored and microphone_lost/restored events with grace period.
Added (backend, this session): answers on a proctored attempt are refused with 423 `devices_required` ("Your camera must be on to continue… the clock keeps running") while the latest browser report for the camera (incl. permission_revoked) or microphone is a loss older than the grace period; a *_restored event lifts it. Tests: `test_camera_and_microphone_must_stay_on_to_answer` (within grace 200, after grace 423 camera, restore 200, mic loss 423, restore 200, permission_revoked 423, restore 200) and `test_normal_exam_never_needs_devices` — 2 passed; ruff clean.
Frontend (UI workstream, in progress): overlay blocks keyboard answering too, reconnect re-binds tracks and reports only the device that was off, per-device status from real track state, live mic level bar in the self-view, 423 handled (answer kept as not saved, retried after reconnect, never a logout).
Limitation: the block relies on the browser reporting device loss; a modified client that never reports a loss is not caught by this rule (device checks are browser-side by nature) — the device check at start, snapshots and human review remain the other layers.
