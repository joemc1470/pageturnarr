import asyncio
import time
import shutil
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text
from app.database import get_db
from app.models.book import Book
from app.models.audiobook import Audiobook
from app.models.download import Download, DownloadStatus
from app.models.indexer import Indexer
from app.schemas.responses import SystemStatus
from app.config import settings
from app.services.runtime_settings import rt
from app.services import scheduler


def _mask(value: str | None) -> str:
    """Return a bullet-masked indicator that a secret is set, or empty string."""
    if not value:
        return ""
    # Reveal last 4 chars so users can sanity-check which key is loaded.
    if len(value) <= 6:
        return "•" * len(value)
    return "•" * (len(value) - 4) + value[-4:]

router = APIRouter(prefix="/system", tags=["system"])
_start_time = time.time()


@router.get("/status", response_model=SystemStatus)
async def get_status(db: AsyncSession = Depends(get_db)):
    # Check DB
    try:
        await db.execute(text("SELECT 1"))
        db_connected = True
    except Exception:
        db_connected = False

    books_count = (await db.execute(select(func.count()).select_from(Book))).scalar_one()
    audiobooks_count = (
        await db.execute(select(func.count()).select_from(Audiobook))
    ).scalar_one()
    active_downloads = (
        await db.execute(
            select(func.count()).select_from(Download).where(
                Download.status.in_([DownloadStatus.queued, DownloadStatus.downloading])
            )
        )
    ).scalar_one()

    # Disk space
    disk_free_gb = None
    try:
        usage = shutil.disk_usage("/")
        disk_free_gb = round(usage.free / (1024 ** 3), 2)
    except Exception:
        pass

    return SystemStatus(
        status="ok",
        version="0.1.0",
        db_connected=db_connected,
        books_count=books_count,
        audiobooks_count=audiobooks_count,
        downloads_active=active_downloads,
        disk_free_gb=disk_free_gb,
        uptime_seconds=round(time.time() - _start_time, 1),
    )


@router.get("/health")
async def health_check(deep: bool = False):
    """Health check.

    Default: cheap liveness ping (returns immediately).
    `?deep=1`: probes every external dependency (SAB, indexers,
    audiobookshelf) and the library filesystems, returning a
    per-dep status block.
    """
    if not deep:
        return {"status": "ok", "service": "pageturnarr"}

    import asyncio
    from app.services.downloaders.sabnzbd import SabznzbClient
    from app.services.indexers.newznab import NewznabClient
    from app.services.audiobookshelf import AudiobookshelfClient

    checks: dict = {}

    async def check_sab():
        sab = SabznzbClient()
        try:
            await sab.get_queue()
            return {"ok": True, "url": settings.sabnzbd_url}
        except Exception as e:
            return {"ok": False, "url": settings.sabnzbd_url, "error": str(e)[:200]}
        finally:
            await sab.close()

    async def check_indexer(name: str, url: str, key: str):
        if not key:
            return {"ok": False, "url": url, "error": "no api key configured"}
        client = NewznabClient(base_url=url, api_key=key)
        try:
            await client.get_capabilities()
            return {"ok": True, "url": url}
        except Exception as e:
            return {"ok": False, "url": url, "error": str(e)[:200]}
        finally:
            await client.close()

    async def check_abs():
        abs_client = AudiobookshelfClient()
        if not abs_client.configured():
            return {"ok": None, "url": "", "error": "not configured"}
        try:
            libs = await abs_client.list_libraries()
            return {
                "ok": True,
                "url": settings.audiobookshelf_url,
                "libraries": len(libs),
            }
        except Exception as e:
            return {
                "ok": False,
                "url": settings.audiobookshelf_url,
                "error": str(e)[:200],
            }
        finally:
            await abs_client.close()

    def check_library(root: str) -> dict:
        try:
            import os
            if not os.path.isdir(root):
                return {"ok": False, "path": root, "error": "not a directory"}
            usage = shutil.disk_usage(root)
            return {
                "ok": True,
                "path": root,
                "free_gb": round(usage.free / (1024 ** 3), 2),
            }
        except Exception as e:
            return {"ok": False, "path": root, "error": str(e)[:200]}

    (
        checks["sabnzbd"],
        checks["nzbgeek"],
        checks["nzbplanet"],
        checks["audiobookshelf"],
    ) = await asyncio.gather(
        check_sab(),
        check_indexer("nzbgeek", settings.nzbgeek_url, settings.nzbgeek_api_key),
        check_indexer("nzbplanet", settings.nzbplanet_url, settings.nzbplanet_api_key),
        check_abs(),
    )
    checks["books_library"] = check_library(settings.books_root)
    checks["audiobooks_library"] = check_library(settings.audiobooks_root)

    # Overall status: degraded if any hard-required dep is down
    hard_required = ("sabnzbd", "nzbgeek", "nzbplanet", "books_library")
    any_down = any(
        checks[k].get("ok") is False for k in hard_required
    )

    return {
        "status": "degraded" if any_down else "ok",
        "service": "pageturnarr",
        "checks": checks,
    }


