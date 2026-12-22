# TALVO backend — operations notes

FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL. The project-level `README.md` covers running the stack; this file
covers environment variables, backup and restore, the role and permission model, and the rules behind monthly
performance, development plans, department analytics and reports.

## Environment variables

Set these in the repository-root `.env` (read by `docker-compose.yml`) or in `backend/.env` when running without Docker.

| Variable | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | yes (set by compose) | `postgresql+psycopg://user:password@host:5432/db` |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | yes (compose) | Database container credentials |
| `SECRET_KEY` | yes | Signs access tokens. Long random value; changing it signs everyone out |
| `ENCRYPTION_KEY` | recommended | Fernet key encrypting the stored SMTP password and proctoring evidence. Generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Keep it with your backups: encrypted evidence cannot be read without it |
| `SEED_ADMIN_EMAIL`, `SEED_ADMIN_PASSWORD` | first start | Creates the first Super Administrator if it does not exist |
| `FRONTEND_URL`, `CORS_ORIGINS` | yes | Links in e-mails and allowed browser origins |
| `DEFAULT_TIMEZONE` | no | Organization timezone for scheduling (default `Asia/Kolkata`) |
| `EVIDENCE_DIR` | no | Where encrypted proctoring evidence is stored (`/data/evidence` in Docker) |
| `WORKER_INTERVAL_SECONDS` | no | Background worker tick (default 5) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_SENDER_EMAIL`, `SMTP_SENDER_NAME`, `SMTP_ENCRYPTION` | no | Seeds the e-mail configuration on first start (`SMTP_ENCRYPTION` = `starttls`, `ssl` or `none`). Afterwards SMTP is managed under *Email & Notifications*; the password is stored encrypted and never returned by the API |
| `ANTHROPIC_API_KEY` | no | Enables Claude for question generation and for drafting monthly performance summaries. Empty = built-in template generator / deterministic summary template; nothing else changes |
| `GEMINI_API_KEY` | no | Enables Gemini (Google AI Studio key) for the same AI features, called over the Interactions REST API. |
| `GEMINI_MODEL` | no | Gemini model id. Default `gemini-3.8-flash`. |
| `AI_PROVIDER` | no | `anthropic` or `gemini`. Only matters when both keys are set; empty = Claude first. |
| `QUESTION_GEN_MODEL`, `QUESTION_GEN_TIMEOUT_SECONDS` | no | Claude model and timeout (defaults `claude-sonnet-5-5`, 90 s; summaries use a 30 s timeout) |

When running with Docker, make sure `ANTHROPIC_API_KEY` is also passed through to the `backend` and `worker` services
in `docker-compose.yml` (`ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:-}` in the shared `x-backend-env` block).

## Database backup and restore

All application data lives in PostgreSQL; proctoring evidence files live in the `evidence` volume and are
encrypted with `ENCRYPTION_KEY`. Back up all three (database, evidence volume, `.env` with its keys).

Back up (custom-format dump, compressed, restorable table by table):

```powershell
docker compose exec -T db pg_dump -U itap -d itap -Fc -f /tmp/itap.dump
docker compose cp db:/tmp/itap.dump .\backups\itap-$(Get-Date -Format yyyyMMdd-HHmm).dump
docker compose exec -T db rm /tmp/itap.dump
```

On Linux/macOS the same in one step: `docker compose exec -T db pg_dump -U itap -d itap -Fc > backups/itap-$(date +%Y%m%d-%H%M).dump`.

Evidence volume:

```powershell
docker run --rm -v itap_evidence:/data -v ${PWD}\backups:/backup alpine tar czf /backup/evidence.tgz -C /data .
```

(`docker volume ls` shows the exact volume name; it is prefixed with the compose project name.)

Restore into a running stack (replaces the current data — stop the app services first so nothing writes during the restore):

```powershell
docker compose stop backend worker
docker compose cp .\backups\itap-20261202-0300.dump db:/tmp/restore.dump
docker compose exec -T db pg_restore -U itap -d itap --clean --if-exists --no-owner /tmp/restore.dump
docker compose exec -T db rm /tmp/restore.dump
docker compose run --rm migrate          # applies any newer migrations (alembic upgrade head) and reference data
docker compose start backend worker
```

Notes:
- `--clean --if-exists` drops and recreates the objects in the dump. To restore into an empty database instead,
  create it first (`docker compose exec db createdb -U itap itap_restore`) and pass `-d itap_restore`.
- The audit table is append-only on PostgreSQL (trigger from migration 0002). `pg_restore --clean` drops and
  recreates it together with its trigger, which is expected; ordinary UPDATE/DELETE stay blocked.
- Restore the same `ENCRYPTION_KEY` and `SECRET_KEY` that were in use when the backup was taken.
- Test a restore regularly against a scratch database; a backup that has never been restored is not a backup.

## Roles and permissions

Every request is authorised on the backend. A role is a named set of permissions; a user can hold several roles.
Role **codes** are stable identifiers used in code and data; the **display names** follow the product spec and
can be read from `GET /api/roles`.

| Code | Display name | Scope | Typical permissions |
|---|---|---|---|
| `super_admin` | Super Administrator | Organization | Every permission, always (cannot be reduced) |
| `org_admin` | Administrator | Organization | Organization, settings, departments, designations, employees, roles, skills framework, e-mail, audit, review cycles and weights, reports |
| `department_head` | Department Head | Own departments and reporting lines | Skills rating, work and goals, assessment results, monthly review + approval, development plans, reports, registrations, modules |
| `team_lead` | Manager | Own reporting lines | Work and goals, assessment results, skills rating, development plans, modules |
| `exam_reviewer` | Assessment Reviewer | Organization (for the permissions it grants) | Assessment results, examination review, proctoring evidence |
| `employee` | Employee | Self only | Self-service: own work, goals, assessments, reviews, development |
| `assessment_manager` | Assessment Manager (additional) | Organization | Question bank, modules, assessments, results, reports |
| `performance_reviewer` | Performance Reviewer (additional) | Organization | Monthly manager reviews, skills rating, development plans |

Rules:
- Org-wide scope applies only to permissions granted *by* an org-wide role (`super_admin`, `org_admin`,
  `assessment_manager`, `exam_reviewer`, `performance_reviewer`). A Manager who is also an Assessment Reviewer sees
  every exam result but can still only assign work to their own team.
- Department-scoped people see the members of departments they head/manage plus their direct and indirect reports
  (five levels). Nobody reviews or approves their own records.
- Permissions per role are editable under *Organization → Roles*; you can only grant permissions you hold.
- Migration `0006c` renames the built-in roles to the display names above only where the old built-in name is
  still in place, so a name an administrator customised is kept.

## Monthly performance

- Components: assessments, skills, verified work, goals, learning. **Recommended default weights: assessments 35,
  skills 25, work 25, goals 15, learning 0.** Learning stays a full component: give it a weight to include it.
- New installations get these defaults from bootstrap. **Existing installations keep their stored default** — it is
  never changed silently. *Organization → Settings → Weights* shows the recommendation and offers
  *Reset to recommended* (`POST /api/performance/weights/reset-defaults`, audited). Department/designation
  overrides are untouched by the reset.
- A component without evidence is N/A and excluded; the remaining weights are re-normalised.
- Each review shows the comparison with the employee's most recent earlier review (per component and overall:
  change and improvement % = change ÷ previous score; N/A where either side has no evidence), and the
  *areas requiring development*: required skills below their level, and weighted components scoring below the
  organization's "Meets Expectations" threshold (rating thresholds, default 55).
- Monthly summary: a reviewer drafts it (`POST /performance/reviews/{id}/summary/draft`) — written by Claude when
  `ANTHROPIC_API_KEY` is set, otherwise by a deterministic template from the same evidence — then edits and approves
  it (`PUT /performance/reviews/{id}/summary`, approval needs `performance.approve`). The employee sees only the
  approved text, after publication. The summary never changes the rating; ratings still need manager approval.

## Development plans

When a monthly review is approved, a **recommended** plan is drafted for its development areas (idempotent per
review): per skill gap, target = required level, suggested completion 30 days per level of gap (max 90), the best
mapped learning module (module `skill_id`, plus any skill-mapping table the learning-modules feature provides),
reassessment at the next scheduled assessment, and milestones; components below target get one focused activity.
The plan is hidden from the employee until a manager approves it (`POST /development/plans/{id}/approve`).

## Department intelligence

`GET /api/dashboard/departments/comparison` compares departments over a period. Assessment scores are normalised
for difficulty mix: with the organization's success ratio per difficulty `r_d`, a department's expected ratio is
`Σ r_d × marks_d / Σ marks`, and its adjusted score is `actual ÷ expected × organization ratio × 100` — the score
it would have on the organization's overall mix. Difficulty is taken from the attempt-time question snapshot.

## Reports

`GET /api/reports` lists every report with the filters it honours; `GET /api/reports/{kind}?format=json|csv|xlsx|pdf`
runs one. Filters: `start`, `end`, `department_id`, `designation_id`, `user_id`, `skill_id`, `module_id`,
`assessment_id`, `month`. All reports are limited to the caller's scope (the automation report is org-wide only).

Large exports: rows are computed in one read-only pass in the request. Above 5,000 rows CSV is streamed in chunks
and Excel is written in openpyxl's constant-memory mode; PDF is capped at 5,000 rows with a note. Background export
jobs were deliberately not added — there is no export-file storage or expiry yet, and streaming keeps memory bounded.
