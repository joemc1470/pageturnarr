"""Post-processing service for downloaded books and audiobooks.

Handles:
- Metadata embedding using calibre for ebooks
- ID3 tagging using mutagen for audiobooks
- File organization to library structure
- Error handling and logging
"""

import logging
import os
import shutil
from datetime import datetime
from pathlib import Path

from mutagen.mp4 import MP4, MP4Cover
from mutagen.mp3 import MP3
from mutagen.id3 import ID3, APIC, TIT2, TPE1, TALB, TPE2
import httpx

from app.config import settings
from app.models.audiobook import AudiobookStatus
from app.models.book import BookStatus
from app.models.download import Download, DownloadType
from app.services.downloaders.sabnzbd import SabznzbClient

logger = logging.getLogger(__name__)


class PostProcessError(Exception):
    """Base exception for post-processing failures."""
    pass


def _revert_linked_entity_to_wanted(download: Download) -> None:
    """Revert a failed download's linked Book/Audiobook back to 'wanted'.

    The grab path flips the entity wanted -> downloading. If the download
    then fails, search_missing (which only re-searches status == 'wanted')
    would never look at it again — the item is stranded in 'downloading'
    forever. Flipping it back to 'wanted' here re-enters it into the
    auto-search loop on the next tick, matching the pre-lifecycle behavior
    where a failed item simply stayed 'wanted'.

    Only reverts from 'downloading' — never clobbers a terminal 'imported'
    (e.g. a late failure webhook for an item that already landed). Guards
    each relationship access; a manual /grab may have no linked entity.
    """
    book = download.book
    if book is not None and book.status == BookStatus.downloading:
        book.status = BookStatus.wanted
        logger.info(
            f"reverted book {book.id} downloading -> wanted after "
            f"failed download {download.id}"
        )
    ab = download.audiobook
    if ab is not None and ab.status == AudiobookStatus.downloading:
        ab.status = AudiobookStatus.wanted
        logger.info(
            f"reverted audiobook {ab.id} downloading -> wanted after "
            f"failed download {download.id}"
        )


_MEDIA_EXTENSIONS = [".epub", ".pdf", ".mobi", ".azw3", ".m4b", ".mp3", ".aac"]


def _resolve_media_file(path: Path) -> Path | None:
    """Pick the media file to import from a completed download's output.

    ``path`` may already be a file, or a directory — SABnzbd jobs and
    multi-file torrents both commonly land a folder. Searches recursively
    (releases often nest a folder), matches extensions case-insensitively
    (``.EPUB`` happens in the wild), skips sample files, and prefers the
    largest candidate of the highest-priority extension.
    """
    if path.is_file():
        return path
    if path.is_dir():
        for ext in _MEDIA_EXTENSIONS:
            files = [
                f
                for f in path.rglob("*")
                if f.is_file()
                and f.suffix.lower() == ext
                and "sample" not in f.name.lower()
            ]
            if files:
                return max(files, key=lambda f: f.stat().st_size)
    return None


def _transfer_file(src: Path, dst: Path, import_mode: str) -> None:
    """Move or copy ``src`` to ``dst`` per ``import_mode``.

    "move" (default, used for SAB): relocate — SAB's output dir is
    scratch space, so this is safe and correct.

    "copy" (used for torrents): the source must keep existing so the
    torrent client can keep seeding from it. Try a hardlink first (same
    filesystem, instant, zero extra disk); fall back to a real copy when
    src/dst are on different filesystems.
    """
    if import_mode == "copy":
        try:
            os.link(str(src), str(dst))
        except OSError:
            shutil.copy2(str(src), str(dst))
        return
    shutil.move(str(src), str(dst))


