# TALVO — Running and Testing: Command Reference

Every command below was checked against the project files (`docker-compose.yml`, `backend/Dockerfile`,
`frontend/Dockerfile`, `backend/alembic.ini`, `backend/app/cli.py`, `backend/pyproject.toml`,
`frontend/package.json`, `frontend/vite.config.ts`). Commands are PowerShell; run them from the folder named in each
section. "Verified" notes say what was actually executed while writing this page (2026-12-03).

Prerequisites: Python 3.12, Node.js 22 (the frontend image uses `node:22-alpine`), Docker Desktop with Compose v2.

---

## 1. Configuration (`.env`)

```powershell
# project root
copy .env.example .env
```

Fill in at least `POSTGRES_PASSWORD`, `SECRET_KEY`, `ENCRYPTION_KEY`, `SEED_ADMIN_PASSWORD`. Generate keys:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"                                   # SECRET_KEY
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"      # ENCRYPTION_KEY
```

* Docker Compose reads the **root** `.env`.
* The backend run outside Docker reads environment variables, plus a `.env` file in its **current directory**
  (`backend/.env` when started from `backend/`) — `backend/app/core/config.py` (`env_file=".env"`).
* The app **refuses to start** with the placeholder `SECRET_KEY` (S-001). Anyone who knows a published key can forge
  sign-in tokens.
* `ENCRYPTION_KEY` is **required**: `docker-compose.yml` stops with "set ENCRYPTION_KEY in .env" when it is empty, and a
  fresh installation without it refuses to start. Older installations that used the legacy key derived from
  `SECRET_KEY` keep working, with a warning under *Automation Center → attention* (`/api/system/attention`). To move
  to an explicit key, or to rotate it (dry run unless `--apply`; all-or-nothing):

  ```powershell
  # backend/ (or: docker compose run --rm -e OLD_ENCRYPTION_KEY -e NEW_ENCRYPTION_KEY backend ...)
  $env:OLD_ENCRYPTION_KEY = "derived"          # or the current key
  $env:NEW_ENCRYPTION_KEY = "<new Fernet key>"
  python -m app.cli rotate-encryption-key      # dry run
  python -m app.cli rotate-encryption-key --apply
  ```

  then set `ENCRYPTION_KEY` to the new key and restart the API and worker (see `docs/BACKUP_AND_RESTORE.md`).
* `ENABLE_API_DOCS` (default `false`): interactive API docs (`/api/docs`, `/api/redoc`, `/api/openapi.json`) return 404
  unless it is `true` (S-013).
* Never zip or share `.env` (see `docs/BACKUP_AND_RESTORE.md`, section 7).

---

## 2. Full Docker start-up (recommended for testers)

```powershell
# project root
docker compose up -d --build
docker compose ps                       # wait until backend, worker, frontend are "healthy"; migrate "exited (0)"
```

* App: `http://localhost:8080` (`WEB_PORT`). The API port (`API_PORT`, 8000) is published on `127.0.0.1` only; API
  docs at `http://localhost:8000/api/docs` exist only with `ENABLE_API_DOCS=true`.
* *Not verified on the test machine:* Docker Desktop crashed on start there (3 Dec 2026), so this section, the nginx
  security headers and the container start-up are untested (see `docs/TEST_RESULTS.md` § 13).
* Sign in with `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` (created on first start only if the password is set).
* The one-shot `migrate` service runs `alembic upgrade head && python -m app.cli bootstrap`.
* With the local mail catcher (Mailpit, UI at `http://localhost:8025`): set `SMTP_HOST=mailpit`, `SMTP_PORT=1025`,
  `SMTP_ENCRYPTION=none`, `SMTP_SENDER_EMAIL=noreply@itap.local` in `.env` **before the first start**, then

  ```powershell
  docker compose --profile bundled-db --profile mail up -d
  ```

  (Already started without it? Configure the same values in the app under *Settings → E-mail & notifications*.)

