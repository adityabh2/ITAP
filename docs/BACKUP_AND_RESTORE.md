# TALVO — Backup and Restore

This is the operator procedure for the Docker Compose stack (`docker-compose.yml`). It extends the short section in
`backend/README.md` ("Database backup and restore"). All commands are PowerShell and are run from the project root
(the folder that contains `docker-compose.yml`).

## 1. What must be backed up

| Item | Where it lives | Why it matters |
|---|---|---|
| PostgreSQL database | Docker volume `<project>_pgdata` (service `db`) | All application data: people, skills, questions and answer keys, assessments, attempts, results, reviews, audit log, e-mail queue |
| Evidence / file volume | Docker volume `<project>_evidence`, mounted at `/data/evidence` in `backend` and `worker` | Proctoring snapshots and recordings (`snapshots/`, `recordings/`) **and uploaded learning-module materials** (`learning/`). Every file is Fernet-encrypted with `ENCRYPTION_KEY` |
| `ENCRYPTION_KEY` | `.env` | Decrypts every evidence/material file and the stored SMTP password (`email_provider_settings.password_encrypted`) |
| `SECRET_KEY` | `.env` | Signs sign-in tokens. **If `ENCRYPTION_KEY` is empty, the encryption key is derived from `SECRET_KEY`** (`backend/app/core/crypto.py`), so then `SECRET_KEY` is also the encryption key |
| Rest of `.env` | `.env` | Database credentials, ports, SMTP seed, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` |

`<project>` is the Compose project name — by default the folder name in lower case (`itap`). Confirm the real
names with:

```powershell
docker volume ls --filter name=pgdata
docker volume ls --filter name=evidence
```

The examples below use `itap_pgdata` / `itap_evidence` and the default database user/name `itap`.
If you changed `POSTGRES_USER` / `POSTGRES_DB` in `.env`, substitute them.

## 2. The ENCRYPTION_KEY rule (read this first)

* **Back up `ENCRYPTION_KEY` together with every database and evidence backup**, and store it separately from the
  backup files themselves (a password manager or secrets vault). A database or evidence backup without the key that
  was in use when it was taken cannot be decrypted: proctoring evidence, learning materials and the SMTP password are
  lost.
* **Never rotate (change) `ENCRYPTION_KEY` on a running installation** unless every encrypted value is re-encrypted
  with the new key first (all files under `/data/evidence` and `email_provider_settings.password_encrypted`). Use the
  built-in command `python -m app.cli rotate-encryption-key` with `OLD_ENCRYPTION_KEY` (the current key, or `derived`)
  and `NEW_ENCRYPTION_KEY` set: it is a dry run unless `--apply` is given and is all-or-nothing (see
  `docs/RUNNING_AND_TESTING.md` § 1). Plan a maintenance window, stop the API and worker, take a backup, run it against
  a restored copy first, then set `ENCRYPTION_KEY` to the new key and restart; keep the old key until the re-encrypted
  data has been verified. (The command is covered by an automated test; it has not been exercised on real
  production-size data.)
* New installations must set an explicit `ENCRYPTION_KEY` (Docker Compose refuses to start without it). Only older
  installations may still run on the legacy key derived from `SECRET_KEY`; for them the same rules apply to
  `SECRET_KEY` (it is the encryption key), `/api/system/attention` shows a warning, and switching from "derived" to
  "explicit" is a key rotation with the command above.
* Rotating `SECRET_KEY` alone (with an explicit `ENCRYPTION_KEY`) is safe: it only signs every user out.

## 3. Back up

Create the target folder once:

```powershell
New-Item -ItemType Directory -Force .\backups | Out-Null
$stamp = Get-Date -Format yyyyMMdd-HHmm
```

### 3.1 Database (custom-format dump)

```powershell
docker compose exec -T db pg_dump -U itap -d itap -Fc -f /tmp/itap.dump
docker compose cp db:/tmp/itap.dump ".\backups\itap-$stamp.dump"
docker compose exec -T db rm /tmp/itap.dump
```

The dump is written inside the container and copied out, because redirecting binary output (`>`) in Windows
PowerShell 5.1 corrupts it. Do **not** use `docker compose exec db pg_dump ... > file.dump` in PowerShell 5.1.

The dump is consistent even while the application is running (pg_dump uses a single snapshot).

### 3.2 Evidence and learning-material volume

```powershell
docker run --rm -v itap_evidence:/data:ro -v "${PWD}\backups:/backup" alpine tar czf "/backup/evidence-$stamp.tgz" -C /data .
```

Take this right after the database dump so database rows and files match. Files created between the two steps
are simply not in the archive; rows that point to a missing file show "no image stored" / fail to download.

### 3.3 Keys

Copy `ENCRYPTION_KEY` and `SECRET_KEY` (and the rest of `.env`) to your secrets store the first time, and again
whenever they change. Do not put `.env` in the same unencrypted folder or archive as the backups.

### 3.4 Check the backup

```powershell
Get-ChildItem .\backups | Sort-Object LastWriteTime -Descending | Select-Object -First 4 Name, Length, LastWriteTime
# List the contents of the dump (needs the db container; the file is copied in temporarily):
docker compose cp ".\backups\itap-$stamp.dump" db:/tmp/check.dump
docker compose exec -T db pg_restore -l /tmp/check.dump | Select-Object -First 20
docker compose exec -T db rm /tmp/check.dump
# List the evidence archive:
docker run --rm -v "${PWD}\backups:/backup" alpine tar tzf "/backup/evidence-$stamp.tgz" | Select-Object -First 20
```

A non-empty table of contents (`pg_restore -l`) and an archive listing that shows `./snapshots/`, `./recordings/`
and/or `./learning/` folders (when such files exist) mean the files are readable. It does not prove the restore works
— see section 5.

## 4. Restore

Restoring **replaces** the current data. Stop the services that write to the database and the evidence volume first.

### 4.1 Database

```powershell
$dump = ".\backups\itap-20261202-0300.dump"      # the file to restore
docker compose stop backend worker frontend
docker compose cp $dump db:/tmp/restore.dump
docker compose exec -T db pg_restore -U itap -d itap --clean --if-exists --no-owner /tmp/restore.dump
docker compose exec -T db rm /tmp/restore.dump
docker compose run --rm migrate          # alembic upgrade head + reference data (bootstrap); safe to repeat
```

Notes:
* `--clean --if-exists` drops and recreates the objects in the dump. The audit table is append-only on PostgreSQL
  (trigger from migration 0002); `pg_restore --clean` drops and recreates it with its trigger, which is expected.
* To restore into a scratch database instead (recommended for testing a backup):

  ```powershell
  docker compose exec -T db createdb -U itap itap_restore
  docker compose cp $dump db:/tmp/restore.dump
  docker compose exec -T db pg_restore -U itap -d itap_restore --no-owner /tmp/restore.dump
  docker compose exec -T db rm /tmp/restore.dump
  ```

* A dump taken on an older release restores fine; the `migrate` step then upgrades the schema. Restoring a dump from
  a *newer* release into older code is not supported.

### 4.2 Evidence and learning-material volume

```powershell
$archive = "evidence-20261202-0300.tgz"
docker run --rm -v itap_evidence:/data -v "${PWD}\backups:/backup" alpine sh -c "rm -rf /data/* && tar xzf /backup/$archive -C /data"
```

The backend image runs as the non-root system user `app`. If downloads later fail with "permission denied" in the
backend log, fix the owner to the `app` user's ids:

```powershell
docker compose run --rm --entrypoint id backend          # prints uid/gid of the app user, e.g. uid=999(app) gid=999(app)
docker run --rm -v itap_evidence:/data alpine chown -R 999:999 /data   # use the ids printed above
```

### 4.3 Keys and start-up

1. Make sure `.env` contains the **same `ENCRYPTION_KEY` and `SECRET_KEY`** that were in use when the backup was
   taken (or the key used for the evidence, if `ENCRYPTION_KEY` was empty: `SECRET_KEY`).
2. Start everything: `docker compose up -d`
3. `docker compose ps` — `backend`, `worker` and `frontend` should report `healthy`; `migrate` should have exited 0.

### 4.4 Restoring onto a new machine

1. Copy the project (without `.env` from the old machine's archive — see "Delivery" below), create `.env` from
   `.env.example`, and paste the **original** `POSTGRES_*`, `SECRET_KEY` and `ENCRYPTION_KEY` values.
2. `docker compose up -d db` and wait until `docker compose ps` shows `db` healthy.
3. Restore the database (4.1, from `docker compose cp` on) and the evidence volume (4.2). The volume is created on
   first use; if `docker volume ls` does not show it yet, run `docker compose create backend` first.
4. `docker compose up -d --build`.

## 5. Verify a restore

Do this after every restore, and regularly (at least monthly) against a scratch database — a backup that has never
been restored is not a backup.

```powershell
# Row counts of the main tables
docker compose exec -T db psql -U itap -d itap -c "select (select count(*) from users) users, (select count(*) from questions) questions, (select count(*) from assessments) assessments, (select count(*) from attempts) attempts, (select count(*) from audit_logs) audit_rows, (select max(at) from audit_logs) last_audit;"
# Schema is at the newest migration
docker compose run --rm migrate
docker compose exec -T db psql -U itap -d itap -c "select version_num from alembic_version;"
# API health
Invoke-RestMethod http://localhost:8000/api/health
```

(`Invoke-RestMethod` — PowerShell; or open `http://localhost:8000/api/health` in a browser. Use your `API_PORT`.)