async def process_ebook(
    download: Download, file_path: str, import_mode: str = "move"
) -> bool:
    """Process downloaded ebook: embed metadata and organize to library.

    Args:
        download: Download record with metadata
        file_path: Path to downloaded file
        import_mode: "move" (default, SAB) or "copy" (torrents — never
            touches the source so seeding continues)

    Returns:
        True on success, False on failure
    """
    try:
        file_path_obj = Path(file_path)
        if not file_path_obj.exists():
            raise PostProcessError(f"File not found: {file_path}")

        # Validate it's an ebook format
        file_ext = file_path_obj.suffix.lower()
        if file_ext not in [".epub", ".pdf", ".mobi", ".azw3"]:
            raise PostProcessError(f"Unsupported format: {file_ext}")

        # Get author name
        author_name = "Unknown"
        if download.book and download.book.author:
            author_name = download.book.author.name
        logger.info(f"Processing ebook: {download.title} by {author_name}")

        # Embed metadata using calibre
        if not await _embed_ebook_metadata(download, file_path_obj):
            raise PostProcessError("Failed to embed metadata with calibre")

        # Organize file to library structure
        output_path = await _organize_ebook(
            download, file_path_obj, author_name, import_mode=import_mode
        )
        if not output_path:
            raise PostProcessError("Failed to organize ebook to library")

        # Update download record
        download.output_path = str(output_path)

        # Promote the linked Book: it's now on disk. Set path + file_size
        # and flip status -> imported so the library distinguishes
        # "wanted" from "have it". Guard each access — a manual /grab
        # may have no book attached.
        if download.book is not None:
            download.book.path = str(output_path)
            try:
                download.book.file_size = output_path.stat().st_size
            except OSError as e:
                logger.warning(f"Could not stat {output_path} for file_size: {e}")
            # Record the on-disk quality from the imported file's extension
            # so the cutoff/upgrade engine knows what we currently have.
            download.book.quality = output_path.suffix.lstrip(".").lower() or None
            download.book.status = BookStatus.imported

        logger.info(f"Ebook processed successfully: {output_path}")
        return True

    except PostProcessError as e:
        logger.error(f"Post-processing error for {download.title}: {str(e)}")
        return False
    except Exception:
        logger.exception(f"Unexpected error processing ebook {download.title}")
        return False


def _ebook_meta_binary() -> str:
    """Resolve calibre's ``ebook-meta`` CLI from the configured install.

    ``settings.calibre_path`` points at ``calibredb`` (default, on PATH).
    ``ebook-meta`` is its sibling — the tool that actually writes tags
    in place. If calibre_path is an absolute path we resolve the sibling
    next to it; otherwise we assume ``ebook-meta`` is on PATH too.
    """
    calibre_path = settings.calibre_path or "calibredb"
    p = Path(calibre_path)
    if p.is_absolute() or p.parent != Path("."):
        return str(p.with_name("ebook-meta"))
    return "ebook-meta"


async def _embed_ebook_metadata(download: Download, file_path: Path) -> bool:
    """Embed title/author metadata into an ebook via calibre's ebook-meta.

    Best-effort by design: metadata embedding is a polish step, not a
    gate. If calibre isn't installed (``ebook-meta`` not found) or the
    call fails, we log and return True so an import that already landed
    on disk still succeeds. We only return False on an unexpected
    internal error.

    Args:
        download: Download with the linked Book (for title/author)
        file_path: Path to the ebook file (tagged in place)

    Returns:
        True on success OR graceful skip; False only on internal error.
    """
    import asyncio
    import shutil as _shutil

    try:
        binary = _ebook_meta_binary()
        # Resolve against PATH; if absent, skip gracefully.
        if _shutil.which(binary) is None:
            logger.info(
                f"calibre '{binary}' not found on PATH — skipping ebook "
                f"metadata embed for {file_path.name} (file still imported)"
            )
            return True

        title = download.book.title if download.book else download.title
        author = None
        if download.book and download.book.author:
            author = download.book.author.name

        cmd = [binary, str(file_path)]
        if title:
            cmd += ["--title", title]
        if author:
            cmd += ["--authors", author]

        # Nothing to set beyond the filename? Don't bother shelling out.
        if len(cmd) == 2:
            logger.debug(f"No metadata to embed for {file_path.name}")
            return True

        logger.debug(f"Embedding metadata: {' '.join(cmd)}")
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()
        if proc.returncode != 0:
            # Tool present but failed (corrupt file, unsupported field).
            # Log and skip — don't fail the import.
            logger.warning(
                f"ebook-meta exited {proc.returncode} for {file_path.name}: "
                f"{stderr.decode(errors='replace').strip()}"
            )
            return True

        logger.info(f"Embedded metadata into {file_path.name}")
        return True

    except Exception as e:
        logger.error(f"Failed to embed metadata: {str(e)}")
        return False