| Task | Command |
|---|---|
| Logs | `docker compose logs -f backend` · `docker compose logs -f worker` |
| Re-run migrations + reference data | `docker compose run --rm migrate` |
| Stop (keep data) | `docker compose down` |
| Delete all data (database + evidence volumes) | `docker compose down -v` |
| Create another Super Admin (prints a one-time activation link) | `docker compose run --rm backend python -m app.cli create-admin admin2@company.com "Jane Admin"` |

### Demo data in Docker

`DEMO_PASSWORD` is **not** in the compose file's environment block, so pass it explicitly with `-e`:

```powershell
$env:DEMO_PASSWORD = "<choose: 10+ chars, an uppercase letter and a digit>"
docker compose run --rm -e DEMO_PASSWORD backend python -m app.cli seed-demo --full
```

Without `-e DEMO_PASSWORD` the loader generates a password and prints it once in the output.

| Variant | Command |
|---|---|
| Starter framework only (departments, designations, skills, 16 starter questions; no people) | `docker compose run --rm backend python -m app.cli seed-demo` |
| Full demo organisation (refuses to run twice) | `... seed-demo --full` |
| Replace existing demo data | `... seed-demo --full --reset-demo` |
| Remove demo data only | `... seed-demo --reset-demo` |
| Options | `--scale 1.0` `--history-days 91` `--review-months 5` `--seed 42` |

---

## 3. Local development (without Docker for the app)

### 3.1 Database (Docker `db` service)

The `db` service in `docker-compose.yml` publishes **no port**, so a backend running on the host cannot reach it as
is. Create `docker-compose.override.yml` in the project root (Compose merges it automatically; it is a local file —
do not ship it):

```yaml
services:
  db:
    ports:
      - "127.0.0.1:5432:5432"
```

Then:

```powershell
# project root
docker compose up -d db
docker compose ps db                     # wait for "healthy"
```

(Any other PostgreSQL 16 works too; point `DATABASE_URL` at it.)

### 3.2 Backend dependencies

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

(`requirements.txt` includes the test tools `pytest` and `ruff`; the Docker image strips them.)

### 3.3 Backend environment

Create `backend/.env` (never commit/ship it) or set variables in the shell:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://itap:<POSTGRES_PASSWORD>@localhost:5432/itap"
$env:SECRET_KEY = "<long random string>"
$env:ENCRYPTION_KEY = "<Fernet key>"
$env:SEED_ADMIN_PASSWORD = "<admin password>"
$env:EVIDENCE_DIR = "$PWD\.evidence"          # default /data/evidence would be created as C:/data/evidence
$env:CORS_ORIGINS = "http://localhost:5173"
```

### 3.4 Migrations, reference data, demo data

```powershell
# backend/, venv active
alembic upgrade head                      # alembic.ini: script_location = migrations
python -m app.cli bootstrap               # roles, permissions, proficiency levels, criteria, e-mail templates, seed admin
$env:DEMO_PASSWORD = "<demo password>"
python -m app.cli seed-demo --full        # optional demo organisation (see section 2 for variants)
```

### 3.5 Run the API and the worker

```powershell
uvicorn app.main:app --reload --port 8000   # docs at /api/docs only with $env:ENABLE_API_DOCS = "true"
python -m app.worker                        # second terminal: exam expiry/auto-submit, evaluation, schedules, e-mail
```

The worker is required for: auto-submission of abandoned exams, scheduled sessions, reminders and every e-mail.

### 3.6 Frontend

```powershell
cd frontend
npm ci                                     # or: npm install
npm run dev                                # http://localhost:5173, proxies /api to http://localhost:8000
```

To proxy to another API port: `$env:VITE_API_PROXY = "http://localhost:8001"; npm run dev` (`vite.config.ts`).

---

## 4. Tests and checks

### 4.1 Backend tests (pytest)

```powershell
cd backend                                 # venv active
pytest                                     # in-memory SQLite (tests/conftest.py)
pytest tests/test_exam_engine.py -q        # one file
$env:TEST_DATABASE_URL = "postgresql+psycopg://itap:<password>@localhost:5432/itap_test"; pytest   # against PostgreSQL
```

For the PostgreSQL run create the test database once:
`docker compose exec -T db createdb -U itap itap_test`.

Lint: `ruff check app tests`.

*Verified (3 Dec 2026, final merged code):* full suite on SQLite (`python -m pytest`, 24 test modules) — 293 passed,
0 failed, 1 skipped, exit 0 (earlier run of the same day: 291 passed, 10–13 minutes). The skip is `test_allocation_concurrency.py::test_parallel_threads_on_postgres`,
which needs PostgreSQL. On PostgreSQL 16 (scratch database `itap_pytest`) the files
`test_allocation_concurrency`, `test_allocation`, `test_reviewer_scope`, `test_auth_security`,
`test_proctoring_policy`, `test_lifecycle_publish` gave 42 passed, 0 skipped. `ruff check app tests`: all checks
passed. The final full run includes the device-enforcement tests in `test_proctoring_policy.py`. Details:
`docs/TEST_RESULTS.md`.

### 4.2 Frontend TypeScript check

```powershell
cd frontend
npm run typecheck                          # tsc -b --noEmit
```

*Verified:* passes with no errors (2026-12-03).

### 4.3 Frontend unit tests (Vitest)

```powershell
cd frontend
npm test                                   # = vitest run (all *.test.ts / *.test.tsx)
npx vitest run src/components/ui/pagination.test.tsx src/hooks/useListParams.test.tsx
npx vitest                                 # watch mode
```

* `vite.config.ts` sets `test.environment = "node"`. Component and hook tests opt into a DOM per file with the first
  line `// @vitest-environment jsdom`.
