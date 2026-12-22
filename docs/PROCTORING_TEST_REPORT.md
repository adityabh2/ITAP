# ITAP — Proctoring Test Report

> The other December reports and the demo accounts named here were removed on 23 Dec 2026 and readable in Git history (`git show 97e0aea:<path>`). This file
> stays because it is the form for the camera and microphone tests that nobody has done yet.

> **Historical snapshot.** This report describes the application at Alembic migration 0009. The current head is **0024** (assignment snapshot 0022, recruitment 0023, application/assessment link 0024). Nothing below was re-executed against the current source; current results are in `docs/TEST_RESULTS.md`.

Procedure: `docs/HUMAN_TESTING_GUIDE.md`, Chapter 6 ("Camera, microphone and proctoring").

Status: **PARTIAL**. API-level checks, the denied-device browser case, evidence access and the reviewer workflow were
run on 3 Dec 2026. **Every physical-hardware check is NOT YET RUN**: the only browser available to the tester (the
Claude desktop built-in Chromium pane) has camera and microphone permission denied, so no real media stream could be
produced, although a webcam and microphone exist on the machine. Mocked or fake media streams, virtual test-pattern
cameras, device checks attested through the API, or having seen only the permission popup are **not** hardware
evidence. A single event (silence, one focus loss, one tab switch) is not proof of misconduct.

| Field | Value |
|---|---|
| Tester | Claude (automated agent) |
| Reviewer (second person) | |
| Date(s) | 3 Dec 2026 |
| ITAP build / version | Final merged code, Alembic head 0009 (gate stack) |
| Overall result | PARTIAL — API/browser-pane checks PASS; physical hardware NOT YET RUN |

Evidence: `docs/archive/_browser_test_notes.md` § "Proctored mode — pass 2", § "Security / fixes, pass 2",
§ "Owner request"; test IDs from `docs/TEST_RESULTS.md`.

## 1. Environment and devices

| Item | Value |
|---|---|
| Operating system + version | Windows 11 Pro |
| Computer model | Not recorded |
| Browser + version | Claude desktop built-in Chromium 156 pane (camera and microphone permission **denied**) |
| App address used (must be localhost or https) | `http://[::1]:5175` (gate stack web), API :8002/:8003 |
| Webcam model (built-in / USB) | Present on the machine; not usable from the pane — NOT YET RUN |
| Microphone model (built-in / USB / headset) | Present on the machine; not usable from the pane — NOT YET RUN |
| Face detection available in this browser (FaceDetector) | NOT YET RUN |
| Worker running (Automation Center heartbeat) | Yes — heartbeat 4 s old, 10 jobs, none failing |
| Proctored assessment / session id used | Assessment 13, instance 77; API-driven attempt 575 |
| Normal assessment / session id used | Gate Normal exams: attempts 573 (auto-submit), 574 (takeover) |
| 2-minute assessment / session id used | Normal short exams used for attempts 573/574 (ids of the assessment not recorded); proctored 2-minute exam NOT YET RUN |

Policy configured on assessment 13 before testing: tab_switch warn → final_warn → submit; window_blur same;
fullscreen_exit warn, warn, final_warn; camera_lost / microphone_lost warn → final_warn → submit with 15 s grace;
**auto_submit = false**; require_fullscreen true; copy/paste + right-click blocked (deterrent).

Owner decision (3 Dec 2026): camera and microphone must stay on for the whole attempt of a **proctored** exam
(backend refuses answers with 423 `devices_required` while a device is reported lost beyond the grace period; UI
overlay). **Normal** exams stay device-free (earlier owner requirement).

## 2. Media stream verification

| Check | Expected | Actual | Result | Evidence |
|---|---|---|---|---|
| Live camera preview moves with tester | Real-time movement | — | NOT YET RUN (no usable camera in the pane) | — |
| Microphone meter rises when speaking | Visible rise | — | NOT YET RUN (no usable microphone) | — |
| Microphone meter falls when silent | Near zero | — | NOT YET RUN | — |
| Camera and microphone both Passed before Start | Start enabled only then | Both Failed (denied); Start disabled before and after ticking consent | PASS (negative case only); positive case NOT YET RUN | PRO-01 |
| Normal assessment never requests devices (Test 1) | No prompt, exam works | No device check; `getUserMedia` called 0 times; exam worked with both permissions denied | PASS | EXM-06 |
| Streams released after submit (camera light off) | Released | — | NOT YET RUN | — |

## 3. Permission tests

