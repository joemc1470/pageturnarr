"""
SABnzbd download service.
Handles sending NZBs to SABnzbd and tracking downloads.
"""
import logging
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.config import settings
from app.services.downloaders.sabnzbd import SabznzbClient
from app.models.download import Download, DownloadStatus, DownloadType

logger = logging.getLogger(__name__)


def get_category_for_download(download: Download) -> str:
    """
    Determine the SABnzbd category for a download based on its type.
    
    Args:
        download: Download record to categorize
    
    Returns:
        Category string for SABnzbd ("books" or "audiobooks")
    """
    if download.type == DownloadType.audiobook:
        return "audiobooks"
    return "books"


async def add_nzb_to_sab(
    db: AsyncSession,
    nzb_url: str,
    book_id: int | None = None,
    audiobook_id: int | None = None,
    title: str = "Download",
    category: str | None = None,
) -> Download | None:
    """
    Add an NZB to SABnzbd and create a Download record.
    
    ALWAYS creates a Download record with status 'queued', even if SABnzbd add fails.
    On SABnzbd failure, sets downloader_id=None and logs the error for retry.
    
    Args:
        db: AsyncSession for database operations
        nzb_url: URL of the NZB to download
        book_id: ID of the Book (optional) to associate with download
        audiobook_id: ID of the Audiobook (optional) to associate with download
        title: Title/name of the download (for SABnzbd)
        category: SABnzbd category (default: "books" or "audiobooks" based on type)
    
    Returns:
        Download record (always, even on SABnzbd failure)
    """
    client = SabznzbClient(
        url=settings.sabnzbd_url,
        api_key=settings.sabnzbd_api_key,
    )
    
    try:
        # Determine download type.
        # Priority:
        #   1. audiobook_id set → audiobook
        #   2. book_id set → book
        #   3. Neither set (standalone /downloads/grab) → infer from
        #      the category hint, defaulting to book.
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

        # Determine category if not provided
        if category is None:
            category = "audiobooks" if download_type == DownloadType.audiobook else "books"
        
        logger.info(f"Creating Download record for {download_type}: {title} (category: {category})")
        
        # ALWAYS create the Download record first, regardless of SABnzbd success
        download = Download(
            type=download_type,
            book_id=book_id,
            audiobook_id=audiobook_id,
            title=title,
            indexer=None,  # Will be set if needed
            nzb_id=None,  # NZB ID from indexer if available
            guid=None,
            nzb_url=nzb_url,  # Persist the real URL so retries re-send it
            size_bytes=None,  # Could be set from search result
            downloader="sabnzbd",
            downloader_id=None,  # Will be set if SABnzbd add succeeds
            status=DownloadStatus.queued,
            progress=0.0,
            sab_send_attempts=0,
            started_at=datetime.utcnow(),
            is_manual=True,
        )
        
        db.add(download)
        await db.flush()
        await db.refresh(download)
        
        logger.info(f"Created Download record: {download.id} (queued status, waiting for SABnzbd)")
        
        # Now try to add NZB to SABnzbd
        try:
            logger.info(f"Attempting to add NZB to SABnzbd: {title}")
            nzo_id = await client.add_nzb_url(
                nzb_url=nzb_url,
                category=category,
                name=title,
            )
            
            if nzo_id:
                logger.info(f"Successfully added to SABnzbd with ID: {nzo_id}")
                download.downloader_id = nzo_id
                await db.flush()
                # Fire the 'grab' event to DB-configured notification
                # channels (best-effort). No-op when none are configured,
                # so the common path / tests touch nothing. Never raises.
                try:
                    from app.services.notifier import notify_on_grab
                    await notify_on_grab(download, db_session=db)
                except Exception as notify_err:  # noqa: BLE001
                    logger.warning(f"grab notify raised (grab succeeded): {notify_err}")
            else:
                logger.error(f"SABnzbd returned no job ID for: {title}")
                logger.info(f"Download {download.id} will be retried later")
        
        except Exception as sab_error:
            # SABnzbd is offline or unreachable - download stays queued with downloader_id=None
            logger.error(
                f"SABnzbd add failed for Download {download.id} ({title}): {sab_error}",
                exc_info=True
            )
            logger.info(
                f"Download {download.id} created with queued status. "
                f"Will retry via retry_failed_downloads() when SABnzbd is online."
            )
        
        return download
    
    except Exception as e:
        logger.error(f"Unexpected error in add_nzb_to_sab: {e}", exc_info=True)
        raise
    finally:
        await client.close()


