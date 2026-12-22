# TALVO — User Guide

TALVO (Talent Assessment & Development Platform) — *Prove skills. Hire right. Grow teams.*

This guide describes the screens as built on 9 Dec 2026. Setup and start-up commands are in `RUNNING_AND_TESTING.md`;
first-time organisation setup is in `ORGANIZATION_SETUP_GUIDE.md`.

## 1. Signing in

Open the portal, enter your work e-mail and password and choose **Sign in**. The eye button shows or hides the
password. **Forgot password?** sends a single-use reset link (valid for 2 hours) when e-mail delivery is configured.

## 2. Administrators

The application has two workspaces, **Employees** and **Recruitment**. People who may use both see a switch at the top
of the sidebar; everyone else sees only their own. Skills, questions, examinations and scoring are shared; employees
and candidates are kept apart.

**Employees workspace**

| Section | What you do there |
|---|---|
| Home | Key figures for the chosen period with the change from the period before, weekly and monthly average score, examination activity (scheduled, available, in progress, completed, missed), score distribution, department performance, best scores, flagged activity, what needs attention. Filters: period, department, employee, module, examination. **Create examination** is at the top. A new installation shows a setup checklist first. |
| People | Add, invite, import, edit, activate or deactivate people; designations; organisation details; quick setup. **Departments** opens under it: create and edit departments, set the head, choose the skills they need, see their people and results. |
| Skills | The skill catalogue (a new installation starts with ten common categories you can change), and the learning modules that teach the skills: create, edit, assign, pause and archive modules, upload material. An employee can propose a module for themselves, which waits for approval. Only a Super Administrator can delete a module. |
| Exams | The list of examinations, the calendar and question papers. **Create exam** opens the five-step builder. **Question Bank** opens under it: add, review, approve, deactivate, import and bulk-manage questions; AI generator. A question that is the same as, or very similar to, an existing one is refused however it arrives (typed, edited, imported, generated or written for a module) unless you explicitly allow the duplicate, which is recorded in the audit log. |
| Performance | **Employees** (the Performance Centre, below), Results (review queue), Monthly performance, Reports, Departments, Development, Goals, Work. |

At the bottom, in both workspaces: **Proctoring** (live sessions, incidents, reviews, evidence, policies, security audit;
a flag is a signal for a person to review, never proof of misconduct), **Notifications** (your own, and e-mail delivery:
templates, queue and the real status of every message) and **Settings** (roles and permissions, score weights, background
jobs, audit log). The Recruitment workspace is described at the end of this guide.

### 2.1 Creating an examination (five steps)

1. **Exam details** — name, description, department, modules or skills. The standard template is already selected: 45 minutes, an own selection of questions for each employee (two people may share some; nobody gets one twice), automatic submission at the deadline, Proctored mode with every check on and two warnings before the exam ends (switch a single exam or a template to Normal if you do not want camera and microphone checks).
2. **Assign employees** — pick departments or people; the count is shown.
3. **Questions** — number of questions, difficulty mix, and whether the bank has enough of them. *Never share a question between people* is a stricter setting that needs a much larger bank. If there are too few, publishing is blocked and the shortfall is explained.
4. **Schedule** — opening time, window, duration, time zone.
5. **Review & publish** — a summary and a list of anything still missing. Save as a draft or publish. Pressing Publish twice creates one examination.

Open an examination session to follow it: counts by status, everyone's attempts, whether the e-mails were sent, **Retry failed e-mails** and **Export CSV**.

Advanced settings are optional; a normal examination never needs them.

### 2.2 Employee Performance Centre (Performance → Employees)

- **All employees** — one row per employee: examinations assigned, completed, pending, missed; average, highest and lowest score; this week, last week, this month; trend; last examination; status. Click a column heading to sort. Filters: search, department, module, examination, dates, status, trend, score range.
- **Weekly** — any week (previous / next / pick a date): assigned, completed, pending, missed, marks, average, previous week and the change.
- **Score matrix** — employees down, periods across (weeks of a month, months of a year, or quarters), coloured by score band with a key; the period average is in the last column.
- **View details** opens the employee record: summary, weekly and monthly charts, module-wise scores and the complete examination history (assigned, scheduled, attempted, status, marks, percentage, time taken, result). **View result** opens the marked paper.
- **Export CSV** on every view downloads all rows that match the filters on screen.

