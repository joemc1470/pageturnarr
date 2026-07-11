"""
Audiobook NZB search service.
Searches configured Newznab indexers using audiobook-specific categories (3000 series).
Scores results by title match, narrator match, and grab count.

Prefers Prowlarr's aggregated search if configured; falls back to direct
Newznab calls otherwise.
"""
import asyncio
import logging
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services.indexers.newznab import NewznabClient, NzbResult
from app.services.indexers.prowlarr import (
    ProwlarrClient,
    AUDIOBOOK_CATEGORIES as PROWLARR_AUDIOBOOK_CATEGORIES,
)
from app.services.indexer_config import IndexerConfig, load_enabled_indexers
from app.services.protocol import torrents_included, protocol_allowed

logger = logging.getLogger(__name__)

# Newznab audiobook category IDs
AUDIOBOOK_CATEGORIES = ["3030", "3000"]  # 3030=audiobooks, 3000=audio (broad)


def _configured_indexers() -> list[dict]:
    """Return the list of indexers with populated API keys.

    Reads from settings (env) so there's one source of truth
    shared with the books search path. Empty keys are skipped —
    that way a deployment with only NZBgeek configured will still
    work.
    """
    out: list[dict] = []
    if settings.nzbgeek_api_key:
        out.append(
            {
                "name": "NZBgeek",
                "url": settings.nzbgeek_url,
                "api_key": settings.nzbgeek_api_key,
            }
        )
    if settings.nzbplanet_api_key:
        out.append(
            {
                "name": "NZBPlanet",
                "url": settings.nzbplanet_url,
                "api_key": settings.nzbplanet_api_key,
            }
        )
    return out


@dataclass
class AudiobookNzbResult:
    title: str
    guid: str
    link: str
    size: int
    indexer: str
    grabs: int
    nzb_url: str
    category: str
    score: float = 0.0
    # Carried through so scoring can weight by protocol and dispatch can
    # route the grab. Default usenet keeps direct-newznab results correct.
    protocol: str = "usenet"
    seeders: int | None = None


def _score_result(result: NzbResult, query: str, narrator: str | None = None) -> float:
    """Score a result by relevance to the query and optional narrator."""
    score = 0.0
    title_lower = result.title.lower()
    query_lower = query.lower()

    # Title match
    if query_lower in title_lower:
        score += 10.0
    else:
        # Partial word matching
        words = query_lower.split()
        matches = sum(1 for w in words if w in title_lower)
        score += (matches / max(len(words), 1)) * 8.0

    # Narrator match bonus
    if narrator and narrator.lower() in title_lower:
        score += 5.0

    # Audiobook category bonus
    if result.category in AUDIOBOOK_CATEGORIES:
        score += 3.0

    # Popularity signal
    score += min(result.grabs / 10.0, 5.0)

    # Size sanity (audiobooks are usually > 50MB, < 10GB)
    size_mb = result.size / (1024 * 1024)
    if 50 <= size_mb <= 10_000:
        score += 2.0

    # Protocol preference nudge (mirrors the ebook scorer). "prefer-*" only
    # reorders — the "-only" modes are hard-filtered at the search layer.
    proto = (getattr(result, "protocol", "usenet") or "usenet").lower()
    from app.services.runtime_settings import rt

    pref = rt("protocol_preference")
    if (pref == "prefer-usenet" and proto == "usenet") or (
        pref == "prefer-torrent" and proto == "torrent"
    ):
        score += settings.protocol_score_bonus

    return score


async def _search_indexer(
    name: str, url: str, api_key: str, query: str, limit: int
) -> list[NzbResult]:
    """Search a single indexer, return results or empty list on failure."""
    client = NewznabClient(base_url=url, api_key=api_key)
    try:
        results = await client.search_audiobooks(query, limit=limit)
        logger.info(f"{name}: {len(results)} audiobook results for '{query}'")
        return results
    except Exception as e:
        logger.warning(f"{name} audiobook search failed: {e}")
        return []
    finally:
        await client.close()