| Test | Expected | Actual | Result | Evidence |
|---|---|---|---|---|
| Camera and microphone both denied | Clear message, Start disabled | Browser Passed; Camera Failed "Permission was denied. Allow the camera for this site… then press Retry"; Microphone Failed (same); Start disabled | PASS | PRO-01 |
| Retry button label (D-017) and consent accessible name (D-016), final UI | "Retry" offered; consent named | Button reads "Retry device check" after the first attempt, Start stays disabled; consent checkbox named "I have read the notice and consent to proctoring for this examination." | PASS (denied-device case) | DR-16, DR-18 |
| Start-screen policy text (D-018), final UI | Matches policy | auto_submit off: "tab switching: Warning → Final warning (flagged for review). This assessment is never submitted automatically for a violation" | PASS | DR-19 |
| Test 3 Camera denied (microphone allowed) | Clear message, Start disabled | — | NOT YET RUN (single-device denial needs a real browser with devices) | — |
| Test 3 Camera Retry after allowing | Preview appears, Passed | — | NOT YET RUN | — |
| Test 4 Microphone denied (camera allowed) | Clear message, Start disabled | — | NOT YET RUN | — |
| Test 4 Microphone Retry after allowing | Meter works, Passed | — | NOT YET RUN | — |
| Test 5 No camera present | "Not found" message | — | NOT YET RUN | — |
| Test 5 No microphone present | "Not found" message | — | NOT YET RUN | — |
| Consent refused (Test 11 step 4) | Cannot start; not a violation | API: `consent_given=false` → 412 "Consent is required"; review queue 3 → 3 | PASS (API) | PRO-02, PRO-03 |
| Backend refuses start without a valid device check | 412, no attempt | Start without check 412; forged `{mode: normal, camera_ok…}` 412; `camera_ok=false` 412; `microphone_ok=false` 412; 0 attempts created | PASS (API) | PRO-02 |

## 4. Interruption and recovery

| Test | Expected | Actual | Result | Evidence |
|---|---|---|---|---|
| Test 6 Camera unplugged during exam | Notice + `camera_lost` | API only: `camera_lost` within grace, then `camera_restored` logged (duration 5000 ms on the loss) | PASS (API); hardware NOT YET RUN | PRO-04 |
| Test 6 Camera reconnected | Preview back + `camera_restored`, deadline unchanged | — | NOT YET RUN (hardware) | — |
| Test 6 Lens covered | Flag only, no automatic sanction | — | NOT YET RUN | — |
| Test 7 Microphone unplugged | Notice + `microphone_lost` | API only: `microphone_lost` within grace / `microphone_restored` | PASS (API); hardware NOT YET RUN | PRO-04 |
| Test 7 Microphone reconnected | `microphone_restored`, deadline unchanged | — | NOT YET RUN (hardware) | — |
| Test 7 Two minutes of silence | No warning / violation | — | NOT YET RUN | — |
| Devices must stay on (owner rule): answers refused while a device is lost beyond grace | 423 `devices_required`; restore lifts; Normal unaffected | Within grace 200; after grace 423 (camera); restore 200; mic loss 423; restore 200; `permission_revoked` 423; restore 200; Normal exam never needs devices | PASS (automated tests only; also in final full run 293 passed) | AUT-09, AUT-14, PRO-08 |
| Device-enforcement UI: overlay blocks keyboard answering, reconnect re-binds tracks, 423 handled (answer kept as not saved, retried, never a logout), live mic bar | Works with real devices | Helper functions unit-tested only (Vitest 79 passed); not runnable in the pane (devices denied) | NOT YET RUN in browser (hardware checklist) | PRO-09 |
| Test 9 Refresh and resume | Same attempt, same deadline, device re-check | Normal mode: resume with clock kept running (EXM-07); proctored device re-check NOT YET RUN | PARTIAL | EXM-07 |
| Test 10 Browser closed, 2-minute exam | Server auto-submit at start + 2 min | Normal mode: attempt 573 auto-submitted at the deadline exactly; proctored variant NOT YET RUN | PASS (Normal) / NOT YET RUN (proctored) | EXM-08 |

## 5. Tab and fullscreen tests

| Test | Expected | Actual | Result | Evidence |
|---|---|---|---|---|
| First tab switch | Warning + event | API: `tab_hidden` #1 → warn; `tab_visible` logged (info, 4000 ms) | PASS (API); browser NOT YET RUN | PRO-04 |
| Second tab switch | Final warning + event | API: `tab_hidden` #2 → final_warn | PASS (API) | PRO-04 |
| Third tab switch | Auto-submit per policy | auto_submit = false → 3rd and 4th = final_warn, attempt stayed in_progress (correct for this policy) | PASS (API) | PRO-05; start-screen text corrected (D-018, DR-19) |
| Auto-submit when configured | Submitted at threshold | `test_auto_submit_only_when_configured_and_max_tab_switches` | PASS (automated) | PRO-07 |
| Minimise browser | Event recorded | — | NOT YET RUN | — |
| Fullscreen exit (Esc) | Notice + `fullscreen_exit` | API: `fullscreen_exit` #1 → warn | PASS (API); browser NOT YET RUN | PRO-04 |
| Return to fullscreen | Notice cleared | API: `fullscreen_enter` logged | PASS (API); browser NOT YET RUN | PRO-04 |
| Network lost / restored | Logged, not a violation | API: `network_lost` / `network_restored` logged | PASS (API) | PRO-04 |
| Unknown event type | Refused | 422 | PASS (API) | PRO-04 |
| Copy / paste / right-click | Blocked + event | — | NOT YET RUN | — |
| Same exam in second tab | Old tab cannot save; superseded | Normal exam: tab A 409 `session_superseded`, dialog shown, still signed in | PASS (Normal mode) | EXM-09 |
| Events after the attempt is closed | Not recorded | First: accepted 200 (FAIL, D-020); after fix `recorded:false` | PASS after fix (automated) | PRO-06, DR-17 |