If a table name differs in your version, list them with
`docker compose exec -T db psql -U itap -d itap -c "\dt"`.

Then, in the browser (`http://localhost:8080`):

1. Sign in as an administrator — proves users and password hashes came back.
2. **Reports → Audit logs**: the newest entries are from just before the backup time.
3. **Assessments → Examination monitoring**: open a proctored attempt and view a snapshot — proves the evidence volume
   and `ENCRYPTION_KEY` match. An error such as "No image is stored" for every snapshot, or a 500 with an
   `InvalidToken` error in `docker compose logs backend`, means the key is wrong.
4. **Skills & learning → Learning modules**: download an uploaded material — same check for learning files.
5. **Settings → E-mail & notifications**: send a test e-mail — proves the SMTP password decrypts.

## 6. Schedule

* Database dump: at least daily; keep 7 daily, 4 weekly and 12 monthly copies.
* Evidence archive: daily (it can be large; consider a weekly full plus daily incremental with your backup tool).
  Evidence past the retention period is deleted by the worker, so old archives may contain files the live system
  no longer has — that is expected.
* Store copies off the machine, encrypted at rest. The dump contains personal data, answer keys and password hashes.

## 7. Delivery and the local `.env`

* The project folder on the developer machine contains a real `.env`. **Never include `.env` in a zip, e-mail, shared
  drive or repository.** When packaging the project for delivery, exclude it explicitly, e.g.:

  ```powershell
  $src = Get-ChildItem -Force . | Where-Object { $_.Name -notin @('.env', 'backups', 'node_modules') }
  Compress-Archive -Path $src.FullName -DestinationPath ..\TALVO-delivery.zip
  ```

  and also leave out `frontend\node_modules`, `frontend\dist`, `backend\.venv`, `backend\.pytest_cache`,
  `backend\.ruff_cache` and any `backups` folder. Ship `.env.example` instead.
* `.dockerignore` files already keep `.env` out of the Docker build contexts (`backend/.dockerignore`,
  `frontend/.dockerignore`, root `.dockerignore`), so images do not contain it.
* **If `.env` was ever shared** (zipped, attached, pasted, committed): treat every value as compromised and rotate:
  `POSTGRES_PASSWORD` (change it in PostgreSQL with `ALTER USER` *and* in `.env`), `SECRET_KEY` (signs everyone out),
  `SEED_ADMIN_PASSWORD` (change the admin's password in the app — the variable is only used at first start),
  `SMTP_PASSWORD` (at the mail provider, then in *Settings → E-mail*), `ANTHROPIC_API_KEY` (revoke in the Anthropic
  console and issue a new one). For `ENCRYPTION_KEY` follow section 2: a leaked key only matters to someone who also
  has the database/evidence files; rotating it requires re-encrypting all evidence and the SMTP password.
