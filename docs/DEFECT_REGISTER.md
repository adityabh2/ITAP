# TALVO — Defect Register

Status values: **OPEN** · **FIXED-VERIFIED** (fix retested, evidence given) · **FIXED-RETEST PENDING** (fix made, not
yet retested in the stated way) · **ACCEPTED** (known, deliberately not changed). Priorities: P1 critical … P4 cosmetic.
The December test reports and `docs/archive` named in this register were removed on 23 Dec 2026 and readable in Git history (`git show 97e0aea:<path>`).
Evidence abbreviations as in `docs/TEST_RESULTS.md` (N = `docs/archive/_browser_test_notes.md`; test IDs refer to
`TEST_RESULTS.md`). IDs are the original ones from the test log.

Prefixes: **D-** functional/UX defects from browser passes · **S-** security review findings (3 Dec 2026) ·
**T-** defects in tests or test scripts (not in the product).

## Summary

| Status | D | S | T | Total |
|---|---|---|---|---|
| FIXED-VERIFIED | 18 | 13 | 2 | 33 |
| FIXED-RETEST PENDING | 2 | 2 | 0 | 4 |
| OPEN (design decision) | 1 | 0 | 0 | 1 |
| ACCEPTED | 0 | 0 | 0 | 0 |
| **Total** | **21** | **15** | **2** | **38** |

Count of D- rows in § 1 on 7 Dec 2026, after the dashboards work (D-055…D-062): 47 FIXED-VERIFIED, 3 FIXED-RETEST PENDING, 3 OPEN.
After the admin UI and Question Bank bulk work of 8 Dec 2026 (D-063…D-070): 52 FIXED-VERIFIED, 5 FIXED-RETEST PENDING, 4 OPEN. The table above predates the modules and dashboards rows and was not recounted.
After TALVO Phase 1 of 9 Dec 2026 (D-071…D-078): 57 FIXED-VERIFIED, 5 FIXED-RETEST PENDING, 7 OPEN (new open: D-076 P1, D-077 P2, D-078 P3).
After the Performance Centre work of 9 Dec 2026 (D-076, D-077 fixed; D-079…D-084 added): 62 FIXED-VERIFIED, 7 FIXED-RETEST PENDING, 6 OPEN.

S-007…S-013 were reported as one group in the security review and are split into seven rows below (see § 2).
UI retests of the final build (D-010…D-019, D-021) are from the coordinator's real-browser retest report of
3 Dec 2026 (built-in pane, `http://[::1]:5175`); test IDs DR-11…DR-22 in `TEST_RESULTS.md`.

## 1. Functional defects (D-)

| ID | Priority | Area | Description / reproduction | Root cause (where known) | Fix (file) | Retest evidence | Status |
|---|---|---|---|---|---|---|---|
| D-001 | P2 | Review desk | "Plans to approve" showed 100 although 170 were waiting | Count taken from a capped list | `frontend/src/features/dashboard/ReviewerDashboard.tsx` (real count from API total) | DR-01: 170 shown (N § Defects seen in pass 1) | FIXED-VERIFIED |
| D-002 | P2 | Adaptive planning | Adaptive plan employee picker listed only directly targeted users (20 of 34) | Department/designation targets not expanded | `backend/app/modules/assessments/adaptive.py` | DR-02: 34 listed; B1-04 PASS | FIXED-VERIFIED |
| D-003 | P3 | Roles | `GET /roles` (role + permission matrix) readable by any signed-in user | Sign-in-only guard | `backend/app/modules/organization/router.py` (`roles.manage` or `settings.manage`; new `/roles/options`) | DR-03: 200\|200\|403×8 for /roles, /roles/1, /permissions, /roles/options | FIXED-VERIFIED |
| D-004 | P3 | My assessments | Long countdowns shown as hours ("Opens in 496:01:57") | Formatter had no day unit | `frontend/src/components/shared/Countdown.tsx` | DR-04: "Opens in 20 days / 13 days / 6 days / 1:40" | FIXED-VERIFIED |
| D-005 | P2 | Exam start | Start screen offered "Start examination" with an attempt already in progress | Start screen unaware of running attempt | `in_progress_attempt` on `/my/assessments` + briefing; idempotent start (`resumed: true`) — `backend/app/modules/examinations/service.py`, `frontend/src/features/examinations/ExamRunner.tsx` | DR-05 / EXM-07: "Resume examination", 01:43 left | FIXED-VERIFIED |
| D-006 | P2 (a11y) | Exam, login | Exam option buttons and login inputs had no accessible name | Labels not associated | Exam options as named radios/checkboxes (`ExamRunner.tsx`); `Field` component associates labels (`frontend/src/components/ui/form.tsx`) | Exam part DR-06 PASS; login part DR-07 PASS (browser accessibility tree on /login: textbox "E-mail", textbox "Password" — gate stack, 3 Dec 2026) | FIXED-VERIFIED |
| D-007 | P3 | Results | Total can be negative (−0.25/11) with negative marking; % clamped to 0 but raw shown unexplained | — | `raw_score` + `credited_score` + `scoring_rules` text (`backend/app/modules/examinations/service.py`, `frontend/src/features/examinations/ResultDetail.tsx`) | DR-08: rules text on result page; `test_negative_total_raw_vs_credited` | FIXED-VERIFIED |
| D-008 | P3 | Assessments scope | Dept head saw all assessment names; question_quality report org-wide for scoped managers | Lists not scoped to caller | Scoped lists, details, counts, adaptive plan, allocation; guessed ids 403 (`backend/app/modules/assessments/service.py`, `backend/app/modules/reports/`) | DR-09; ROL-11 (385\|385\|151\|106\|403) | FIXED-VERIFIED |
| D-009 | P3 | Reviewer role | Assessment Reviewer held `employees.view` + org-wide results → saw directory, skills matrix, org dashboard | Role definition + org-wide scope | `exam_reviewer` = assessments.results + exams.review + evidence.view, assignment-scoped (`backend/app/core/permissions.py` `ASSIGNMENT_SCOPED_ROLES`; `backend/app/modules/evaluation/`); migration 0008b | DR-10, REV-01…REV-06, MIG-04 | FIXED-VERIFIED |
| D-010 | P2 (a11y) | Assessment Studio | Step-1 type cards are buttons without accessible names; name field's name is its placeholder | — | UI workstream (`frontend/src/features/assessments/wizard/`) | DR-11: 1 radiogroup, 11 named radios with aria-checked, Name input labelled, 0 unnamed buttons | FIXED-VERIFIED |
| D-011 | P3 | My assessments | "Upcoming" sorted latest first | Sort direction | `frontend/src/features/examinations/MyAssessments.tsx` (soonest first) | DR-12: sorted 6, 13, 20 days | FIXED-VERIFIED |
| D-012 | P2 | My assessments | At opening time card said "Open now" but stayed under Upcoming without Start until refresh (30 s poll) | No refetch on countdown end | `MyAssessments.tsx` / `Countdown.tsx` (refetch when countdown ends) | DR-13: opened 15:08:00Z, "Available now" + Start at 15:08:02.7Z without reload | FIXED-VERIFIED |
| D-013 | P2 | Stat tiles | CountUp tiles showed 0 in a background tab (result page "Wrong 0 / Unanswered 0" vs API 2/2) | Value only set by animation frames | `frontend/src/components/ui/surface.tsx` (real value initial + fallback) | DR-14: 2 / 2 in background tab | FIXED-VERIFIED |
| D-014 | P3 | Assessment Studio | Step-2 pickers flash "Nothing to choose from" while loading | Empty state shown during load | UI workstream (Studio pickers) | Fix shipped with unit tests (Vitest 79 passed); loading flash not re-observed live (DR-15) | FIXED-RETEST PENDING (fixed – unit tested) |
| D-015 | P3 | Sign-in throttle | Per-IP spray limit (30 failed / 5 min) also blocks correct-password sign-ins from that IP; an office behind one NAT address can be locked out by one noisy client | Design of S-004 per-IP window | — | Observed in SEC-07 / SEC-04 second run | OPEN (P3, design decision — accepted trade-off unless the owner decides otherwise) |
| D-016 | P2 (a11y) | Proctoring | Consent checkbox has no accessible name (reads "on") | — | UI workstream | DR-16: accessible name "I have read the notice and consent to proctoring for this examination." | FIXED-VERIFIED |
| D-017 | P3 | Proctoring | Device check says "press Retry" but the button stays "Allow camera and microphone" | — | UI workstream (device check) | DR-18: "Retry device check" after the first attempt; Start stays disabled | FIXED-VERIFIED |
| D-018 | P2 | Proctoring | Start screen says "tab switching: Warn → Final Warn → Submit" although auto_submit is off (3rd switch is only a final warning + review flag) | Text not derived from `auto_submit` | Briefing returns `security.auto_submit` and `max_tab_switches` (backend); `frontend/src/features/examinations/policy.ts` | DR-19: "Warning → Final warning (flagged for review). This assessment is never submitted automatically for a violation" | FIXED-VERIFIED |
| D-019 | P3 | Review desk | "Proctoring incidents" lists recovery / informational events (tab_visible, *_restored, network_*) as awaiting a decision | Filter on event type missing | `frontend/src/features/dashboard/incidents.ts` | DR-20: tile 5 = 5 listed rows, no recovery/logged-only events | FIXED-VERIFIED |
| D-020 | P3 | Proctoring | Proctoring events accepted (200) after the attempt was submitted | No closed-attempt check for events | `backend/app/modules/proctoring/service.py` (returns `{"action":"none","recorded":false}`, 200) | PRO-06 FAIL → DR-17 `test_no_events_after_the_attempt_is_closed` PASS (43 passed) | FIXED-VERIFIED |
| D-021 | P2 | Pagination UI | A page past the end (old link, e.g. question bank `?page=40`) showed the empty state "No questions match – adjust the filters" and hid the pagination bar, so there was no way back; same pattern on ~20 list pages | Each page treated an empty past-the-end page as "no results" | Central: `frontend/src/services/api-client.ts` detects an empty page past the end of any paged response and fires an event; `frontend/src/hooks/useListParams.ts` moves the URL to the last real page | DR-21 FAIL → DR-22: questions `?page=40` → page 7 of 7 (601–605); employees `?page=9` → page 3 of 3 (51–51); tsc clean; hook tests 20 passed | FIXED-VERIFIED |

