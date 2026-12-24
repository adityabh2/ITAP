# TALVO — Talent Assessment & Development Platform

**Prove skills. Hire right. Grow teams.**

TALVO is an internal company platform for employee examinations, skill assessments, learning modules and performance tracking. It connects every employee's **role → required skills → assessed proficiency → assigned & verified work → goals → assessments → monthly performance → development plan** in one platform, with separate workspaces for administrators, managers/reviewers and employees.

New employees start from a resume: HR uploads it, TALVO reads the skills, HR approves, and TALVO creates the account, sends the sign-in details and prepares the examinations ([how](docs/USER_GUIDE.md)).

| Layer | Stack |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, Radix/shadcn-style components, TanStack Query, React Hook Form + Zod, Recharts |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 |
| Database | PostgreSQL 16 |
| Background jobs | One PostgreSQL-backed worker process (no Redis): exam expiry & auto-submission, evaluation, recurring schedules, reminders, e-mail queue with retries, evidence retention |
| Evidence storage | Private Docker volume; snapshots and recordings are Fernet-encrypted at rest and only served through an authorised, audited API |

More: [user guide](docs/USER_GUIDE.md) · [acceptance report](docs/ACCEPTANCE_REPORT.md) · [defect register](docs/DEFECT_REGISTER.md) ·
[roles](docs/ROLE_PERMISSION_MATRIX.md) · [running and testing](docs/RUNNING_AND_TESTING.md) · [backup and restore](docs/BACKUP_AND_RESTORE.md)

---

## 1. Run it locally with Docker

Prerequisites: Docker Desktop (or Docker Engine + Compose v2).

```powershell
copy .env.example .env
```

Edit `.env` and set at least `POSTGRES_PASSWORD`, `SECRET_KEY`, `ENCRYPTION_KEY` and `SEED_ADMIN_PASSWORD` (the comments show how to generate the keys). Then:

```powershell
docker compose up -d --build
```

Open **http://localhost:8080** and sign in with `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD`. API docs: **http://localhost:8000/api/docs**.

On first start the `migrate` service applies all database migrations and loads reference data (roles, permissions, the five-level proficiency framework, rating criteria, default weights (assessments 35, skills 25, verified work 25, goals 15), e-mail templates), then exits; `backend`, `worker` and `frontend` start after it succeeds.

### Everyday commands

