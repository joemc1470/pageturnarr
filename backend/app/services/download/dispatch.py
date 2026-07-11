"""Protocol-aware grab dispatch.

One entry point — :func:`grab` — routes a scored search result to the
right downloader by its ``protocol``:

    * usenet  → app.services.download.send_to_sab.add_nzb_to_sab (unchanged)
    * torrent → :func:`add_torrent` (qBittorrent, else Deluge)

The torrent path mirrors ``add_nzb_to_sab``'s Download-row contract exactly:
a Download row is ALWAYS created (status ``queued``), the real URL/magnet is
persisted to ``nzb_url`` so a later retry can re-send it, and ``downloader_id``
is left ``None`` on failure so :func:`retry_failed_torrents` picks it up when
the client comes back — the same offline-resilient behavior SABnzbd has.

Only the torrent side lives here; the SABnzbd code is untouched.
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services.runtime_settings import rt
from app.models.download import Download, DownloadStatus, DownloadType
from app.services.download.send_to_sab import (
    add_nzb_to_sab,
    get_category_for_download,
)
from app.services.downloaders.qbittorrent import QbittorrentClient
from app.services.downloaders.deluge import DelugeClient

logger = logging.getLogger(__name__)

QBITTORRENT = "qbittorrent"
DELUGE = "deluge"


def _preferred_torrent_downloader() -> str:
    """Name of the torrent client to route new grabs to.

    qBittorrent wins when configured; else Deluge (Joe's client) when its
    password is set. Falls back to the qBittorrent label when neither is
    configured so the row is still retryable once a client is wired up.
    """
    if rt("qbittorrent_url"):
        return QBITTORRENT
    if rt("deluge_password"):
        return DELUGE
    return QBITTORRENT


def _client_for(downloader: str | None):
    """Build a torrent client for a downloader name, or None if that client
    isn't configured. Used for both new grabs and retries so a row is always
    re-sent via the same kind of client it was created for."""
    if downloader == QBITTORRENT and rt("qbittorrent_url"):
        return QbittorrentClient()
    if downloader == DELUGE and rt("deluge_password"):
        return DelugeClient(url=rt("deluge_url"), password=rt("deluge_password"))
    return None


async def _close_quietly(client) -> None:
    close = getattr(client, "close", None)
    if close is None:
        return
    try:
        await close()
    except Exception:  # noqa: BLE001
        pass


def _torrent_category(downloader: str, download: Download, category: str | None) -> str:
    """Resolve the category/label for a torrent add.

    qBittorrent honors settings.qbittorrent_category when set, else the
    caller-supplied category, else the type-based default. Deluge uses the
    caller category (its label) or the type-based default.
    """
    base = category or get_category_for_download(download)
    if downloader == QBITTORRENT and settings.qbittorrent_category:
        return settings.qbittorrent_category
    return base


async def add_torrent(
    db: AsyncSession,
    url_or_magnet: str,
    book_id: int | None = None,
    audiobook_id: int | None = None,
    title: str = "Download",
    category: str | None = None,
) -> Download | None:
    """Add a torrent to the configured client and create a Download record.

    Mirrors add_nzb_to_sab exactly, but for torrents: downloader is
    "qbittorrent"/"deluge", downloader_id is the torrent hash (None on
    failure), protocol is "torrent". ALWAYS returns a Download row.
    """
    downloader = _preferred_torrent_downloader()

    # Determine download type (same priority order as add_nzb_to_sab).
    if audiobook_id:
        download_type = DownloadType.audiobook
    elif book_id:
        download_type = DownloadType.book
    else:
        download_type = (
            DownloadType.audiobook
            if (category or "").lower() in ("audiobooks", "audiobook", "audio")
            else DownloadType.book
        )

    logger.info(f"Creating torrent Download record for {download_type}: {title}")

    # ALWAYS create the row first, regardless of client success.
    download = Download(
        type=download_type,
        book_id=book_id,
        audiobook_id=audiobook_id,
        title=title,
        indexer=None,
        nzb_id=None,
        guid=None,
        nzb_url=url_or_magnet,  # persist so retries can re-send it
        size_bytes=None,
        protocol="torrent",
        downloader=downloader,
        downloader_id=None,  # set on successful add
        status=DownloadStatus.queued,
        progress=0.0,
        sab_send_attempts=0,
        started_at=datetime.utcnow(),
        is_manual=True,
    )
    db.add(download)
    await db.flush()
    await db.refresh(download)

    logger.info(f"Created torrent Download record: {download.id} (queued)")

    client = _client_for(downloader)
    if client is None:
        logger.error(
            f"No torrent client configured for Download {download.id} "
            f"({title}); leaving queued for retry once a client is set."
        )
        return download

    cat = _torrent_category(downloader, download, category)
    try:
        logger.info(f"Adding torrent to {downloader}: {title}")
        torrent_hash = await client.add_torrent(url_or_magnet, category=cat)
        if torrent_hash:
            logger.info(f"Added to {downloader} with hash: {torrent_hash}")
            download.downloader_id = torrent_hash
            await db.flush()
            try:
                from app.services.notifier import notify_on_grab
                await notify_on_grab(download, db_session=db)
            except Exception as notify_err:  # noqa: BLE001
                logger.warning(f"grab notify raised (grab succeeded): {notify_err}")
        else:
            logger.error(f"{downloader} returned no hash for: {title}")
            logger.info(f"Download {download.id} will be retried later")
    except Exception as add_error:  # noqa: BLE001
        logger.error(
            f"{downloader} add failed for Download {download.id} ({title}): {add_error}",
            exc_info=True,
        )
        logger.info(
            f"Download {download.id} created with queued status. Will retry via "
            f"retry_failed_torrents() when {downloader} is online."
        )
    finally:
        await _close_quietly(client)

    return download


async def grab(
    db: AsyncSession,
    result,
    book_id: int | None = None,
    audiobook_id: int | None = None,
    title: str | None = None,
    category: str | None = None,
) -> Download | None:
    """Route a search result to the right downloader by its protocol.

    ``result`` is any scored search result (SearchResult / AudiobookNzbResult
    / NzbResult) exposing ``.protocol``, ``.nzb_url`` (or ``.link``) and
    ``.title``. Usenet results go to the existing SABnzbd path unchanged.
    """
    protocol = (getattr(result, "protocol", "usenet") or "usenet").lower()
    url = getattr(result, "nzb_url", None) or getattr(result, "link", None)
    title = title or getattr(result, "title", "Download")

    if protocol == "torrent":
        return await add_torrent(
            db,
            url_or_magnet=url,
            book_id=book_id,
            audiobook_id=audiobook_id,
            title=title,
            category=category,
        )

    return await add_nzb_to_sab(
        db=db,
        nzb_url=url,
        book_id=book_id,
        audiobook_id=audiobook_id,
        title=title,
        category=category,
    )


async def retry_failed_torrents(db: AsyncSession) -> int:
    """Re-add torrent Downloads that never reached their client.

    Sibling of retry_failed_downloads (which handles SABnzbd). Queries for
    queued torrent rows with downloader_id NULL and re-sends the stored
    nzb_url via the same kind of client the row was created for.
    """
    logger.info("Starting retry_failed_torrents()...")

    stmt = select(Download).where(
        Download.status == DownloadStatus.queued,
        Download.downloader.in_((QBITTORRENT, DELUGE)),
        Download.downloader_id.is_(None),
    )
    pending = (await db.execute(stmt)).scalars().all()

    if not pending:
        logger.info("No pending torrents to retry")
        return 0

    logger.info(f"Found {len(pending)} pending torrent(s) to retry")

    successful = 0
    for download in pending:
        retry_url = download.nzb_url
        if not retry_url:
            logger.warning(
                f"Download {download.id} has no stored nzb_url; cannot retry — skipping"
            )
            continue

        client = _client_for(download.downloader)
        if client is None:
            logger.warning(
                f"Download {download.id}: torrent client '{download.downloader}' "
                f"not configured; skipping retry"
            )
            continue

        cat = _torrent_category(download.downloader, download, None)
        try:
            logger.info(
                f"Retrying torrent Download {download.id}: {download.title} "
                f"(attempt {download.sab_send_attempts + 1})"
            )
            torrent_hash = await client.add_torrent(retry_url, category=cat)
            if torrent_hash:
                logger.info(f"Retry successful for Download {download.id}: {torrent_hash}")
                download.downloader_id = torrent_hash
                successful += 1
            else:
                logger.warning(f"Retry failed for Download {download.id}: no hash returned")
                download.sab_send_attempts += 1
        except Exception as e:  # noqa: BLE001
            logger.error(f"Error retrying Download {download.id}: {e}", exc_info=True)
            download.sab_send_attempts += 1
        finally:
            await _close_quietly(client)

    await db.commit()
    logger.info(
        f"Torrent retry complete: {successful} successful, "
        f"{len(pending) - successful} still pending"
    )
    return successful


__all__ = ["grab", "add_torrent", "retry_failed_torrents"]