@router.get("/logs")
async def get_logs(lines: int = 100):
    """Return last N lines of app log (stub)."""
    return {"lines": [], "note": "Log streaming not yet implemented"}


# ── Database backup / restore ────────────────────────────────────────
class RestoreRequest(BaseModel):
    name: str


@router.post("/backup")
async def create_backup():
    """Snapshot the SQLite DB with the online backup API, then prune to N.

    Safe on a live DB — this is a transactionally consistent copy, not a raw
    file copy. Retention is controlled by PAGETURNARR_BACKUP_RETENTION
    (default 7); older snapshots are removed after the new one is written.
    """
    from app.services import backup

    try:
        dest = await asyncio.to_thread(backup.backup_database)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {
        "ok": True,
        "name": dest.name,
        "size_bytes": dest.stat().st_size,
        "backup_dir": str(dest.parent),
    }


@router.get("/backups")
async def get_backups():
    """List existing DB backups, newest first."""
    from app.services import backup

    return {
        "backups": backup.list_backups(),
        "backup_dir": settings.backup_dir,
        "retention": settings.backup_retention,
    }


@router.post("/restore")
async def restore_backup(req: RestoreRequest):
    """Restore the DB from a named backup. DESTRUCTIVE — overwrites live data.

    Take a fresh backup first, then restart the app so no worker keeps a
    stale schema view. `name` must be a bare filename from `GET /backups`.
    """
    from app.services import backup

    try:
        await asyncio.to_thread(backup.restore_database, req.name)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {
        "ok": True,
        "restored": Path(req.name).name,
        "note": "Restart the app to ensure all connections see the restored schema.",
    }


@router.post("/kindle/test")
async def test_kindle_send():
    """Send a tiny placeholder file to the configured kindle_email.

    Verifies SMTP creds + Amazon's approved-sender list without waiting
    for a real import. Returns 200 with `{"ok": True}` on success or
    `{"ok": False, "error": "..."}` on any failure path.
    """
    from app.services import kindle

    if not kindle._is_configured():
        return {
            "ok": False,
            "error": (
                "Kindle send not configured — need kindle_send_enabled, "
                "kindle_email, and smtp_host all set"
            ),
        }

    import tempfile
    from pathlib import Path

    # Write a stub one-page text "book" we can email as a sanity check.
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt", prefix="pt-kindle-test-", delete=False
    ) as f:
        f.write(
            "Pageturnarr Kindle Test\n\n"
            "If you're seeing this on your Kindle, Send-to-Kindle is "
            "configured correctly. Real ebook imports will send "
            "automatically from now on.\n"
        )
        test_path = Path(f.name)

    try:
        ok = await asyncio.to_thread(
            kindle._send_email_with_attachment,
            test_path,
            "Pageturnarr Kindle Test",
        )
        if ok:
            return {"ok": True, "sent_to": settings.kindle_email}
        return {
            "ok": False,
            "error": "SMTP send failed — check container logs for details",
        }
    finally:
        try:
            test_path.unlink()
        except FileNotFoundError:
            pass


