# Proctoring — browser test results (repair pass, 3 Dec 2026)

**What this is:** results of driving the real exam screen (`frontend/src/features/examinations/ExamRunner*.tsx`) in a real Chromium browser against the isolated gate stack (API :8002/:8003 + worker, web http://[::1]:5175, database `itap_gate`). The built-in browser pane has camera and microphone permission denied, so **synthetic media** was injected into the page for these runs: a canvas `captureStream()` camera (animated image) and a Web Audio oscillator microphone whose loudness the test controls ("speaking" / "silence"). These runs prove the application logic (stream handling, meter, events, overlays, release); they are **not** physical-hardware acceptance — those rows stay NOT YET RUN in `PROCTORING_TEST_REPORT.md`.

Assessment: "Gate Proctored check" (id 13), session 129, policy tab_switch / window_blur `warn → final_warn → submit` with `auto_submit = false`, camera/microphone grace 15 s, fullscreen not required for this run. Attempts 583 (Divya Pillai) and two further attempts on the same session.

## Defects found and fixed in this pass

| ID | Severity | Symptom (reproduced) | Root cause | Fix | Retest |
|---|---|---|---|---|---|
| P-01 | P1 | One tab switch counted as two violations (escalates twice as fast; two warning dialogs) | Chrome fires `blur` just before `visibilitychange(hidden)`; the handler reported `window_blur` (still visible at that instant) **and** `tab_hidden` | Blur now settles for 600 ms and is dropped if the page becomes hidden or focus returns (one user action = one incident); `window_focus` is only reported after a reported blur | Replayed Chrome's sequence (blur → hidden → visible → focus) three times: exactly `tab_hidden` warn #1 / final_warn #2 / final_warn #3 + `tab_visible` (logged), no `window_blur`/`window_focus`. Real tab change in the pane (which only fires blur): one `window_blur` warn #1. PASS |
| P-02 | P3 | Reviewer timeline cluttered with "tab_visible" returns that had no preceding switch (6 seen) | `visibilitychange(visible)` was reported even when no hide had been recorded | A return is only reported after a recorded `tab_hidden` | Code fix; tsc clean; covered by the coalescing replay (returns appear only after a switch) |
| P-03 | P1 | **Camera light / microphone stay on after the exam** when the candidate had used "Reconnect devices" (stream #3 still live after submit) | The page stopped only the stream it originally handed to the exam; the exam screen swapped in a new stream on reconnect and never stopped it | The exam screen releases its current stream on every end path (manual submit, time expiry, 410, policy auto-submit) and reports stream swaps to the page, whose unmount cleanup then releases the right one | After reconnect + submit: live tracks `[]`. A first attempt at the fix (release on unmount inside the exam screen) caused a false lost/restored pair at start under React StrictMode's double mount; replaced by the page-level hand-over — retest: no events at start, live tracks after submit `[]`. PASS |

## Verified behaviour (synthetic media, real browser, real backend)

| ID | Check | Result |
|---|---|---|
| PB-01 | Device check: camera stream bound to the preview (`videoWidth 320`, playing, readyState 4); "Camera — Passed · Synthetic test camera is live." | PASS |
| PB-02 | Microphone meter driven by a real AnalyserNode: silence → meter 0 and "Waiting — Say something…"; "speaking" → meter 100 and "Passed — Input detected."; silence again → 0 | PASS |
| PB-03 | Start stays disabled until camera passed, microphone passed **and** consent ticked | PASS |
| PB-04 | Hand-over to the exam: self-view shows the same live stream; status "Camera on · Mic on"; no false device events at start | PASS |
| PB-05 | Tab switching (see P-01) incl. policy wording "Warning 1 of 3", "Final warning 3 of 3 … flagged for review by a person", no auto-submit with `auto_submit=false` | PASS |
| PB-06 | Camera track ends → `camera_lost` (grace); overlay "Your camera stopped… Camera: off / Microphone: on"; all options disabled; keyboard answering blocked; focus trapped in the overlay; timer keeps running | PASS |
| PB-07 | Camera off for 31 s (> 15 s grace) → server converts the loss into a counted `camera_lost` warning when the restore arrives | PASS |
| PB-08 | "Reconnect devices" → only `camera_restored` sent (not the microphone); overlay closes; options re-enabled | PASS |
| PB-09 | Microphone track ends → `microphone_lost` (grace), overlay "Microphone: off"; reconnect → only `microphone_restored` | PASS |
| PB-10 | Silence during the exam produced no event | PASS |
| PB-11 | Submit after a reconnect → all media tracks stopped (P-03) | PASS (after fix) |
| PB-12 | Obstruction check on a dark synthetic image raised `camera_obstructed` as **logged** only (no sanction, human review) | PASS |

## Notes
- Real Chrome on a real tab switch fires `visibilitychange`; the built-in pane keeps background tabs "visible" and fires only `blur` — both paths were exercised.
- Clicking outside the browser window during an exam is a real focus loss and is recorded as `window_blur` per policy.
- Physical camera/microphone behaviour (real preview, real voice, unplugging, OS privacy toggles, permission revocation from the address bar) — NOT YET RUN; see `PROCTORING_TEST_REPORT.md` and `HUMAN_TESTING_GUIDE.md` chapter 6.

## Owner requests (same day): camera starts automatically; a tab switch ends the exam

| ID | Change | Where | Verified on |
|---|---|---|---|
| PR-01 | The device check requests camera + microphone automatically when it opens (after the candidate's "Continue" click — the browser still asks for permission once per site); Retry stays available | `ExamRunnerDevices.tsx` | Gate stack and the rebuilt Docker build (:8081): `getUserMedia` called with no "Allow" click, live preview, Camera Passed |
| PR-02 | New per-assessment choice "When the candidate switches tab": End the exam immediately / Warn twice, then end it / Warn and flag for review. It writes the real settings (`security.policy.tab_switch` and `security.auto_submit`) | `components/shared/assessment.tsx` (`TabSwitchRuleField`), Studio step 7 and the assessment page Proctoring tab; unit tests `tabSwitchRule.test.ts` (4) | Gate: set to "End the exam immediately" in the UI, saved and published v3 (stored `auto_submit=true`, `tab_switch=["submit"]`) |
| PR-03 | End-to-end: first tab switch ends the exam | — | Gate session 130 (Priya Nair) and Docker session 2 (`employee@gmail.com`): `tab_hidden` → server `submit` / attempt `submitted` (reason violation), answer saved before the switch kept, screen "Your examination was ended automatically under this assessment's proctoring rules…", all media tracks stopped |
| PR-04 | Start-screen wording for the strict rule: "tab switching: the first time ends your exam immediately and submits your saved answers" | `policy.ts` | Docker build |
| P-04 (fix) | Microphone "input detected" depended on animation frames, which pause/slow in a background or unpainted tab, so the check could stay "Waiting" while the meter moved | Meter now samples on a 50 ms timer and resumes a suspended AudioContext (`useMicLevel`, `ExamRunnerDevices.tsx`) | Docker build, background tab: Microphone Passed after speech; meter 100 speaking → 0 silent |

Test data left on the Docker stack (:8081): exam "Proctored check (camera + tab rule)" (assessment 2, session 2, opens 3 Dec 23:10 IST, window 7 days) assigned to `admin@gmail.com` (0/1 attempts) and `employee@gmail.com` (1 test attempt used, retake granted → 1/2). Passwords are in the local `.env` (`EXAM_USER_*`, `EXAM_USER2_*`), not in this repository's archive.
Physical camera/microphone verification remains NOT YET RUN (synthetic media in these runs).
