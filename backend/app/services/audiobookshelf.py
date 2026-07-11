"""Audiobookshelf integration — trigger library scans after imports.

Pageturnarr writes ebooks to /data/media/ebooks and audiobooks to
/data/media/audiobooks, which are bind-mounted into the audiobookshelf
container at the same paths. That means abs can see every file we
write — it just needs to be told to rescan its libraries after we
drop something new in.

Rather than a full library scan, we auto-map each Download's destination
to the right abs library by matching the download type, then fire a
targeted scan against just that library id.
"""
from dataclasses import dataclass
import logging

import httpx

from app.config import settings
from app.models.download import Download, DownloadType

logger = logging.getLogger(__name__)


@dataclass
class AbsLibrary:
    id: str
    name: str
    media_type: str  # "book" or "podcast"
    folders: list[str]


class AudiobookshelfClient:
    """Minimal audiobookshelf API client.

    Only covers what pageturnarr actually needs: list libraries,
    trigger a library scan. Uses an API token (JWT) from settings.
    """

    def __init__(
        self,
        url: str | None = None,
        token: str | None = None,
    ):
        self.url = (url or settings.audiobookshelf_url).rstrip("/")
        self.token = token or settings.audiobookshelf_token
        self._client: httpx.AsyncClient | None = None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=15.0,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "User-Agent": "Pageturnarr/0.1",
                },
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def configured(self) -> bool:
        """True if both URL and token are set. Callers can bail early."""
        return bool(self.url and self.token)

    async def list_libraries(self) -> list[AbsLibrary]:
        """GET /api/libraries — cached lookup for scan routing."""
        client = self._http()
        resp = await client.get(f"{self.url}/api/libraries")
        resp.raise_for_status()
        data = resp.json()
        out: list[AbsLibrary] = []
        for lib in data.get("libraries", []):
            out.append(
                AbsLibrary(
                    id=lib["id"],
                    name=lib["name"],
                    media_type=lib.get("mediaType", ""),
                    folders=[f.get("fullPath", "") for f in lib.get("folders", [])],
                )
            )
        return out

    async def scan_library(self, library_id: str) -> bool:
        """POST /api/libraries/{id}/scan — return True on 200."""
        client = self._http()
        resp = await client.post(f"{self.url}/api/libraries/{library_id}/scan")
        if resp.status_code == 200:
            return True
        logger.warning(
            f"abs scan_library({library_id}) failed: {resp.status_code} {resp.text[:200]}"
        )
        return False

    async def scan_library_folder(
        self,
        library_id: str,
        folder_id: str,
    ) -> bool:
        """POST /api/libraries/{id}/scan?folder={folder_id}.

        Audiobookshelf 2.33+ lets you scope a scan to a single folder
        inside a library. We don't use this today but keeping the
        hook in place for when we split ebooks by subfolder.
        """
        client = self._http()
        resp = await client.post(
            f"{self.url}/api/libraries/{library_id}/scan",
            params={"folder": folder_id},
        )
        return resp.status_code == 200


async def notify_abs_of_import(download: Download) -> None:
    """Fire-and-forget scan trigger after a successful pageturnarr import.

    Called from postprocess after a Download flips to `imported`.
    Picks the right library based on whether the download was a book
    or an audiobook, then fires a scan. Any error is logged and
    swallowed — we never want an abs hiccup to fail a pageturnarr
    import that already landed on disk.
    """
    client = AudiobookshelfClient()
    if not client.configured():
        logger.debug("audiobookshelf not configured; skipping scan")
        return

    try:
        libraries = await client.list_libraries()
    except Exception as e:
        logger.warning(f"abs list_libraries failed: {e}")
        await client.close()
        return

    # Route by download type. Book → first library whose folders contain
    # the books root. Audiobook → first library whose folders contain the
    # audiobooks root. This is resilient to the user renaming libraries.
    target_root = (
        settings.audiobooks_root
        if download.type == DownloadType.audiobook
        else settings.books_root
    )

    target = next(
        (lib for lib in libraries if any(target_root in f for f in lib.folders)),
        None,
    )

    if target is None:
        logger.info(
            f"abs: no library found for root {target_root}; skipping scan "
            f"(libraries: {[(lib.name, lib.folders) for lib in libraries]})"
        )
        await client.close()
        return

    try:
        ok = await client.scan_library(target.id)
        if ok:
            logger.info(
                f"abs: triggered scan on library '{target.name}' "
                f"({target.id}) after import of download {download.id}"
            )
        else:
            logger.warning(f"abs: scan_library returned non-200 for {target.id}")
    except Exception as e:
        logger.warning(f"abs: scan_library raised: {e}")
    finally:
        await client.close()