@router.post("/search-missing/run")
async def run_search_missing():
    """Manually trigger the search_missing scheduler.

    Walks every monitored Book/Audiobook with status=wanted, hits the
    indexers, scores results, and (if `auto_download_wanted` is on)
    auto-grabs the top scored release. Returns immediately — the actual
    work runs as a fire-and-forget background task so the UI stays
    responsive while indexers + SAB do their thing.
    """
    # Fire-and-forget. The scheduler function manages its own DB session,
    # so we don't pass `db` here — that would close out from under it.
    asyncio.create_task(scheduler.search_missing())
    return {
        "status": "queued",
        "auto_download": settings.auto_download_wanted,
        "note": (
            "search_missing started in background — watch the Activity tab "
            "for new download rows" if settings.auto_download_wanted
            else "search_missing started in background — auto_download_wanted "
            "is off, so this only logs candidates without grabbing"
        ),
    }


@router.post("/search-upgrades/run")
async def run_search_upgrades():
    """Manually trigger the cutoff-unmet upgrade pass.

    Walks every monitored, IMPORTED book/audiobook whose current quality
    is below its profile cutoff (with upgrade_allowed on) and grabs a
    better release when auto_download_wanted is on. Fire-and-forget; the
    job manages its own DB session.
    """
    asyncio.create_task(scheduler.search_upgrades())
    return {
        "status": "queued",
        "auto_download": settings.auto_download_wanted,
        "note": (
            "search_upgrades started in background — watch the Activity tab "
            "for upgrade grabs" if settings.auto_download_wanted
            else "search_upgrades started in background — auto_download_wanted "
            "is off, so this only logs upgrade candidates without grabbing"
        ),
    }


@router.get("/config")
async def get_config(db: AsyncSession = Depends(get_db)):
    """Return live Pydantic config for the Settings UI.

    Secrets are masked — we show the last 4 characters so you can
    confirm which key is loaded without leaking the whole value.
    """
    indexer_count = (
        await db.execute(select(func.count()).select_from(Indexer))
    ).scalar_one()

    return {
        "app_name": settings.app_name,
        # Top-level so the Settings "Auto-Download Wanted" pill can read it
        # directly (config.auto_download_wanted) instead of rendering "Unknown".
        "auto_download_wanted": settings.auto_download_wanted,
        "library": {
            "books_root": settings.books_root,
            "audiobooks_root": settings.audiobooks_root,
        },
        # Torrent-client values report the EFFECTIVE config (UI override
        # via /settings wins, env fallback) — see app.services.runtime_settings.
        "download_clients": {
            "protocol_preference": rt("protocol_preference"),
            "sabnzbd_url": settings.sabnzbd_url,
            "sabnzbd_api_key_masked": _mask(settings.sabnzbd_api_key),
            "qbittorrent_url": rt("qbittorrent_url"),
            "qbittorrent_password_set": bool(rt("qbittorrent_password")),
            "qbittorrent_category": rt("qbittorrent_category"),
            "deluge_url": rt("deluge_url"),
            "deluge_password_set": bool(rt("deluge_password")),
        },
        "media_servers": {
            "plex_url": settings.plex_url,
            "plex_token_masked": _mask(settings.plex_token),
            "audiobookshelf_url": settings.audiobookshelf_url,
            "audiobookshelf_token_masked": _mask(settings.audiobookshelf_token),
        },
        "notifications": {
            "discord_webhook_configured": bool(settings.discord_webhook_url),
            "obsidian_vault_path": settings.obsidian_vault_path,
        },
        "kindle": {
            "enabled": settings.kindle_send_enabled,
            "email": settings.kindle_email,
            "format": settings.kindle_format,
            "smtp_host": settings.smtp_host,
            "smtp_port": settings.smtp_port,
            "smtp_from": settings.smtp_from,
            "smtp_use_tls": settings.smtp_use_tls,
            "smtp_password_set": bool(settings.smtp_password),
            "configured": bool(
                settings.kindle_send_enabled
                and settings.kindle_email
                and settings.smtp_host
            ),
        },
        "indexers": {
            "count": indexer_count,
            "nzbgeek_url": settings.nzbgeek_url,
            "nzbgeek_api_key_masked": _mask(settings.nzbgeek_api_key),
            "nzbplanet_url": settings.nzbplanet_url,
            "nzbplanet_api_key_masked": _mask(settings.nzbplanet_api_key),
        },
        "postprocess": {
            "enabled": settings.enable_postprocess,
            "calibre_path": settings.calibre_path,
        },
        "scheduler": {
            "search_interval_hours": settings.search_interval_hours,
            "import_interval_minutes": settings.import_interval_minutes,
        },
    }
