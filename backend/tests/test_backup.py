"""SQLite backup/restore tests.

Covers requirement (c): the backup path produces a valid, openable SQLite
file — plus retention pruning, restore round-trip, and the HTTP endpoint.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import settings
from app.routers import system
from app.services import backup


def _make_db(path: Path, rows: list[str]) -> None:
    """Create a small SQLite DB with a `notes` table and the given rows."""
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")
        conn.executemany(
            "INSERT INTO notes (body) VALUES (?)", [(r,) for r in rows]
        )
        conn.commit()
    finally:
        conn.close()


def _point_settings_at(monkeypatch, db_path: Path, backup_dir: Path, retention: int = 7):
    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setattr(settings, "backup_dir", str(backup_dir))
    monkeypatch.setattr(settings, "backup_retention", retention)


def test_backup_produces_valid_openable_sqlite(tmp_path, monkeypatch):
    db_path = tmp_path / "live.db"
    backup_dir = tmp_path / "backups"
    _make_db(db_path, ["alpha", "beta"])
    _point_settings_at(monkeypatch, db_path, backup_dir)

    dest = backup.backup_database()

    assert dest.exists()
    assert dest.parent == backup_dir
    # The snapshot must be a valid SQLite file we can open and query.
    conn = sqlite3.connect(str(dest))
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        bodies = {r[0] for r in conn.execute("SELECT body FROM notes")}
    finally:
        conn.close()
    assert bodies == {"alpha", "beta"}


def test_retention_prunes_oldest(tmp_path, monkeypatch):
    db_path = tmp_path / "live.db"
    backup_dir = tmp_path / "backups"
    _make_db(db_path, ["x"])
    _point_settings_at(monkeypatch, db_path, backup_dir, retention=3)

    # More backups than the retention limit. _unique_backup_path disambiguates
    # same-second names, so all five are distinct files.
    for _ in range(5):
        backup.backup_database()

    remaining = backup.list_backups()
    assert len(remaining) == 3


def test_restore_round_trips(tmp_path, monkeypatch):
    db_path = tmp_path / "live.db"
    backup_dir = tmp_path / "backups"
    _make_db(db_path, ["original"])
    _point_settings_at(monkeypatch, db_path, backup_dir)

    snap = backup.backup_database()

    # Mutate the live DB after the snapshot.
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("INSERT INTO notes (body) VALUES ('added-later')")
        conn.commit()
    finally:
        conn.close()

    backup.restore_database(snap.name)

    conn = sqlite3.connect(str(db_path))
    try:
        bodies = {r[0] for r in conn.execute("SELECT body FROM notes")}
    finally:
        conn.close()
    assert bodies == {"original"}  # the post-snapshot row is gone after restore


def test_restore_rejects_path_traversal(tmp_path, monkeypatch):
    db_path = tmp_path / "live.db"
    backup_dir = tmp_path / "backups"
    _make_db(db_path, ["x"])
    _point_settings_at(monkeypatch, db_path, backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)

    # A traversal attempt collapses to a bare filename that doesn't exist.
    try:
        backup.restore_database("../../etc/passwd")
        assert False, "expected FileNotFoundError"
    except FileNotFoundError:
        pass


def test_backup_endpoints(tmp_path, monkeypatch):
    db_path = tmp_path / "live.db"
    backup_dir = tmp_path / "backups"
    _make_db(db_path, ["endpoint"])
    _point_settings_at(monkeypatch, db_path, backup_dir)

    app = FastAPI()
    app.include_router(system.router, prefix="/api")
    client = TestClient(app)

    resp = client.post("/api/system/backup")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    name = body["name"]

    # File is real and openable.
    snap = backup_dir / name
    assert snap.exists()
    conn = sqlite3.connect(str(snap))
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()

    listing = client.get("/api/system/backups")
    assert listing.status_code == 200
    names = {b["name"] for b in listing.json()["backups"]}
    assert name in names
