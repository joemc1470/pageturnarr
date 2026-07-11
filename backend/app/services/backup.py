"""SQLite backup & restore — safe snapshots of the live database.

A running Pageturnarr holds the SQLite DB open, so a raw file copy (``cp``)
can capture a torn, half-written page mid-transaction. This module uses
SQLite's *online backup API* (``sqlite3.Connection.backup``) instead, which
produces a transactionally consistent copy even while the app is writing.

Backups land in ``settings.backup_dir`` as ``pageturnarr-<UTC timestamp>.db``.
After each new backup the directory is pruned to ``settings.backup_retention``
snapshots (oldest first). The timestamped names sort chronologically, so
retention is a simple sort-and-trim.

Restore uses the same online backup API in reverse — the backup file's pages
are copied *into* the live database connection, overwriting its contents in
place. That avoids swapping the file out from under open connections. A
restore still clobbers current data, so callers must treat it as
destructive; see :func:`restore_database`.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings

logger = logging.getLogger("pageturnarr.backup")

# Snapshot filenames: pageturnarr-YYYYMMDDTHHMMSSZ[-N].db
BACKUP_PREFIX = "pageturnarr-"
BACKUP_SUFFIX = ".db"
_TIMESTAMP_FMT = "%Y%m%dT%H%M%SZ"


def database_file_path() -> Path:
    """Filesystem path of the SQLite DB, derived from ``settings.database_url``.

    Raises ``ValueError`` for non-file databases (``:memory:``) or non-SQLite
    URLs — backup only makes sense for an on-disk SQLite file.
    """
    url = settings.database_url
    for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
        if url.startswith(prefix):
            raw = url[len(prefix):]
            break
    else:
        raise ValueError(f"backup only supports on-disk SQLite URLs, got: {url!r}")
    if not raw or raw == ":memory:" or raw.startswith(":memory:"):
        raise ValueError("cannot back up an in-memory database")
    return Path(raw)


def _backup_dir() -> Path:
    d = Path(settings.backup_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sqlite_online_copy(src: Path, dest: Path) -> None:
    """Copy ``src`` DB into ``dest`` file using SQLite's online backup API."""
    src_conn = sqlite3.connect(str(src))
    try:
        dest_conn = sqlite3.connect(str(dest))
        try:
            src_conn.backup(dest_conn)
        finally:
            dest_conn.close()
    finally:
        src_conn.close()


def _unique_backup_path(backup_dir: Path) -> Path:
    """A timestamped destination path, disambiguated if one already exists."""
    ts = datetime.now(timezone.utc).strftime(_TIMESTAMP_FMT)
    dest = backup_dir / f"{BACKUP_PREFIX}{ts}{BACKUP_SUFFIX}"
    counter = 1
    while dest.exists():
        dest = backup_dir / f"{BACKUP_PREFIX}{ts}-{counter}{BACKUP_SUFFIX}"
        counter += 1
    return dest


def backup_database(
    *,
    db_path: Path | None = None,
    backup_dir: Path | None = None,
    retention: int | None = None,
) -> Path:
    """Snapshot the live SQLite DB and prune old backups. Returns the new file."""
    src = db_path or database_file_path()
    if not src.exists():
        raise FileNotFoundError(f"database file not found: {src}")

    bdir = Path(backup_dir) if backup_dir is not None else _backup_dir()
    bdir.mkdir(parents=True, exist_ok=True)
    dest = _unique_backup_path(bdir)

    _sqlite_online_copy(src, dest)
    logger.info("backup: wrote %s (%d bytes)", dest.name, dest.stat().st_size)

    keep = settings.backup_retention if retention is None else retention
    prune_backups(bdir, keep)
    return dest


def prune_backups(backup_dir: Path, keep: int) -> list[Path]:
    """Delete all but the newest ``keep`` backups. Returns the removed paths."""
    if keep < 0:
        keep = 0
    backups = _list_backup_files(backup_dir)  # newest first
    stale = backups[keep:]
    for path in stale:
        try:
            path.unlink()
            logger.info("backup: pruned %s", path.name)
        except FileNotFoundError:
            pass
    return stale


def _list_backup_files(backup_dir: Path) -> list[Path]:
    """Backup files in the dir, newest first (filenames sort chronologically)."""
    if not backup_dir.is_dir():
        return []
    files = [
        p
        for p in backup_dir.iterdir()
        if p.is_file()
        and p.name.startswith(BACKUP_PREFIX)
        and p.name.endswith(BACKUP_SUFFIX)
    ]
    return sorted(files, key=lambda p: p.name, reverse=True)


def list_backups(backup_dir: Path | None = None) -> list[dict]:
    """Return backup metadata (name, size, mtime), newest first."""
    bdir = Path(backup_dir) if backup_dir is not None else Path(settings.backup_dir)
    out: list[dict] = []
    for p in _list_backup_files(bdir):
        st = p.stat()
        out.append(
            {
                "name": p.name,
                "size_bytes": st.st_size,
                "created_at": datetime.fromtimestamp(
                    st.st_mtime, tz=timezone.utc
                ).isoformat(),
            }
        )
    return out


def restore_database(
    backup_name: str,
    *,
    db_path: Path | None = None,
    backup_dir: Path | None = None,
) -> Path:
    """Restore the live DB from a named backup. DESTRUCTIVE — clobbers data.

    ``backup_name`` is a bare filename inside the backup directory; any path
    component is stripped to prevent traversal. The backup's pages are copied
    into the live DB via the online backup API. In a running appliance you
    should take a fresh backup first and restart the app afterward so no
    process is left holding a stale schema view.
    """
    bdir = Path(backup_dir) if backup_dir is not None else Path(settings.backup_dir)
    safe_name = Path(backup_name).name  # strip any directory components
    src = bdir / safe_name
    if not src.is_file():
        raise FileNotFoundError(f"backup not found: {safe_name}")

    dest = db_path or database_file_path()
    _sqlite_online_copy(src, dest)
    logger.info("restore: restored %s into %s", safe_name, dest)
    return dest
