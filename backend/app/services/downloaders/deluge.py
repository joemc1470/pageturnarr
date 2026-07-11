"""
Deluge Web JSON-RPC client.
Docs: https://deluge.readthedocs.io/en/latest/reference/webapi.html

The Deluge Web UI exposes a JSON-RPC endpoint at ``{url}/json``. Every call
is authenticated by a session cookie obtained via ``auth.login``; the
webUI process is itself a separate client that must be attached to the
daemon (``web.connect``) before any ``core.*`` method will work. Both are
handled once per client instance by ``_ensure_session``.

Soft-fail policy (mirrors ``SabznzbClient``): network/RPC errors are
logged and swallowed — callers get ``None``/``False``/``[]``, never an
exception.
"""
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx


logger = logging.getLogger("pageturnarr.deluge")

_BTIH_RE = re.compile(r"btih:([A-Fa-f0-9]{40})")


class DelugeRPCError(Exception):
    """Raised when a Deluge JSON-RPC response carries a non-null "error"."""


@dataclass
class DelugeTorrent:
    hash: str
    name: str
    state: str
    progress: float  # normalized 0..1 (Deluge reports 0..100)
    save_path: str
    content_path: str
    eta: int
    ratio: float
    category: str


class DelugeClient:
    """Deluge Web JSON-RPC client."""

    def __init__(
        self,
        url: str | None = None,
        password: str | None = None,
    ):
        from app.services.runtime_settings import rt

        self.url = (url or rt("deluge_url")).rstrip("/")
        self.password = password or rt("deluge_password")
        self._client: httpx.AsyncClient | None = None
        self._request_id = 0
        self._connected = False

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=20.0)
        return self._client

    async def _rpc(self, method: str, params: list) -> Any:
        """POST a JSON-RPC call and return its "result".

        Raises ``DelugeRPCError`` when the response's "error" field is
        non-null — that's a failure even on HTTP 200, which is how Deluge
        reports bad auth, unknown methods, etc.
        """
        client = self._get_client()
        self._request_id += 1
        resp = await client.post(
            f"{self.url}/json",
            json={"method": method, "params": params, "id": self._request_id},
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("error"):
            raise DelugeRPCError(f"{method}: {data['error']}")
        return data.get("result")

    async def _ensure_session(self) -> bool:
        """Log in and attach the webUI to the daemon, once per client instance."""
        if self._connected:
            return True
        if not await self._rpc("auth.login", [self.password]):
            return False
        connected = await self._rpc("web.connected", [])
        if not connected:
            hosts = await self._rpc("web.get_hosts", [])
            if not hosts:
                return False
            host_id = hosts[0][0]
            await self._rpc("web.connect", [host_id])
            connected = await self._rpc("web.connected", [])
            if not connected:
                return False
        self._connected = True
        return True

    @staticmethod
    def _hash_from_magnet(magnet: str) -> str | None:
        match = _BTIH_RE.search(magnet)
        return match.group(1).lower() if match else None

    async def add_torrent(
        self,
        url_or_magnet: str,
        category: str,
        save_path: str | None = None,
    ) -> str | None:
        """Add a magnet link or .torrent URL. Returns the lowercase hex hash, or None on failure.

        A duplicate add returns a null result with no error — in that case
        the hash is recovered from the magnet's ``btih`` param when
        possible, otherwise this soft-fails to None.
        """
        try:
            if not await self._ensure_session():
                return None
            options = {"download_location": save_path} if save_path else {}
            is_magnet = url_or_magnet.startswith("magnet:")
            method = "core.add_torrent_magnet" if is_magnet else "core.add_torrent_url"
            try:
                torrent_hash = await self._rpc(method, [url_or_magnet, options])
            except Exception as e:
                # Deluge 2.x raises AddTorrentError (RPC error code 4) for a
                # duplicate add — "Torrent already in session (<hash>)." A
                # duplicate means the torrent is present and healthy, so
                # recover its hash instead of failing the grab.
                torrent_hash = self._duplicate_hash(e, url_or_magnet)
                if torrent_hash is None:
                    raise
            if not torrent_hash and is_magnet:
                torrent_hash = self._hash_from_magnet(url_or_magnet)
            if not torrent_hash:
                return None
            torrent_hash = torrent_hash.lower()
            if category:
                try:
                    await self._rpc("label.set_torrent", [torrent_hash, category])
                except Exception as e:
                    # Label plugin may not be enabled — labels are optional.
                    logger.debug(f"Deluge label.set_torrent failed (non-fatal): {e}")
            return torrent_hash
        except Exception as e:
            logger.warning(f"Deluge add_torrent failed: {e}")
            return None

    @staticmethod
    def _duplicate_hash(exc: Exception, url_or_magnet: str) -> str | None:
        """Hash recovery for duplicate adds ("Torrent already in session").

        Works for magnets (btih param) and .torrent URLs (the hash embedded
        in Deluge's error message). Returns None when the error isn't a
        duplicate — callers re-raise in that case.
        """
        msg = str(exc)
        if "already in session" not in msg and "already being added" not in msg:
            return None
        m = re.search(r"[0-9a-fA-F]{40}", msg)
        if m:
            return m.group(0).lower()
        if url_or_magnet.startswith("magnet:"):
            return DelugeClient._hash_from_magnet(url_or_magnet)
        return None

    async def get_torrents(
        self,
        hashes: list[str] | None = None,
        category: str | None = None,
    ) -> list[DelugeTorrent]:
        """List torrents, optionally filtered by hash list and/or label.

        ``content_path`` has no Deluge equivalent, so it's approximated as
        ``save_path + "/" + name``; import code already handles files vs.
        directories, so this holds for both single-file and multi-file
        torrents.
        """
        try:
            if not await self._ensure_session():
                return []
            filter_dict = {"id": hashes} if hashes else {}
            fields = ["name", "state", "progress", "save_path", "eta", "ratio", "label"]
            result = await self._rpc("core.get_torrents_status", [filter_dict, fields])
            if not result:
                return []
            torrents = []
            for torrent_hash, info in result.items():
                label = info.get("label", "")
                if category and label != category:
                    continue
                name = info.get("name", "")
                save_path = info.get("save_path", "")
                torrents.append(
                    DelugeTorrent(
                        hash=torrent_hash.lower(),
                        name=name,
                        state=(info.get("state") or "").lower(),
                        progress=float(info.get("progress", 0) or 0) / 100,
                        save_path=save_path,
                        content_path=f"{save_path}/{name}" if save_path and name else save_path,
                        eta=int(info.get("eta", 0) or 0),
                        ratio=float(info.get("ratio", 0) or 0),
                        category=label,
                    )
                )
            return torrents
        except Exception as e:
            logger.warning(f"Deluge get_torrents failed: {e}")
            return []

    async def delete_torrent(self, hash: str, delete_files: bool = False) -> bool:
        try:
            if not await self._ensure_session():
                return False
            return bool(await self._rpc("core.remove_torrent", [hash, delete_files]))
        except Exception as e:
            logger.warning(f"Deluge delete_torrent failed: {e}")
            return False

    async def test_connection(self) -> bool:
        try:
            return await self._ensure_session()
        except Exception as e:
            logger.warning(f"Deluge test_connection failed: {e}")
            return False

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
