"""
Prowlarr aggregated-search client.

Prowlarr exposes /api/v1/search which fans the query out across every
indexer it manages and returns a flat JSON list. That's much cleaner
than the per-indexer Newznab path — one config (Prowlarr URL +
API key) replaces N configs.

This client returns NzbResult objects so callers don't need to know
whether the search came from Prowlarr or a direct Newznab indexer.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Iterable
import httpx

from app.services.indexers.newznab import NzbResult

logger = logging.getLogger(__name__)


# Prowlarr / Newznab category numbers
EBOOK_CATEGORIES = [7020, 7000]      # ebook + book parent
AUDIOBOOK_CATEGORIES = [3030, 3000]  # audiobook + audio parent


class ProwlarrClient:
    """Talks to Prowlarr's REST API. Single client per call site is fine —
    the underlying httpx client is closed in close()."""

    def __init__(self, base_url: str, api_key: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._client: httpx.AsyncClient | None = None

    def _get(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                follow_redirects=True,
                headers={
                    "X-Api-Key": self.api_key,
                    "User-Agent": "Pageturnarr/0.1",
                },
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def search(
        self,
        query: str,
        categories: Iterable[int],
        limit: int = 50,
        include_torrents: bool = False,
    ) -> list[NzbResult]:
        """Run an aggregated search across every indexer Prowlarr manages.

        Filters out results without a usable downloadUrl. When
        ``include_torrents`` is False (the default), torrent results
        are dropped — SABnzbd doesn't speak torrent.
        """
        client = self._get()
        # Prowlarr accepts the categories param multiple times; httpx
        # serializes a list under one key as repeated query params,
        # which is exactly what we want.
        params = {
            "query": query,
            "type": "search",
            "categories": list(categories),
            "limit": limit,
        }
        try:
            resp = await client.get(
                f"{self.base_url}/api/v1/search", params=params
            )
            resp.raise_for_status()
            raw = resp.json()
        except Exception as e:
            logger.warning(f"Prowlarr search failed for '{query}': {e}")
            return []

        results: list[NzbResult] = []
        for item in raw:
            protocol = (item.get("protocol") or "usenet").lower()
            if not include_torrents and protocol == "torrent":
                continue
            download_url = item.get("downloadUrl") or item.get("magnetUrl")
            if not download_url:
                continue
            # Seeders/leechers only exist for torrents. Drop dead torrents
            # (0 seeders won't complete) and keep the count for the scoring
            # tie-breaker (more seeders > fewer).
            seeders: int | None = None
            if protocol == "torrent":
                raw_seed = item.get("seeders")
                seeders = int(raw_seed) if raw_seed is not None else None
                if not seeders:  # None or 0 → dead torrent
                    continue
            pub_raw = item.get("publishDate")
            pub_date: datetime | None = None
            if pub_raw:
                try:
                    pub_date = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                except ValueError:
                    pub_date = None
            cats = item.get("categories") or []
            primary_cat = ""
            if cats:
                primary_cat = str(cats[0].get("id") or cats[0].get("name") or "")
            results.append(
                NzbResult(
                    title=item.get("title", ""),
                    guid=item.get("guid", ""),
                    link=download_url,
                    nzb_url=download_url,
                    size=int(item.get("size") or 0),
                    pub_date=pub_date,
                    indexer=item.get("indexer") or "Prowlarr",
                    category=primary_cat,
                    files=int(item.get("files") or 1),
                    grabs=int(item.get("grabs") or 0),
                    info_url=item.get("infoUrl", ""),
                    protocol=protocol,
                    seeders=seeders,
                )
            )
        return results


__all__ = ["ProwlarrClient", "EBOOK_CATEGORIES", "AUDIOBOOK_CATEGORIES"]
