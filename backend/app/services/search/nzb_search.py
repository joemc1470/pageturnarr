"""
NZB search service.

Source of truth is the DB `Indexer` table. When a session is passed,
`search_indexers` loads ENABLED rows and fans the query out across them
(routing each row to Prowlarr's aggregated /api/v1/search or per-indexer
Newznab based on the row's type). When no session is available (legacy
callers / unit tests), it falls back to the env keys: Prowlarr if
configured, else direct Newznab against NZBgeek + NZBPlanet.
"""
import hashlib
import logging
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services.indexers.newznab import NewznabClient
from app.services.indexers.prowlarr import ProwlarrClient, EBOOK_CATEGORIES
from app.services.indexer_config import IndexerConfig, load_enabled_indexers
from app.services.protocol import torrents_included, protocol_allowed

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    """Result from NZB search combining multiple indexers."""
    title: str
    guid: str
    link: str
    nzb_url: str
    size: int
    indexer: str
    pub_date: str | None
    files: int
    grabs: int
    # Acquisition protocol + torrent health, carried through from the
    # indexer result so scoring can weight by protocol and dispatch can
    # route the grab. Default usenet keeps legacy/newznab results correct.
    protocol: str = "usenet"
    seeders: int | None = None


def _to_search_result(r, indexer_name: str | None = None) -> SearchResult:
    pub = r.pub_date.isoformat() if r.pub_date else None
    return SearchResult(
        title=r.title,
        guid=r.guid,
        link=r.link,
        nzb_url=r.nzb_url or r.link,
        size=r.size,
        indexer=indexer_name or r.indexer or "?",
        pub_date=pub,
        files=r.files,
        grabs=r.grabs,
        protocol=getattr(r, "protocol", "usenet"),
        seeders=getattr(r, "seeders", None),
    )


async def _search_via_prowlarr(query: str, limit: int) -> list[SearchResult]:
    client = ProwlarrClient(
        base_url=settings.prowlarr_url,
        api_key=settings.prowlarr_api_key,
    )
    try:
        raw = await client.search(
            query,
            categories=EBOOK_CATEGORIES,
            limit=limit,
            include_torrents=torrents_included(),
        )
        logger.info(f"Prowlarr: {len(raw)} ebook results for '{query}'")
        return [_to_search_result(r) for r in raw]
    finally:
        await client.close()


async def _search_via_direct_newznab(query: str, limit: int) -> list[SearchResult]:
    """Fallback: hit NZBgeek + NZBPlanet directly."""
    out: dict[str, SearchResult] = {}
    clients: list[tuple[str, NewznabClient]] = []
    if settings.nzbgeek_api_key:
        clients.append(("NZBgeek", NewznabClient(
            base_url=settings.nzbgeek_url, api_key=settings.nzbgeek_api_key,
        )))
    if settings.nzbplanet_api_key:
        clients.append(("NZBPlanet", NewznabClient(
            base_url=settings.nzbplanet_url, api_key=settings.nzbplanet_api_key,
        )))

    for name, client in clients:
        try:
            logger.info(f"Searching {name} for: {query}")
            raw = await client.search_books(query, limit=limit)
            for r in raw:
                title_hash = hashlib.md5(r.title.lower().encode()).hexdigest()
                if title_hash not in out:
                    out[title_hash] = _to_search_result(r, indexer_name=name)
        except Exception as e:
            logger.error(f"Error searching {name}: {e}")
        finally:
            try:
                await client.close()
            except Exception:
                pass
    return list(out.values())


