"""
APScheduler for periodic searches and library syncs.

search_missing (every 6 hours) walks every Book/Audiobook that is
wanted + monitored, searches the indexers, and (when
settings.auto_download_wanted is true) auto-grabs the top result.
Each action is logged to the downloads table so users can audit
what the scheduler did overnight.

sync_downloads (every 5 minutes) polls SABnzbd, looks up any
Download rows still queued / downloading / importing, and fires
the webhook handler in-process when SAB reports Completed. This
is the fallback for deployments where SAB isn't configured to
call the pageturnarr webhook directly. It also polls qBittorrent
for torrent Download rows (downloader=="qbittorrent") the same
way — but a completed torrent is imported via copy/hardlink, never
moved, so it keeps seeding from its original path.
"""
import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.audiobook import Audiobook, AudiobookStatus
from app.models.author import Author
from app.models.book import Book, BookStatus
from app.models.download import Download, DownloadStatus
from app.services.download.send_to_sab import retry_failed_downloads
from app.services.download.dispatch import (
    _client_for,
    _close_quietly,
    grab as dispatch_grab,
    retry_failed_torrents,
)
from app.services.downloaders.sabnzbd import SabznzbClient
from app.services.metadata.openlibrary import OpenLibraryClient
from app.services.postprocess import (
    handle_qbittorrent_complete,
    handle_qbittorrent_failed,
    handle_sabnzbd_webhook,
)
from app.services.scoring import sort_by_score, parse_quality
from app.services.search.nzb_search import search_indexers
from app.services.search.audiobook_search import search_audiobook_nzbs
from app.services.quality import (
    get_profile_for_book,
    get_profile_for_audiobook,
    is_cutoff_unmet,
    is_upgrade,
)
from app.routers.blocklist import get_blocked_guids, get_blocked_titles

logger = logging.getLogger("pageturnarr.scheduler")

scheduler = AsyncIOScheduler()


def _normalize_title(s: str) -> str:
    """Lowercase + collapse punctuation to single spaces + strip.

    Mirrors app.routers.blocklist._normalize_title so a release title
    compares equal to a stored Blocklist.normalized_title.
    """
    import re
    return " ".join(re.sub(r"[^a-z0-9\s]", " ", s.lower()).split())


def _title_matches(wanted_title: str, result_title: str) -> bool:
    """Crude substring match — every token of wanted must appear in result.

    Case-insensitive, ignores punctuation. Good enough to catch
    obvious mismatches without rejecting scene-release filenames.
    """
    def normalize(s: str) -> str:
        import re
        return re.sub(r"[^a-z0-9\s]", " ", s.lower())

    wanted_tokens = [t for t in normalize(wanted_title).split() if len(t) > 2]
    result_norm = normalize(result_title)
    return all(t in result_norm for t in wanted_tokens)


