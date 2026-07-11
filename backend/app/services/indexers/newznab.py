"""
Newznab / Torznab API client.
Uses the XML RSS feed format that Newznab-compliant indexers expose.
Book categories: 7020 (ebooks), 3030 (audiobooks)
"""
from dataclasses import dataclass, field
from datetime import datetime
import httpx
import defusedxml.ElementTree as ET


@dataclass
class NzbResult:
    title: str
    guid: str
    link: str
    size: int
    pub_date: datetime | None
    indexer: str
    category: str
    files: int = 1
    grabs: int = 0
    info_url: str = ""
    nzb_url: str = ""
    # Acquisition protocol + torrent health. Newznab indexers are always
    # usenet, so these carry the defaults; the Prowlarr client sets them
    # from the aggregated payload (protocol="torrent", seeders=N).
    protocol: str = "usenet"
    seeders: int | None = None
    extra_attrs: dict = field(default_factory=dict)


BOOK_CATEGORIES = ["7020"]
AUDIOBOOK_CATEGORIES = ["3030", "3000"]
NEWZNAB_NS = "http://www.newznab.com/DTD/2010/feeds/attributes/"


class NewznabClient:
    """Newznab and Torznab protocol client."""

    def __init__(self, base_url: str, api_key: str, api_path: str = "/api"):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.api_path = api_path
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                follow_redirects=True,
                headers={"User-Agent": "Pageturnarr/0.1"},
            )
        return self._client

    def _endpoint(self) -> str:
        return f"{self.base_url}{self.api_path}"

    def _base_params(self) -> dict:
        params: dict = {"o": "xml"}
        if self.api_key:
            params["apikey"] = self.api_key
        return params

    def _parse_rss(self, xml_text: str, indexer: str = "") -> list[NzbResult]:
        """Parse Newznab RSS XML into NzbResult objects."""
        root = ET.fromstring(xml_text)
        channel = root.find("channel")
        if channel is None:
            return []

        results = []
        for item in channel.findall("item"):
            title = item.findtext("title") or ""
            guid = item.findtext("guid") or ""
            link = item.findtext("link") or ""
            pub_date_raw = item.findtext("pubDate")
            category = item.findtext("category") or ""

            # Parse date
            pub_date = None
            if pub_date_raw:
                try:
                    from email.utils import parsedate_to_datetime
                    pub_date = parsedate_to_datetime(pub_date_raw)
                except Exception:
                    pass

            # Newznab attrs
            extra: dict = {}
            size = 0
            for attr in item.findall(f"{{{NEWZNAB_NS}}}attr"):
                name = attr.get("name", "")
                value = attr.get("value", "")
                if name == "size":
                    try:
                        size = int(value)
                    except ValueError:
                        pass
                elif name == "files":
                    extra["files"] = int(value) if value.isdigit() else 1
                elif name == "grabs":
                    extra["grabs"] = int(value) if value.isdigit() else 0
                elif name == "category":
                    category = category or value
                else:
                    extra[name] = value

            # Enclosure fallback for size/link
            enc = item.find("enclosure")
            if enc is not None:
                if not size and enc.get("length"):
                    try:
                        size = int(enc.get("length", 0))
                    except ValueError:
                        pass
                if not link:
                    link = enc.get("url", "")

            results.append(NzbResult(
                title=title,
                guid=guid,
                link=link,
                size=size,
                pub_date=pub_date,
                indexer=indexer,
                category=category,
                files=extra.pop("files", 1),
                grabs=extra.pop("grabs", 0),
                extra_attrs=extra,
            ))

        return results

    async def get_capabilities(self) -> dict:
        """Fetch indexer capabilities (t=caps)."""
        client = self._get_client()
        params = self._base_params()
        params["t"] = "caps"
        resp = await client.get(self._endpoint(), params=params)
        resp.raise_for_status()

        root = ET.fromstring(resp.text)
        caps: dict = {}

        server = root.find("server")
        if server is not None:
            caps["server"] = server.attrib

        limits = root.find("limits")
        if limits is not None:
            caps["limits"] = limits.attrib

        searching = root.find("searching")
        if searching is not None:
            caps["searching"] = {s.tag: s.attrib for s in searching}

        categories = root.find("categories")
        if categories is not None:
            cats = []
            for cat in categories.findall("category"):
                cats.append({"id": cat.get("id"), "name": cat.get("name")})
                for sub in cat.findall("subcat"):
                    cats.append({"id": sub.get("id"), "name": f"{cat.get('name')} > {sub.get('name')}"})
            caps["categories"] = cats

        return caps

    async def search(
        self,
        query: str,
        categories: list[str] | None = None,
        limit: int = 100,
    ) -> list[NzbResult]:
        """Perform a general search."""
        client = self._get_client()
        params = self._base_params()
        params["t"] = "search"
        params["q"] = query
        params["limit"] = str(limit)
        if categories:
            params["cat"] = ",".join(categories)

        resp = await client.get(self._endpoint(), params=params)
        resp.raise_for_status()
        return self._parse_rss(resp.text, indexer=self.base_url)

    async def search_books(self, query: str, limit: int = 100) -> list[NzbResult]:
        """Search specifically in book categories."""
        return await self.search(query, categories=BOOK_CATEGORIES, limit=limit)

    async def search_audiobooks(self, query: str, limit: int = 100) -> list[NzbResult]:
        """Search specifically in audiobook categories."""
        return await self.search(query, categories=AUDIOBOOK_CATEGORIES, limit=limit)

    async def get_nzb_url(self, guid: str) -> str:
        """Get the NZB download URL for a specific result."""
        params = self._base_params()
        params["t"] = "get"
        params["id"] = guid
        return f"{self._endpoint()}?{'&'.join(f'{k}={v}' for k, v in params.items())}"

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