async def _search_one_db_indexer(
    cfg: IndexerConfig, query: str, limit: int
) -> list[SearchResult]:
    """Search a single DB-configured indexer row (Prowlarr or Newznab)."""
    if cfg.is_prowlarr:
        client = ProwlarrClient(base_url=cfg.url, api_key=cfg.api_key)
        try:
            raw = await client.search(
                query,
                categories=EBOOK_CATEGORIES,
                limit=limit,
                include_torrents=torrents_included(),
            )
            logger.info(f"{cfg.name} (prowlarr): {len(raw)} results for '{query}'")
            return [_to_search_result(r, indexer_name=cfg.name) for r in raw]
        finally:
            await client.close()

    client = NewznabClient(
        base_url=cfg.url, api_key=cfg.api_key, api_path=cfg.api_path
    )
    try:
        # Honor per-row category overrides; default to the ebook category.
        cats = cfg.categories or None
        if cats:
            raw = await client.search(query, categories=cats, limit=limit)
        else:
            raw = await client.search_books(query, limit=limit)
        logger.info(f"{cfg.name} (newznab): {len(raw)} results for '{query}'")
        return [_to_search_result(r, indexer_name=cfg.name) for r in raw]
    except Exception as e:
        logger.error(f"Error searching {cfg.name}: {e}")
        return []
    finally:
        try:
            await client.close()
        except Exception:
            pass


async def _search_via_db_indexers(
    indexers: list[IndexerConfig], query: str, limit: int
) -> list[SearchResult]:
    """Fan out across enabled DB indexer rows, dedupe by lowercased title."""
    out: dict[str, SearchResult] = {}
    for cfg in indexers:
        try:
            results = await _search_one_db_indexer(cfg, query, limit)
        except Exception as e:
            logger.error(f"DB indexer {cfg.name} search failed: {e}")
            continue
        for r in results:
            key = hashlib.md5(r.title.lower().encode()).hexdigest()
            if key not in out or r.grabs > out[key].grabs:
                out[key] = r
    return list(out.values())


async def search_indexers(
    book_title: str,
    author: str = "",
    limit: int = 10,
    session: AsyncSession | None = None,
) -> list[SearchResult]:
    """Search the configured indexers for a book NZB.

    Source of truth: the DB `Indexer` table. When `session` is provided we
    load ENABLED rows and fan out across them (Prowlarr rows go through the
    aggregated search; Newznab rows hit per-indexer). When no session is
    available (legacy callers / unit tests) — or when the table yields no
    usable enabled rows — we fall back to the env path: Prowlarr if
    configured, else direct Newznab against NZBgeek/NZBPlanet.

    Results are deduped by lowercased title and sorted by grabs desc.
    """
    query = f"{book_title} {author}".strip() if author else book_title

    results: list[SearchResult] = []
    used_db = False
    if session is not None:
        try:
            indexers = await load_enabled_indexers(session, for_audiobooks=False)
        except Exception as e:
            logger.warning(f"load_enabled_indexers failed, falling back to env: {e}")
            indexers = []
        if indexers:
            used_db = True
            results = await _search_via_db_indexers(indexers, query, limit=limit * 3)

    if not used_db:
        # Env fallback (no session, or no enabled DB rows configured yet).
        if settings.prowlarr_url and settings.prowlarr_api_key:
            results = await _search_via_prowlarr(query, limit=limit * 3)
        else:
            results = await _search_via_direct_newznab(query, limit=limit * 3)

    # Protocol policy filter. torrents_included() already kept torrents out
    # of the Prowlarr payload when no torrent client is configured; this
    # additionally enforces the "-only" hard filters (e.g. drop usenet
    # results under torrent-only) uniformly across every search path.
    results = [r for r in results if protocol_allowed(r.protocol)]

    # Dedupe by lowercased title — keep highest-grab copy on collision.
    by_title: dict[str, SearchResult] = {}
    for r in results:
        key = hashlib.md5(r.title.lower().encode()).hexdigest()
        if key not in by_title or r.grabs > by_title[key].grabs:
            by_title[key] = r

    sorted_results = sorted(
        by_title.values(),
        key=lambda x: (-x.grabs, -x.size),
    )
    return sorted_results[:limit]


__all__ = ["search_indexers", "SearchResult"]