| Task | Command |
|---|---|
| Build images | `docker compose build` |
| Start | `docker compose up -d` |
| Stop | `docker compose down` |
| Status / health | `docker compose ps` |
| Logs (all / one service) | `docker compose logs -f` · `docker compose logs -f worker` |
| Run migrations manually | `docker compose run --rm migrate` |
| Initialise reference data | `docker compose run --rm backend python -m app.cli bootstrap` |
| Create another Super Admin (prints a one-time activation link) | `docker compose run --rm backend python -m app.cli create-admin admin2@company.com "Jane Admin"` |
| Local mail catcher (see every e-mail at http://localhost:8025) | `docker compose --profile bundled-db --profile mail up -d` and set `SMTP_HOST=mailpit`, `SMTP_PORT=1025`, `SMTP_ENCRYPTION=none`, `SMTP_SENDER_EMAIL=noreply@itap.local` in `.env` before the first start (or configure the same under *Email & Notifications*) |
| **Reset local data** (deletes the database and evidence volumes) | `docker compose down -v` then `docker compose up -d` |

`docker compose down` keeps your data; only `down -v` deletes the `pgdata` and `evidence` volumes.

> Proctored exams need camera/microphone access, which browsers only allow on `https://` or `http://localhost`. To use proctoring from other machines, put the frontend behind HTTPS.

---

## 1a. Database endpoint and server deployment

**Database.** `.env` decides where the database is:

| Mode | `COMPOSE_PROFILES` | `DB_HOST` | Notes |
|---|---|---|---|
| Bundled PostgreSQL container (default) | `bundled-db` | `db` | Data lives in the `pgdata` Docker volume |
| External PostgreSQL 16 (e.g. AWS RDS) | empty | the endpoint host name | Also set `DB_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`; the database must exist and the server must be allowed to reach it |

An `.env` written before these settings existed must add `COMPOSE_PROFILES=bundled-db`, or the bundled database will not start.

**Deploying to the server.** `.github/workflows/deploy.yml` copies the code to `~/itap` on the server over SSH and runs
`docker compose up -d --build`. It runs automatically after CI passes on `main`, or by hand (GitHub → Actions → Deploy →
Run workflow). It uses the repository variables `EC2_HOST` and `EC2_USER` (default `ubuntu`) and the secret
`EC2_SSH_KEY`. Docker is installed on the server on the first run if it is missing. The server also needs a filled-in
`~/itap/.env`: either create it there, or store its full contents in a repository secret named `ENV_FILE`, which is
written to the server on every deploy.

## 2. Develop without Docker

```powershell
# backend (needs a PostgreSQL; set DATABASE_URL, SECRET_KEY, SEED_ADMIN_PASSWORD in backend/.env)
cd backend
python -m venv .venv; .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
python -m app.cli bootstrap
uvicorn app.main:app --reload          # http://localhost:8000/api/docs
python -m app.worker                   # in a second terminal (runs app/workers/worker.py)
```

```powershell
cd frontend
npm install
npm run dev                            # http://localhost:5173 (proxies /api to :8000)
```

### Tests

```powershell
cd backend
pytest                                  # SQLite in-memory
$env:TEST_DATABASE_URL="postgresql+psycopg://itap:<password>@localhost:5432/itap_test"; pytest   # against PostgreSQL
```

```powershell
cd frontend
npx tsc -b --noEmit
npx vitest run
npm run build
```

---

## 3. How the important rules are enforced

### Examination clock (backend-authoritative)
- On **Start** the server records its own start time and stores a permanent deadline: **the earlier of start + duration and the assessment's closing time**. Example: window 18:00–19:00, 60-minute duration, started 18:45 → ends 19:00. A 15-minute exam started at 18:00 ends at exactly 18:15. There is no grace period.
- Every answer save is checked against server time. A save that arrives **at or after** the deadline is rejected (`410`) and the previously saved answer is kept. Client timestamps are never trusted.
- "Saved" is shown only after the server confirms the write. The countdown is corrected for client clock skew and doesn't pause for refreshes, hidden tabs or lost connections.
- Expired attempts are closed **by the server**: lazily on any request touching the attempt, and by the worker every few seconds — so a closed browser still gets submitted and scored. Automatic submissions are stamped at the exact deadline with reason `time_expired` or `window_closed`.
- Submission and evaluation are idempotent (one result per attempt, enforced by a unique constraint and row locks). If evaluation fails, the attempt shows **Submitted – Evaluation Pending** and the worker retries.
- A second tab/device gets a new session token; the old one can no longer save answers.
- Retakes create a new attempt. Score corrections go through the review centre, which stores original score, revised score, reviewer, reason and time.
- Navigation modes: **Free** (default), **Sequential**, **Locked** — enforced server-side.

### Normal vs Proctored
- **Normal** assessments never request camera/microphone and the proctoring endpoints refuse them.
- **Proctored** assessments require a live camera and microphone, a working mic level, a privacy notice and explicit consent before Start (checked again on the server). Continuous recording is a separate setting **and** a separate consent.
- Browser events (tab switch, focus loss, fullscreen exit, back navigation, device loss, multiple sessions, copy/paste/right-click/shortcuts) are recorded and handled by a configurable per-event policy, e.g. *warn → final warning → submit*.
- Snapshots are taken from the already-authorised camera stream only for configured events, rate-limited, encrypted, and recorded as **failed** when capture fails.
- AI-assisted checks run in the browser: face counting via the browser's FaceDetector API where available (no identification), and camera-obstruction detection from frame statistics everywhere. Findings carry a confidence and an explanation, go to the review queue, and **never** trigger automatic sanctions.

### Skills
- Required skills come from the employee's department and designation (designation overrides department; an individual override can be set for specific responsibilities).
- The official proficiency level changes only through an authorised rater with a reason and linked evidence. Raising someone to **Advanced/Expert** requires at least two non-manager evidence items (assessments, verified work, development). One good exam never promotes anyone; assessment results are shown as an *indicator* only after at least two assessments.
- All rating changes are kept in history with their evidence.

### Work & goals
- Completion, timeliness and quality are separate. Employees can't mark their own work verified; a manager must verify it and rate quality (1–5). Duplicate open tasks are blocked and no-op status updates are ignored so activity can't inflate performance.

### Monthly performance
- Components: assessments, skills & competencies, verified work, goals, and optional learning & improvement (default weights 35/25/25/15/0, configurable per department and designation, must total 100). Existing organisations keep their stored weights until an admin applies the recommended defaults in Settings.
- A component with no evidence is **Not Applicable**, excluded, and the remaining weights are re-normalised — it is never silently zero.
- Managers may override a component only with a written explanation; a final rating that differs from the calculated one needs a justification; approval freezes a per-component breakdown so the rating is reproducible; published reviews are immutable. Disputes are separate records; an upheld dispute records the revised rating without rewriting the original.

### Access control & audit
- Permissions are checked on the backend for every request. Managers see only their departments and reporting lines; org-wide roles apply org-wide only for the permissions those roles grant. Employees only ever see their own records.
- Important actions are written to `audit_logs` in the same transaction as the change. On PostgreSQL a trigger makes the audit table append-only (UPDATE/DELETE/TRUNCATE are rejected).

---

## 4. Project layout

```
backend/
  app/
    main.py          app factory: middleware, exception handlers, /api router, /api/health, /api/time
    core/            config, security (hashing, JWT, current user), permissions (roles, scoping),
                     exceptions (error shape), logging (request ids), rate_limit, clock, crypto
    database/        engine (connection.py), SessionLocal / get_db (session.py), Base + mixins (base.py)
    models/          SQLAlchemy models
    schemas/         shared Pydantic types (Email, pagination envelope, response base)
    api/             router.py (mounts every feature under /api), dependencies.py
    modules/<feature>/
                     router.py (thin handlers), schemas.py (request/response models), service.py (rules, queries)
                     features: auth, organization, departments, employees, skills, learning_modules, work, goals,
                     questions, assessments, question_generation, question_allocation, examinations, proctoring,
                     evaluation, performance, development, notifications, reports, system, expertise, module_exams,
                     integrity, recruitment, campaigns
    services/        cross-feature helpers: audit, scheduler, bootstrap
    integrations/    ai/ (Claude question generation), email/ (SMTP), storage/ (encrypted evidence files)
    workers/         worker.py (tick loop, advisory lock, heartbeat) + jobs.py (one function per job)
    utils/           row/rows/get_or_404/apply/client_ip, table import parsing, pagination
    worker.py        `python -m app.worker` entry point (runs app.workers.worker)
    cli.py           bootstrap / create-admin / rotate-encryption-key
  migrations/        Alembic migrations (alembic.ini points here)
  scripts/           acceptance_e2e.py and qa/ (scripted checks against a throwaway database, load measurement)
  tests/             exam engine acceptance tests, platform, allocation, modules and API hardening tests
frontend/
  src/components     UI kit and app layout
  src/pages          auth, exam (runner, results), org, assess, perf (work, goals, performance, employee workspace)
docker-compose.yml   db, migrate, backend, worker, frontend (+ optional mailpit)
```

### API conventions
- Errors always have the shape `{"detail": ..., "code": "<snake_case>"}` (`not_found`, `forbidden`, `conflict`,
  `validation_error` with the field list in `detail`, `rate_limited`, `internal_error`, ...). 500 responses carry a
  generic message and the request id; the traceback is only in the server log.
- Every response has an `X-Request-ID` header (the caller's value when it is a safe token); log lines include it.
- `POST /api/auth/login`, `/register`, `/forgot-password` and `/activate` allow 10 requests per minute per client
  IP and e-mail address (429 `rate_limited`). The limiter is in-process: each API process counts on its own.
- Lists that used to be unbounded (`/work-items`, `/goals`, `/modules`, `/instances`, `/review-queue`,
  `/notifications`, `/email/jobs`) accept `page` and `page_size` (max 200). Without `page` they keep their original
  shape (capped server-side); with `page` they return `{items, total, page, page_size}`.
- `GET /api/system/attention` (settings, e-mail or audit permission) summarises what needs an operator: worker
  heartbeat, failed background jobs (`job_runs`), e-mail backlog, pending modules and draft questions, unique-paper
  shortages, evaluation backlog, open review items and disputes.

## 5. This folder (`itap`)

Created on 9 Dec 2026 from the earlier project folder. It contains the code, the `.env` file, the frontend packages
(`frontend/node_modules`) and a Python environment (`backend/.venv`). The command wrappers in `backend/.venv/Scripts`
are not portable, so start tools through Python:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

**The product is called TALVO** (since 22 Dec 2026; before that ITAP, Merit and SkillOrbit). Everything people see says
TALVO: screens, titles, e-mails, reports, export file names and documents. The technical names stayed `itap` on
purpose, so nothing has to be moved or reconfigured: the repository and folder, Docker images and the Compose project
(`name: itap`), database name and user, logger names, saved browser settings, environment variables, API addresses,
demo account addresses (`@itap.local`), QA database names and the evidence-link signing label. Migration `0025` updates
the name in stored template texts and notifications; texts an administrator changed are kept.

Things to know about this folder and the earlier technical rename to `itap`:

- **Database.** The database lives in this folder, in `pgdata` (PostgreSQL 16, address `127.0.0.1`, port
  `5433`, database `itap`, user `itap`, password = `POSTGRES_PASSWORD` in `.env`). It was created on 9 Dec 2026 by
  restoring `backups/itap-before-modules-20261207-1305.dump` (taken 7 Dec 2026) and upgrading it to the current
  schema (migration `0017`). Anything entered after that backup was taken is not in it. Passwords, `SECRET_KEY` and
  `ENCRYPTION_KEY` were not changed, so restored encrypted values stay readable.

  ```powershell
  .\start-db.ps1     # start the database (needed after every restart of the computer)
  .\start-api.ps1    # start the database if needed, then the API on http://127.0.0.1:8000
  .\backup-db.ps1    # write backups\itap-<date>.dump
  .\stop-db.ps1      # stop the database (do this before copying the folder)
  ```

  `pgdata` belongs to this folder: moving or renaming the `itap` folder is fine when the database is stopped;
  deleting the folder deletes the database. Docker is separate: `docker compose up` uses its own, new, empty
  `itap_pgdata` volume, not this database.
- **Accounts.** The seed administrator's address was changed to `admin@itap.local` in the restored database (same password as before). The other accounts keep their own addresses.
- **Evidence links issued before the rename stop working** (the signing label changed); new links are issued on demand.
- **The earlier product names appear in four code files only**, where they are needed to remove them from stored data:
  `backend/app/modules/notifications/service.py` (refreshes stored e-mail templates and the sender name),
  `backend/tests/test_rename_templates.py`, `frontend/src/services/api-client.ts` (moves saved browser settings so
  nobody is signed out) and `frontend/src/services/storage.test.ts`.
- **Docker** creates new, empty volumes for the `itap` project (`itap_pgdata`, `itap_evidence`).
