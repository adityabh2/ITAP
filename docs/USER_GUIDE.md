# TALVO — User Guide

TALVO (Talent Assessment & Development Platform) — *Prove skills. Hire right. Grow teams.*

This guide describes the screens as built on 23 Dec 2026. Setup and start-up commands are in `RUNNING_AND_TESTING.md`;
first-time organisation setup is in `ORGANIZATION_SETUP_GUIDE.md`.

## 1. Signing in

Open the portal, enter your work e-mail and password and choose **Sign in**. The eye button shows or hides the
password. **Forgot password?** sends a single-use reset link (valid for 2 hours) when e-mail delivery is configured.

## 2. Administrators

The application has two workspaces, **Employees** and **Recruitment**. People who may use both see a switch at the top
of the sidebar; everyone else sees only their own. Skills, questions, examinations and scoring are shared; employees
and candidates are kept apart.

**Administrator menu**

| Section | What you do there |
|---|---|
| Dashboard | Key figures, weekly and monthly scores, department performance, running examinations, what needs attention. **Create examination** is at the top. |
| Employees | Add, invite, import, edit, activate or deactivate people. |
| Departments | Create departments, set the head, and choose **Required skills** with one *Add skills* action. Removing a skill here never deletes it from the skill list. |
| Designations | Roles, the departments they belong to and any extra or higher skill requirements. |
| Skills & Modules | The skill list (a new installation starts with 11 categories you can change) and the learning modules. An employee can propose a module for themselves, which waits for approval. Only a Super Administrator can delete a module. |
| Internal Exams | Examinations, calendar, question papers. **Create exam** opens the five-step builder everywhere. |
| Question Bank | Add, review, approve, import and generate questions. A question that is the same as, or very similar to, an existing one is refused however it arrives, unless you explicitly allow it. |
| Results & Performance | Results to review and the Performance Centre below. |
| Reports | Tables you can filter and export. |

Also in the menu: **Proctoring** (live sessions, incidents, reviews, evidence, policies, security audit;
a flag is a signal for a person to review, never proof of misconduct), **Notifications** (your own, and e-mail delivery:
templates, queue and the real status of every message) and **Settings** (roles and permissions, score weights, background
jobs, audit log). The Recruitment workspace is described at the end of this guide.

### 2.1 Creating an examination (five steps)

1. **Information**: name and template (for example Weekly Knowledge Test, Monthly Skill Assessment, Technical Assessment). A template only fills in the settings.
2. **Audience**: the whole organisation, departments, people, or a mix, with exceptions. Everyone is counted once.
   People whose profile lacks topics are named; complete the profile or untick them.
3. **Questions & settings**: number, time, difficulty and mode. Each person's paper comes from their department,
   designation and My Expertise. **Normal** is the default. **Proctored** needs camera and microphone and switches every
   check on, with two warnings before the examination ends. No question is given to two people unless you allow it. If there
   are too few questions, the exact number per skill is shown with a link to generate them; generated questions need approval.
4. **Schedule**: opening time, how long it stays open, reminders.
5. **Review & publish**: audience, coverage, papers and capacity. Pressing Publish twice creates one examination.

For more than 100 people the papers are prepared in the background and the progress is shown. You can close the page.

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
| Dashboard | What to do now, your examinations by state (upcoming, available, in progress, submitted, missed), weekly and monthly performance, marks over time, skills, recent activity. **Start exam** appears when an examination is open. |
| My Expertise | The topics you work with. You were asked for them at your first sign-in; change them here at any time. |
| Modules | Modules assigned to you, their material and your progress. You can add a module for yourself with **Add module**; it waits for an administrator's approval. You cannot edit, assign or delete modules. |
| Exams | Upcoming and open examinations. |
| Results | Results that have been released to you, with the marked paper where the examination allows it. |
| Performance | Monthly performance, skills, development, goals, work. |
| Profile | Your details and password. |
| Help & Support | How examinations work and who to contact. |

### 3.1 Taking an examination

- The countdown is kept by the server. When it reaches zero the examination is submitted with the answers saved so far; there is no extra time and nothing can be changed afterwards.
- Each answer is saved as you choose it, and the screen shows when it is saved. After a refresh or a lost connection, sign in again and continue: answers and remaining time are kept.
- A Normal examination never asks for camera or microphone. A Proctored examination shows a privacy notice, asks for consent and checks the devices before it starts.
- Only results released to you count in your own charts.

## 4. What has not been verified

See `ACCEPTANCE_REPORT.md` for the current list.


## Recruitment (added 2026-12-14)

Recruitment is a separate area for people with the **Recruiter** or **Hiring Manager** role (administrators see it
too). External candidates are never employees: they do not appear in the employee directory, in pickers or in any
employee count.

1. **Jobs → New job opening.** *Use their skills* fills the required skills from the department and designation. Under *How
   much each skill counts* you can give a skill more weight; it then gets more questions. Preferred skills are assessed
   only if you choose it. The hiring manager you name sees this job.
2. **Add candidates.** Type, paste or choose a CSV file. Every line is checked before anything is saved: new, already on the
   job, or left out with the reason. *Find someone who applied before* adds an earlier candidate.
3. **Create assessment** on the job, in three steps: settings, candidates, preview. The preview shows the questions per
   skill, capacity, times, whether e-mail works and a sample paper; it creates and sends nothing. For many candidates the work
   continues in the background with its progress shown.
4. **Sign-in details.** Each candidate gets their own username (`TV-CND-…`) and temporary password for this one
   examination, e-mailed separately with the job, the times and the instructions. Candidates sign in at
   `/candidate/login`. They work until the examination closes. **Invitations** shows how each message
   travelled: queued, retrying, sent, sent again or failed. *Sent* means the mail server accepted it; the application
   cannot know whether it was read. If e-mail delivery is not set up, the details are shown to you **once** after
   creating the assessment, to pass on yourself; they cannot be shown again.
5. **Lost or leaked details:** Invitations → **New sign-in details**. The old ones stop working at once and an assessment
   already started continues where it was.
6. **Results.** Open the job to compare candidates by total and by skill with the reviewers' notes, shortlist them and
   export the table. **Pipeline** shows every application by stage. Moving someone to Shortlisted, Interview, Hired,
   Rejected or Withdrawn is always a person's decision and is recorded with their name; leaving the process ends the
   candidate's access. Candidates see their own percentage only if you ticked that when creating the assessment, and never
   the answers.
7. **Scorecard and interviews.** Open a candidate to rate each skill from 1 to 5 with a comment and evidence, and to plan
   interviews and record their outcome. Ratings never change the marks, and an outcome never moves anyone by itself.
   Tick two to four people under **Results** to compare them.
8. **Reminders.** Under **Invitations**, choose an assessment and remind everyone who has not started. A candidate gets at most one
   reminder an hour. This needs a mail server.

A Hiring Manager sees only the jobs they are the hiring manager of, and can rate, comment and record interviews there.