How the figures are calculated:

- Averages use evaluated examinations only. A pending or missed examination, or one with no marks available, is never counted as zero. The number of examinations behind an average is always shown or exported.
- One result per assigned examination; a retake replaces the earlier attempt rather than counting twice.
- Weeks run Monday to Sunday in the organisation's time zone.
- Trend compares the two most recent weeks that have a result: 3 points or more up is *Improving*, 3 or more down is *Declining*.
- *Needs attention* means an average below 50 % or two or more missed examinations in the period.
- You see only the people in your scope (a department head sees their department).

## 3. Employees

| Section | What you see |
|---|---|
| Home | What to do now, your examinations by state (upcoming, available, in progress, submitted, missed), weekly and monthly performance, marks over time, skills, recent activity. **Start exam** appears when an examination is open. |
| My Modules | Modules assigned to you, their material and your progress. You can add a module for yourself with **Add module**; it waits for an administrator's approval. You cannot edit, assign or delete modules. |
| My Examinations | Upcoming and open examinations. |
| My Results | Results that have been released to you, with the marked paper where the examination allows it. |
| My Performance | Monthly performance, skills, development, goals, work. |
| Profile | Your details and password. |
| Help & Support | How examinations work and who to contact. |

### 3.1 Taking an examination

- The countdown is kept by the server. When it reaches zero the examination is submitted with the answers saved so far; there is no extra time and nothing can be changed afterwards.
- Each answer is saved as you choose it, and the screen shows when it is saved. After a refresh or a lost connection, sign in again and continue: answers and remaining time are kept.
- A Normal examination never asks for camera or microphone. A Proctored examination shows a privacy notice, asks for consent and checks the devices before it starts.
- Only results released to you count in your own charts.

## 4. What has not been verified

See `TALVO_PHASE_REPORT.md` for the current list. On 9 Dec 2026: the new screens were not walked through in a browser by a signed-in person; real camera/microphone hardware, real e-mail delivery and Docker were not exercised.


## Recruitment (added 2026-12-14)

Recruitment is a separate area for people with the **Recruiter** or **Hiring Manager** role (administrators see it
too). External candidates are never employees: they do not appear in the employee directory, in pickers or in any
employee count.

1. **Jobs → New job opening.** Give the title, department and designation. *Use their skills* fills the
   required skills from what that department and designation already require; adjust them for the job. Required
   skills are what candidates are assessed on; preferred skills are only noted.
2. **Add candidates.** Type or paste one person per line (name, e-mail, optional phone) or choose a CSV file. A preview
   shows who will be added. Adding the same people again changes nothing; one person can apply to several jobs.
3. **Create assessment** on the job. One assessment is made for every applicant who has none, with the same number of
   questions for each required skill. It is refused, with the exact numbers, when there are too few approved questions.
4. **Sign-in details.** Each candidate gets their own username (`TV-CND-…`) and temporary password for this one
   examination, e-mailed separately with the job, the times and the instructions. Candidates sign in at
   `/candidate/login`. They work until the examination closes. **Candidates** and **Exams** show how each message
   travelled: queued, retrying, sent, sent again or failed. *Sent* means the mail server accepted it; the application
   cannot know whether it was read. If e-mail delivery is not set up, the details are shown to you **once** after
   creating the assessment, to pass on yourself; they cannot be shown again.
5. **Lost or leaked details:** Candidates → **New sign-in details**. The old ones stop working at once and an assessment
   already started continues where it was.
6. **Results.** Open the job to compare candidates by total and by skill with the reviewers' notes, shortlist them and
   export the table. **Pipeline** shows every application by stage. Moving someone to Shortlisted, Interview, Hired,
   Rejected or Withdrawn is always a person's decision and is recorded with their name; leaving the process ends the
   candidate's access. Candidates are not shown their score.

A Hiring Manager sees only the jobs they are the hiring manager of, and can add review comments there.