Owner decision (3 Dec 2026, recorded): "camera and microphone must stay on during the exam" applies to **proctored**
exams for the whole attempt (backend 423 `devices_required` + UI); **Normal** exams stay device-free, per the earlier
owner requirement that Normal exams never request camera or microphone.

## 2. Security findings (S-)

S-007…S-013 were reported **as one group** ("P3, open") in the security review of 3 Dec 2026. They are split here
as agreed: S-007 login timing + failed-login audit · S-008 snapshot content type · S-009 evidence after close &
foreign event_id · S-010 recording chunk limits · S-011 performance.cycles scope for custom roles · S-012
answer-key holders taking exams · S-013 API docs / password length / zip-bomb.

| ID | Priority | Area | Description / reproduction | Root cause (where known) | Fix (file) | Retest evidence | Status |
|---|---|---|---|---|---|---|---|
| S-001 | P1 | Config | App started with placeholder `SECRET_KEY` outside Docker | No startup check | `backend/app/core/config.py` refuses placeholder | SEC-01 | FIXED-VERIFIED |
| S-002 | P2 | Proxy | nginx appended client `X-Forwarded-For` (spoofable IP for throttling); API port published on all interfaces | Header appended; port binding | `frontend/nginx.conf` (overwrite with `$remote_addr`); `docker-compose.yml` (`127.0.0.1:${API_PORT}`) | SEC-02 BLOCKED (Docker) | FIXED-RETEST PENDING |
| S-003 | P2 | Headers | No CSP / X-Frame-Options; nested nginx locations dropped security headers | nginx `add_header` inheritance | `frontend/security-headers.conf` included in every location | SEC-03 BLOCKED (Docker) | FIXED-RETEST PENDING |
| S-004 | P2 | Sign-in | Rate limit keyed on IP+e-mail only (password spraying), counters per process | In-memory limiter | DB-backed throttle `backend/app/core/rate_limit.py` (10/min per IP+e-mail, 30 failed/5 min per IP, 15-min cool-down after 10 failures/15 min, 429 + Retry-After, admin clear, audited); migration 0008a `auth_throttle` | SEC-04…SEC-08 (live, 2 processes) | FIXED-VERIFIED |
| S-005 | P2 | Encryption | Empty `ENCRYPTION_KEY` silently derived from `SECRET_KEY` | Implicit fallback | `backend/app/core/crypto.py` (explicit key for new installs; legacy derived key works with warning in `/system/attention`); `python -m app.cli rotate-encryption-key` (`backend/app/cli.py`); compose requires the key | SEC-09; MIG-06, MIG-08 | FIXED-VERIFIED (rotation: unit test only) |
| S-006 | P2 | Sessions | No server-side logout; token in localStorage | Stateless JWT only | `POST /auth/logout` bumps `token_version` (`backend/app/modules/auth/`) | SEC-10 | FIXED-VERIFIED (all sessions of the user end — policy note) |
| S-007 | P3 | Sign-in | Login timing revealed whether an e-mail exists; failed logins not audited | bcrypt skipped for unknown e-mail | Dummy bcrypt; audit `auth.login_failed/login/logout/activate` (`backend/app/modules/auth/service.py`) | SEC-11 (2462 vs 2446 ms; 40 audit rows without password) | FIXED-VERIFIED |
| S-008 | P3 | Evidence | Snapshot content type trusted from the client | No content check | Magic-byte check (`backend/app/modules/proctoring/service.py`) | SEC-14 | FIXED-VERIFIED |
| S-009 | P3 | Evidence | Snapshots accepted after close; event_id of another attempt accepted | Missing state/ownership checks | Same file: 409 after close; event_id must belong to attempt | SEC-14, SEC-15 | FIXED-VERIFIED |
| S-010 | P3 | Evidence | Unlimited recording chunks | No limit | Continuous recording disabled (410) instead of capped | SEC-16 | FIXED-VERIFIED |
| S-011 | P3 | Performance | `performance.cycles` list not scoped for custom roles with only `performance.review` | Unscoped list | `backend/app/modules/performance/service.py` | SEC-17 / AUT-07 | FIXED-VERIFIED |
| S-012 | P3 | Exams | Question managers (answer-key holders) could be assigned and sit exams | No exclusion | Never assigned; start 403 (`backend/app/modules/examinations/service.py`, assessments) | SEC-18 | FIXED-VERIFIED |
| S-013 | P3 | API / auth / uploads | Public `/api/docs`; passwords > 72 bytes silently truncated by bcrypt; DOCX/PDF zip-bomb | Defaults | Docs off unless `ENABLE_API_DOCS=true` (`backend/app/main.py`); > 72 UTF-8 bytes refused (`backend/app/core/security.py`); zip-bomb guards (`backend/app/modules/learning_modules/materials.py`) | SEC-12 (13/13 live), SEC-13 | FIXED-VERIFIED |
| S-014 | P3 | Packaging | `.dockerignore` did not exclude `.env.*` | — | `.dockerignore` | SEC-19 (file read; image build BLOCKED) | FIXED-VERIFIED |
| S-015 | P3 | Pagination UI | Bar showed "Showing 30–30 of 30" on a page past the end | — | `frontend/src/components/ui/pagination.tsx` | SEC-20 unit test | FIXED-VERIFIED |