async def _auto_grab_books(session, wanted_books, blocked_guids, blocked_titles):
    """Search + score + auto-grab the wanted books list.

    On a successful grab the Book transitions wanted -> downloading so
    the library can tell "still searching" from "in flight". The final
    wanted -> imported transition (and path/file_size) happens in the
    post-process import path.
    """
    for book in wanted_books:
        author_name = book.author.name if book.author else ""
        try:
            results = await search_indexers(
                book_title=book.title,
                author=author_name,
                limit=5,
                session=session,
            )
        except Exception as e:
            logger.warning(
                f"search_missing: indexer search failed for book "
                f"{book.id} ({book.title}): {e}"
            )
            continue

        if not results:
            logger.info(
                f"search_missing: no results for book {book.id} "
                f"({book.title})"
            )
            continue

        # Resolve the effective quality profile for this book (its own
        # override -> author default -> global book default), then score
        # every result through it. Profile gates disallowed qualities and
        # ranks by ladder position.
        profile = await get_profile_for_book(session, book)
        scored = sort_by_score(
            results,
            book_title=book.title,
            author_name=author_name,
            blocked_guids=blocked_guids,
            blocked_titles=blocked_titles,
            profile=profile,
            current_quality=book.quality,
        )
        top_scored = next((s for s in scored if not s.blocked), None)
        if top_scored is None:
            logger.info(
                f"search_missing: {len(results)} results for book "
                f"{book.id} ({book.title}) all rejected by quality "
                f"rules; skipping"
            )
            continue
        top = top_scored.result
        logger.info(
            f"search_missing: best candidate for book {book.id} "
            f"({book.title}) is '{top.title}' score={top_scored.score:.1f} "
            f"reasons={top_scored.reasons}"
        )

        if not settings.auto_download_wanted:
            logger.info(
                f"search_missing: would auto-grab '{top.title}' for "
                f"book {book.id} ({book.title}) — auto_download_wanted "
                f"is off, skipping"
            )
            continue

        # Skip if we already have a Download row for this book that
        # is still in-flight or already imported. Avoids re-grabbing.
        existing_q = select(Download).where(
            Download.book_id == book.id,
            Download.status.in_(
                (
                    DownloadStatus.queued,
                    DownloadStatus.downloading,
                    DownloadStatus.importing,
                    DownloadStatus.imported,
                )
            ),
        )
        existing = (
            (await session.execute(existing_q)).scalar_one_or_none()
        )
        if existing is not None:
            logger.debug(
                f"search_missing: book {book.id} already has "
                f"download {existing.id} ({existing.status}); skipping"
            )
            continue

        try:
            dl = await dispatch_grab(
                session,
                top,
                book_id=book.id,
                title=top.title,
                category="books",
            )
            # We've handed the release to the downloader — reflect that on
            # the Book
            # so the UI stops showing it as plain "wanted".
            book.status = BookStatus.downloading
            logger.info(
                f"search_missing: auto-grabbed '{top.title}' for "
                f"book {book.id} ({book.title}) as download {dl.id}"
            )
        except Exception as e:
            logger.warning(
                f"search_missing: auto-grab failed for book "
                f"{book.id}: {e}"
            )


async def _auto_grab_audiobooks(
    session, wanted_audiobooks, blocked_guids, blocked_titles
):
    """Search + score + auto-grab the wanted audiobooks list.

    Reuses the audiobook NZB search/scoring path (search_audiobook_nzbs
    already returns results sorted by score desc). Applies the same
    blocklist gates the books path uses — guid match and normalized
    title match — plus a token sanity check so a bad indexer match
    doesn't grab the wrong title. On success the Audiobook transitions
    wanted -> downloading.
    """
    for ab in wanted_audiobooks:
        try:
            results = await search_audiobook_nzbs(
                ab.title, narrator=ab.narrator, limit=5, session=session
            )
        except Exception as e:
            logger.warning(
                f"search_missing: audiobook search failed for "
                f"{ab.id} ({ab.title}): {e}"
            )
            continue

        if not results:
            logger.info(
                f"search_missing: no audiobook results for {ab.id} "
                f"({ab.title})"
            )
            continue

        # Walk best-first (already score-sorted) and take the first
        # result that survives the blocklist + title sanity gates.
        top = None
        for r in results:
            if r.guid and r.guid in blocked_guids:
                continue
            if blocked_titles and _normalize_title(r.title) in blocked_titles:
                continue
            if not _title_matches(ab.title, r.title):
                continue
            top = r
            break

        if top is None:
            logger.info(
                f"search_missing: {len(results)} audiobook results for "
                f"{ab.id} ({ab.title}) all rejected by blocklist/title "
                f"rules; skipping"
            )
            continue

        logger.info(
            f"search_missing: best audiobook candidate for {ab.id} "
            f"({ab.title}) is '{top.title}' score={top.score:.1f}"
        )

        if not settings.auto_download_wanted:
            logger.info(
                f"search_missing: would auto-grab audiobook '{top.title}' "
                f"for {ab.id} ({ab.title}) — auto_download_wanted is off, "
                f"skipping"
            )
            continue

        existing_q = select(Download).where(
            Download.audiobook_id == ab.id,
            Download.status.in_(
                (
                    DownloadStatus.queued,
                    DownloadStatus.downloading,
                    DownloadStatus.importing,
                    DownloadStatus.imported,
                )
            ),
        )
        existing = (
            (await session.execute(existing_q)).scalar_one_or_none()
        )
        if existing is not None:
            logger.debug(
                f"search_missing: audiobook {ab.id} already has "
                f"download {existing.id} ({existing.status}); skipping"
            )
            continue

        try:
            dl = await dispatch_grab(
                session,
                top,
                audiobook_id=ab.id,
                title=top.title,
                category="audiobooks",
            )
            ab.status = AudiobookStatus.downloading
            logger.info(
                f"search_missing: auto-grabbed audiobook '{top.title}' for "
                f"{ab.id} ({ab.title}) as download {dl.id}"
            )
        except Exception as e:
            logger.warning(
                f"search_missing: audiobook auto-grab failed for "
                f"{ab.id}: {e}"
            )


