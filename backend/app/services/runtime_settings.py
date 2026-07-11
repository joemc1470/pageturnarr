"""DB-backed runtime overrides for a small set of UI-editable config keys.

The torrent client block (qBittorrent/Deluge credentials, category, protocol
preference) is editable from the Settings UI, which persists through the
generic ``/settings`` key-value store. Env vars (``app.config.settings``)
remain the fallback so env-only deployments keep working unchanged.

Reads must stay synchronous (scoring and search call them from sync
helpers), so values are served from a module cache that is loaded at app
startup and refreshed by the settings router whenever an overridable key
is written. A missing/empty DB row always falls through to the env value.
"""
from __future__ import annotations

from sqlalchemy import select

from app.config import settings as _env

# Keys the Settings UI may override at runtime. Everything else is env-only.
OVERRIDABLE_KEYS = frozenset(
    {
        "qbittorrent_url",
        "qbittorrent_username",
        "qbittorrent_password",
        "qbittorrent_category",
        "deluge_url",
        "deluge_password",
        "protocol_preference",
    }
)

_cache: dict[str, str] = {}


def rt(key: str) -> str:
    """Effective value for an overridable key: DB override, else env."""
    if key in _cache:
        return _cache[key]
    return getattr(_env, key)


def override_active(key: str) -> bool:
    return key in _cache


async def load_runtime_settings(session) -> None:
    """(Re)load all overridable keys from the settings table.

    Empty-string rows are treated as "no override" so clearing a field in
    the UI falls back to the env value instead of blanking it.
    """
    from app.models.setting import Setting

    result = await session.execute(
        select(Setting).where(Setting.key.in_(OVERRIDABLE_KEYS))
    )
    rows = result.scalars().all()
    _cache.clear()
    _cache.update({r.key: r.value for r in rows if (r.value or "") != ""})


def clear_runtime_settings() -> None:
    """Test hook: drop all overrides."""
    _cache.clear()
