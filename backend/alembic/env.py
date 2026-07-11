"""Alembic migration environment for Pageturnarr.

Pageturnarr's app engine is async (sqlite+aiosqlite). Alembic runs against
a plain sync engine — the conventional pattern — so here we derive the
sync URL from the same app setting the app uses, stripping the async
driver. There is no second source of truth for the DB location.

`render_as_batch=True` is essential: SQLite cannot ALTER most columns in
place, so Alembic emits batch operations (create new table → copy → swap)
for any column change. Every future migration gets SQLite-safe ALTERs for
free.
"""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# Importing the models registers every table on Base.metadata, which is
# what autogenerate diffs against.
from app.config import settings
from app.database import Base
import app.models  # noqa: F401  (side-effect: registers all ORM models)

config = context.config

if config.config_file_name is not None:
    # disable_existing_loggers=False: this env runs inside the live app on
    # startup (via app.services.migrations), and the default True would tear
    # down the app's already-configured loggers.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _sync_url() -> str:
    """Return the sync SQLite URL for migrations.

    Prefer an explicit sqlalchemy.url set by the caller (the runtime
    helper sets it via Config.set_main_option); otherwise derive it from
    the app setting by dropping the async "+aiosqlite" driver.
    """
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        return configured
    return settings.database_url.replace("+aiosqlite", "")


def run_migrations_offline() -> None:
    """Emit SQL to stdout without a live DB connection (`--sql` mode)."""
    context.configure(
        url=_sync_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against a live sync SQLite connection."""
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _sync_url()
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