async def _search_via_prowlarr(query: str, limit: int) -> list[NzbResult]:
    client = ProwlarrClient(
        base_url=settings.prowlarr_url,
        api_key=settings.prowlarr_api_key,
    )
    try:
        results = await client.search(
            query,
            categories=PROWLARR_AUDIOBOOK_CATEGORIES,
            limit=limit,
            include_torrents=torrents_included(),
        )
        logger.info(f"Prowlarr: {len(results)} audiobook results for '{query}'")
        return results
    finally:
        await client.close()


async def _search_one_db_indexer_audio(
    cfg: IndexerConfig, query: str, limit: int
) -> list[NzbResult]:
    """Search a single DB-configured indexer row for audiobooks."""
    if cfg.is_prowlarr:
        client = ProwlarrClient(base_url=cfg.url, api_key=cfg.api_key)
        try:
            return await client.search(
                query,
                categories=PROWLARR_AUDIOBOOK_CATEGORIES,
                limit=limit,
                include_torrents=torrents_included(),
            )
        finally:
            await client.close()

    client = NewznabClient(
        base_url=cfg.url, api_key=cfg.api_key, api_path=cfg.api_path
    )
    try:
        return await client.search_audiobooks(query, limit=limit)
    except Exception as e:
        logger.warning(f"{cfg.name} audiobook search failed: {e}")
        return []
    finally:
        await client.close()


async def search_audiobook_nzbs(
    query: str,
    narrator: str | None = None,
    limit: int = 50,
    session: AsyncSession | None = None,
) -> list[AudiobookNzbResult]:
    """
    Search the configured indexers for an audiobook NZB.

    Source of truth: the DB `Indexer` table (when `session` is provided and
    has enabled rows). Falls back to the env path otherwise — Prowlarr if
    configured, else direct Newznab against the env-keyed indexers.
    Deduplicates by GUID, scores by title/narrator match + popularity.
    Returns top results sorted by score descending.
    """
    deduped: list[NzbResult] = []

    db_indexers: list[IndexerConfig] = []
    if session is not None:
        try:
            db_indexers = await load_enabled_indexers(session, for_audiobooks=True)
        except Exception as e:
            logger.warning(
                f"load_enabled_indexers (audio) failed, falling back to env: {e}"
            )
            db_indexers = []

    if db_indexers:
        tasks = [
            _search_one_db_indexer_audio(cfg, query, limit) for cfg in db_indexers
        ]
        all_results_nested = await asyncio.gather(*tasks)
        seen_guids: set[str] = set()
        for results in all_results_nested:
            for r in results:
                if r.guid and r.guid not in seen_guids:
                    seen_guids.add(r.guid)
                    deduped.append(r)
                elif not r.guid:
                    deduped.append(r)
    elif settings.prowlarr_url and settings.prowlarr_api_key:
        deduped = await _search_via_prowlarr(query, limit=limit * 2)
    else:
        indexers = _configured_indexers()
        if not indexers:
            logger.warning("search_audiobook_nzbs: no indexers configured")
            return []
        tasks = [
            _search_indexer(idx["name"], idx["url"], idx["api_key"], query, limit)
            for idx in indexers
        ]
        all_results_nested = await asyncio.gather(*tasks)
        seen_guids: set[str] = set()
        for results in all_results_nested:
            for r in results:
                if r.guid and r.guid not in seen_guids:
                    seen_guids.add(r.guid)
                    deduped.append(r)
                elif not r.guid:
                    deduped.append(r)

    # Protocol policy filter — enforce the "-only" hard filters uniformly
    # (torrents already excluded upstream when no torrent client is set).
    deduped = [r for r in deduped if protocol_allowed(getattr(r, "protocol", "usenet"))]

    # Score and sort
    scored: list[AudiobookNzbResult] = []
    for r in deduped:
        score = _score_result(r, query, narrator)
        scored.append(AudiobookNzbResult(
            title=r.title,
            guid=r.guid,
            link=r.link,
            size=r.size,
            indexer=r.indexer,
            grabs=r.grabs,
            nzb_url=r.link,
            category=r.category,
            score=score,
            protocol=getattr(r, "protocol", "usenet"),
            seeders=getattr(r, "seeders", None),
        ))

    # Sort by score; break ties toward healthier torrents (more seeders).
    scored.sort(key=lambda x: (x.score, x.seeders or 0), reverse=True)
    return scored[:limit]
