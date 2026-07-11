from datetime import date
import httpx
from app.schemas.responses import SearchResult


class OpenLibraryClient:
    """OpenLibrary.org API client."""

    BASE_URL = "https://openlibrary.org"

    def __init__(self):
        self._client = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.BASE_URL,
                timeout=30.0,
                headers={"User-Agent": "Pageturnarr/0.1 (book automation tool)"},
            )
        return self._client

    async def search_books(self, query: str, limit: int = 20) -> list[SearchResult]:
        client = self._get_client()
        resp = await client.get(
            "/search.json",
            params={"q": query, "limit": limit, "fields": "key,title,author_name,first_publish_year,isbn,cover_i,number_of_pages_median,language"},
        )
        resp.raise_for_status()
        data = resp.json()

        results = []
        for doc in data.get("docs", []):
            isbn_13 = None
            for isbn in doc.get("isbn", []):
                if len(isbn) == 13:
                    isbn_13 = isbn
                    break

            cover_url = None
            if doc.get("cover_i"):
                cover_url = f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-L.jpg"

            pub_date = None
            year = doc.get("first_publish_year")
            if year:
                try:
                    pub_date = date(int(year), 1, 1)
                except (ValueError, TypeError):
                    pass

            authors = doc.get("author_name", [])
            results.append(SearchResult(
                source="openlibrary",
                external_id=doc.get("key", ""),
                title=doc.get("title", "Unknown"),
                author=authors[0] if authors else None,
                cover_url=cover_url,
                isbn_13=isbn_13,
                publish_date=pub_date,
                page_count=doc.get("number_of_pages_median"),
                language=(doc.get("language") or [None])[0],
            ))

        return results

    async def get_book(self, work_id: str) -> dict:
        """Get detailed metadata for a work (e.g. /works/OL45804W)."""
        client = self._get_client()
        if not work_id.startswith("/"):
            work_id = f"/works/{work_id}"
        resp = await client.get(f"{work_id}.json")
        resp.raise_for_status()
        return resp.json()

    async def get_editions(self, work_id: str, limit: int = 10) -> list[dict]:
        """Get editions for a work."""
        client = self._get_client()
        if not work_id.startswith("/"):
            work_id = f"/works/{work_id}"
        resp = await client.get(f"{work_id}/editions.json", params={"limit": limit})
        resp.raise_for_status()
        return resp.json().get("entries", [])

    # ── Author search + bibliography ────────────────────────────────

    async def search_authors(self, query: str, limit: int = 10) -> list[dict]:
        """Search OpenLibrary for authors by name.

        Returns a list of {olid, name, birth_date, top_work,
        work_count, cover_url}. OLID is the author key suffix
        (e.g. 'OL234432A'), NOT the full '/authors/OL...' path.
        """
        client = self._get_client()
        resp = await client.get(
            "/search/authors.json",
            params={"q": query, "limit": limit},
        )
        resp.raise_for_status()
        data = resp.json()

        out: list[dict] = []
        for doc in data.get("docs", [])[:limit]:
            olid = doc.get("key", "")
            # doc['key'] can be bare OLID or '/authors/OLID' — normalize
            if olid.startswith("/authors/"):
                olid = olid.removeprefix("/authors/")

            cover_id = doc.get("top_subject_cover_id") or doc.get("photos", [None])[0]
            cover_url = (
                f"https://covers.openlibrary.org/a/id/{cover_id}-L.jpg"
                if cover_id
                else None
            )
            out.append(
                {
                    "olid": olid,
                    "name": doc.get("name", ""),
                    "birth_date": doc.get("birth_date"),
                    "death_date": doc.get("death_date"),
                    "top_work": doc.get("top_work"),
                    "work_count": doc.get("work_count", 0),
                    "cover_url": cover_url,
                }
            )
        return out

    async def fetch_bibliography(
        self,
        olid: str,
        limit: int = 500,
    ) -> list[dict]:
        """Fetch all published works for an author.

        Hits /authors/{olid}/works.json, paginates through until we've
        seen every work or hit the limit. Returns a list of
        {work_key, title, first_publish_date, covers}.
        """
        client = self._get_client()
        if not olid.startswith("OL"):
            # Accept both bare OLID and full key
            olid = olid.removeprefix("/authors/")

        page_size = min(limit, 100)
        offset = 0
        out: list[dict] = []

        while len(out) < limit:
            resp = await client.get(
                f"/authors/{olid}/works.json",
                params={"limit": page_size, "offset": offset},
            )
            resp.raise_for_status()
            data = resp.json()
            entries = data.get("entries", [])
            if not entries:
                break

            for entry in entries:
                work_key = entry.get("key", "")
                if work_key.startswith("/works/"):
                    work_key = work_key.removeprefix("/works/")
                out.append(
                    {
                        "work_key": work_key,
                        "title": entry.get("title", ""),
                        "first_publish_date": entry.get("first_publish_date"),
                        "covers": entry.get("covers", []),
                        "subjects": entry.get("subjects", []),
                    }
                )

            if len(entries) < page_size:
                break
            offset += page_size

        return out[:limit]

    # ── Import-list resolvers ───────────────────────────────────────

    async def fetch_subject_works(
        self, subject: str, limit: int = 100
    ) -> list[dict]:
        """Works tagged with an OpenLibrary subject.

        Hits /subjects/{subject}.json. Returns a normalized list of
        {work_key, title, author, covers, external_id}. `subject` is the
        slug form (spaces -> underscores, lowercased), e.g. "science_fiction".
        """
        client = self._get_client()
        slug = subject.strip().lower().replace(" ", "_")
        resp = await client.get(
            f"/subjects/{slug}.json", params={"limit": limit}
        )
        resp.raise_for_status()
        data = resp.json()

        out: list[dict] = []
        for work in data.get("works", []):
            key = work.get("key", "")
            if key.startswith("/works/"):
                key = key.removeprefix("/works/")
            authors = work.get("authors", []) or []
            author = authors[0].get("name") if authors else None
            cover_id = work.get("cover_id")
            covers = [cover_id] if cover_id else []
            out.append(
                {
                    "work_key": key,
                    "title": (work.get("title") or "").strip(),
                    "author": author,
                    "covers": covers,
                    "external_id": key,
                }
            )
        return out

    async def fetch_list_seeds(
        self, list_id: str, username: str | None = None, limit: int = 100
    ) -> list[dict]:
        """Seeds (works/editions) on an OpenLibrary list.

        OL list seed URLs are /people/{username}/lists/{list_id}/seeds.json.
        A bare list id without a username can't be resolved, so `username`
        is required for this source; we raise a clear error otherwise.

        Returns a normalized list of {work_key, title, author, covers,
        external_id}. Seed entries are thin (often just a title + url), so
        author/cover may be None.
        """
        if not username:
            raise ValueError(
                "openlibrary_list requires a 'username' in source_config "
                "(OL list URLs are /people/{username}/lists/{id})"
            )
        client = self._get_client()
        lid = list_id.strip()
        resp = await client.get(
            f"/people/{username}/lists/{lid}/seeds.json",
            params={"limit": limit},
        )
        resp.raise_for_status()
        data = resp.json()

        out: list[dict] = []
        for entry in data.get("entries", []):
            url = entry.get("url", "") or ""
            # Seed url looks like /works/OL...W or /books/OL...M
            key = url.rsplit("/", 1)[-1] if url else ""
            title = (entry.get("title") or "").strip()
            if not title:
                continue
            out.append(
                {
                    "work_key": key,
                    "title": title,
                    "author": None,
                    "covers": [],
                    "external_id": key or title,
                }
            )
        return out

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
