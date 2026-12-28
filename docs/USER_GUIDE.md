# TALVO — User Guide

TALVO (Talent Assessment & Development Platform) — *Prove skills. Hire right. Grow teams.*

This guide describes the screens as built on 24 Dec 2026. Setup and start-up commands are in `RUNNING_AND_TESTING.md`;
first-time organisation setup is in `ORGANIZATION_SETUP_GUIDE.md`.

## 1. Signing in

Open the portal, enter your work e-mail or employee code and your password, and choose **Sign in**. The eye button shows or hides the
password. **Forgot password?** sends a single-use reset link (valid for 2 hours) when e-mail delivery is configured.
**Employee Enrollment** is for employees without access: enter your employee code and work e-mail, type the six digits we e-mail you, fill in
your role and skills, and send. HR approves it; then you get your sign-in details. Not on HR's records? Ask for an exception there.
**I applied for a job** leads to the separate candidate sign-in.

If HR added you, your e-mail holds a temporary password. You choose your own at the first sign-in.

## 2. Administrators

TALVO has two workspaces. The switch at the top of the menu changes the menu and the dashboard, and TALVO remembers your choice. It
appears only if your role may open both. Employees and candidates are never counted together.

| Section | Pages |
|---|---|
| **Overview** | Dashboard: six key figures, charts, what needs attention, and the employee performance table. The filters apply to everything on the page. |
| **People** | People & Onboarding, Employees, Departments, Designations, Organisation (chart and setup guide) |
| **Skills & Learning** | Skill Catalogue, Department Skills, Designation Skills, Learning Modules |
| **Examinations** | Examination Creation, Examination Campaigns, Examination Calendar, Question Bank |
| **Performance** | Employee Performance, Results, Monthly Reviews, Development Progress, Goals |
| **Recruitment** (own workspace) | Recruitment Dashboard; Jobs, Candidates, Resume Management, Resume Analysis; Assessment Creation, Examination Results; Shortlisting, Recruitment Pipeline, Reports |
| **Integrity & Proctoring** | Overview, Live Sessions, Incidents, Reviews, Evidence, Policies, Audit Reports. A flag is a signal for a person to review, never proof of misconduct. |
| **Administration** (both workspaces) | Users & Permissions, Automation Settings, AI Settings, Notification Settings, Proctoring Policies, Audit Logs, Organisation Settings |

**Employees** can be shown by account state: Active, Pending activation, Inactive. Deactivating someone changes the counts and keeps
their history.

**Four kinds of skill information are kept apart:** what a department requires, what a designation requires, what a person says they
know (with a level), and what has been verified.

**Question Bank**: click Question, Skill, Module, Difficulty, Status or Times used to sort. After *Select all matching*
you can untick single rows; the action leaves those out.

### 2.0 Quick Create (Examinations → Examination Creation)

Three steps: who takes it, skills and questions, and when (once, weekly, every two weeks or monthly). It is proctored unless you change that.
Administrators, HR and other people who run TALVO are left out of "Everyone" unless you name them or mark them as taking part.
A one-time examination cannot be published while questions are missing; a repeating one waits and tells you.

**My own questions** (step 2): write questions one after another, or pick some from the Question Bank. Everybody gets the
same paper, and such an examination runs one time only. What you write is also kept in the Question Bank.

### 2.0.1 Campaigns

A campaign is a name with a group of people that you use again. Choose one, or press **New campaign**, while you create an
examination: its people are filled in, and you can still change them for that examination. **Examination Campaigns →
Campaigns** lists each campaign with its examinations, how many people finished, and the average. Changing the people of a
campaign does not change examinations that exist already. Archiving hides a campaign and keeps its examinations.

### 2.0.2 Revoking an examination for several people

Open the examination session, tick the people, and press **Revoke selected**. Only people who have not started can be
ticked. They are told, the examination leaves their list, and mails still waiting for them are stopped. **Add people** gives
it back. For candidates, tick them under **Recruitment → Examination Results → Invitations**; their sign-in stops working.

### 2.0.3 The Gemini key

**Administration → AI Settings**: enter the key and press **Save key**. Enter a new one at any time to replace it. The key is
stored encrypted and never shown again, only its last four characters. A saved key is used before one set on the server.

### 2.1 Creating an examination (five steps)

1. **Examination Details**: name and template (for example Weekly Knowledge Test, Monthly Skill Assessment, Technical Assessment). A template only fills in the settings.
2. **Select Audience**: the whole organisation, departments, people, or a mix, with exceptions. Everyone is counted once.
   People whose profile lacks topics are named; complete the profile or untick them.
3. **Questions and Settings**: number, time, difficulty and mode. Each person's paper comes from their department,
   designation and My Expertise. **Proctored** is the default; **Normal** has no checks. Proctored needs camera and microphone and switches every
   check on, with two warnings before the examination ends. No question is given to two people unless you allow it. If there
   are too few questions, the exact number per skill is shown with a link to generate them; generated questions need approval.
4. **Schedule**: opening time, how long it stays open, reminders.
5. **Review and Publish**: audience, coverage, papers and capacity. Pressing Publish twice creates one examination.

For more than 100 people the papers are prepared in the background and the progress is shown. You can close the page.

