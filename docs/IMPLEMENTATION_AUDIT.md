# TALVO: Implementation audit (25 Dec 2026)

What existed at commit `c1f4443` (the live version), what was wrong or missing against the "Ultimate Final Master Product Prompt",
and what was done. Paths are relative to the repository. Test results are in `ACCEPTANCE_REPORT.md`.

## 1. The system

| Part | Where | Notes |
|---|---|---|
| Web application | `frontend/src` (React, TypeScript, Vite, Tailwind) | menus and pages in `app/menu.ts`, `app/navigation.tsx`, `app/routes.tsx`; one folder per area in `features/` |
| API | `backend/app` (FastAPI, SQLAlchemy) | one folder per area in `modules/`; permissions in `core/permissions.py` |
| Database | PostgreSQL; migrations in `backend/migrations/versions` | this release adds `0032_enrollment_single_use.py` |
| Background work | `backend/app/workers/jobs.py`, `services/scheduler.py` | each job can be watched, paused and retried in `modules/system/automation.py` |
| AI | `backend/app/integrations/ai` | optional; without a key every feature works by hand or from templates |

## 2. Already there and kept

| Area | Files |
|---|---|
| Roles, permissions, limits by department | `core/permissions.py`, `core/security.py` |
| Two workspaces with their own menus | `app/menu.ts`, `layouts/` |
| Question bank, examinations, own paper for each person, saved answers, server clock | `modules/assessments`, `modules/examinations`, `modules/campaigns` |
| Proctoring rules, evidence, review by a person | `modules/proctoring`, `frontend/src/features/examinations` |
| Resume reading, resume match with an explanation | `modules/onboarding/reader.py`, `modules/recruitment/resumes.py` |
| Generated questions: explanation, skill, module, difficulty, source and review status are stored | `models/assessments.py` (`Question`), `integrations/ai/question_ai.py` |
| Results, reports, learning, notifications, audit log | `modules/results`, `modules/reports`, `services/audit.py` |

## 3. Defects and gaps found

| ID | Severity | Finding | Now |
|---|---|---|---|
| A-01 | High | Anybody could send the open registration form; an employee code was not compared with HR's records first | Replaced by enrollment: code, proven e-mail, profile, HR (`modules/auth/enrollment.py`, `features/authentication/Enroll.tsx`) |
| A-02 | High | A candidate's password worked again and again until the examination closed | Works once; the session survives a reload; HR can choose password, code or personal link and how long it is valid (`modules/recruitment/credentials.py`) |
| A-03 | High | Resumes became candidates without a person confirming name and address | HR confirms first; several or missing addresses are shown (`modules/recruitment/resumes.py`, `ResumeLibrary.tsx`) |
| A-04 | High | People who run TALVO were put into examinations for everyone | Left out unless named or marked as taking part (`employee_profiles.participates`) |
| A-05 | Medium | Leaving fullscreen was noted, but answering went on | The server holds the examination until fullscreen is back (`modules/proctoring/service.py`) |
| A-06 | Medium | A hired candidate had to be typed in again as an employee | One controlled step makes one onboarding record; the recruitment history stays (`HireDialog.tsx`) |
| A-07 | Medium | No two-week schedule, no preview of dates, no skipping or end date | Added (`modules/assessment_rules`, `UpcomingDates.tsx`) |
| A-08 | Medium | The shortest way to an examination had five steps | Quick Create: audience, skills and questions, schedule (`features/assessments/QuickCreate.tsx`) |
| A-09 | Medium | Skills typed by employees reached no one | They wait for HR and become one catalogue entry (`NewSkills.tsx`) |
| A-10 | Medium | Candidate page: Start appeared up to 30 seconds after the opening time | Found in the browser; the page now asks every two seconds around the opening (`CandidatePortal.tsx`, `candidateOpens.test.tsx`) |
| A-11 | Medium | Dashboards had no score distribution, no passed and failed chart and no e-mail status of resumes | Added from real records (`AdminDashboard.tsx`, `RecruitmentDashboard.tsx`) |

## 4. Security

- Enrollment codes and tickets are stored only as hashes, expire (10 minutes, 2 hours) and allow five tries. Refused attempts are logged
  without the address. The queued e-mail that carries the code is encrypted.
- Candidate passwords are stored only as hashes. Using, replacing or withdrawing one ends its session. Two sign-ins at the same moment
  cannot both succeed.
- A candidate reaches their own examination only; employees do not reach recruitment and recruiters do not reach employee records without
  the permission.
- Proctoring is monitoring inside the browser. It is **not** a lock on the computer: a second device or person out of view is not noticed.
  The examination page and the reviewer's page both say what is and is not watched. A person decides about every flag.

## 5. Database change

`0032`: new empty columns on `candidate_credentials`, `user_topics`, `expertise_topics`, `registration_requests`, `onboarding_records` and
`employee_profiles`, and one new table, `enrollments`. No existing row is changed or removed. Going back to 0031 removes only what was
stored in those columns and that table.

## 6. Still open

D-015, D-062 (parts), D-079, R-011, T-009 and T-014 in `DEFECT_REGISTER.md`, and what `ACCEPTANCE_REPORT.md` lists as not tested.
