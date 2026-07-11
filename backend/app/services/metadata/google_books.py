from datetime import date
import httpx
from app.schemas.responses import SearchResult
from app.config import settings


class GoogleBooksClient:
    """Google Books API client."""

    BASE_URL = "https://www.googleapis.com/books/v1"

    def __init__(self):
        self._client = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.BASE_URL,
                timeout=30.0,
            )
        return self._client

    async def search_books(self, query: str, limit: int = 20) -> list[SearchResult]:
        client = self._get_client()
        params: dict = {"q": query, "maxResults": min(limit, 40), "printType": "books"}
        if settings.google_books_api_key:
            params["key"] = settings.google_books_api_key

        resp = await client.get("/volumes", params=params)
        resp.raise_for_status()
        data = resp.json()

        results = []
        for item in data.get("items", []):
            vol = item.get("volumeInfo", {})
            isbns = vol.get("industryIdentifiers", [])
            isbn_13 = next((i["identifier"] for i in isbns if i.get("type") == "ISBN_13"), None)

            # Cover image
            images = vol.get("imageLinks", {})
            cover_url = images.get("thumbnail") or images.get("smallThumbnail")
            if cover_url:
                cover_url = cover_url.replace("http://", "https://").replace("&zoom=1", "")

            pub_date = None
            raw_date = vol.get("publishedDate", "")
            if raw_date:
                try:
                    parts = raw_date.split("-")
                    pub_date = date(int(parts[0]), int(parts[1]) if len(parts) > 1 else 1, int(parts[2]) if len(parts) > 2 else 1)
                except (ValueError, IndexError):
                    pass

            authors = vol.get("authors", [])
            results.append(SearchResult(
                source="google_books",
                external_id=item.get("id", ""),
                title=vol.get("title", "Unknown"),
                author=authors[0] if authors else None,
                description=vol.get("description"),
                cover_url=cover_url,
                isbn_13=isbn_13,
                publish_date=pub_date,
                page_count=vol.get("pageCount"),
                language=vol.get("language"),
            ))

        return results

    async def get_book(self, volume_id: str) -> dict:
        client = self._get_client()
        params = {}
        if settings.google_books_api_key:
            params["key"] = settings.google_books_api_key
        resp = await client.get(f"/volumes/{volume_id}", params=params)
        resp.raise_for_status()
        return resp.json()

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
