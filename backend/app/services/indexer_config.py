"""Indexer unification: the DB `Indexer` table is the source of truth.

Historically two configs didn't talk:
  * the DB `Indexer` table (CRUD'd by the Settings UI), and
  * the env keys (NZBGEEK_*, NZBPLANET_*, PROWLARR_*) the search
    pipeline actually read.

This module makes the DB rows authoritative. On startup
`seed_indexers_from_env` populates the table from the env keys IF the
table is empty, so an existing env-only deployment carries its config
over transparently. Thereafter, `load_enabled_indexers` reads ENABLED
rows and the search pipeline fans out across them.

Both newznab and prowlarr are supported via the row's `type`/`url`/
`api_key`/`categories`. A Prowlarr row is modeled as a single
`newznab`-type row with a sentinel marker in `api_path` so the search
layer routes it through ProwlarrClient instead of NewznabClient. (We
avoid adding a new enum value to keep the additive-migration story
table-only.)
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.indexer import Indexer, IndexerType, IndexerProtocol

logger = logging.getLogger("pageturnarr.indexer_config")

# Sentinel stored in Indexer.api_path to flag a row whose URL should be
# queried via Prowlarr's aggregated /api/v1/search rather than per-indexer
# Newznab. Keeps Prowlarr a first-class DB row without a new enum value.
PROWLARR_MARKER = "__prowlarr__"


@dataclass
class IndexerConfig:
    """A normalized, search-ready view of an enabled Indexer row."""
    id: int
    name: str
    url: str
    api_key: str
    api_path: str
    is_prowlarr: bool
    supports_books: bool
    supports_audiobooks: bool
    categories: list[str]
    priority: int


def _parse_categories(raw: str | None) -> list[str]:
    """Parse the JSON-array categories column into a list of strings."""
    if not raw:
        return []
    try:
        val = json.loads(raw)
        if isinstance(val, list):
            return [str(v) for v in val]
    except (ValueError, TypeError):
        pass
    return []


async def seed_indexers_from_env(session: AsyncSession) -> int:
    """Populate the Indexer table from env keys IF it's currently empty.

    Returns the number of rows created. Safe to call on every startup:
    once any indexer row exists (seeded or user-created) this is a no-op,
    so we never clobber user edits or re-add a deleted indexer.
    """
    count = (
        await session.execute(select(func.count()).select_from(Indexer))
    ).scalar_one()
    if count:
        return 0

    created = 0

    # Prowlarr first — when present it's the preferred aggregator.
    if settings.prowlarr_url and settings.prowlarr_api_key:
        session.add(
            Indexer(
                name="Prowlarr",
                url=settings.prowlarr_url,
                api_key=settings.prowlarr_api_key,
                api_path=PROWLARR_MARKER,
                type=IndexerType.newznab,
                protocol=IndexerProtocol.usenet,
                supports_books=True,
                supports_audiobooks=True,
                enabled=True,
                priority=1,
            )
        )
        created += 1

    if settings.nzbgeek_api_key:
        session.add(
            Indexer(
                name="NZBgeek",
                url=settings.nzbgeek_url,
                api_key=settings.nzbgeek_api_key,
                api_path="/api",
                type=IndexerType.newznab,
                protocol=IndexerProtocol.usenet,
                supports_books=True,
                supports_audiobooks=True,
                enabled=True,
                priority=25,
            )
        )
        created += 1

    if settings.nzbplanet_api_key:
        session.add(
            Indexer(
                name="NZBPlanet",
                url=settings.nzbplanet_url,
                api_key=settings.nzbplanet_api_key,
                api_path="/api",
                type=IndexerType.newznab,
                protocol=IndexerProtocol.usenet,
                supports_books=True,
                supports_audiobooks=True,
                enabled=True,
                priority=25,
            )
        )
        created += 1

    if created:
        await session.flush()
        logger.info("seed_indexers_from_env: seeded %d indexer row(s)", created)
    return created


async def load_enabled_indexers(
    session: AsyncSession,
    *,
    for_audiobooks: bool = False,
) -> list[IndexerConfig]:
    """Return enabled indexer rows as search-ready configs, by priority.

    `for_audiobooks` filters to rows with supports_audiobooks; otherwise
    rows with supports_books. Rows missing an api_key are dropped (an
    unauthenticated newznab call is useless).
    """
    rows = (
        await session.execute(
            select(Indexer)
            .where(Indexer.enabled == True)  # noqa: E712
            .order_by(Indexer.priority)
        )
    ).scalars().all()

    out: list[IndexerConfig] = []
    for r in rows:
        if for_audiobooks and not r.supports_audiobooks:
            continue
        if not for_audiobooks and not r.supports_books:
            continue
        is_prowlarr = (r.api_path or "") == PROWLARR_MARKER
        if not r.api_key:
            # Prowlarr and Newznab both require a key.
            continue
        out.append(
            IndexerConfig(
                id=r.id,
                name=r.name,
                url=r.url,
                api_key=r.api_key,
                api_path=r.api_path or "/api",
                is_prowlarr=is_prowlarr,
                supports_books=r.supports_books,
                supports_audiobooks=r.supports_audiobooks,
                categories=_parse_categories(r.categories),
                priority=r.priority,
            )
        )
    return out


__all__ = [
    "IndexerConfig",
    "PROWLARR_MARKER",
    "seed_indexers_from_env",
    "load_enabled_indexers",
]