async def search_missing():
    """Periodic search over wanted books and audiobooks."""
    logger.info(
        f"search_missing tick (auto_download={settings.auto_download_wanted})"
    )

    async with AsyncSessionLocal() as session:
        wanted_books_q = (
            select(Book)
            .where(Book.status == BookStatus.wanted, Book.monitored == True)  # noqa: E712
            .options(selectinload(Book.author))
        )
        wanted_books = (await session.execute(wanted_books_q)).scalars().all()

        wanted_audiobooks_q = (
            select(Audiobook)
            .where(
                Audiobook.status == AudiobookStatus.wanted,
                Audiobook.monitored == True,  # noqa: E712
            )
            .options(selectinload(Audiobook.author))
        )
        wanted_audiobooks = (
            (await session.execute(wanted_audiobooks_q)).scalars().all()
        )

        logger.info(
            f"search_missing: {len(wanted_books)} wanted books, "
            f"{len(wanted_audiobooks)} wanted audiobooks"
        )

        if not wanted_books and not wanted_audiobooks:
            return

        # One blocklist read shared by both the book and audiobook paths.
        blocked_guids = await get_blocked_guids(session)
        blocked_titles = await get_blocked_titles(session)

        if wanted_books:
            await _auto_grab_books(
                session, wanted_books, blocked_guids, blocked_titles
            )
        if wanted_audiobooks:
            await _auto_grab_audiobooks(
                session, wanted_audiobooks, blocked_guids, blocked_titles
            )

        await session.commit()


