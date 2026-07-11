"""Alembic migration adoption + equivalence tests.

These guard the three properties that make migrations safe to ship onto a
live, create_all-built production database:

  (a) An empty DB brought to head via Alembic has the SAME schema (tables,
      columns, indexes) that ``Base.metadata.create_all`` produces. If these
      ever diverge, a fresh Alembic install and a legacy install would run
      different schemas — the classic silent drift bug.
  (b) A create_all-built DB with no ``alembic_version`` table adopts cleanly
      via the runtime policy (stamp baseline → upgrade) without error.
  (c) A genuinely fresh DB is built to head and lands on the baseline
      revision.
"""
from __future__ import annotations

import pytest

from pathlib import Path

from alembic import command
from sqlalchemy import create_engine, inspect

from app.config import settings
from app.database import Base
import app.models  # noqa: F401  (register all ORM models on Base.metadata)
from app.services import migrations


def _sync_url(path: Path) -> str:
    return f"sqlite:///{path}"


def _schema_snapshot(engine) -> dict:
    """{table: {"columns": set, "indexes": set}} — the alembic_version
    bookkeeping table is excluded so create_all and Alembic are comparable."""
    insp = inspect(engine)
    snapshot: dict = {}
    for table in insp.get_table_names():
        if table == "alembic_version":
            continue
        columns = {c["name"] for c in insp.get_columns(table)}
        indexes = {ix["name"] for ix in insp.get_indexes(table)}
        snapshot[table] = {"columns": columns, "indexes": indexes}
    return snapshot


def test_upgrade_head_matches_create_all(tmp_path):
    """(a) alembic upgrade head ≡ create_all, compared via the inspector."""
    # DB 1 — built by create_all (the legacy source of truth).
    create_all_path = tmp_path / "create_all.db"
    ca_engine = create_engine(_sync_url(create_all_path))
    Base.metadata.create_all(ca_engine)
    expected = _schema_snapshot(ca_engine)
    ca_engine.dispose()

    # DB 2 — built by running the migration chain to head.
    alembic_path = tmp_path / "alembic.db"
    cfg = migrations.make_alembic_config(_sync_url(alembic_path))
    command.upgrade(cfg, "head")
    al_engine = create_engine(_sync_url(alembic_path))
    actual = _schema_snapshot(al_engine)
    al_engine.dispose()

    assert set(actual) == set(expected), (
        f"table set differs: only in alembic={set(actual) - set(expected)}, "
        f"only in create_all={set(expected) - set(actual)}"
    )
    for table in expected:
        assert actual[table]["columns"] == expected[table]["columns"], (
            f"column mismatch on {table}: "
            f"alembic-only={actual[table]['columns'] - expected[table]['columns']}, "
            f"create_all-only={expected[table]['columns'] - actual[table]['columns']}"
        )
        assert actual[table]["indexes"] == expected[table]["indexes"], (
            f"index mismatch on {table}: "
            f"alembic-only={actual[table]['indexes'] - expected[table]['indexes']}, "
            f"create_all-only={expected[table]['indexes'] - actual[table]['indexes']}"
        )


def test_create_all_db_adopts_via_stamp_and_upgrade(tmp_path, monkeypatch):
    """(b) An existing create_all DB (no alembic_version) adopts cleanly."""
    db_path = tmp_path / "legacy.db"
    # Simulate the live production DB: schema built by create_all, unstamped.
    legacy_engine = create_engine(_sync_url(db_path))
    Base.metadata.create_all(legacy_engine)
    assert "alembic_version" not in inspect(legacy_engine).get_table_names()
    legacy_engine.dispose()

    # Point the runtime at this DB and run the startup policy.
    monkeypatch.setattr(
        settings, "database_url", f"sqlite+aiosqlite:///{db_path}"
    )
    migrations.run_migrations()  # must not raise

    # It should now be stamped at the baseline (head) and carry the version row.
    check_engine = create_engine(_sync_url(db_path))
    tables = inspect(check_engine).get_table_names()
    check_engine.dispose()
    assert "alembic_version" in tables
    # Adoption stamps baseline then upgrades to head — assert it reached the
    # chain head (survives new migrations being added past baseline).
    assert migrations.current_revision(_sync_url(db_path)) == migrations.head_revision()


def test_fresh_db_builds_to_head(tmp_path, monkeypatch):
    """(c) A brand-new DB is built to head and lands on the baseline."""
    db_path = tmp_path / "fresh.db"
    monkeypatch.setattr(
        settings, "database_url", f"sqlite+aiosqlite:///{db_path}"
    )
    migrations.run_migrations()

    engine = create_engine(_sync_url(db_path))
    tables = set(inspect(engine).get_table_names())
    engine.dispose()
    assert "books" in tables and "authors" in tables and "alembic_version" in tables
    assert migrations.current_revision(_sync_url(db_path)) == migrations.head_revision()


def test_mismatched_unversioned_db_is_not_stamped(tmp_path, monkeypatch, caplog):
    """A stray table set that does NOT match baseline must not be stamped."""
    db_path = tmp_path / "foreign.db"
    engine = create_engine(_sync_url(db_path))
    with engine.begin() as conn:
        from sqlalchemy import text

        conn.execute(text("CREATE TABLE something_else (id INTEGER PRIMARY KEY)"))
    engine.dispose()

    monkeypatch.setattr(
        settings, "database_url", f"sqlite+aiosqlite:///{db_path}"
    )
    # Refusing to stamp is not enough — a mismatched schema must FAIL
    # startup so the operator reconciles intentionally (release review #9).
    with pytest.raises(RuntimeError, match="does not match the Alembic baseline"):
        migrations.run_migrations()

    assert migrations.current_revision(_sync_url(db_path)) is None