## 3. Test defects (T-)

| ID | Priority | Area | Description / reproduction | Root cause (where known) | Fix (file) | Retest evidence | Status |
|---|---|---|---|---|---|---|---|
| T-001 | P3 | Backend tests | `test_interleaved_allocators_never_overlap` hung ~20 min on PostgreSQL | Test simulated allocator B inside allocator A's thread while A held `SELECT … FOR UPDATE` → self-deadlock (proves the row lock works) | `backend/tests/test_allocation_concurrency.py` made dialect-aware: on PostgreSQL B gets a 1.5 s `lock_timeout` and must be refused, A completes, papers disjoint; SQLite path unchanged | AUT-05: 42 passed, 0 skipped on PostgreSQL | FIXED-VERIFIED |
| T-002 | P4 | Live security script | S-013d (exactly 72-byte password) could not run in the first clean live pass: the script's own spray check had just triggered the per-IP window, so every later login returned 429 | Check ordering in `security_live.py` (script, not product) | S-013d run separately after the window expired | SEC-12: S-013d PASS; live total 13/13 | FIXED-VERIFIED |
| T-003 | P3 | Backend tests | `test_platform::test_department_transfer_preserves_history` returned 422 instead of 200 once in a full-suite run (4 Dec), after the new rule "a newly chosen designation must belong to the department" (org setup, migration 0010) | Not found: the test passes alone, with its own file, with every other file before it in two halves, and in a later full run (342 passed, 1 skipped). The 422 message was not captured | None yet; the rule only fires when the designation changes, and this test changes only the department | Watch the next full runs. If it recurs, capture the response body (the test helper prints it) | OPEN — INTERMITTENT |
| D-024 | P2 | UI shell | Sidebar highlight stayed on Home on every admin page | `offsetTop` measured against the tooltip wrapper, and React Router's NavLink marks `/admin` as active for every admin path | Measure with getBoundingClientRect against the list and tag the active item with `data-active`; `end` on Home | Browser: highlight top 218/142/104/26 px for Security / Modules & Exams / Organization & People / Home | FIXED-VERIFIED |
| D-025 | P3 | Exams list | Row actions overflowed; Delete cut off at 1440 px | Three text buttons in one cell | Icon buttons with tooltips and labelled aria | Browser screenshot | FIXED-VERIFIED |
| D-026 | P2 | Exam engine | POST /exams/{id}/start returned 422 "query.request missing" after audit context was added | `audit_request_context` typed its request as Any | Typed as fastapi.Request | test_integrity_hardening::test_exam_start_with_audit_request_context | FIXED-VERIFIED |
| D-027 | P2 | Frontend API client | An expired exam session (401 session_expired) would sign the employee out | Shared client signed out on any 401 | Skip sign-out for code session_expired (exam screen resumes instead) | tsc + vitest; code review | FIXED (not browser-tested with a live exam) |
| D-028 | P3 | Home dashboard | Upcoming exams card half empty; small heatmap | Row-spanning card with short list | Pinned summary footer with calendar link; larger heatmap cells | Browser screenshot | FIXED-VERIFIED |
| D-029 | P1 | Exam detail page | Opening an exam crashed with React error #310 | The Delete feature added two hooks after the page's early "loading" return, so the hook count changed between renders | Hooks moved above every early return (`frontend/src/features/assessments/AssessmentDetail.tsx`); all components scanned for the same pattern | Browser: exam detail loads; no other cases found | FIXED-VERIFIED |
| D-030 | P2 | Quick exam | Quick-create counted administrators in the audience while generation (correctly) excluded them, so an admin-only choice was "created" with nobody assigned | Audience count did not subtract answer-key holders | `_target_people` / `audience_count` subtract them; 422 when nobody is left (`backend/app/modules/assessments/templates.py`) | test_exam_templates::test_quick_create_never_counts_answer_key_holders, ::test_audience_count_leaves_out_answer_key_holders | FIXED-VERIFIED |
| D-031 | P2 | Docker | 502 from the web container after rebuilding only the backend | nginx resolved `backend` once at start and kept the old container address | Per-request resolution through Docker DNS (`frontend/nginx.conf`) | `--force-recreate` of backend alone: no 502 | FIXED-VERIFIED |
| D-032 | P2 | Exam Studio builder | Template default skills would have replaced the skills chosen for the exam in the create request | Object spread order (`...cfgBody(cfg)` after `skill_ids`) | Spread first, explicit fields after (`frontend/src/features/assessments/studio/ExamBuilder.tsx`) | Caught by tsc (TS2783) before release; tsc clean | FIXED-VERIFIED |
| D-033 | P3 | Tests | `test_api_hardening::test_get_endpoints_never_leak_secrets` failed for the new `/assessment-templates/{key}` routes | The test needs a sample value for every path parameter | Sample `key` = "technical" (`backend/tests/test_api_hardening.py`) | Test passes | FIXED-VERIFIED |
| D-034 | P3 | Build process | `docker compose build backend` rebuilt nothing; the stack kept running the previous API image (migration 0014 missing) | In docker-compose.yml only the `migrate` service has `build:`; backend and worker reuse its image | Build with `docker compose build migrate frontend` (documented here) | After rebuilding `migrate`: `alembic current` = 0014 | FIXED-VERIFIED |
| D-035 | P1 | Exam Creation Home | Home tab crashed ("Cannot read properties of undefined (reading 'length')") | `/assessments` returns a plain array when no `page` is given; the home expected the paged shape | Requests send `page=1&page_size=…` (`frontend/src/features/assessments/studio/ExamHome.tsx`) | Browser: home renders drafts and recent exams | FIXED-VERIFIED |
| D-036 | P2 | Exam Studio builder | Changing step, or a failed step check, left the page scrolled at the bottom, so the new step or the error was out of view | The app scrolls an inner container, not the window; smooth scrollIntoView also did nothing in the embedded browser | Instant `scrollIntoView` on the header on every step change, and onto the first invalid field when a check fails (`ExamBuilder.tsx`) | Browser, 375 px: scrollTop 1612 → 0 on Continue; failed check brings the name field to y≈388 | FIXED-VERIFIED |
| D-037 | P3 | Exam Studio builder (mobile) | Header squeezed the exam name to "New…" between the back link and the save badge | Title shared one flex row at 375 px | Title takes its own row below `sm` (`ExamBuilder.tsx`) | Browser, 375 px: full name shown | FIXED-VERIFIED |
| D-038 | P3 | Exam Studio builder | The "Questions needed" warning stayed after lowering the question count | Pool error only cleared on step change | Any config change clears it (`setCfg` in `ExamBuilder.tsx`) | tsc clean; not yet re-checked in the browser | FIXED |
| D-039 | P1 | Proctored exam start | When the server refused to start (e.g. 409 "Questions needed"), the device-check screen showed nothing; the button just stopped spinning | The page catches the start error and stores it; DeviceCheck copied the error prop into state only on first render | DeviceCheck follows the page's error and keeps ownership of the stream (`frontend/src/features/examinations/ExamRunnerDevices.tsx`) | Browser: 409 message shown under the consent box | FIXED-VERIFIED |
| D-040 | P3 | Device check | A long camera label (no spaces) ran across into the privacy notice | No word breaking on the status line | `break-words` + `overflow-wrap:anywhere` (`ExamRunnerDevices.tsx`) | Browser: label wraps inside its card | FIXED-VERIFIED |
| D-041 | P3 | Exam briefing | "…review by a person.You review the privacy notice…" (missing space) | JSX line break swallowed the space | Explicit space (`ExamRunner.tsx`) | tsc clean | FIXED |
| D-042 | P2 | Exam screen (narrow windows) | Below the two-column breakpoint the camera self-view filled the full width under the question | The palette column stacks and the card stretched | Self-view capped at 240 px until `lg` (`ExamRunner.tsx`) | tsc clean; not re-checked in the browser (the test attempt was already submitted) | FIXED |
| D-043 | P3 | Exam builder: question picker | Picker opened on "All skills" instead of the exam's skill | Filter state initialised when the builder first mounted (before skills were chosen) | Reset skill filter and page each time the picker opens (`studio/QuestionPicker.tsx`) | tsc clean; frontend rebuilt | FIXED |
| D-044 | P3 | Exam builder: "Questions needed" | With "Allow repeats" on, the OK line still said "a full paper of new questions" | Fixed wording | Says questions may repeat when repeats are allowed (`studio/ShortfallPanel.tsx`) | tsc clean; frontend rebuilt | FIXED |
| D-045 | P2 | Exam builder: hand-picked questions | Saving a draft with already-seen hand-picked questions was refused (409) although the builder said drafts may be saved | Server checked seen questions for every publish mode | Drafts keep them with a warning; publish still refuses (`assessments/templates.py`) | test_chosen_seen_questions_save_as_draft_with_warning | FIXED-VERIFIED |
| D-046 | P2 | Exam builder: hand-picked questions | A weekly / 15th-30th exam with hand-picked questions gave the same people the same questions every session | Fixed question list served as-is each session | Repeating schedules with hand-picked questions require "allow repeats" (409 otherwise) | test_chosen_questions_on_repeating_schedule_need_repeats | FIXED-VERIFIED |
| D-047 | P2 | Exam builder: question check | Check re-ran on unrelated edits and exam creation ran the full fix search | Whole config in the query key; fixes always computed | Key limited to fields that affect the verdict; creation skips fixes | test_quick_create_shortfall_skips_fix_search | FIXED-VERIFIED |
| D-048 | P2 | Exam builder: permissions | Generate / Approve shown to users without question-bank or module rights (403 on click) | Not permission-gated | Gated by `questions.manage` / `modules.manage` | tsc clean | FIXED |
| D-049 | P3 | Exam builder | Template change does not re-apply the designation's suggested level; switching back to automatic does not restore "different paper per person"; pre-feature org templates show Intermediate whatever their mix; "Generate" fix pre-fills the first skill; hand-picked order lost when shuffling is off | Deferred minors from review | — | Review | OPEN |
| D-050 | P2 | Modules: Create assessment | Quick-create from the "Module completion" template always failed (422) | System template stored `kind="module"`, which is not an allowed exam kind | Template is `kind="training"`, 20 questions / 30 min / 70 %; existing system rows upgraded on start (`assessments/templates.py`) | test_module_completion_template_defaults, test_quick_create_with_module_ids | FIXED-VERIFIED |
| D-051 | P3 | Tests | API-hardening test looped on the new `/` → frontend redirect | Test client followed redirects back to itself | Test uses `follow_redirects=False` (`tests/test_api_hardening.py`) | Full backend suite | FIXED-VERIFIED |
| D-052 | P3 | Modules: notifications | "Module approved" notification linked to `/my/modules`, which no longer exists | Old route kept in the message | Links to `/my/learning` (`learning_modules/service.py`) | test_module_approved_notification_links_to_my_learning | FIXED-VERIFIED |
| D-053 | P2 | Modules: progress | Employees could set their own module progress to any percent and mark a module complete without opening it | Progress was self-reported | Progress counts only sections read in the in-app reader; "completed" refused below 100 % (`learning_modules/reading.py`, `learning.py`); self-report dialog removed (`learning/MyLearning.tsx`) | test_modules_workflow.py reader/progress tests | FIXED-VERIFIED |
| D-054 | P2 | Modules: files | Scanned, encrypted, empty or damaged files were accepted silently and looked usable | Extraction ran inline and its failure was not shown | Background processing with Waiting / Reading / Ready / Failed and the reason, plus Retry and Replace (`learning_modules/processing.py`, `materials.py`, `modules/ModulePage.tsx`) | test_modules_workflow.py extraction tests | FIXED-VERIFIED |
| D-055 | P2 | Dashboards: scope | Roles that reach the new dashboards without "reports.view" (e.g. Performance Reviewer, Assessment Reviewer) were scoped as "own department and reports": near-empty "Team performance" for an org-wide role, and possibly reports' results for a reviewer | Scope always taken from "reports.view" | Scope from the first accepted permission the caller holds (`reports/activity.py` `view_perm`, `org_analytics.py`) | test_analytics_scope_follows_the_permission_the_caller_holds; test_org_activity_for_reviewer_uses_assignment_scope | FIXED-VERIFIED |
| D-056 | P2 | Dashboards: speed | One database query per result row for the time zone (about 20,000 per analytics load at 5,000 results) and one per open assignment for "pending" | Time zone looked up on every call | Time zone cached per request; pending counted with one batched query (`reports/personal.py`) | Existing dashboard suites green; no timing test | FIXED-RETEST PENDING |
| D-057 | P3 | Dashboards: date range | "This week" ran five weeks when the week started in the previous month (e.g. 2 Dec → 30 Nov … 5 Jan) | End date built from today's month with the start day | `components/dashboard/useUrlFilters.ts` | useUrlFilters.test "week that starts in the previous month" | FIXED-VERIFIED |
| D-058 | P2 | Flagged activity | Stage counts (last 30 days) did not match the list under them (all time); the admin "New flagged events" tile opened an undated list | The two calls used different default dates | Both use the same dates, 30 days by default; tile passes its range (`security/Incidents.tsx`, `dashboard/AdminDashboard.tsx`) | tsc; page wiring, no browser check yet | FIXED-RETEST PENDING |
| D-059 | P3 | Flagged activity | A closed case could be re-decided, leaving an inconsistent stage and an old close time | Resolve did not check `closed_at` | Re-deciding a closed case answers 409 (`integrity/service.py`) | test_closed_incident_cannot_be_redecided | FIXED-VERIFIED |
| D-060 | P3 | Admin dashboard | Average tile read "Target null%" with no results in range; employees tile said "active in this period" for active accounts | Target was null when nothing was in range; wrong wording | Target falls back to the default pass mark; wording "active accounts" (`org_analytics.py`, `AdminDashboard.tsx`) | test_analytics_target_is_never_null | FIXED-VERIFIED |
| D-061 | P4 | Flagged activity | Clicking an item in the Activity tab reloaded the whole app | Plain link instead of router link | `security/Incidents.tsx` | tsc; no browser check yet | FIXED-RETEST PENDING |
| D-062 | P3 | Dashboards: known gaps | Deferred from the final review: employee result paging ordered by evaluation time but dated by release time; /security/overview returns empty (not 403) for out-of-scope filters and its attempt figures ignore some filters; security date filters use UTC days; average tile mixes all-time average with range change; O(n²) chart labels; module filter loads every assessment; a head's "departments" count includes indirect reports' departments | — | — | Final review 7 Dec 2026 | OPEN |
| D-063 | P2 | Question Bank bulk actions | Picked rows that had left the filtered list (e.g. archived one by one after ticking, or ticked while the previous filter's rows were still shown) could still be acted on | Ids were sent without the filter; checkboxes enabled on placeholder rows | `questions/bulk.py` (ids re-checked against the filter, skipped "No longer matches the filters"); `selection.ts`; `Questions.tsx` | `test_picked_ids_are_rechecked_against_the_filters`; `selection.test.ts` | FIXED-VERIFIED |
| D-064 | P2 | Question Bank bulk actions | After "The matching questions changed" (409) the selection stayed on and the list was not refreshed, so retrying failed again | Error only toasted | `questions/BulkBar.tsx` (clears selection, refetches, says "select again") | tsc; no browser check yet | FIXED-RETEST PENDING |
| D-065 | P2 | Question Bank bulk actions | Bulk Approve skipped flagged (active) questions as "Already active", leaving their flags open | Approve accepted only draft/blocked | `questions/bulk.py` | `test_bulk_approve_resolves_flags_on_active_questions` | FIXED-VERIFIED |
| D-066 | P3 | Question Bank bulk actions | Malformed request bodies (text ids, non-object filter, text numbers) returned 500; filter selection counted and fetched in two reads | No body validation; separate count query | `questions/bulk.py` (`clean_body`, single read) | `test_bulk_rejects_malformed_bodies`; `test_bulk_by_filter_rechecks_the_count` | FIXED-VERIFIED |
| D-067 | P3 | Question export | CSV formula guard missed cells starting with tab or carriage return; export audit did not say what was exported | — | `questions/bulk.py` | `test_export_guards_tab_and_carriage_return` | FIXED-VERIFIED |
| D-068 | P3 | Forms | "More details" collapsed while the user cleared its only filled field and could not be hidden; the discard bar could reappear on reopen; untick/re-tick looked like an unsaved change; Esc during a save closed without asking | Section state derived from values; bar state not reset; array order compared | `ui/form.tsx`, `ui/dialog.tsx`, `hooks/useUnsavedGuard.ts`, six form dialogs | `components/ui/form-kit.test.tsx` | FIXED-VERIFIED |
| D-069 | P4 | Navigation / bulk bar | "Me" stayed open on management pages after opening it by hand; "Select all N" offered above the 5,000 limit; bulk buttons usable from the keyboard while running; last summary survived a filter change | — | `layouts/AppShell.tsx`, `questions/BulkBar.tsx`, `Questions.tsx` | tsc; no browser check yet | FIXED-RETEST PENDING |
| D-070 | P4 | Admin UI: known gaps | Deferred from the final review: bulk audit names (`question.activate/deactivate/approve`) differ from single-action names (`restore/block/quality_approve`); no Module column or status sort in the bank list; unticking one row during "all matching" drops to this page without a notice; bulk actions do not top up module exam pools (single actions don't either) | — | — | — | OPEN |
| D-071 | P2 | Modules: a manager's own module | A department head or manager (not organisation-wide) who adds a module for themselves gets it "pending". First fixed on 9 Dec by letting owners manage their own modules; an independent review the same day showed that let the owner shape the exam they sit (topics, material, pause, assignments), so that fix was withdrawn. Final rule: the module waits for someone above them, who approves and runs it; the owner cannot edit it. | By design: the owner is examined on the module | `learning_modules/service.py` (`can_manage`, `module_for_manager` unchanged from before) | `tests/test_modules_admin_only.py::test_a_manager_cannot_run_a_module_they_are_examined_on` | FIXED-VERIFIED |
| D-072 | P2 | Modules: employees could create and edit modules | `POST /modules` and `PUT /modules/{id}` accepted any signed-in user (the proposal workflow). TALVO makes the module library administrator-only: both now need `modules.manage`, as do material uploads; the employee screens are read-only. | — | — | `tests/test_modules_admin_only.py`; `tests/test_role_matrix.py` | FIXED-VERIFIED |
| D-073 | P3 | Question Bank: near-duplicates were only found by a report | Saving a question that differed from an existing one by a word was accepted; only exact duplicates were refused. Saving now warns (409) and the override is audited. Editing an existing question into a near-duplicate is still not checked. | — | — | `tests/test_question_similar.py` | FIXED-VERIFIED (create; other paths: D-078) |
| D-074 | P1 | Modules: owner could shape or generate the questions they are examined on | Introduced by the first D-071 fix on 9 Dec, caught the same day (own review: generation; independent review: material, topics, auto-generation on create/approve, archive/pause, assignments), before any build. The owner rule was removed again; generation additionally refuses a module the caller owns unless they are organisation-wide. | Ownership added to a shared helper without reviewing every caller | `learning_modules/service.py`, `question_generation/service.py` | same test as D-071 (13 direct API refusals) | FIXED-VERIFIED |
| D-075 | P2 | Question Bank: duplicate override not always audited | With "Allow duplicate", an exact copy whose scenario text differed was saved without a `question.duplicate_override` audit row; an exact copy of a question pending review was reported as "very similar". Both fixed. | Fingerprint ignores the scenario, similarity does not | `questions/service.py` | `tests/test_question_similar.py` (5 passed) | FIXED-VERIFIED |
| D-076 | P1 | Exam integrity: question access is checked against the module owner, not everyone examined on it | Pre-existing (found by the 9 Dec review). A manager can create a module owned by a report, assign it to their own department (which includes themselves) and still read its questions with answers, generate and approve them. `ensure_question_reader` and the generate guard test `user_id` only. Also: a custom role giving the owner `questions.manage` bypasses the owner rule. | Audience (owner + assigned) not used in the check | `ensure_question_reader` and the generate guard now use `examined_on` (owner, or assigned personally / by department / by designation). Residual by design: a holder of `questions.manage` sees the whole bank, so a custom role that gives an examinee that permission still exposes questions — do not grant it to people who sit exams | `test_modules_admin_only.py::test_a_manager_examined_on_a_module_through_an_assignment_cannot_reach_its_questions` (red then green, 9 Dec) | FIXED-VERIFIED |
| D-077 | P2 | Reports: question analytics not scoped | Pre-existing (found by the 9 Dec review). `/question-analytics` accepts `reports.view` (department heads have it) and returns the titles of every question served, across the organisation. | No scope filter | `/question-analytics` now requires `questions.manage` (report access alone is refused) | `test_modules_admin_only.py::test_question_analytics_needs_question_bank_permission` (red then green); role matrix rerun | FIXED-VERIFIED |
| D-078 | P3 | Question Bank: near-duplicate check gaps | Only single "create" is checked: bulk create, import, edit, module-exam questions and generated drafts are not; the check reads the whole bank on every save (slow on very large banks); two simultaneous saves can both pass. | First version | — | — | FIXED 2026-12-22 (every path uses `questions/duplicates.py`; the bank is read once per process and saves are serialised on PostgreSQL; `test_question_duplicates.py`, 5 tests seen failing first. Two simultaneous saves were not tested on PostgreSQL) |
| D-079 | P3 | Performance Centre: aggregation is done per request in the application | The centre pages its answers on the server, but each request reads every assigned examination of the people in scope and aggregates in Python. Correct and fast on the test data; not measured on a very large organisation (tens of thousands of assignments). The Module and Examination filter lists show the first 200 entries. | First version | — | — | OPEN |
| D-080 | P3 | Tests: two older tests still created modules as an employee | `test_api_hardening::test_system_attention` and `test_modules_workflow::test_module_approved_notification_links_to_my_learning` failed in the full run after modules became administrator-only (found by `full6.log`: 556 passed, 2 failed). | Tests not updated with the rule | Both now insert a legacy pending module directly | rerun 9 Dec, both pass | FIXED-VERIFIED |
| D-081 | P1 | Performance Centre: switching view crashed the page | Found by review before release. The previous view's answer was reused as a placeholder for the next view, whose fields differ. | Placeholder kept across query keys | Placeholder kept only within the same view (and the same employee on the record page) | type check and build; not exercised in a browser | FIXED-RETEST PENDING |
| D-082 | P2 | Performance Centre: scope used the wrong permission | Found by review. Results-only roles were scoped by `reports.view`: a performance reviewer saw nobody, and a case-assigned assessment reviewer who is someone's manager saw that person's whole history. | `_people` hard-coded `reports.view` | Scope uses the permission the caller holds; case-assigned reviewers are refused (403) | `test_results_only_roles_get_the_scope_of_the_permission_they_hold` | FIXED-VERIFIED |
| D-083 | P2 | Performance Centre: a result with no marks available counted as 0 % | Found by review. Evaluation stores 0 % when the maximum is 0; the centre averaged it. | No `max_score > 0` check | Such a record is completed but carries no score | `test_a_result_with_no_marks_available_is_not_a_zero` | FIXED-VERIFIED |
| D-084 | P3 | Performance Centre: filter and link mismatches | Found by review. Module filter was empty for roles without `modules.manage`; flagged-activity figures ignored the module/examination filter and could undercount past 50,000 events; the "Need attention" tile linked to an unfiltered list. | First version | Filter lists come from `/performance-centre/options`; flags follow the filters, newest first; the tile link carries the dashboard period and filters | `test_filter_options_list_modules_and_examinations_in_scope`; link and flags filter not separately tested | FIXED-RETEST PENDING |

| P-01 | P1 | Proctoring (tab switching) | One tab switch recorded as two violations (window_blur + tab_hidden), escalating warnings twice as fast | Chrome fires blur just before visibilitychange; both were reported | Blur settles 600 ms and is dropped when the page becomes hidden; focus only reported after a reported blur (`frontend/src/features/examinations/ExamRunner.tsx`) | PROCTORING_BROWSER_TEST_RESULTS.md P-01 / PB-05 | FIXED-VERIFIED |
| P-02 | P3 | Proctoring (timeline) | tab_visible "returns" recorded without a preceding switch | visible state reported unconditionally | Return reported only after a recorded tab_hidden (`ExamRunner.tsx`) | PROCTORING_BROWSER_TEST_RESULTS.md P-02 | FIXED-VERIFIED |
| P-03 | P1 | Proctoring (privacy) | Camera/microphone stayed on after the exam when "Reconnect devices" had been used | Page stopped only the original stream; the reconnected stream was never stopped | Exam screen releases its current stream on every end path and reports stream swaps to the page (`ExamRunner.tsx`) | PROCTORING_BROWSER_TEST_RESULTS.md P-03 / PB-11 | FIXED-VERIFIED |
| D-022 | P3 | Calendar | "+N more" jumped to the month list instead of showing the day | — | Day cell expands in place (`frontend/src/features/assessments/Calendar.tsx`) | Browser: 3 Dec cell expanded to 12 entries (8 sessions, 4 publications) | FIXED-VERIFIED |
| D-023 | P3 | Scheduling wording | Cancel toast says "assignees notified" for a never-published session (nothing is sent, correctly); starting a cancelled session answers 403 "not assigned" | — | — | Browser + API, gate stack | FIXED-RETEST PENDING (2026-12-14: the toast and the confirmation now say nobody was told when the session was never published; type check only, not seen in a browser. Starting an unpublished cancelled session still answers 403 by design) |


## Audit of 2026-12-14

A read-only pass over the whole source (692 frontend API calls against 368 routes, dead links, markers, permissions,
documents). No frontend call to a missing or wrong endpoint, no fake data, no unfinished TODO was found. Defects it
confirmed:

| ID | Sev | Area | Defect | Status |
| --- | --- | --- | --- | --- |
| R-001 | P1 | Recruitment | A Hiring Manager (review only) could see every job, candidate contact details and result in the organisation and review any application | FIXED (test: `test_a_hiring_manager_sees_only_their_own_jobs…`, seen failing first) |
| R-002 | P2 | Recruitment | An unexpected error while publishing a recruitment assessment left the assessment and the new candidate accounts behind | FIXED (test seen failing first) |
| R-003 | P2 | Recruitment | Progress and results ran two to three queries per candidate (25 statements for 9 candidates) | FIXED: fixed number of statements (test seen failing first) |
| R-004 | P3 | Recruitment | Any user, including an employee without recruitment access, could be set as hiring manager | FIXED (same test as R-001) |
| R-005 | P3 | Recruitment | Reviews could be added to hired, rejected or closed applications | FIXED |
| R-006 | P3 | Examinations | Three "create" actions (command palette, empty exam list, setup checklist) opened the advanced studio instead of the standard builder | FIXED (unit test seen failing first) |
| R-007 | P3 | Employees | "Performance" on an employee opened the monthly performance list with a filter the page ignores | FIXED: opens that employee's record (type check only) |
| R-008 | P3 | Modules | A notification linked to `/admin/modules/{id}`, which redirects to the list and loses the module | FIXED: links to the module page |
| R-009 | P3 | Tests | `test_user_deletion` scheduled a session at a fixed date without setting the clock and failed from 2026-12-14 10:00 | FIXED |
| R-010 | P3 | Recruitment | The assessment's time zone is read from the first organisation, not the job's | FIXED 2026-12-22 (code only, no separate test: there is one organisation) |
| R-012 | P2 | Examinations | With "Entire organisation" chosen, the live question check and the "already seen" check looked at nobody, so a hand-picked question someone had already had was accepted; people left out were ignored too | FIXED 2026-12-22 (tests seen failing first) |
| R-013 | P2 | Examinations | An unexpected error while publishing from the builder left a half-made examination behind | FIXED 2026-12-22 (test seen failing first) |
| R-014 | P3 | Recruitment | R-003 was incomplete: results still ran one query per candidate who had finished, and the job list several per job | FIXED 2026-12-22 (results: test seen failing first) |
| R-011 | — | Scope | The application is effectively single-organisation: only recruitment and one report filter by organisation; skills, questions, assessments, departments and employees do not | OPEN: design limit, not changed |

Reassessed and still open: **D-015** (per-IP sign-in block also stops correct-password sign-ins; left as the recorded
design decision, because changing it weakens the spray limit), **D-078** (near-duplicate check only on single
question create; edit, bulk, import, module questions and generation check exact duplicates only, and the check reads
the whole bank), **D-049**, **D-062**, **D-070**, **D-079**. Still awaiting a browser retest: D-014, D-056, D-058,
D-061, D-064, D-069, D-081, D-084, S-002, S-003 (ten rows; the summary counts at the top of this file are older).

## Audit for the TALVO brief (2026-12-22)

| ID | Sev | Area | Defect | Status |
| --- | --- | --- | --- | --- |
| T-001 | P1 | Accounts | With automatic approval on and no mail server (or verification off), anyone could register an address that is not theirs and be active at once | FIXED: active only after the address is confirmed (`test_automatic_activation_never_lets_in_an_unverified_address`) |
| T-002 | P1 | Recruitment | A candidate with two applications could open both examinations from either link | FIXED: a session is limited to one examination (`test_candidate_a_cannot_reach_candidate_b_or_their_own_other_examination`) |
| T-003 | P2 | Examinations | Pressing Publish twice, or retrying after a lost connection, could create two examinations | FIXED: one request key per attempt, and a row lock on publish (`test_the_same_request_sent_twice_creates_one_examination`; not tested with truly simultaneous requests on PostgreSQL) |
| T-004 | P2 | Recruitment | Access to an assessment could not be withdrawn or replaced | FIXED: new sign-in details cancel the old ones and their sessions |
| T-005 | P2 | Recruitment | Nothing showed whether an invitation had been sent | FIXED: true delivery status per candidate and per examination, and retry |
| T-006 | P3 | Recruitment | CSV rows with a problem were counted but not explained | FIXED: line number and reason for each |
| T-007 | P2 | Recruitment | Without a mail server, a second copy of the "create assessment" request sent while the first was still running (about 12 s for 500 candidates) created a second examination | FIXED (`test_a_second_copy_of_the_request_makes_nothing_even_without_a_mail_server`, seen failing first) |
| T-008 | P3 | Recruitment | Creating an assessment for 500 people takes about 12 s with only a "please wait" state, no count of progress | OPEN |
| T-009 | P3 | Tests | Migrations before 0025 cannot run on SQLite, so the whole chain is tested on PostgreSQL in CI only | OPEN: known limit |
| T-010 | P1 | Server | When about 100 people pressed Start or signed in together, requests waited for each other's database connections for 30 s and failed with "Internal server error" | FIXED: requests above the number of connections wait their turn (`test_request_limit.py`, fault reproduced first; 500 candidates on PostgreSQL without errors) |
| T-011 | P3 | CI | The 500-candidate measurement stopped at start because it had no `ENCRYPTION_KEY`, so it measured nothing | FIXED: it makes a throwaway key |
| T-012 | P3 | Database | Three indexes in the models were never created by a migration | FIXED: migration 0027, and a test compares migrations with models on PostgreSQL |
| T-013 | P2 | Recruitment | After submitting, a candidate was pointed to "My results" and "View result", pages a candidate cannot open | FIXED (`candidateExit.test.tsx`, seen failing first) |
| T-014 | P3 | Libraries | `npm audit` reports known faults in react-router 6 and zod 3; the fixes are new major versions. No use found here that takes an outside address or an oversized list | OPEN: upgrade separately |

## Final master brief (2026-12-23)

D-078 and T-008 are fixed. The builder parts of D-049 (template change, going back to automatic) are fixed.

| ID | Sev | Area | Defect | Status |
| --- | --- | --- | --- | --- |
| M-001 | P2 | Recruitment | The weight of a skill was stored but did not change the number of questions | FIXED (tests) |
| M-002 | P2 | Recruitment | Creating an assessment always took every candidate, with no preview | FIXED: choose people, preview creates nothing (tests, browser) |
| M-003 | P2 | Papers | Preparing papers without repeats was too slow: 500 internal people did not finish | FIXED: see the measurements in `ACCEPTANCE_REPORT.md` |
| M-004 | P2 | Examinations | A large campaign kept the page waiting and could not continue after an interruption | FIXED: background work with progress (`test_an_interruption_leaves_one_examination`) |
| M-005 | P2 | Examinations | New examinations started as Proctored and shared questions by default; the brief asks for Normal and no repeats | CHANGED (`test_proctored_default.py`) |
| M-006 | P2 | Papers | A person with only one topic could be left short because others with a choice were served first | FIXED (`test_someone_with_one_topic_is_served_before_someone_with_a_choice`) |
| M-007 | P2 | Examinations | The live question check did not cover personal papers | FIXED (`test_the_live_check_covers_personal_papers`) |
| M-008 | P3 | Recruitment | An import was checked only in the browser, so employees and people already on the job were found late | FIXED (test, browser) |
| M-009 | P3 | Onboarding | A new organisation's "what do you work with" form suggested nothing, although the skills existed | FIXED (`test_the_picker_offers_the_skill_catalogue`) |
| M-010 | P3 | Dashboards | Recruitment assessments were counted and listed with the employees' examinations | FIXED (test seen failing first) |
| M-011 | P3 | Recruitment | Editing a job could drop its hiring manager and skill weights | FIXED (frontend test) |
| M-012 | P3 | Builder | The page said a missing level is filled from the same skill, which is not so for personal papers | FIXED (wording) |
| M-013 | P3 | Menus | Menus did not follow the brief | CHANGED (`navigation.test.ts`) |

Still open: D-015, D-062, D-070, D-079, R-011, T-009, T-014.

## Product restructuring (2026-12-24)

| ID | Severity | Area | Defect | Status |
|---|---|---|---|---|
| N-001 | P2 | Dashboards | Candidates and recruitment assessments could enter employee figures; some filters were ignored | FIXED (`test_dashboard_restructure`, `test_org_analytics`) |
| N-002 | P2 | Employee activity | A result released after it was evaluated was missing from, or misplaced in, the employee's activity | FIXED (`test_a_result_is_listed_on_the_day_it_was_released`); part of D-062 |
| N-003 | P2 | Integrity | Attempt figures ignored the examination and person filters; days were cut at midnight UTC instead of the organisation's midnight | FIXED (`test_overview_attempt_figures_follow_every_filter`, `test_dates_are_days_in_the_organisation_time_zone`); part of D-062 |
| N-004 | P2 | Question bank | No module column or status sort; unticking one row of "all matching" dropped the whole selection; bulk actions did not refill module pools; bulk audit names differed | FIXED (`test_question_bulk`); closes D-070 |
| N-005 | P2 | All pages | Tables made the whole page wider than a phone: hidden labels escaped the scrolling box | FIXED (page sweep, see the acceptance report) |
| N-006 | P2 | Employees | The one-time skills step stood in front of an open examination | FIXED (`onboardingGate.test.tsx`) |
| N-007 | P3 | Builder | The difficulty split shown did not add up (5 questions shown as 2 + 3 + 1), and a 3-question paper was all medium | FIXED (`test_templates_mix`, `studio.test.ts`) |
| N-008 | P3 | Builder | Opening the builder saved an empty draft | FIXED (browser) |
| N-009 | P3 | Sign-in | The page to return to after sign-in was not checked, so an address starting with `//` could lead to another site | FIXED (`returnPath.test.ts`) |
| N-010 | P3 | Performance Centre | Every assessment in the installation was read for each request | FIXED: only those given to the people in scope; part of D-062 and D-079 |
| N-011 | P3 | Examination page | The closing time was shown without its date | FIXED (wording) |
| N-012 | P4 | Compare departments | The page opened on "Unassigned" instead of the first department | FIXED (browser) |

**D-062, what is left (P4):** a department head's department count includes the departments of indirect reports; a filter outside
the person's scope gives an empty Integrity overview instead of a refusal (nothing is disclosed).
**D-079, what is left (P3):** the Performance Centre still adds up in the application, not in the database. Not measured with tens of
thousands of assignments.

Still open: D-015 (several people behind one address can lock each other out; kept on purpose, because loosening it weakens
sign-in protection), D-062 and D-079 as described, R-011, T-009, T-014 (react-router 7 and zod 4 are major upgrades).

## Product automation (2026-12-24)

| ID | Severity | Area | Defect | Status |
|---|---|---|---|---|
| P-001 | P2 | Sign-in | The password label was not tied to its field, so a screen reader did not name it | FIXED (shared `PasswordInput`) |
| P-002 | P3 | Resumes | A file name with an accent or a dash broke the download | FIXED (`test_a_resume_with_any_file_name_can_be_downloaded`) |
| P-003 | P2 | Dashboard | HR saw no onboarding figures and none for the whole organisation | FIXED (role default, browser) |
| P-004 | P3 | Dashboard | The setup checklist was shown to people who cannot open the setup guide | FIXED |
| P-005 | P3 | E-mail | A refused message was reported as program text instead of a sentence | FIXED (`test_why_an_invitation_was_not_sent_is_said_in_words`) |
| P-006 | P4 | Examinations | Employees read "Created from the … template" on an examination without instructions | FIXED |
| P-007 | P4 | Dark theme | Four selection bars were washed-out grey | FIXED (browser) |
| P-008 | P4 | Phone | The status column of the onboarding list was off the screen | FIXED: also under the name |
| P-009 | P4 | Tests | On PostgreSQL every test rebuilt all tables | CHANGED: built once for each run, emptied for each test |
| P-010 | P2 | Lists | Sorted from high to low on PostgreSQL, rows without a value came first: people who had not started stood above those with 100% | FIXED: empty values last, both ways (`test_full_lifecycle`, `test_employees_past_end_invalid_sort_and_filters` on PostgreSQL) |
| P-011 | P2 | Examinations | On PostgreSQL, questions picked by hand could appear in another order than chosen, with shuffling off | FIXED (`test_chosen_questions_keep_the_order_they_were_chosen_in`) |

Still open: D-015, D-062, D-079, R-011, T-009, T-014, as described above.

## Final product redesign (2026-12-24)

| ID | Severity | Area | Defect | Status |
|---|---|---|---|---|
| F-001 | P1 | Access requests | Employees who asked for access were stored but shown only under Employees → Registrations; people HR had already added were refused | FIXED (`test_access_requests`, browser) |
| F-002 | P1 | Access requests | Without a mail server, approval still said the details were on their way; nobody received the password | FIXED: shown once to the approver (`test_without_mail_the_approver_gets_the_password_once_to_pass_on`, browser) |
| F-003 | P1 | Examinations | Start waited forever when the browser left the fullscreen request unanswered | FIXED: waits 3 seconds, the page still asks for fullscreen (`devices.test.ts`, browser) |
| F-004 | P2 | Proctoring | A frozen picture, a muted microphone or a page that went silent was not noticed | FIXED (`devices.test.ts`, `test_integrity_hardening`, browser with a synthetic camera) |
| F-005 | P3 | Recruitment | An optional skill added to a test ignored the weight set on the job | FIXED |

Still open: D-015, D-062, D-079, R-011, T-009, T-014, as described above.

## Ultimate final product (2026-12-25)

A-01 to A-11 are listed with their files in `IMPLEMENTATION_AUDIT.md`; all are fixed. Still open: D-015, D-062, D-079, R-011, T-009, T-014.

## Final master prompt (2026-12-28)

B-01 to B-08 are listed in `IMPLEMENTATION_AUDIT.md`; all are fixed. Still open: D-015, D-062, D-079, R-011, T-009, T-014.
