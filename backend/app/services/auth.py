"""Sonarr/Radarr-style API key: generated on first run, persisted in the
`settings` table, cached in memory so the auth middleware never hits the
DB per-request."""

import logging
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.setting import Setting

logger = logging.getLogger("pageturnarr.auth")

API_KEY_SETTING_KEY = "auth_api_key"

_cached_api_key: str | None = None


def get_cached_api_key() -> str | None:
    return _cached_api_key


def _set_cached_api_key(value: str | None) -> None:
    global _cached_api_key
    _cached_api_key = value


async def ensure_api_key(db: AsyncSession) -> str:
    """Return the persisted API key, generating + persisting one on first run.

    Caller is responsible for committing the session afterward.
    """
    result = await db.execute(select(Setting).where(Setting.key == API_KEY_SETTING_KEY))
    setting = result.scalar_one_or_none()
    if setting and setting.value:
        _set_cached_api_key(setting.value)
        return setting.value

    api_key = secrets.token_hex(16)
    if setting:
        setting.value = api_key
    else:
        db.add(
            Setting(
                key=API_KEY_SETTING_KEY,
                value=api_key,
                section="auth",
                description="API key required for /api/* requests (X-Api-Key header or ?apikey= query param).",
            )
        )
    await db.flush()
    _set_cached_api_key(api_key)
    logger.warning(
        "Generated new Pageturnarr API key (first run): %s\n"
        "Set the X-Api-Key header or ?apikey= query param on API requests. "
        "You can view or regenerate this later in Settings.",
        api_key,
    )
    return api_key


async def regenerate_api_key(db: AsyncSession) -> str:
    """Issue a new API key, replacing the old one. Caller commits."""
    api_key = secrets.token_hex(16)
    result = await db.execute(select(Setting).where(Setting.key == API_KEY_SETTING_KEY))
    setting = result.scalar_one_or_none()
    if setting:
        setting.value = api_key
    else:
        db.add(Setting(key=API_KEY_SETTING_KEY, value=api_key, section="auth"))
    await db.flush()
    _set_cached_api_key(api_key)
    logger.warning("Pageturnarr API key regenerated via Settings.")
    return api_key