async def _organize_ebook(
    download: Download, file_path: Path, author_name: str, import_mode: str = "move"
) -> Path | None:
    """Organize ebook to library structure: /library/{author}/{title}/{title}.ext

    Args:
        download: Download record
        file_path: Source file path
        author_name: Author name for directory
        import_mode: "move" (default) or "copy" — see _transfer_file

    Returns:
        Path to final file location, or None on error
    """
    try:
        library_root = Path(settings.books_root)
        library_root.mkdir(parents=True, exist_ok=True)

        # Sanitize author and title for filesystem
        author_dir = _sanitize_filename(author_name)
        title_dir = _sanitize_filename(download.title)
        file_ext = file_path.suffix

        # Create target directory structure
        target_dir = library_root / author_dir / title_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        # Move (or copy) file to target
        target_file = target_dir / f"{title_dir}{file_ext}"

        # If file already exists, overwrite
        if target_file.exists():
            logger.warning(f"Overwriting existing file: {target_file}")
            target_file.unlink()

        _transfer_file(file_path, target_file, import_mode)
        logger.info(f"Organized ebook ({import_mode}): {file_path} -> {target_file}")
        return target_file

    except Exception as e:
        logger.error(f"Failed to organize ebook: {str(e)}")
        return None


async def process_audiobook(
    download: Download, file_path: str, import_mode: str = "move"
) -> bool:
    """Process downloaded audiobook: tag metadata and organize to library.

    Args:
        download: Download record with metadata
        file_path: Path to downloaded file
        import_mode: "move" (default, SAB) or "copy" (torrents — never
            touches the source so seeding continues)

    Returns:
        True on success, False on failure
    """
    try:
        file_path_obj = Path(file_path)
        if not file_path_obj.exists():
            raise PostProcessError(f"File not found: {file_path}")

        # Validate it's an audiobook format
        file_ext = file_path_obj.suffix.lower()
        if file_ext not in [".m4b", ".mp3", ".aac", ".flac", ".m4a"]:
            raise PostProcessError(f"Unsupported audiobook format: {file_ext}")

        # Get metadata
        if not download.audiobook:
            raise PostProcessError("Download missing audiobook reference")

        title = download.audiobook.title
        author_name = download.audiobook.author.name if download.audiobook.author else "Unknown"
        narrator = download.audiobook.narrator or ""
        series = download.audiobook.publisher or ""  # Use publisher as series fallback

        logger.info(f"Processing audiobook: {title} by {author_name}, narrated by {narrator}")

        # Tag the file with metadata
        if not await _tag_audiobook(file_path_obj, title, author_name, narrator, series, download):
            raise PostProcessError("Failed to tag audiobook")

        # Organize file to library structure
        output_path = await _organize_audiobook(
            download, file_path_obj, author_name, series, import_mode=import_mode
        )
        if not output_path:
            raise PostProcessError("Failed to organize audiobook to library")

        # Update download record
        download.output_path = str(output_path)

        # Promote the linked Audiobook: path + file_size + format, and
        # flip status -> imported. Mirrors the ebook path above.
        if download.audiobook is not None:
            download.audiobook.path = str(output_path)
            try:
                download.audiobook.file_size = output_path.stat().st_size
            except OSError as e:
                logger.warning(f"Could not stat {output_path} for file_size: {e}")
            _fmt = output_path.suffix.lstrip(".").lower() or None
            download.audiobook.format = _fmt
            # Mirror into `quality` for the cutoff/upgrade engine, which
            # reads `quality` uniformly across books + audiobooks.
            download.audiobook.quality = _fmt
            download.audiobook.status = AudiobookStatus.imported

        logger.info(f"Audiobook processed successfully: {output_path}")
        return True

    except PostProcessError as e:
        logger.error(f"Post-processing error for {download.title}: {str(e)}")
        return False
    except Exception:
        logger.exception(f"Unexpected error processing audiobook {download.title}")
        return False