* Dev dependencies used by those tests: `@testing-library/react`, `@testing-library/dom`, `jsdom` (added
  2026-12-03).

*Verified (final run, 3 Dec 2026):* `npx vitest run` — Test Files 10 passed, Tests 79 passed; `npx tsc --noEmit -p .`
exit 0; `npx vite build` built in ~18 s. No ESLint is configured in the project; strict TypeScript is the lint gate.
The past-the-end defect (S-015) is fixed and the bar reads "Page N is past the end (T records)"; an old link past the
last page now moves to the last real page (D-021).

### 4.4 Production build

```powershell
cd frontend
npm run build                              # tsc -b && vite build  -> frontend/dist
npm run preview                            # serve the built files locally
```

Docker builds the same way (`frontend/Dockerfile`: `npm ci` then `npm run build`, served by nginx on port 8080):

```powershell
docker compose build                       # both images
docker compose build frontend              # one image
```

### 4.5 End-to-end tests

**API end-to-end (available):** `backend/scripts/acceptance_e2e.py` drives a running stack through the HTTP API
(creates its own department, people, skill, questions and assessments; prints PASS/FAIL per check):

```powershell
cd backend                                 # venv active
$env:ADMIN_PASSWORD = "<super admin password>"
python scripts/acceptance_e2e.py --api http://localhost:8000/api --db "postgresql+psycopg://itap:<password>@localhost:5432/itap" --admin-email admin@itap.local
```

The `--db` URL is used only to read invitation tokens from queued e-mail jobs, so the database must be reachable from
the host (see 3.1). Use `--worker-wait 30` on slow machines.

**Browser end-to-end (not set up):** `@playwright/test` is **not** in `frontend/package.json`, there is no Playwright
config or browser test in the repository, and no browsers are installed under `%LOCALAPPDATA%\ms-playwright`
(the folder exists but holds only `.links`). To add browser tests later:

```powershell
cd frontend
npm install --save-dev @playwright/test
npx playwright install chromium            # downloads a browser (~150 MB) — needs approval/network
npx playwright test
```

Until then, browser testing is manual: follow `docs/HUMAN_TESTING_GUIDE.md`.

---

## 5. Quick health checks

```powershell
Invoke-RestMethod http://localhost:8000/api/health       # {"status":"ok","server_time":...}
Invoke-RestMethod http://localhost:8000/api/time
docker compose ps
```

The worker's heartbeat is shown in the app under *Automation Center* (`/admin/automation`).
