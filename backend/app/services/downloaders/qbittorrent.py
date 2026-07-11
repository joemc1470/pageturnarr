"""
qBittorrent Web API v2 client.
Docs: https://github.com/qbittorrent/qBittorrent/wiki/WebUI-API-(qBittorrent-4.1)
"""
import asyncio
import base64
import logging
import re
from dataclasses import dataclass

import httpx


logger = logging.getLogger(__name__)

_MAGNET_BTIH_RE = re.compile(r"urn:btih:([A-Za-z0-9]+)")

# States meaning "done, seeding or complete" (progress == 1.0).
DONE_STATES = {"uploading", "stalledUP", "pausedUP", "queuedUP", "forcedUP"}


def _parse_magnet_hash(magnet: str) -> str | None:
    """Extract the info hash from a magnet URI as lowercase 40-char hex.

    ``xt=urn:btih:`` encodes the hash as either 40-char hex or 32-char
    base32; base32 is decoded here so callers always get a consistent
    hex string.
    """
    match = _MAGNET_BTIH_RE.search(magnet)
    if not match:
        return None
    raw = match.group(1)
    if len(raw) == 40:
        return raw.lower()
    if len(raw) == 32:
        try:
            return base64.b32decode(raw.upper()).hex().lower()
        except Exception:
            return None
    return None


@dataclass
class QbitTorrent:
    hash: str
    name: str
    state: str
    progress: float
    save_path: str
    content_path: str
    eta: int
    ratio: float
    category: str


class QbittorrentClient:
    """qBittorrent Web API v2 client."""

    def __init__(
        self,
        url: str | None = None,
        username: str | None = None,
        password: str | None = None,
    ):
        from app.services.runtime_settings import rt

        self.url = (url or rt("qbittorrent_url")).rstrip("/")
        self.username = username or rt("qbittorrent_username")
        self.password = password or rt("qbittorrent_password")
        self._client: httpx.AsyncClient | None = None
        self._logged_in = False
        # Polling cadence for resolving the hash of URL-added torrents
        # (qBittorrent fetches the .torrent itself, so the add response
        # carries no hash). Exposed as instance attributes so tests can
        # speed up the wait instead of sleeping for real.
        self._poll_attempts = 10
        self._poll_delay = 1.0

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=20.0)
        return self._client

    def _api_url(self, path: str) -> str:
        return f"{self.url}/api/v2/{path}"

    async def _login(self) -> bool:
        client = self._get_client()
        try:
            resp = await client.post(
                self._api_url("auth/login"),
                data={"username": self.username, "password": self.password},
            )
        except httpx.HTTPError as exc:
            logger.warning("qBittorrent login failed: %s", exc)
            return False
        if resp.status_code != 200 or resp.text.strip() != "Ok.":
            logger.warning("qBittorrent login rejected (status=%s)", resp.status_code)
            self._logged_in = False
            return False
        self._logged_in = True
        return True

    async def _request(self, method: str, path: str, **kwargs) -> httpx.Response | None:
        """Authenticated request. Logs in first if needed, and on a 403
        (expired/missing session cookie) re-logs in and retries once."""
        if not self._logged_in and not await self._login():
            return None

        client = self._get_client()
        try:
            resp = await client.request(method, self._api_url(path), **kwargs)
        except httpx.HTTPError as exc:
            logger.warning("qBittorrent request %s %s failed: %s", method, path, exc)
            return None

        if resp.status_code == 403:
            self._logged_in = False
            if not await self._login():
                return None
            try:
                resp = await client.request(method, self._api_url(path), **kwargs)
            except httpx.HTTPError as exc:
                logger.warning("qBittorrent request %s %s failed: %s", method, path, exc)
                return None

        return resp

    async def add_torrent(
        self,
        url_or_magnet: str,
        category: str,
        save_path: str | None = None,
    ) -> str | None:
        """Add a torrent by magnet link or .torrent URL.

        Returns the torrent hash (lowercase 40-char hex) on success,
        None on failure. For magnet links the hash is parsed directly
        from the ``btih`` URN — qBittorrent's add endpoint doesn't
        return it. For plain .torrent URLs, the fetch is done BY
        qBittorrent (we just pass ``urls=``), so there's no hash in
        the response either; we resolve it by snapshotting
        ``torrents/info?category=`` before the add, then polling it
        afterwards for the newest addition (bounded retries, ~10s).
        """
        magnet_hash = _parse_magnet_hash(url_or_magnet)

        existing_hashes: set[str] | None = None
        if magnet_hash is None:
            existing = await self.get_torrents(category=category)
            existing_hashes = {t.hash for t in existing}

        data = {"urls": url_or_magnet, "category": category}
        if save_path:
            data["savepath"] = save_path

        resp = await self._request("POST", "torrents/add", data=data)
        if resp is None or resp.status_code != 200:
            return None

        if magnet_hash:
            return magnet_hash

        return await self._resolve_hash_by_polling(category, existing_hashes or set())

    async def _resolve_hash_by_polling(
        self, category: str, existing_hashes: set[str]
    ) -> str | None:
        for _ in range(self._poll_attempts):
            await asyncio.sleep(self._poll_delay)
            torrents = await self.get_torrents(category=category)
            new = [t for t in torrents if t.hash not in existing_hashes]
            if new:
                return new[0].hash
        return None

    async def get_torrents(
        self,
        hashes: list[str] | None = None,
        category: str | None = None,
    ) -> list[QbitTorrent]:
        params = {}
        if hashes:
            params["hashes"] = "|".join(hashes)
        if category:
            params["category"] = category

        resp = await self._request("GET", "torrents/info", params=params)
        if resp is None or resp.status_code != 200:
            return []
        try:
            data = resp.json()
        except ValueError:
            return []

        return [
            QbitTorrent(
                hash=t.get("hash", ""),
                name=t.get("name", ""),
                state=t.get("state", ""),
                progress=float(t.get("progress", 0) or 0),
                save_path=t.get("save_path", ""),
                content_path=t.get("content_path", ""),
                eta=int(t.get("eta", 0) or 0),
                ratio=float(t.get("ratio", 0) or 0),
                category=t.get("category", ""),
            )
            for t in data
        ]

    async def delete_torrent(self, hash: str, delete_files: bool = False) -> bool:
        data = {"hashes": hash, "deleteFiles": "true" if delete_files else "false"}
        resp = await self._request("POST", "torrents/delete", data=data)
        return resp is not None and resp.status_code == 200

    async def test_connection(self) -> bool:
        resp = await self._request("GET", "app/version")
        return resp is not None and resp.status_code == 200

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