async def _tag_audiobook(
    file_path: Path, title: str, author: str, narrator: str, series: str, download: Download
) -> bool:
    """Tag audiobook with ID3/MP4 metadata and cover art.

    Args:
        file_path: Path to audiobook file
        title: Audiobook title
        author: Author name
        narrator: Narrator name
        series: Series name
        download: Download record (for cover_url)

    Returns:
        True if successful
    """
    try:
        file_ext = file_path.suffix.lower()

        if file_ext == ".m4b" or file_ext == ".m4a":
            await _tag_m4b(file_path, title, author, narrator, series, download)
        elif file_ext == ".mp3":
            await _tag_mp3(file_path, title, author, narrator, series, download)
        else:
            logger.warning(f"Tagging not supported for format: {file_ext}")

        logger.info(f"Tagged audiobook: {file_path}")
        return True

    except Exception as e:
        logger.error(f"Failed to tag audiobook {file_path}: {str(e)}")
        return False


async def _tag_m4b(
    file_path: Path, title: str, author: str, narrator: str, series: str, download: Download
) -> None:
    """Tag M4B/M4A file with MP4 metadata."""
    audio = MP4(str(file_path))

    # Set tags
    audio["\xa9nam"] = [title]  # Title
    audio["\xa9ART"] = [author]  # Artist (author)
    audio["\xa9alb"] = [series]  # Album (series)
    audio["soaa"] = [narrator]  # Sort album artist (narrator)
    audio["aART"] = [narrator]  # Album artist (narrator)

    # Fetch and embed cover art if available
    if download.audiobook and download.audiobook.cover_url:
        try:
            cover_data = await _fetch_cover_art(download.audiobook.cover_url)
            if cover_data:
                audio["covr"] = [MP4Cover(cover_data, imageformat=MP4Cover.FORMAT_JPEG)]
        except Exception as e:
            logger.warning(f"Failed to fetch/embed cover art: {str(e)}")

    audio.save()


async def _tag_mp3(
    file_path: Path, title: str, author: str, narrator: str, series: str, download: Download
) -> None:
    """Tag MP3 file with ID3v2 metadata."""
    try:
        audio = MP3(str(file_path), ID3=ID3)
    except Exception:
        # Create ID3 if not present
        audio = MP3(str(file_path))
        audio.add_tags()

    # Set ID3v2 tags
    audio.tags["TIT2"] = TIT2(encoding=3, text=[title])  # Title
    audio.tags["TPE1"] = TPE1(encoding=3, text=[author])  # Artist (author)
    audio.tags["TALB"] = TALB(encoding=3, text=[series])  # Album (series)
    audio.tags["TPE2"] = TPE2(encoding=3, text=[narrator])  # Album artist (narrator)

    # Fetch and embed cover art if available
    if download.audiobook and download.audiobook.cover_url:
        try:
            cover_data = await _fetch_cover_art(download.audiobook.cover_url)
            if cover_data:
                audio.tags["APIC"] = APIC(
                    encoding=3,
                    mime="image/jpeg",
                    type=3,  # Front cover
                    desc="Cover",
                    data=cover_data,
                )
        except Exception as e:
            logger.warning(f"Failed to fetch/embed cover art: {str(e)}")

    audio.save()


