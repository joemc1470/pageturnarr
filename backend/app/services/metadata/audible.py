"""
Audible metadata client.
Uses the Audnexus community API (api.audnex.us) for ASIN lookups.
For search, uses Amazon's public search endpoint with careful parsing.
"""
import logging
import httpx
from app.schemas.responses import SearchResult

logger = logging.getLogger(__name__)

AUDNEXUS_BASE = "https://api.audnex.us"
AMAZON_SEARCH_URL = "https://www.audible.com/search"


class AudibleClient:
    """Audible metadata via Audnexus (community API) + Amazon search."""

    def __init__(self):
        self._client = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                headers={
                    "User-Agent": "Pageturnarr/0.1 (book automation tool)",
                    "Accept": "application/json",
                },
                follow_redirects=True,
            )
        return self._client

    async def search_audiobooks(self, query: str, limit: int = 20) -> list[SearchResult]:
        """
        Title/keyword search for audiobooks.

        Audnexus is ASIN-keyed ONLY — it has no free-text search
        endpoint. The old ``GET /books?q=...`` call here always 404'd
        (that route doesn't exist), so it produced nothing but log
        noise. We removed it: title search now returns an empty list
        and the search router falls back to OpenLibrary + Google Books,
        which is what actually returns bibliographic results. Audnexus
        is still used for ASIN lookups via ``get_audiobook_by_asin``.

        Returns:
            Empty list. Kept as an awaitable, typed method so callers
            (and the router fallback chain) are unchanged.
        """
        logger.debug(
            "AudibleClient.search_audiobooks: Audnexus has no text-search "
            "endpoint; deferring to OpenLibrary/Google Books fallback for "
            f"'{query}'"
        )
        return []

    async def get_audiobook_by_asin(self, asin: str, region: str = "us") -> dict | None:
        """Fetch audiobook metadata by Audible ASIN via Audnexus."""
        client = self._get_client()
        try:
            resp = await client.get(f"{AUDNEXUS_BASE}/books/{asin}", params={"region": region})
            if resp.status_code == 200:
                data = resp.json()
                authors = data.get("authors", [])
                narrators = data.get("narrators", [])
                runtime_min = data.get("runtimeLengthMin") or data.get("runtime_length_min")
                return {
                    "asin": data.get("asin"),
                    "title": data.get("title"),
                    "author": authors[0].get("name") if authors else None,
                    "narrator": ", ".join(n.get("name", "") for n in narrators) or None,
                    "description": data.get("summary"),
                    "cover_url": data.get("image"),
                    "duration_seconds": runtime_min * 60 if runtime_min else None,
                    "genres": [g.get("name") for g in data.get("genres", [])],
                    "publisher": data.get("publisherName") or data.get("publisher"),
                    "release_date": data.get("releaseDate") or data.get("release_date"),
                    "language": data.get("language"),
                    "rating": (data.get("rating") or {}).get("overall"),
                    "ratings_count": (data.get("rating") or {}).get("count"),
                }
        except Exception as e:
            logger.warning(f"Audnexus ASIN lookup failed for {asin}: {e}")
        return None

    async def search_to_audiobook_result(self, query: str, limit: int = 20) -> list[SearchResult]:
        """Alias for search_audiobooks — used by the search router."""
        return await self.search_audiobooks(query, limit=limit)

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
