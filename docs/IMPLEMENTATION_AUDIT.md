# TALVO: Implementation audit (28 Dec 2026)

What existed at commit `05ddb1e` (the live version), measured against the "Final Master Prompt", and what this release changed.
Every row was checked in the source. Paths are relative to the repository. Test results are in `ACCEPTANCE_REPORT.md`.

**Status** says what was verified: *Tested* = automated tests and a walk through the browser. *Automated* = automated tests only.
*Partly* = the last column names what is missing. **Priority** is that of the improvement: P1 needed for daily work, P2 important, P3 useful.

## 1. The system

| Part | Where |
|---|---|
| Web application | `frontend/src` (React, TypeScript, Vite, Tailwind); menus in `app/menu.ts`, pages in `app/navigation.tsx`, one folder per area in `features/` |
| API | `backend/app` (FastAPI, SQLAlchemy); one folder per area in `modules/`; permissions in `core/permissions.py` |
| Database | PostgreSQL; `backend/migrations/versions`, this release adds `0034_exam_admin_ai_calls.py` |
| Background work | `backend/app/workers`, `services/scheduler.py`; every job can be watched and retried in `modules/system/automation.py` |
| AI | `backend/app/integrations/ai` (Claude or Gemini); without a key everything works by hand |

No second implementation was made: every improvement below extends the existing service.

## 2. Features

| Feature | Files | What existed | Status | Defect or UX issue found | Improvement in this release | Still to test | Priority |
|---|---|---|---|---|---|---|---|
| Roles and permissions | `core/permissions.py`, migration 0034 | 11 built-in roles for staff, 33 permissions | Tested | The person who runs examinations could not open live monitoring, incidents or evidence without a second role | Examination Administrator holds all rights over internal examinations; clear names for HR Administrator and Reviewer / Proctor | None | P1 |
| Sidebar and workspaces | `app/menu.ts`, `layouts/` | Internal and Recruitment workspaces, menus by permission | Tested | None | Kept. An administrator who takes no examinations sees no employee pages | Screen reader | P1 |
| Examination dashboard | `features/dashboard/ControlCentre.tsx`, `modules/reports/control.py` | One dashboard mixed people and examinations | Tested | What is open now and what comes next was not on the first screen | Examination Control Centre: eight figures, live progress, decisions, next examinations, charts from real records. People view one click away | Hundreds of open examinations at once | P1 |
| Creating an examination | `features/assessments/ExamCreation.tsx`, `QuickCreate.tsx`, `QuickReview.tsx` | Quick Create in three steps, full builder, Advanced Studio | Tested | The first page was one lone card; nothing showed the whole examination before it was sent | Once, repeating or from a template on the first page; a fourth step shows who, what, when and messages, each with a way back | None | P1 |
| Templates | `modules/assessments/templates.py`, `studio/SaveTemplate.tsx` | 10 ready-made templates; saving only from the full builder | Tested | No template by subject; Quick Create always used the standard one | Five added (fortnightly department, networking, DevOps, application testing, CCTV); choose and save templates in Quick Create | None | P1 |
| Automation | `modules/assessment_rules`, `features/assessment-automation` | Weekly, true 14-day, monthly, joining and completion rules; six dates, skip, pause, edit, end, history | Tested | A failed run could not be tried again on screen; "Prepared 26 Dec" was shown for something not yet prepared; only a system administrator could choose automatic publishing | "Try again", progress and failures of each person, correct wording, last day of the month, Examination Administrators may choose automatic publishing | Weeks of real running | P1 |
| Question Bank | `modules/questions`, `features/questions` | Filters, versions, import, duplicates, quality, use count | Tested | Nobody could see when a question was last used or checked | Last used and last reviewed, "Mark as reviewed" | None | P2 |
| AI | `integrations/ai`, `usage.py`, `features/organization/AiSettings.tsx` | Key in settings, drafts until approved, fallback by hand | Partly | A failing service was invisible; no second try after a brief outage | Requests, failures, time, tokens and last error by purpose; one more try when Gemini is overloaded or cannot be reached | A real key was never used | P2 |
| Recruitment | `modules/recruitment`, `features/recruitment` | Job first; resumes, skill match, personal papers, one-time sign-in, ratings, interviews, comparison, hiring | Tested earlier; existing tests repeated | None new | Kept | Large scanned files | P2 |
| Candidate portal | `features/recruitment/CandidatePortal.tsx` | One examination for each sign-in | Tested earlier; existing tests repeated | None new | Kept | Real devices | P2 |
| Employee enrollment and skills | `modules/auth/enrollment.py`, `modules/expertise` | Code, proven e-mail, profile, skills, HR decision | Tested earlier; existing tests repeated | None new | Kept | Real e-mail | P2 |
| Employee dashboard | `features/dashboard/EmployeeDashboard.tsx` | Own examinations, skills, results, learning | Tested | None new | Tile labels are no longer cut off | None | P3 |
| Proctoring | `modules/proctoring`, `modules/integrity`, `features/examinations` | Camera, microphone, fullscreen, tab changes, frozen or covered picture, several faces, phone, voices; two warnings; a person decides | Automated | None new | Alerts and interruptions on the control centre; undecided incidents under "Waiting for you" | **Real camera and microphone** | P1 |
| Results and reports | `modules/evaluation`, `modules/reports` | By person, department, skill; export | Tested | None new | Kept | None | P2 |
| Notifications and e-mail | `modules/notifications`, `workers` | In the application and by e-mail, reminders, retry | Automated | None new | The review step says who is told and when | Real delivery | P2 |

## 3. Defects found in this audit

| ID | Severity | Finding | Now |
|---|---|---|---|
| B-01 | High | Whoever ran examinations could not watch them or decide about incidents | Fixed |
| B-02 | Medium | The dashboard said "Nothing is waiting" while an incident waited for a decision | Fixed (found in the browser) |
| B-03 | Medium | Labels of dashboard tiles were cut off at common window widths | Fixed (found in the browser) |
| B-04 | Medium | A rule showed "Prepared" with a past date before anything had been prepared | Fixed (found in the browser) |
| B-05 | Medium | A failed automatic examination offered no way to try again | Fixed |
| B-06 | Medium | AI errors were visible only in server logs | Fixed |
| B-07 | Low | The examination creation page was one card and an extra click | Fixed (found in the browser) |
| B-08 | Low | Two frontend tests measured compile time and could fail on a busy computer | Fixed |

## 4. Limits that stay

- Proctoring watches inside the browser. It does not lock the computer, and a second device out of view is not noticed. A person decides about every flag.
- AI text is a draft until a person approves it. A resume's text goes to the AI service only when that setting is on.
- Older open points: D-015, D-062, D-079, R-011, T-009 and T-014 in `DEFECT_REGISTER.md`.
