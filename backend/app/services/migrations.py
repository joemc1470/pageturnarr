"""Runtime Alembic driver — the startup migration policy.

Pageturnarr ships as a Docker appliance whose SQLite DB is bind-mounted and
long-lived. Historically the schema was built by ``Base.metadata.create_all``
plus a hand-rolled "ensure columns" step (see ``app.database``). This module
replaces that with Alembic while letting *existing* un-versioned databases
adopt migrations without a manual dump/restore.

Startup policy (``run_migrations``):

* **Fresh DB** (no user tables) → ``upgrade head`` builds the whole schema
  from the migration chain.
* **Already versioned** (``alembic_version`` present) → ``upgrade head``
  applies any pending migrations. No-op when already current.
* **Existing, un-versioned DB** whose live schema matches baseline 0001 →
  ``stamp 0001`` then ``upgrade head``. This is the create_all → Alembic
  adoption path for the live production instance.
* **Existing, un-versioned DB that does NOT match baseline** → refuse to
  auto-migrate and log loudly. We will not guess at a stamp point and risk
  corrupting real user data; an operator must reconcile it manually.

Everything here is synchronous (Alembic is sync). Callers on the async app
path use :func:`run_migrations_async`, which offloads to a thread.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import NullPool

from app.config import settings
from app.database import Base

logger = logging.getLogger("pageturnarr.migrations")

# backend/app/services/migrations.py → parents[2] == backend/
_BACKEND_DIR = Path(__file__).resolve().parents[2]
ALEMBIC_INI = _BACKEND_DIR / "alembic.ini"
ALEMBIC_DIR = _BACKEND_DIR / "alembic"

# The first revision in the chain — the create_all-equivalent baseline.
BASELINE_REVISION = "0001"


def head_revision() -> str:
    """The latest revision in the migration chain (its head).

    A fresh/adopted DB brought to head lands here — which is the baseline
    only while the chain has a single revision. Callers that assert "the
    DB reached head" should compare against this, not BASELINE_REVISION,
    so the assertion survives new migrations being added.
    """
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(make_alembic_config()).get_current_head()


def sync_database_url() -> str:
    """Derive the sync migration URL from the async app URL.

    ``sqlite+aiosqlite:///./pageturnarr.db`` → ``sqlite:///./pageturnarr.db``.
    Single source of truth: we never duplicate the DB path in config.
    """
    return settings.database_url.replace("+aiosqlite", "")


def make_alembic_config(url: str | None = None) -> Config:
    """Build an Alembic ``Config`` pointed at this backend's migrations."""
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    cfg.set_main_option("sqlalchemy.url", url or sync_database_url())
    return cfg


def _schema_matches_baseline(engine) -> bool:
    """True when every ORM-mapped table/column already exists in the DB.

    Used to decide whether an un-versioned DB is safe to stamp at baseline.
    We check that each table the models declare is present and carries at
    least the columns the models expect (a superset in the DB — e.g. an
    extra legacy column — is tolerated; a *missing* table or column is not).
    Type affinity is intentionally not compared: SQLite's loose typing plus
    Alembic's rendering make exact type equality unreliable, and presence is
    the property that actually matters for a safe stamp.
    """
    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())
    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            logger.warning("migrations: baseline mismatch — missing table %r", table.name)
            return False
        live_cols = {c["name"] for c in insp.get_columns(table.name)}
        expected_cols = {c.name for c in table.columns}
        missing = expected_cols - live_cols
        if missing:
            logger.warning(
                "migrations: baseline mismatch — table %r missing columns %s",
                table.name,
                sorted(missing),
            )
            return False
    return True


def run_migrations() -> None:
    """Bring the configured database to head per the startup policy above."""
    url = sync_database_url()
    cfg = make_alembic_config(url)
    engine = create_engine(url, poolclass=NullPool)
    try:
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        has_version = "alembic_version" in tables
        user_tables = tables - {"alembic_version"}

        if has_version:
            logger.info("migrations: versioned DB detected — upgrading to head")
            command.upgrade(cfg, "head")
            return

        if not user_tables:
            logger.info("migrations: fresh database — building schema to head")
            command.upgrade(cfg, "head")
            return

        # Un-versioned DB with real tables: the create_all → Alembic adoption.
        if _schema_matches_baseline(engine):
            logger.info(
                "migrations: existing un-versioned DB matches baseline — "
                "stamping %s then upgrading to head",
                BASELINE_REVISION,
            )
            command.stamp(cfg, BASELINE_REVISION)
            command.upgrade(cfg, "head")
        else:
            logger.error(
                "migrations: existing database does not match baseline schema "
                "and has no alembic_version table. Refusing to auto-migrate to "
                "avoid data loss. Back up the DB and run `alembic stamp` / "
                "`alembic upgrade` manually. Set PAGETURNARR_AUTO_MIGRATE=0 to "
                "skip auto-migration on startup."
            )
            raise RuntimeError(
                "database schema does not match the Alembic baseline — "
                "refusing to start against an unknown schema (see log above)"
            )
    finally:
        engine.dispose()


async def run_migrations_async() -> None:
    """Async wrapper — run the sync migration policy off the event loop."""
    await asyncio.to_thread(run_migrations)


def current_revision(url: str | None = None) -> str | None:
    """Return the DB's current Alembic revision, or None if un-versioned."""
    from alembic.runtime.migration import MigrationContext

    engine = create_engine(url or sync_database_url(), poolclass=NullPool)
    try:
        with engine.connect() as conn:
            return MigrationContext.configure(conn).get_current_revision()
    finally:
        engine.dispose()
