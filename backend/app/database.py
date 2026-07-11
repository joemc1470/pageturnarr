import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.config import settings

logger = logging.getLogger("pageturnarr.database")


engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    connect_args={"check_same_thread": False},
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


# Additive columns we ensure exist on startup. `Base.metadata.create_all`
# only ever CREATEs missing *tables* — it never ALTERs an existing one. So
# when we add a column to a model that maps to a table already present in a
# bind-mounted production DB, every insert/select against that column raises
# `sqlite3.OperationalError: no such column`. This list is the lightweight,
# idempotent migration that backfills such columns. Append a
# `(table, column, ddl)` tuple here whenever a new additive column ships.
#
# `ddl` is the column definition appended to `ALTER TABLE <table> ADD COLUMN`.
# SQLite ADD COLUMN only allows additive, NULL-able (or constant-default)
# columns — which is exactly the safe subset we want to auto-apply.
_ENSURED_COLUMNS: list[tuple[str, str, str]] = [
    # nzb_url: persisted so retry_failed_downloads() can re-send the real
    # NZB URL after SAB recovers. Added after the `downloads` table shipped.
    ("downloads", "nzb_url", "nzb_url VARCHAR(2000)"),
    # Quality-profile engine. These columns ship onto the pre-existing
    # books/audiobooks/authors tables, so the bind-mounted prod DB needs
    # them backfilled here (create_all won't ALTER an existing table).
    #   * quality            — current on-disk format (set at import)
    #   * quality_profile_id — per-item profile override (NULL => default)
    ("books", "quality", "quality VARCHAR(50)"),
    ("books", "quality_profile_id", "quality_profile_id INTEGER"),
    ("audiobooks", "quality", "quality VARCHAR(50)"),
    ("audiobooks", "quality_profile_id", "quality_profile_id INTEGER"),
    ("authors", "quality_profile_id", "quality_profile_id INTEGER"),
]


def _ensure_columns_sync(conn) -> None:
    """Backfill any missing additive columns (see `_ENSURED_COLUMNS`).

    Runs inside a sync-bound connection (via `run_sync`). For each
    (table, column, ddl) we read `PRAGMA table_info(<table>)` and, if the
    column is absent, issue `ALTER TABLE ... ADD COLUMN`. Idempotent: a
    column that already exists is skipped, so this is safe to run on every
    startup. Tables that don't exist yet are skipped (create_all will have
    made them with the column already present from the model).
    """
    for table, column, ddl in _ENSURED_COLUMNS:
        rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
        if not rows:
            # Table doesn't exist — create_all already built it fresh with
            # every current column, so there's nothing to backfill.
            continue
        existing = {r[1] for r in rows}  # PRAGMA col 1 == name
        if column in existing:
            continue
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))
        logger.info("init_db: added missing column %s.%s", table, column)


async def init_db() -> None:
    """Bring the schema up to date on startup, then seed defaults.

    With ``settings.auto_migrate`` on (the default) the schema is owned by
    Alembic: fresh DBs are built to head, and a pre-Alembic production DB
    whose schema matches baseline 0001 is auto-stamped and upgraded (see
    ``app.services.migrations``). With auto-migrate off we fall back to the
    legacy ``create_all`` + additive-column backfill so a manually managed
    deploy still boots with a usable schema.
    """
    # Import all models to register them with Base
    from app.models import (  # noqa: F401
        author, book, audiobook, edition, indexer, download, setting,
        blocklist, quality_profile, import_list, notification,
    )

    if settings.auto_migrate:
        from app.services.migrations import run_migrations_async
        await run_migrations_async()
    else:
        logger.info("init_db: PAGETURNARR_AUTO_MIGRATE off — using create_all")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # create_all won't ALTER a table that already exists in a mounted
            # DB, so ensure additive columns are present afterward.
            await conn.run_sync(_ensure_columns_sync)

    # Seed default quality profiles + indexer rows from env (idempotent).
    # Done in a fresh session so the schema above is fully committed first.
    async with AsyncSessionLocal() as session:
        try:
            from app.services.quality import seed_default_profiles
            from app.services.indexer_config import seed_indexers_from_env

            await seed_default_profiles(session)
            await seed_indexers_from_env(session)
            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("init_db: seeding default profiles/indexers failed")
