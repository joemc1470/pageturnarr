# Database Migrations & Backup

Pageturnarr uses **Alembic** to own its SQLite schema, and a small backup
module built on SQLite's online-backup API. This document is the operator
reference for both.

## TL;DR

- Schema changes are applied automatically on startup. You normally do
  nothing.
- Existing installs (created before Alembic) adopt migrations cleanly on
  first boot — no dump/restore required.
- Take a backup before any upgrade: `POST /api/system/backup`.

---

## Migrations

### How it works

The app engine is async (`sqlite+aiosqlite`). Alembic runs against a plain
sync engine — the conventional pattern — using the **same** database
location as the app: the sync URL is derived from `settings.database_url` by
dropping the `+aiosqlite` driver. There is no second copy of the DB path.

All migrations render with `render_as_batch=True`. SQLite cannot `ALTER`
most columns in place, so Alembic emits the safe "create new table → copy →
swap" batch form for every column change. Future migrations get SQLite-safe
ALTERs for free.

### Startup policy

On boot, when `PAGETURNARR_AUTO_MIGRATE` is on (the default), the app applies
this policy (`app/services/migrations.py`):

| DB state | Action |
|---|---|
| Fresh (no user tables) | `upgrade head` — build the whole schema |
| Already versioned (`alembic_version` present) | `upgrade head` — apply anything pending |
| Existing, **un-versioned**, schema matches baseline `0001` | `stamp 0001` then `upgrade head` |
| Existing, **un-versioned**, schema does **not** match baseline | Refuse; log an error and leave the DB untouched |

The third row is the important one: a production database originally built by
the old `create_all` path has exactly the baseline `0001` schema, so it is
stamped at baseline and then carried forward — no manual intervention.

The last row is a safety valve. If the schema doesn't match baseline, the app
will **not** guess a stamp point and risk corrupting data. Reconcile it
manually (see below), or set `PAGETURNARR_AUTO_MIGRATE=0` to suppress the
startup check while you investigate.

### Settings

| Env var | Default | Meaning |
|---|---|---|
| `PAGETURNARR_AUTO_MIGRATE` | `1` | Run the startup migration policy. Set `0` to manage migrations yourself. |

With auto-migrate off, the app falls back to the legacy `create_all` +
additive-column backfill so a manually managed deploy still boots.

### Manual / CI usage

Run from the `backend/` directory (so `app` is importable):

```bash
# Where are we?
alembic current

# Apply everything
alembic upgrade head

# Adopt an existing pre-Alembic DB by hand (equivalent to the auto path)
alembic stamp 0001
alembic upgrade head

# Preview SQL without touching the DB
alembic upgrade head --sql
```

The DB location comes from `DATABASE_URL` (or `.env`) exactly like the app.

### Adding a migration

1. Change the SQLAlchemy models.
2. From `backend/`: `alembic revision --autogenerate -m "describe change"`.
3. Review the generated script — autogenerate is a starting point, not
   gospel. Confirm it uses batch operations for column changes (the env is
   already configured for this).
4. Commit the migration alongside the model change.

---

## Backup

### What it does

`app/services/backup.py` snapshots the live SQLite database using SQLite's
**online backup API** (`sqlite3.Connection.backup`), which produces a
transactionally consistent copy even while the app is writing. This is
deliberately **not** a raw file copy (`cp`), which can capture a torn page
mid-transaction.

Backups are written to `settings.backup_dir` as
`pageturnarr-<UTC-timestamp>.db`. After each new backup the directory is
pruned to `settings.backup_retention` snapshots (oldest first).

### Settings

| Env var | Default | Meaning |
|---|---|---|
| `PAGETURNARR_BACKUP_DIR` | `./backups` | Directory backups are written to. |
| `PAGETURNARR_BACKUP_RETENTION` | `7` | Number of snapshots to keep. |

In Docker, bind-mount `PAGETURNARR_BACKUP_DIR` to a host path so snapshots
survive container recreation.

### Endpoints

| Method & path | Purpose |
|---|---|
| `POST /api/system/backup` | Take a snapshot now, then prune to retention. Returns the filename and size. |
| `GET /api/system/backups` | List existing snapshots (newest first) with size and timestamp. |
| `POST /api/system/restore` | Restore from a named snapshot. **Destructive.** Body: `{"name": "pageturnarr-....db"}` |

### Restore procedure

Restore copies a snapshot's pages **into** the live database (again via the
online backup API), overwriting current contents in place. It clobbers
whatever is there now, so:

1. `POST /api/system/backup` — take a fresh snapshot first, in case you're
   restoring the wrong file.
2. `POST /api/system/restore` with `{"name": "<from GET /backups>"}`.
3. **Restart the app** so no worker keeps a stale schema/connection view.

The `name` is treated as a bare filename inside the backup directory; any
path components are stripped, so `../` traversal is not possible.

Prefer a stopped-app restore when you can: stop the container, replace the
DB file with the snapshot, start it again. The endpoint exists for the live
case where that isn't convenient.