## 6. Incident records

API-driven attempt 575 (device check attested through the API — not hardware evidence). Events carry occurrence,
severity (medium/high/low/info), action_taken, duration_ms, review_status.

| # | Attempt id | Event type | Tester's noted time | Recorded time | Snapshot? | Warning shown to employee | Result |
|---|---|---|---|---|---|---|---|
| 1 | 575 | tab_hidden #1 → warn; tab_visible (4000 ms) | Not recorded | Recorded | — | API action warn | PASS |
| 2 | 575 | fullscreen_exit #1 → warn; fullscreen_enter | Not recorded | Recorded | — | API action warn | PASS |
| 3 | 575 | tab_hidden #2 → final_warn | Not recorded | Recorded | — | API action final_warn | PASS |
| 4 | 575 | camera_lost (within grace) → camera_restored (5000 ms) | Not recorded | Recorded | — | — | PASS |
| 5 | 575 | microphone_lost (within grace) → microphone_restored | Not recorded | Recorded | — | — | PASS |
| 6 | 575 | network_lost / network_restored | Not recorded | Recorded | — | — | PASS |
| 7 | 575 | tab_hidden #3, #4 → final_warn, not submitted (auto_submit off) | Not recorded | Recorded | — | API action final_warn | PASS |
| 8 | 575 | Snapshot 1 (valid PNG) 201; text-as-PNG 422; HTML-as-JPEG 422; foreign event_id 422; after submit 409; recording chunk 410 | — | — | Yes (snapshot 1) | — | PASS |

## 7. Reviewer verification

| Check | Expected | Actual | Result | Evidence |
|---|---|---|---|---|
| Reviewer sees only assigned cases | Assigned only | Reviewer 2: lands on Review desk, sees the 2 assigned cases only | PASS | REV-06 |
| Events listed in order with correct times | Match tester notes | Events listed on `/admin/attempts/575`; tester times not noted (API-driven) | NOT YET RUN (against hardware notes) | — |
| Snapshot opens for reviewer | Image shown | Assigned reviewer 2: events 200, snapshot 200 | PASS (API) | REV-05 |
| Each evidence view audited (`evidence.access`) | One row per view | 0 → 1 after super view; trail review.assign, evidence.access ×2, exam.review_view, proctoring.classify | PASS | REV-04, REV-05 |
| Event classification saved (`proctoring.classify`) | Saved with note | Reviewer 2 classify 200 (false_positive); empty note refused "A note explaining the decision is required"; decision + note → "Decision recorded"; history and workload updated | PASS | REV-05, REV-06 |
| Unassigned reviewer refused | 403 | Reviewer 1 snapshot 403, classify 403 | PASS | REV-04, REV-05 |
| Department Head without `evidence.view` refused | No evidence shown | Both department heads 403 | PASS (API) | REV-04 |
| Employee refused evidence pages | No evidence shown | Exam taker 403; employee classify 403 | PASS (API) | REV-04, REV-05 |
| Other roles refused (administrator, manager, assessment manager) | 403 | 403 | PASS (API) | REV-04 |
| No automatic sanction from AI/device flags | Human decision only | auto_submit off → no submission; decisions only by reviewer | PASS (API) | PRO-05, REV-06 |
| Recovery/informational events not shown as awaiting decision | Hidden | First pass: listed as awaiting a decision (D-019, FAIL). Final UI: Review desk incidents tile 5 = 5 listed rows, no recovery/logged-only events | PASS (after fix) | D-019, DR-20 |

## 8. Limitations

Known limits of browser-based proctoring (not defects): a browser cannot detect a second device, another person
outside the camera view, screenshots or screen recording, a second monitor (only focus loss), OS-level switching that
keeps browser focus, virtual machines or remote desktop, or notes out of frame. Copy/paste, right-click and fullscreen
enforcement are deterrents only. Face detection exists only in browsers with the FaceDetector API; elsewhere only an
obstruction check runs. Silence and single focus losses have innocent causes and require human review.

| Limitation observed during this run | Notes |
|---|---|
| No usable camera/microphone in the test browser | All hardware rows NOT YET RUN; must be repeated by a person with a real browser and devices |
| Device-loss rule depends on browser reports | A modified client that never reports a loss is not caught by the 423 rule; device check at start, snapshots and human review remain |
| Server-side logout ends all of the user's sessions | Signing out in one browser ends a running exam session in another |

## Sign-off

| Role | Name | Date | Signature |
|---|---|---|---|
| Tester | Claude (automated agent) — API / browser-pane portion only | 3 Dec 2026 | |
| Reviewer | | | |