_COVER_MAX_BYTES = 10 * 1024 * 1024  # generous for a cover, hard cap for RAM


def _cover_url_is_safe(cover_url: str) -> bool:
    """SSRF guard for metadata-supplied cover URLs: http(s) only, and the
    resolved address must be public (no loopback/private/link-local)."""
    import ipaddress
    import socket
    from urllib.parse import urlparse

    parsed = urlparse(cover_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return False
    return True


async def _fetch_cover_art(cover_url: str) -> bytes | None:
    """Fetch cover art from a metadata-supplied URL.

    Hardened: scheme/host validated (see _cover_url_is_safe), response
    streamed with a byte cap, and content-type must be an image.
    """
    if not _cover_url_is_safe(cover_url):
        logger.warning(f"Refusing unsafe cover URL: {cover_url}")
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
            async with client.stream("GET", cover_url) as resp:
                resp.raise_for_status()
                ctype = resp.headers.get("content-type", "")
                if not ctype.lower().startswith("image/"):
                    logger.warning(
                        f"Cover URL returned non-image content-type {ctype!r}: {cover_url}"
                    )
                    return None
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes():
                    total += len(chunk)
                    if total > _COVER_MAX_BYTES:
                        logger.warning(f"Cover exceeded {_COVER_MAX_BYTES} bytes: {cover_url}")
                        return None
                    chunks.append(chunk)
                return b"".join(chunks)
    except Exception as e:
        logger.error(f"Failed to fetch cover from {cover_url}: {str(e)}")
        return None


async def _organize_audiobook(
    download: Download,
    file_path: Path,
    author_name: str,
    series_name: str,
    import_mode: str = "move",
) -> Path | None:
    """Organize audiobook to library structure: /audiobooks/{author}/{series}/{title}/{title}.m4b

    Args:
        download: Download record
        file_path: Source file path
        author_name: Author name for directory
        series_name: Series name for directory
        import_mode: "move" (default) or "copy" — see _transfer_file

    Returns:
        Path to final file location, or None on error
    """
    try:
        library_root = Path(settings.audiobooks_root)
        library_root.mkdir(parents=True, exist_ok=True)

        # Sanitize names for filesystem
        author_dir = _sanitize_filename(author_name)
        series_dir = _sanitize_filename(series_name) if series_name else "Unknown Series"
        title_dir = _sanitize_filename(download.audiobook.title)
        file_ext = file_path.suffix

        # Create target directory structure: /library/author/series/title/
        target_dir = library_root / author_dir / series_dir / title_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        # Move (or copy) file to target (keep original extension, normalize to .m4b if it's m4a)
        if file_ext == ".m4a":
            file_ext = ".m4b"

        target_file = target_dir / f"{title_dir}{file_ext}"

        # If file already exists, overwrite
        if target_file.exists():
            logger.warning(f"Overwriting existing file: {target_file}")
            target_file.unlink()

        _transfer_file(file_path, target_file, import_mode)
        logger.info(f"Organized audiobook ({import_mode}): {file_path} -> {target_file}")
        return target_file

    except Exception as e:
        logger.error(f"Failed to organize audiobook: {str(e)}")
        return None


def _sanitize_filename(name: str) -> str:
    """Sanitize string for use as filesystem directory name.

    Removes/replaces invalid characters.
    """
    # Replace invalid filesystem characters
    invalid_chars = r'<>:"/\|?*'
    for char in invalid_chars:
        name = name.replace(char, "_")

    # Remove leading/trailing spaces and dots
    name = name.strip(". ")

    # Limit length
    name = name[:200]

    return name or "Unknown"


class WebhookRequest:
    """SABnzbd webhook request data."""

    def __init__(self, nzo_id: str, job_name: str, status: str):
        self.nzo_id = nzo_id
        self.job_name = job_name
        self.status = status


async def handle_sabnzbd_webhook(
    nzo_id: str, job_name: str, status: str, db_session
) -> dict:
    """Handle SABnzbd completion webhook.

    Args:
        nzo_id: SABnzbd job ID
        job_name: Job name from SABnzbd
        status: Job status ("complete" or "failed")
        db_session: Database session

    Returns:
        Response dict with status
    """
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.models.book import Book
    from app.models.audiobook import Audiobook

    try:
        # Find download by downloader_id (which is nzo_id)
        # Eager-load book.author / audiobook.author so post-processing
        # can access them without triggering async lazy loads.
        query = (
            select(Download)
            .where(Download.downloader_id == nzo_id)
            .options(
                selectinload(Download.book).selectinload(Book.author),
                selectinload(Download.audiobook).selectinload(Audiobook.author),
            )
        )
        result = await db_session.execute(query)
        download = result.scalar_one_or_none()

        if not download:
            logger.warning(f"No download found for nzo_id: {nzo_id}")
            return {"status": "error", "message": "Download not found"}

        logger.info(f"Webhook received for download {download.id}: {nzo_id}, status={status}")

        if status == "complete":
            return await _handle_sabnzbd_complete(download, nzo_id, db_session)
        elif status == "failed":
            return await _handle_sabnzbd_failed(download, nzo_id, db_session)
        else:
            logger.warning(f"Unknown status: {status}")
            return {"status": "ok"}

    except Exception as e:
        logger.exception(f"Error handling SABnzbd webhook for {nzo_id}")
        return {"status": "error", "message": str(e)}


async def _handle_sabnzbd_complete(download: Download, nzo_id: str, db_session) -> dict:
    """Handle successful SABnzbd job completion.

    Args:
        download: Download record
        nzo_id: SABnzbd job ID
        db_session: Database session

    Returns:
        Response dict
    """
    from app.models.download import DownloadStatus

    try:
        # Update status to importing
        download.status = DownloadStatus.importing
        await db_session.flush()

        # Query SABnzbd for output path
        sab_client = SabznzbClient()
        try:
            history = await sab_client.get_history(limit=100)
            job_output = None

            for entry in history:
                if entry.nzo_id == nzo_id and entry.status == "Completed":
                    job_output = entry.storage
                    break

            if not job_output:
                # Also check queue in case it's still there
                queue = await sab_client.get_queue()
                for job in queue:
                    if job.nzo_id == nzo_id:
                        # Queue doesn't have storage path, use job filename
                        job_output = job.filename
                        break

            if not job_output:
                raise PostProcessError(f"Could not find output path for job {nzo_id}")

            logger.info(f"SABnzbd output path: {job_output}")

            # Find the actual file (SABnzbd usually outputs a directory)
            output_path = Path(job_output)
            file_to_process = _resolve_media_file(output_path)

            if not file_to_process:
                raise PostProcessError(f"No downloadable file found in {job_output}")

            logger.info(f"Processing file: {file_to_process}")

            # Process based on download type
            success = False
            if download.type == DownloadType.book:
                success = await process_ebook(download, str(file_to_process))
            elif download.type == DownloadType.audiobook:
                success = await process_audiobook(download, str(file_to_process))

            if success:
                download.status = DownloadStatus.imported
                download.completed_at = datetime.utcnow()
                download.progress = 100.0
                logger.info(f"Download {download.id} imported successfully")
                # Fire-and-forget notify audiobookshelf + Discord +
                # Obsidian. Any error is logged inside each notifier
                # and never raised — a failing notification path must
                # not fail an import that already landed on disk.
                try:
                    from app.services.audiobookshelf import notify_abs_of_import
                    await notify_abs_of_import(download)
                except Exception as e:
                    logger.warning(
                        f"abs notify raised (import still successful): {e}"
                    )
                try:
                    from app.services.notifier import notify_on_import
                    await notify_on_import(
                        download, success=True, db_session=db_session
                    )
                except Exception as e:
                    logger.warning(
                        f"notifier raised (import still successful): {e}"
                    )
                # Send-to-Kindle: ebook-only, gated on settings.kindle_send_enabled.
                # Fire-and-forget, errors swallowed inside the helper so they
                # never fail an import that already landed on disk.
                try:
                    from app.services.kindle import send_book_to_kindle
                    await send_book_to_kindle(download)
                except Exception as e:
                    logger.warning(
                        f"kindle send raised (import still successful): {e}"
                    )
            else:
                download.status = DownloadStatus.failed
                download.error_message = "Post-processing failed"
                download.completed_at = datetime.utcnow()
                # A failed import strands the linked entity in 'downloading'
                # just like a failed download — revert it so it's re-searched.
                _revert_linked_entity_to_wanted(download)
                logger.error(f"Post-processing failed for download {download.id}")
                try:
                    from app.services.notifier import notify_on_import
                    await notify_on_import(
                        download, success=False, db_session=db_session
                    )
                except Exception as e:
                    logger.warning(f"failure notifier raised: {e}")

            await db_session.flush()
            return {"status": "ok", "message": "Processed"}

        finally:
            await sab_client.close()

    except PostProcessError as e:
        download.status = DownloadStatus.failed
        download.error_message = str(e)
        download.completed_at = datetime.utcnow()
        _revert_linked_entity_to_wanted(download)
        await db_session.flush()
        logger.error(f"Post-processing error: {str(e)}")
        return {"status": "error", "message": str(e)}
    except Exception as e:
        download.status = DownloadStatus.failed
        download.error_message = str(e)
        download.completed_at = datetime.utcnow()
        _revert_linked_entity_to_wanted(download)
        await db_session.flush()
        logger.exception("Unexpected error in post-processing")
        return {"status": "error", "message": str(e)}


async def _handle_sabnzbd_failed(download: Download, nzo_id: str, db_session) -> dict:
    """Handle failed SABnzbd job.

    Args:
        download: Download record
        nzo_id: SABnzbd job ID
        db_session: Database session

    Returns:
        Response dict
    """
    from app.models.download import DownloadStatus

    try:
        # Query SABnzbd for failure reason
        sab_client = SabznzbClient()
        try:
            history = await sab_client.get_history(limit=100)
            fail_message = "Unknown error"

            for entry in history:
                if entry.nzo_id == nzo_id:
                    fail_message = entry.fail_message or "Download failed"
                    break

            download.status = DownloadStatus.failed
            download.error_message = fail_message
            # Stamp completed_at so /downloads/history (ORDER BY completed_at
            # DESC, NULLs last) orders failures alongside imports instead of
            # sinking them. Mirrors the imported path.
            download.completed_at = datetime.utcnow()
            # Re-enter the linked Book/Audiobook into the auto-search loop —
            # otherwise it's stranded in 'downloading' and never re-searched.
            _revert_linked_entity_to_wanted(download)
            await db_session.flush()

            logger.error(f"Download {download.id} failed: {fail_message}")
            return {"status": "ok", "message": "Failure recorded"}

        finally:
            await sab_client.close()

    except Exception as e:
        download.status = DownloadStatus.failed
        download.error_message = str(e)
        download.completed_at = datetime.utcnow()
        _revert_linked_entity_to_wanted(download)
        await db_session.flush()
        logger.exception("Error handling failure webhook")
        return {"status": "error", "message": str(e)}


async def handle_qbittorrent_complete(
    download: Download, content_path: str, db_session
) -> dict:
    """Handle a completed qBittorrent torrent — the seeding-safe import path.

    Mirrors _handle_sabnzbd_complete's flow (resolve file -> process ->
    flip status -> best-effort notify), but imports with
    import_mode="copy" so process_ebook/process_audiobook hardlink (or
    copy) the payload into the library instead of moving it. The torrent
    itself is never touched here — no move, no delete, no pause/remove —
    so it keeps seeding from content_path after this returns.

    Args:
        download: Download record
        content_path: qBittorrent's content_path for the torrent (a file
            or, for multi-file torrents, a directory)
        db_session: Database session

    Returns:
        Response dict
    """
    from app.models.download import DownloadStatus

    try:
        download.status = DownloadStatus.importing
        await db_session.flush()

        file_to_process = _resolve_media_file(Path(content_path))
        if not file_to_process:
            raise PostProcessError(f"No importable file found in {content_path}")

        logger.info(f"Processing torrent payload: {file_to_process}")

        success = False
        if download.type == DownloadType.book:
            success = await process_ebook(
                download, str(file_to_process), import_mode="copy"
            )
        elif download.type == DownloadType.audiobook:
            success = await process_audiobook(
                download, str(file_to_process), import_mode="copy"
            )

        if success:
            download.status = DownloadStatus.imported
            download.completed_at = datetime.utcnow()
            download.progress = 100.0
            logger.info(
                f"Download {download.id} imported successfully "
                f"(seeding preserved at {content_path})"
            )
            try:
                from app.services.audiobookshelf import notify_abs_of_import
                await notify_abs_of_import(download)
            except Exception as e:
                logger.warning(
                    f"abs notify raised (import still successful): {e}"
                )
            try:
                from app.services.notifier import notify_on_import
                await notify_on_import(
                    download, success=True, db_session=db_session
                )
            except Exception as e:
                logger.warning(
                    f"notifier raised (import still successful): {e}"
                )
            try:
                from app.services.kindle import send_book_to_kindle
                await send_book_to_kindle(download)
            except Exception as e:
                logger.warning(
                    f"kindle send raised (import still successful): {e}"
                )
        else:
            download.status = DownloadStatus.failed
            download.error_message = "Post-processing failed"
            download.completed_at = datetime.utcnow()
            _revert_linked_entity_to_wanted(download)
            logger.error(f"Post-processing failed for download {download.id}")
            try:
                from app.services.notifier import notify_on_import
                await notify_on_import(
                    download, success=False, db_session=db_session
                )
            except Exception as e:
                logger.warning(f"failure notifier raised: {e}")

        await db_session.flush()
        return {"status": "ok", "message": "Processed"}

    except PostProcessError as e:
        download.status = DownloadStatus.failed
        download.error_message = str(e)
        download.completed_at = datetime.utcnow()
        _revert_linked_entity_to_wanted(download)
        await db_session.flush()
        logger.error(f"Post-processing error: {str(e)}")
        return {"status": "error", "message": str(e)}
    except Exception as e:
        download.status = DownloadStatus.failed
        download.error_message = str(e)
        download.completed_at = datetime.utcnow()
        _revert_linked_entity_to_wanted(download)
        await db_session.flush()
        logger.exception("Unexpected error in qBittorrent post-processing")
        return {"status": "error", "message": str(e)}


async def handle_qbittorrent_failed(
    download: Download, error_message: str, db_session
) -> dict:
    """Handle a torrent qBittorrent reports as errored / missing files.

    Mirrors _handle_sabnzbd_failed: marks the Download failed and reverts
    the linked Book/Audiobook to wanted so it re-enters the search loop.
    Never touches the torrent (no delete_torrent call).

    Args:
        download: Download record
        error_message: Human-readable failure reason (e.g. the qBittorrent
            torrent state)
        db_session: Database session

    Returns:
        Response dict
    """
    from app.models.download import DownloadStatus

    download.status = DownloadStatus.failed
    download.error_message = error_message
    download.completed_at = datetime.utcnow()
    _revert_linked_entity_to_wanted(download)
    await db_session.flush()

    logger.error(f"Download {download.id} (qBittorrent) failed: {error_message}")
    return {"status": "ok", "message": "Failure recorded"}