async def retry_failed_downloads(db: AsyncSession) -> int:
    """
    Retry adding Downloads to SABnzbd that previously failed.
    
    Queries for Downloads with:
    - status="queued"
    - downloader="sabnzbd"
    - downloader_id=None (not yet successfully added to SABnzbd)
    
    Attempts to add them to SABnzbd again.
    
    Args:
        db: AsyncSession for database operations
    
    Returns:
        Count of successful retries
    """
    logger.info("Starting retry_failed_downloads()...")
    
    # Query for failed downloads awaiting retry
    stmt = select(Download).where(
        Download.status == DownloadStatus.queued,
        Download.downloader == "sabnzbd",
        Download.downloader_id.is_(None),
    )
    result = await db.execute(stmt)
    pending_downloads = result.scalars().all()
    
    if not pending_downloads:
        logger.info("No pending downloads to retry")
        return 0
    
    logger.info(f"Found {len(pending_downloads)} pending downloads to retry")
    
    successful_retries = 0
    client = SabznzbClient(
        url=settings.sabnzbd_url,
        api_key=settings.sabnzbd_api_key,
    )
    
    try:
        for download in pending_downloads:
            try:
                # Use the real stored NZB URL. Older rows (created before
                # nzb_url was persisted) may have it null — those can't be
                # retried meaningfully, so skip them rather than sending the
                # title string as a bogus URL.
                retry_url = download.nzb_url
                if not retry_url:
                    logger.warning(
                        f"Download {download.id} has no stored nzb_url; "
                        f"cannot retry — skipping"
                    )
                    continue

                logger.info(
                    f"Retrying Download {download.id}: {download.title} "
                    f"(attempt {download.sab_send_attempts + 1})"
                )

                # Determine category based on download type
                category = get_category_for_download(download)

                # Attempt to add to SABnzbd using the real NZB URL
                nzo_id = await client.add_nzb_url(
                    nzb_url=retry_url,
                    category=category,
                    name=download.title,
                )
                
                if nzo_id:
                    logger.info(f"Retry successful for Download {download.id}: got job ID {nzo_id}")
                    download.downloader_id = nzo_id
                    successful_retries += 1
                else:
                    logger.warning(f"Retry failed for Download {download.id}: no job ID returned")
                    download.sab_send_attempts += 1
            
            except Exception as e:
                logger.error(
                    f"Error retrying Download {download.id}: {e}",
                    exc_info=True
                )
                download.sab_send_attempts += 1
        
        # Commit all changes
        await db.commit()
        logger.info(f"Retry complete: {successful_retries} successful, "
                   f"{len(pending_downloads) - successful_retries} still pending")
        return successful_retries
    
    except Exception as e:
        logger.error(f"Error in retry_failed_downloads: {e}", exc_info=True)
        await db.rollback()
        return 0
    finally:
        await client.close()


async def test_sab_connection() -> bool:
    """
    Test connection to SABnzbd.
    
    Returns:
        True if connection is successful, False otherwise
    """
    client = SabznzbClient(
        url=settings.sabnzbd_url,
        api_key=settings.sabnzbd_api_key,
    )
    
    try:
        result = await client.test_connection()
        logger.info(f"SABnzbd connection test: {'OK' if result else 'FAILED'}")
        return result
    except Exception as e:
        logger.error(f"Error testing SABnzbd connection: {e}")
        return False
    finally:
        await client.close()


__all__ = ["add_nzb_to_sab", "retry_failed_downloads", "get_category_for_download", "test_sab_connection"]