Open an examination session to follow it: counts by status, everyone's attempts, whether the e-mails were sent, **Retry failed e-mails** and **Export CSV**.

**More Options** on step 3 (scoring, behaviour, security) are optional; a normal examination never needs them.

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

### 2.3 New employees (People → People & Onboarding)

1. **Upload resumes** (PDF, DOCX or TXT, 10 MB each, as many as you like), **Import list** (a CSV or pasted table) or **Add employee**.
   A list is matched with resumes by e-mail, employee code or file name, never by name alone.
2. TALVO reads each resume in the background. **To review** shows what is missing and every skill with the sentence it came from.
   Approve, remove or add skills. A skill that is not in the catalogue must be matched or added by a person.
3. **Send for approval**, then **Approve**, one person or many at once.
4. TALVO creates the account and e-mails a temporary password. No administrator sees the password.
5. The record moves to **Invited** and, after the first sign-in, to **Completed**.

| If this happens | Do this |
|---|---|
| Unreadable resume | *Read again*, replace the file, or fill in the details yourself |
| Same file, same e-mail or same code | The duplicate is named and no second person is created |
| Invitation failed | Read the reason on the record, correct the e-mail, then *Send invitation again*. It is the same account with a new temporary password; the old one stops working |

Resumes are stored encrypted, only for people who may onboard, and each download is recorded. They are read on your own server.
They go to the AI service only if an administrator switches that on in the Automation Control Centre.

**Access requests** (second tab of People & Onboarding, and on the dashboard): employees who asked to be let in. *Review* shows whether
the code and e-mail match your records. *Approve and give access* creates a temporary password and e-mails it. If e-mail is not set up,
you see the password once and pass it on yourself. *Ask for more* and *Reject* need a sentence.

### 2.4 Examinations that prepare themselves (Assessments → Assessment Automation)

Make a rule: when (weekly, every two weeks, monthly, or when somebody joins), who, how many questions, how long. TALVO prepares the examination
from each person's required and approved skills. It then waits under **Prepared for you** until somebody presses *Approve and
publish*, unless the rule says otherwise. If the question bank is too small, the missing number is shown for each skill and
nothing is published. Uploading a resume never publishes an examination. Each rule shows its next six dates: click one to skip it, click
again to take it back. *Pause* stops the rule, *Resume* starts it again without catching up, and a last date ends it.

### 2.5 Automation Control Centre (Settings)

Every automatic step: whether it is on, what starts it, when it last ran, what failed, and *Run now*, *Retry* and *Pause*.

### 2.6 Resumes of candidates (Recruitment → Jobs → a job → Resumes)

TALVO reads the name and e-mail address; you **confirm** them, one by one or many together, and only then is the person a candidate. A resume
with several addresses asks you to choose, one without asks you to type it. Candidates are listed by how many of the job's skills were found. Open one to see the calculation
and the sentences behind it. The match decides nothing. Candidates are never employees.

### 2.7 A recruitment assessment (Recruitment → Assessment Creation)

Seven steps: job, candidates, resume skills, questions, schedule, preview, publish. The job's required skills are always tested; you may
add skills found in resumes, and then every candidate gets them. If there are not enough approved questions, the preview says how many
are missing and publishing stays locked. Every candidate gets their own sign-in, which **works once** (choose password, code or personal link,
and how long it is valid, under *How candidates sign in*). **Candidate Evaluation** then shows results, resume match and reviewers side by side; you decide.

When somebody is hired, *Make an employee* on their page starts one record under People & Onboarding. The recruitment history stays.

### 2.8 Proctored by default

New examinations use the camera and microphone unless you choose *Normal*. A normal examination never asks for them. During a proctored
examination, a camera that is stopped, unplugged or frozen pauses the page until it works again; the clock keeps running. A covered
camera is reported for review. If the
page goes silent for 90 seconds, the attempt goes to review. A person decides what it means.

## 3. Employees

| Page | What you see |
|---|---|
| My Home | What to do now, pending and completed examinations, latest released results, monthly score, skills, notifications, recent activity. |
| My Skills | Where your skills come from, kept apart: tested, needed by your department, needed by your designation, found in your resume (and whether HR checked it), and added by you. Your learning modules, the skills you work with and how well you know each. You are asked once, at your first sign-in; change them here at any time. Skills required by your role are set by an administrator. |
| My Examinations | Upcoming, open and past examinations, and your results. |
| My Performance | Monthly reviews, goals and development. |
| Notifications | Your messages. |
| My Profile | Your details and password. |

If an examination is open before you have chosen your skills, the examination comes first.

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
2. **Add candidates.** Two ways, in one window:
   - **Upload resumes.** Drop the files. Each one is read at once and shows how much of what the job asks for it covers: a
     percentage, the skills found and the skills missing, best match first. Green is 75% or more, blue 40 to 74%, amber less.
     Untick anybody you do not want, type an e-mail address where the resume has none, then **Add**. The percentage only
     compares skills; it adds and rejects nobody by itself.
   - **Type details.** Name, e-mail and, if you like, a phone number. You can also paste rows from a spreadsheet or import a
     CSV file. Every line is checked first: new, already on the job, or left out with the reason. *Applied before?* finds an
     earlier candidate.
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
