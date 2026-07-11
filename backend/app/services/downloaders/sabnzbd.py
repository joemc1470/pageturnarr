"""
SABnzbd API client.
Docs: https://sabnzbd.org/wiki/advanced/api
"""
from dataclasses import dataclass
import httpx
from app.config import settings


@dataclass
class SabJob:
    nzo_id: str
    filename: str
    status: str
    mb_size: float
    mb_left: float
    percentage: float
    timeleft: str
    avg_age: str
    cat: str


@dataclass
class SabHistory:
    nzo_id: str
    name: str
    status: str
    size: int
    download_time: int
    fail_message: str
    stage_log: list[dict]
    storage: str


class SabznzbClient:
    """SABnzbd API client."""

    def __init__(
        self,
        url: str | None = None,
        api_key: str | None = None,
    ):
        self.url = (url or settings.sabnzbd_url).rstrip("/")
        self.api_key = api_key or settings.sabnzbd_api_key
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=20.0)
        return self._client

    def _api_url(self) -> str:
        return f"{self.url}/api"

    def _base_params(self, mode: str) -> dict:
        return {"output": "json", "apikey": self.api_key, "mode": mode}

    @staticmethod
    def _parse_queue_payload(queue: dict) -> tuple[list[SabJob], float]:
        """Turn a SAB ``queue`` object into (jobs, global_speed_bytes_sec).

        SAB reports the aggregate download rate at the queue level as
        ``kbpersec`` (a string, in KB/s); per-slot speed isn't exposed,
        so callers attribute the global rate to whichever slot is
        actively downloading. Returns 0.0 speed when SAB is paused/idle
        or the field is unparseable.
        """
        slots = queue.get("slots", [])
        jobs = [
            SabJob(
                nzo_id=s.get("nzo_id", ""),
                filename=s.get("filename", ""),
                status=s.get("status", ""),
                mb_size=float(s.get("mb", 0) or 0),
                mb_left=float(s.get("mbleft", 0) or 0),
                percentage=float(s.get("percentage", 0) or 0),
                timeleft=s.get("timeleft", ""),
                avg_age=s.get("avg_age", ""),
                cat=s.get("cat", ""),
            )
            for s in slots
        ]
        try:
            speed_bytes = float(queue.get("kbpersec", 0) or 0) * 1024
        except (TypeError, ValueError):
            speed_bytes = 0.0
        return jobs, speed_bytes

    async def get_queue(self) -> list[SabJob]:
        """Get current download queue."""
        jobs, _ = await self.get_queue_with_speed()
        return jobs

    async def get_queue_with_speed(self) -> tuple[list[SabJob], float]:
        """Get the queue plus the aggregate download speed (bytes/sec).

        One HTTP call. Used by the scheduler's sync_downloads to write
        live progress/speed/eta onto Download rows.
        """
        client = self._get_client()
        resp = await client.get(self._api_url(), params=self._base_params("queue"))
        resp.raise_for_status()
        data = resp.json()
        queue = data.get("queue", {})
        return self._parse_queue_payload(queue)

    async def get_history(self, limit: int = 50) -> list[SabHistory]:
        """Get download history."""
        client = self._get_client()
        params = self._base_params("history")
        params["limit"] = str(limit)
        resp = await client.get(self._api_url(), params=params)
        resp.raise_for_status()
        data = resp.json()
        slots = data.get("history", {}).get("slots", [])
        return [
            SabHistory(
                nzo_id=s.get("nzo_id", ""),
                name=s.get("name", ""),
                status=s.get("status", ""),
                size=int(s.get("bytes", 0)),
                download_time=int(s.get("download_time", 0)),
                fail_message=s.get("fail_message", ""),
                stage_log=s.get("stage_log", []),
                storage=s.get("storage", ""),
            )
            for s in slots
        ]

    async def add_nzb_url(
        self,
        nzb_url: str,
        category: str = "books",
        priority: int = 0,
        name: str | None = None,
    ) -> str | None:
        """Add NZB by URL. Returns nzo_id on success."""
        client = self._get_client()
        params = self._base_params("addurl")
        params["name"] = nzb_url
        params["cat"] = category
        params["priority"] = str(priority)
        if name:
            params["nzbname"] = name

        resp = await client.get(self._api_url(), params=params)
        resp.raise_for_status()
        data = resp.json()
        if data.get("status"):
            nzo_ids = data.get("nzo_ids", [])
            return nzo_ids[0] if nzo_ids else None
        return None

    async def add_nzb_file(
        self,
        nzb_content: bytes,
        filename: str,
        category: str = "books",
    ) -> str | None:
        """Upload NZB file directly. Returns nzo_id on success."""
        client = self._get_client()
        params = self._base_params("addfile")
        params["cat"] = category
        files = {"nzbfile": (filename, nzb_content, "application/x-nzb")}
        resp = await client.post(self._api_url(), params=params, files=files)
        resp.raise_for_status()
        data = resp.json()
        if data.get("status"):
            nzo_ids = data.get("nzo_ids", [])
            return nzo_ids[0] if nzo_ids else None
        return None

    async def pause_job(self, nzo_id: str) -> bool:
        client = self._get_client()
        params = self._base_params("queue")
        params["name"] = "pause"
        params["value"] = nzo_id
        resp = await client.get(self._api_url(), params=params)
        return resp.json().get("status", False)

    async def resume_job(self, nzo_id: str) -> bool:
        client = self._get_client()
        params = self._base_params("queue")
        params["name"] = "resume"
        params["value"] = nzo_id
        resp = await client.get(self._api_url(), params=params)
        return resp.json().get("status", False)

    async def remove_job(self, nzo_id: str, delete_files: bool = False) -> bool:
        client = self._get_client()
        params = self._base_params("queue")
        params["name"] = "delete"
        params["value"] = nzo_id
        params["del_files"] = "1" if delete_files else "0"
        resp = await client.get(self._api_url(), params=params)
        return resp.json().get("status", False)

    async def get_version(self) -> str:
        client = self._get_client()
        resp = await client.get(self._api_url(), params=self._base_params("version"))
        resp.raise_for_status()
        return resp.json().get("version", "unknown")

    async def test_connection(self) -> bool:
        try:
            version = await self.get_version()
            return bool(version)
        except Exception:
            return False

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