async def _upgrade_books(session, books, blocked_guids, blocked_titles):
    """Cutoff-unmet upgrade pass for imported books.

    For each imported book whose profile has `upgrade_allowed` AND whose
    current quality ranks below the profile cutoff, re-search and grab a
    release that is a STRICT upgrade (above current, capped at cutoff).
    The grab reuses add_nzb_to_sab; on import the existing post-process
    path overwrites the file and updates Book.quality. Respects
    auto_download_wanted — when off, candidates are only logged.
    """
    for book in books:
        profile = await get_profile_for_book(session, book)
        if not is_cutoff_unmet(profile, book.quality):
            continue

        author_name = book.author.name if book.author else ""
        try:
            results = await search_indexers(
                book_title=book.title, author=author_name, limit=5, session=session
            )
        except Exception as e:
            logger.warning(
                f"search_upgrades: search failed for book {book.id} "
                f"({book.title}): {e}"
            )
            continue
        if not results:
            continue

        scored = sort_by_score(
            results,
            book_title=book.title,
            author_name=author_name,
            blocked_guids=blocked_guids,
            blocked_titles=blocked_titles,
            profile=profile,
            current_quality=book.quality,
        )
        # Best non-blocked candidate that is a real upgrade over what we have.
        top_scored = next(
            (s for s in scored if not s.blocked and s.is_upgrade), None
        )
        if top_scored is None:
            logger.info(
                f"search_upgrades: no upgrade candidate for book {book.id} "
                f"({book.title}) — current quality '{book.quality}'"
            )
            continue
        top = top_scored.result
        logger.info(
            f"search_upgrades: upgrade candidate for book {book.id} "
            f"({book.title}) cur='{book.quality}' -> '{top_scored.quality}' "
            f"score={top_scored.score:.1f}"
        )

        if not settings.auto_download_wanted:
            logger.info(
                f"search_upgrades: would upgrade book {book.id} to "
                f"'{top.title}' — auto_download_wanted off, skipping"
            )
            continue

        # Don't stack upgrade grabs: skip if an in-flight download already
        # exists for this book.
        existing = (
            await session.execute(
                select(Download).where(
                    Download.book_id == book.id,
                    Download.status.in_(
                        (
                            DownloadStatus.queued,
                            DownloadStatus.downloading,
                            DownloadStatus.importing,
                        )
                    ),
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            logger.debug(
                f"search_upgrades: book {book.id} already has in-flight "
                f"download {existing.id}; skipping upgrade"
            )
            continue

        try:
            dl = await dispatch_grab(
                session,
                top,
                book_id=book.id,
                title=top.title,
                category="books",
            )
            # Flip back to downloading so the UI shows the in-flight upgrade
            # and the import path runs (it overwrites + updates quality).
            book.status = BookStatus.downloading
            logger.info(
                f"search_upgrades: grabbed upgrade '{top.title}' for book "
                f"{book.id} as download {dl.id}"
            )
        except Exception as e:
            logger.warning(
                f"search_upgrades: upgrade grab failed for book {book.id}: {e}"
            )


async def _upgrade_audiobooks(session, audiobooks, blocked_guids, blocked_titles):
    """Cutoff-unmet upgrade pass for imported audiobooks (mirrors books)."""
    for ab in audiobooks:
        profile = await get_profile_for_audiobook(session, ab)
        if not is_cutoff_unmet(profile, ab.quality):
            continue

        try:
            results = await search_audiobook_nzbs(
                ab.title, narrator=ab.narrator, limit=5, session=session
            )
        except Exception as e:
            logger.warning(
                f"search_upgrades: audiobook search failed for {ab.id} "
                f"({ab.title}): {e}"
            )
            continue
        if not results:
            continue

        # search_audiobook_nzbs returns score-sorted results. Walk best-first
        # and take the first that survives the blocklist/title gates AND is a
        # strict quality upgrade over what we currently have.
        chosen = None
        for r in results:
            if r.guid and r.guid in blocked_guids:
                continue
            if blocked_titles and _normalize_title(r.title) in blocked_titles:
                continue
            if not _title_matches(ab.title, r.title):
                continue
            cand_quality = parse_quality(r.title, audio=True)
            if not is_upgrade(profile, cand_quality, ab.quality):
                continue
            chosen = (r, cand_quality)
            break

        if chosen is None:
            logger.info(
                f"search_upgrades: no upgrade candidate for audiobook "
                f"{ab.id} ({ab.title}) — current quality '{ab.quality}'"
            )
            continue
        top, cand_quality = chosen
        logger.info(
            f"search_upgrades: upgrade candidate for audiobook {ab.id} "
            f"({ab.title}) cur='{ab.quality}' -> '{cand_quality}'"
        )

        if not settings.auto_download_wanted:
            logger.info(
                f"search_upgrades: would upgrade audiobook {ab.id} to "
                f"'{top.title}' — auto_download_wanted off, skipping"
            )
            continue

        existing = (
            await session.execute(
                select(Download).where(
                    Download.audiobook_id == ab.id,
                    Download.status.in_(
                        (
                            DownloadStatus.queued,
                            DownloadStatus.downloading,
                            DownloadStatus.importing,
                        )
                    ),
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            continue

        try:
            dl = await dispatch_grab(
                session,
                top,
                audiobook_id=ab.id,
                title=top.title,
                category="audiobooks",
            )
            ab.status = AudiobookStatus.downloading
            logger.info(
                f"search_upgrades: grabbed upgrade '{top.title}' for "
                f"audiobook {ab.id} as download {dl.id}"
            )
        except Exception as e:
            logger.warning(
                f"search_upgrades: upgrade grab failed for audiobook "
                f"{ab.id}: {e}"
            )


async def search_upgrades():
    """Periodic upgrade pass over IMPORTED, monitored items (cutoff unmet).

    Distinct from search_missing (which handles `wanted` items). This walks
    `imported` books/audiobooks, and for any whose current on-disk quality
    is below its profile cutoff — with upgrade_allowed on — grabs a better
    release. Gated by auto_download_wanted just like the missing path.
    """
    logger.info(
        f"search_upgrades tick (auto_download={settings.auto_download_wanted})"
    )
    async with AsyncSessionLocal() as session:
        books_q = (
            select(Book)
            .where(
                Book.status == BookStatus.imported,
                Book.monitored == True,  # noqa: E712
            )
            .options(selectinload(Book.author))
        )
        books = (await session.execute(books_q)).scalars().all()

        ab_q = (
            select(Audiobook)
            .where(
                Audiobook.status == AudiobookStatus.imported,
                Audiobook.monitored == True,  # noqa: E712
            )
            .options(selectinload(Audiobook.author))
        )
        audiobooks = (await session.execute(ab_q)).scalars().all()

        if not books and not audiobooks:
            return

        blocked_guids = await get_blocked_guids(session)
        blocked_titles = await get_blocked_titles(session)

        if books:
            await _upgrade_books(session, books, blocked_guids, blocked_titles)
        if audiobooks:
            await _upgrade_audiobooks(
                session, audiobooks, blocked_guids, blocked_titles
            )

        await session.commit()


async def sync_monitored_authors():
    """Daily tick: pull fresh bibliographies for every monitored author.

    Walks authors with monitored=true AND openlibrary_id set, fetches
    their OpenLibrary works list, and creates Book and/or Audiobook
    rows for any title that doesn't already exist under that author.
    Whether books or audiobooks (or both) get seeded is controlled
    by Author.monitor_media_types (comma-separated). New rows land as
    `wanted` + `monitored`, which means the next search_missing tick
    will pick them up.

    Skips authors synced within the last 20 hours so a restart
    doesn't cause duplicate work.
    """
    logger.info("sync_monitored_authors tick")

    cutoff = datetime.utcnow() - timedelta(hours=20)

    async with AsyncSessionLocal() as session:
        q = select(Author).where(
            Author.monitored == True,  # noqa: E712
            Author.openlibrary_id.is_not(None),
        )
        authors = (await session.execute(q)).scalars().all()

        if not authors:
            logger.info("sync_monitored_authors: no monitored authors with OLID")
            return

        ol = OpenLibraryClient()
        try:
            total_added_books = 0
            total_added_audiobooks = 0
            for author in authors:
                if author.last_synced_at and author.last_synced_at > cutoff:
                    logger.debug(
                        f"sync_monitored_authors: skipping "
                        f"{author.name} (synced {author.last_synced_at})"
                    )
                    continue

                try:
                    works = await ol.fetch_bibliography(
                        author.openlibrary_id, limit=500
                    )
                except Exception as e:
                    logger.warning(
                        f"sync_monitored_authors: fetch failed for "
                        f"{author.name}: {e}"
                    )
                    continue

                media_types = [
                    t.strip().lower()
                    for t in (author.monitor_media_types or "books").split(",")
                    if t.strip()
                ]
                seed_books = "books" in media_types
                seed_audiobooks = "audiobooks" in media_types

                existing_book_titles: set[str] = set()
                if seed_books:
                    rows = (
                        await session.execute(
                            select(Book).where(Book.author_id == author.id)
                        )
                    ).scalars().all()
                    existing_book_titles = {
                        (b.title or "").strip().lower() for b in rows
                    }

                existing_audiobook_titles: set[str] = set()
                if seed_audiobooks:
                    rows = (
                        await session.execute(
                            select(Audiobook).where(
                                Audiobook.author_id == author.id
                            )
                        )
                    ).scalars().all()
                    existing_audiobook_titles = {
                        (a.title or "").strip().lower() for a in rows
                    }

                added_books = 0
                added_audiobooks = 0
                for work in works:
                    title = (work.get("title") or "").strip()
                    if not title:
                        continue
                    tl = title.lower()
                    covers = work.get("covers") or []
                    cover_url = (
                        f"https://covers.openlibrary.org/b/id/{covers[0]}-L.jpg"
                        if covers
                        else None
                    )

                    if seed_books and tl not in existing_book_titles:
                        session.add(
                            Book(
                                title=title,
                                author_id=author.id,
                                cover_url=cover_url,
                                status=BookStatus.wanted,
                                monitored=True,
                            )
                        )
                        existing_book_titles.add(tl)
                        added_books += 1

                    if seed_audiobooks and tl not in existing_audiobook_titles:
                        session.add(
                            Audiobook(
                                title=title,
                                author_id=author.id,
                                cover_url=cover_url,
                                status=AudiobookStatus.wanted,
                                monitored=True,
                            )
                        )
                        existing_audiobook_titles.add(tl)
                        added_audiobooks += 1

                author.last_synced_at = datetime.utcnow()
                total_added_books += added_books
                total_added_audiobooks += added_audiobooks
                if added_books or added_audiobooks:
                    logger.info(
                        f"sync_monitored_authors: {author.name} "
                        f"added {added_books} book(s), "
                        f"{added_audiobooks} audiobook(s)"
                    )

            await session.commit()
            logger.info(
                f"sync_monitored_authors: done, total new "
                f"books={total_added_books}, audiobooks={total_added_audiobooks}"
            )
        finally:
            await ol.close()


async def sync_import_lists():
    """Daily tick: sync every enabled import list into the library.

    Each enabled ImportList is resolved through its source (OpenLibrary
    list/subject, or another PageTurnarr instance) and any new works are
    added as wanted + monitored, respecting the list's auto_add, monitor
    level, quality profile, and the exclusion table. A flaky source is
    captured per-list (last_sync_status) and never aborts the sweep.
    """
    logger.info("sync_import_lists tick")
    from app.services.import_lists import sync_all_import_lists

    async with AsyncSessionLocal() as session:
        try:
            results = await sync_all_import_lists(session)
            await session.commit()
            if results:
                added = sum(
                    r["added_books"] + r["added_audiobooks"] for r in results
                )
                logger.info(
                    f"sync_import_lists: {len(results)} list(s), {added} item(s) added"
                )
        except Exception as e:
            await session.rollback()
            logger.warning(f"sync_import_lists failed: {e}")


def _parse_timeleft(timeleft: str) -> int | None:
    """Parse SAB's ``timeleft`` ("H:MM:SS" / "MM:SS" / "SS") into seconds.

    Returns None when empty/unparseable. SAB shows "0:00:00" for an
    idle/near-done slot, which parses to 0 (a valid ETA).
    """
    if not timeleft:
        return None
    parts = timeleft.strip().split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    seconds = 0
    for n in nums:
        seconds = seconds * 60 + n
    return seconds


# qBittorrent torrent.state values that mean "done seeding-side, ready
# to import" — progress must also be >= 1.0. Anything else in-flight
# (downloading, metaDL, stalledDL, checkingDL, allocating, forcedDL,
# queuedDL, pausedDL, moving, ...) is treated as still-downloading.
# One merged vocabulary keeps the torrent sync loop client-agnostic:
# qBittorrent reports mixed-case states, Deluge lowercase. Both clients
# normalize progress to 0..1, so the >= 1.0 guard disambiguates Deluge's
# pre-download "queued"/"paused" from their post-completion forms.
_TORRENT_COMPLETE_STATES = {
    "uploading",
    "stalledUP",
    "pausedUP",
    "queuedUP",
    "forcedUP",
    "seeding",
    "paused",
    "queued",
}
# Terminal failure states — mirrors SAB's "failed" transition.
_TORRENT_FAILED_STATES = {"error", "missingFiles", "missingfiles"}


def _torrent_is_complete(torrent) -> bool:
    return torrent.progress >= 1.0 and torrent.state in _TORRENT_COMPLETE_STATES


async def _sync_qbittorrent_downloads(session) -> None:
    """Poll qBittorrent for in-flight torrent Download rows.

    Mirrors the SAB pass in sync_downloads above, but a completed
    torrent is imported via handle_qbittorrent_complete, which uses
    import_mode="copy" (hardlink, falling back to a real copy) so the
    payload is never moved or deleted — the torrent keeps seeding from
    its original content_path.
    """
    in_flight_statuses = (
        DownloadStatus.queued,
        DownloadStatus.downloading,
        DownloadStatus.importing,
    )
    pending = (
        await session.execute(
            select(Download)
            .options(
                # The import/revert paths traverse download.book.author /
                # download.audiobook.author — eager-load them exactly like
                # the SAB webhook query does, or the async session raises
                # greenlet_spawn on the first lazy access and poisons the
                # whole tick.
                selectinload(Download.book).selectinload(Book.author),
                selectinload(Download.audiobook).selectinload(Audiobook.author),
            )
            .where(
                Download.status.in_(in_flight_statuses),
                Download.downloader.in_(("qbittorrent", "deluge")),
                Download.downloader_id.is_not(None),
            )
        )
    ).scalars().all()

    if not pending:
        return

    by_hash = {}
    for downloader_name in ("qbittorrent", "deluge"):
        rows = [d for d in pending if d.downloader == downloader_name]
        if not rows:
            continue
        client = _client_for(downloader_name)
        if client is None:
            # Rows exist but their client is no longer configured; leave
            # them queued — retry_failed_torrents owns re-sending.
            continue
        logger.info(
            f"sync_downloads: {len(rows)} {downloader_name} download(s) to check"
        )
        try:
            torrents = await client.get_torrents(
                hashes=[d.downloader_id for d in rows]
            )
        except Exception as e:
            logger.warning(f"sync_downloads: {downloader_name} poll failed: {e}")
            continue
        finally:
            await _close_quietly(client)
        by_hash.update({t.hash: t for t in torrents})

    for download in pending:
        torrent = by_hash.get(download.downloader_id)
        if torrent is None:
            continue  # not seen yet, or no longer in qBittorrent

        download.progress = torrent.progress * 100
        download.eta_seconds = torrent.eta

        if torrent.state in _TORRENT_FAILED_STATES:
            logger.info(
                f"sync_downloads: qBittorrent torrent failed for "
                f"download {download.id} ({download.downloader_id}): "
                f"{torrent.state}"
            )
            await handle_qbittorrent_failed(
                download,
                error_message=f"qBittorrent state: {torrent.state}",
                db_session=session,
            )
        elif _torrent_is_complete(torrent):
            logger.info(
                f"sync_downloads: qBittorrent torrent complete for "
                f"download {download.id} ({download.downloader_id})"
            )
            result = await handle_qbittorrent_complete(
                download, torrent.content_path, db_session=session
            )
            logger.info(f"sync_downloads: result={result}")
        elif download.status == DownloadStatus.queued:
            download.status = DownloadStatus.downloading


async def sync_downloads():
    """Poll SAB + qBittorrent, write live progress, import on completion.

    Two SAB reads per tick:
    - the *queue*  → live progress/speed/eta for in-flight downloads
    - the *history* → terminal completed/failed transitions

    Previously only history was consulted, so Download.progress /
    download_speed / eta_seconds never moved off their defaults and
    /downloads/active always showed 0%. Now the queue drives those
    fields, and a slot that's actively downloading also flips the
    Download status queued -> downloading.

    After the SAB pass, qBittorrent torrent Download rows are polled the
    same way via _sync_qbittorrent_downloads — see that function for why
    completed torrents are copied/hardlinked instead of moved.
    """
    logger.debug("sync_downloads tick")

    sab = SabznzbClient()
    queue_jobs: list = []
    queue_speed_bytes = 0.0
    try:
        queue_jobs, queue_speed_bytes = await sab.get_queue_with_speed()
    except Exception as e:
        # Queue is best-effort live data — log and keep going so the
        # history-driven completion path still runs.
        logger.warning(f"sync_downloads: SAB queue fetch failed: {e}")

    history: list = []
    try:
        history = await sab.get_history(limit=100)
    except Exception as e:
        # SAB being down/unconfigured must NOT abort the tick — the
        # torrent pass below still has to run (torrent-only deployments
        # have no SAB at all). SAB rows simply no-op against empty maps.
        logger.warning(f"sync_downloads: SAB history fetch failed: {e}")

    # nzo_id → SabHistory / SabJob
    sab_by_nzo = {h.nzo_id: h for h in history}
    queue_by_nzo = {j.nzo_id: j for j in queue_jobs}

    in_flight_statuses = (
        DownloadStatus.queued,
        DownloadStatus.downloading,
        DownloadStatus.importing,
    )

    async with AsyncSessionLocal() as session:
        pending = (
            await session.execute(
                select(Download).where(
                    Download.status.in_(in_flight_statuses),
                    Download.downloader_id.is_not(None),
                )
            )
        ).scalars().all()

        if pending:
            logger.info(f"sync_downloads: {len(pending)} download(s) to check")

            for download in pending:
                # ── Live progress from the queue ────────────────────
                job = queue_by_nzo.get(download.downloader_id)
                if job is not None:
                    download.progress = job.percentage
                    download.eta_seconds = _parse_timeleft(job.timeleft)
                    job_status = (job.status or "").lower()
                    # SAB only meaningfully moves bytes for the actively
                    # downloading slot; attribute the aggregate speed there.
                    if job_status == "downloading":
                        download.download_speed = queue_speed_bytes
                        if download.status == DownloadStatus.queued:
                            download.status = DownloadStatus.downloading
                    else:
                        # paused / queued / fetching — no live rate
                        download.download_speed = None

                # ── Terminal transitions from history ───────────────
                sab_entry = sab_by_nzo.get(download.downloader_id)
                if sab_entry is None:
                    continue  # still in queue, or too old for history window

                sab_status = (sab_entry.status or "").lower()
                if sab_status == "completed":
                    logger.info(
                        f"sync_downloads: firing complete webhook for "
                        f"download {download.id} ({download.downloader_id})"
                    )
                    result = await handle_sabnzbd_webhook(
                        nzo_id=download.downloader_id,
                        job_name=sab_entry.name,
                        status="complete",
                        db_session=session,
                    )
                    logger.info(f"sync_downloads: result={result}")
                elif sab_status == "failed":
                    logger.info(
                        f"sync_downloads: firing failed webhook for "
                        f"download {download.id} ({download.downloader_id})"
                    )
                    await handle_sabnzbd_webhook(
                        nzo_id=download.downloader_id,
                        job_name=sab_entry.name,
                        status="failed",
                        db_session=session,
                    )

        await _sync_qbittorrent_downloads(session)

        await session.commit()

    await sab.close()


async def retry_pending_downloads():
    """Re-send downloads that failed to reach SAB (downloader_id is null).

    add_nzb_to_sab() always creates the Download row even when SAB is
    offline, leaving it queued with downloader_id=None. Without a
    scheduled retry those rows would sit forever. This tick re-attempts
    the SAB add using the real stored nzb_url so SAB-offline grabs
    eventually land once SAB is back.
    """
    logger.debug("retry_pending_downloads tick")
    async with AsyncSessionLocal() as session:
        try:
            count = await retry_failed_downloads(session)
            if count:
                logger.info(
                    f"retry_pending_downloads: re-sent {count} download(s) to SAB"
                )
        except Exception as e:
            logger.warning(f"retry_pending_downloads failed: {e}")

        # Torrent rows that never reached qBittorrent/Deluge get the same
        # retry treatment (separate session commit path in the sibling).
        try:
            t_count = await retry_failed_torrents(session)
            if t_count:
                logger.info(
                    f"retry_pending_downloads: re-sent {t_count} torrent(s)"
                )
        except Exception as e:
            logger.warning(f"retry_pending_downloads (torrents) failed: {e}")


def start_scheduler():
    if getattr(scheduler, "running", False):
        logger.warning("start_scheduler called twice — ignoring")
        return
    scheduler.add_job(search_missing, "interval", hours=6)
    # Upgrade pass runs on the same cadence as search_missing but offset so
    # the two don't hammer indexers simultaneously on startup.
    scheduler.add_job(search_upgrades, "interval", hours=6)
    scheduler.add_job(sync_downloads, "interval", minutes=5)
    scheduler.add_job(retry_pending_downloads, "interval", minutes=10)
    scheduler.add_job(sync_monitored_authors, "interval", hours=24)
    scheduler.add_job(sync_import_lists, "interval", hours=24)
    scheduler.start()


def stop_scheduler():
    scheduler.shutdown()
