"""
Tests for the Phase-1 "make it work" fixes.

Covers, one section per fix:
  1. Book/Audiobook status lifecycle (import sets path/file_size + imported)
  2. Live download progress (queue parsing + sync_downloads writes fields)
  3. Audiobook metadata search no longer hits the dead Audnexus /books route
  4. Audiobook auto-acquisition wired into search_missing
  5. Retry path scheduled + uses the real stored NZB URL
  6. Blocklist enforced by normalized title in the scorer
  7. Ebook metadata embedding degrades gracefully when calibre is absent
"""
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.audiobook import Audiobook, AudiobookStatus
from app.models.author import Author
from app.models.book import Book, BookStatus
from app.models.download import Download, DownloadStatus, DownloadType


# ─────────────────────────────────────────────────────────────────────
# Shared in-memory DB fixtures
# ─────────────────────────────────────────────────────────────────────
@pytest.fixture
async def session():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        echo=False,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Local = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Local() as s:
        yield s
        await s.close()
    await engine.dispose()


@pytest.fixture
async def author(session: AsyncSession):
    a = Author(name="Brandon Sanderson")
    session.add(a)
    await session.flush()
    await session.refresh(a)
    return a


# ═════════════════════════════════════════════════════════════════════
# Fix 1 — status lifecycle
# ═════════════════════════════════════════════════════════════════════
class TestStatusLifecycle:
    @pytest.mark.asyncio
    async def test_import_promotes_book_and_sets_path_and_size(self, author):
        """process_ebook flips Book wanted->imported and sets path/file_size."""
        from app.services.postprocess import process_ebook

        book = Book(title="Mistborn", author_id=author.id, status=BookStatus.downloading)
        download = Mock(spec=Download)
        download.id = 1
        download.type = DownloadType.book
        download.title = "Mistborn"
        download.book = book
        download.audiobook = None
        download.output_path = None

        # Give the linked book a real author object for path building.
        book.author = author

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "mistborn.epub"
            src.write_text("x" * 4242)  # known byte length
            with patch("app.config.settings.books_root", tmp):
                # Skip the calibre embed entirely for this test.
                with patch(
                    "app.services.postprocess._embed_ebook_metadata",
                    new_callable=AsyncMock,
                    return_value=True,
                ):
                    ok = await process_ebook(download, str(src))

        assert ok is True
        assert book.status == BookStatus.imported
        assert book.path is not None
        assert "Mistborn" in book.path
        assert book.file_size == 4242

    @pytest.mark.asyncio
    async def test_import_promotes_audiobook_sets_path_size_format(self, author):
        """process_audiobook flips Audiobook->imported, sets path/size/format."""
        from app.services.postprocess import process_audiobook

        ab = Audiobook(
            title="The Way of Kings",
            author_id=author.id,
            status=AudiobookStatus.downloading,
        )
        ab.author = author
        ab.narrator = "Michael Kramer"
        ab.publisher = "Stormlight"

        download = Mock(spec=Download)
        download.id = 2
        download.type = DownloadType.audiobook
        download.title = "The Way of Kings"
        download.book = None
        download.audiobook = ab
        download.output_path = None

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "wok.m4b"
            src.write_bytes(b"y" * 999)
            with patch("app.config.settings.audiobooks_root", tmp):
                with patch(
                    "app.services.postprocess._tag_audiobook",
                    new_callable=AsyncMock,
                    return_value=True,
                ):
                    ok = await process_audiobook(download, str(src))

        assert ok is True
        assert ab.status == AudiobookStatus.imported
        assert ab.path is not None
        assert ab.file_size == 999
        assert ab.format == "m4b"

    @pytest.mark.asyncio
    async def test_grab_book_transitions_wanted_to_downloading(self, session, author):
        """POST grab moves a wanted book to downloading."""
        from app.routers.books import grab_book, NzbGrabRequest

        book = Book(title="Elantris", author_id=author.id, status=BookStatus.wanted)
        session.add(book)
        await session.flush()
        await session.refresh(book)

        with patch("app.services.download.send_to_sab.SabznzbClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.add_nzb_url.return_value = "nzo_1"
            mock_client.close = AsyncMock()
            mock_cls.return_value = mock_client

            await grab_book(
                book.id,
                NzbGrabRequest(nzb_url="http://x/e.nzb", title="Elantris"),
                category="books",
                db=session,
            )

        await session.refresh(book)
        assert book.status == BookStatus.downloading


# ═════════════════════════════════════════════════════════════════════
# Fix 2 — live download progress
# ═════════════════════════════════════════════════════════════════════
class TestLiveProgress:
    def test_parse_timeleft(self):
        from app.services.scheduler import _parse_timeleft

        assert _parse_timeleft("0:10:30") == 630
        assert _parse_timeleft("1:00:00") == 3600
        assert _parse_timeleft("00:45") == 45
        assert _parse_timeleft("0:00:00") == 0
        assert _parse_timeleft("") is None
        assert _parse_timeleft("garbage") is None

    def test_queue_payload_speed_parsing(self):
        from app.services.downloaders.sabnzbd import SabznzbClient

        queue = {
            "kbpersec": "2048.0",  # 2048 KB/s
            "slots": [
                {
                    "nzo_id": "nzo_a",
                    "filename": "Book A",
                    "status": "Downloading",
                    "mb": "100",
                    "mbleft": "40",
                    "percentage": "60",
                    "timeleft": "0:00:20",
                }
            ],
        }
        jobs, speed = SabznzbClient._parse_queue_payload(queue)
        assert speed == 2048.0 * 1024
        assert len(jobs) == 1
        assert jobs[0].percentage == 60.0
        assert jobs[0].status == "Downloading"

    def test_queue_payload_handles_missing_speed(self):
        from app.services.downloaders.sabnzbd import SabznzbClient

        jobs, speed = SabznzbClient._parse_queue_payload({"slots": []})
        assert jobs == []
        assert speed == 0.0

    @pytest.mark.asyncio
    async def test_sync_downloads_writes_progress(self, session, author):
        """sync_downloads pulls the queue and writes progress/speed/eta."""
        import app.services.scheduler as sched
        from app.services.downloaders.sabnzbd import SabJob

        book = Book(title="Warbreaker", author_id=author.id, status=BookStatus.downloading)
        session.add(book)
        await session.flush()

        dl = Download(
            type=DownloadType.book,
            book_id=book.id,
            title="Warbreaker",
            status=DownloadStatus.queued,
            downloader="sabnzbd",
            downloader_id="nzo_live",
            progress=0.0,
        )
        session.add(dl)
        await session.flush()
        await session.refresh(dl)

        active_job = SabJob(
            nzo_id="nzo_live",
            filename="Warbreaker",
            status="Downloading",
            mb_size=100.0,
            mb_left=25.0,
            percentage=75.0,
            timeleft="0:01:00",
            avg_age="1h",
            cat="books",
        )

        fake_sab = AsyncMock()
        fake_sab.get_queue_with_speed.return_value = ([active_job], 1024.0 * 1024)
        fake_sab.get_history.return_value = []  # nothing terminal
        fake_sab.close = AsyncMock()

        # Patch the SAB client and bind sync_downloads to our test session.
        with patch.object(sched, "SabznzbClient", return_value=fake_sab):
            with patch.object(sched, "AsyncSessionLocal", _session_factory(session)):
                await sched.sync_downloads()

        await session.refresh(dl)
        assert dl.progress == 75.0
        assert dl.eta_seconds == 60
        assert dl.download_speed == 1024.0 * 1024
        # queued -> downloading because the slot is actively downloading
        assert dl.status == DownloadStatus.downloading


# ═════════════════════════════════════════════════════════════════════
# Fix 3 — audiobook metadata search
# ═════════════════════════════════════════════════════════════════════
class TestAudiobookSearch:
    @pytest.mark.asyncio
    async def test_search_audiobooks_makes_no_http_call(self):
        """The dead Audnexus /books route must never be hit anymore."""
        from app.services.metadata.audible import AudibleClient

        client = AudibleClient()
        # Spy on the underlying httpx client — it must not be used.
        spy = AsyncMock()
        with patch.object(client, "_get_client", return_value=spy):
            results = await client.search_audiobooks("dune", limit=5)

        assert results == []
        spy.get.assert_not_called()

    @pytest.mark.asyncio
    async def test_router_falls_back_to_openlibrary(self):
        """With Audnexus returning [], the router uses OpenLibrary/Google."""
        from app.routers import search as search_router
        from app.schemas.responses import SearchResult

        ol_hit = SearchResult(
            source="openlibrary", external_id="OL1", title="Dune", author="Frank Herbert"
        )
        with patch.object(
            search_router._audible,
            "search_audiobooks",
            new_callable=AsyncMock,
            return_value=[],
        ):
            with patch.object(
                search_router._ol,
                "search_books",
                new_callable=AsyncMock,
                return_value=[ol_hit],
            ):
                out = await search_router.search_audiobooks(
                    q="dune", source="all", limit=10
                )

        assert any(r.title == "Dune" for r in out)


# ═════════════════════════════════════════════════════════════════════
# Fix 4 — audiobook auto-acquisition
# ═════════════════════════════════════════════════════════════════════
class TestAudiobookAutoGrab:
    @pytest.mark.asyncio
    async def test_search_missing_grabs_wanted_audiobook(self, session, author):
        """A wanted+monitored audiobook is searched, scored, and grabbed."""
        import app.services.scheduler as sched
        from app.services.search.audiobook_search import AudiobookNzbResult

        ab = Audiobook(
            title="Skyward",
            author_id=author.id,
            status=AudiobookStatus.wanted,
            monitored=True,
        )
        ab.author = author
        session.add(ab)
        await session.flush()
        await session.refresh(ab)

        fake_result = AudiobookNzbResult(
            title="Skyward by Brandon Sanderson [M4B]",
            guid="g-sky",
            link="http://x/sky.nzb",
            size=500_000_000,
            indexer="NZBgeek",
            grabs=12,
            nzb_url="http://x/sky.nzb",
            category="3030",
            score=18.0,
        )

        grabbed = {}

        async def fake_add(db, result, book_id=None, audiobook_id=None, title="", category=""):
            grabbed["nzb_url"] = result.nzb_url
            grabbed["audiobook_id"] = audiobook_id
            grabbed["category"] = category
            d = Download(
                type=DownloadType.audiobook,
                audiobook_id=audiobook_id,
                title=title,
                status=DownloadStatus.queued,
                downloader="sabnzbd",
            )
            db.add(d)
            await db.flush()
            await db.refresh(d)
            return d

        with patch.object(sched.settings, "auto_download_wanted", True):
            with patch.object(
                sched,
                "search_audiobook_nzbs",
                new_callable=AsyncMock,
                return_value=[fake_result],
            ):
                with patch.object(sched, "dispatch_grab", side_effect=fake_add):
                    with patch.object(
                        sched, "AsyncSessionLocal", _session_factory(session)
                    ):
                        await sched.search_missing()

        await session.refresh(ab)
        assert grabbed["audiobook_id"] == ab.id
        assert grabbed["category"] == "audiobooks"
        assert grabbed["nzb_url"] == "http://x/sky.nzb"
        assert ab.status == AudiobookStatus.downloading

    @pytest.mark.asyncio
    async def test_audiobook_blocklisted_title_is_skipped(self, session, author):
        """A wanted audiobook whose only result is blocklisted isn't grabbed."""
        import app.services.scheduler as sched
        from app.services.search.audiobook_search import AudiobookNzbResult

        ab = Audiobook(
            title="Skyward",
            author_id=author.id,
            status=AudiobookStatus.wanted,
            monitored=True,
        )
        ab.author = author
        session.add(ab)
        await session.flush()

        bad = AudiobookNzbResult(
            title="Skyward",
            guid="g-bad",
            link="http://x/bad.nzb",
            size=500_000_000,
            indexer="NZBgeek",
            grabs=1,
            nzb_url="http://x/bad.nzb",
            category="3030",
            score=10.0,
        )

        called = {"add": False}

        async def fake_add(*a, **k):
            called["add"] = True

        with patch.object(sched.settings, "auto_download_wanted", True):
            with patch.object(
                sched,
                "search_audiobook_nzbs",
                new_callable=AsyncMock,
                return_value=[bad],
            ):
                # Normalized "skyward" is on the blocklist.
                with patch.object(
                    sched,
                    "get_blocked_titles",
                    new_callable=AsyncMock,
                    return_value={"skyward"},
                ):
                    with patch.object(
                        sched, "get_blocked_guids", new_callable=AsyncMock, return_value=set()
                    ):
                        with patch.object(sched, "dispatch_grab", side_effect=fake_add):
                            with patch.object(
                                sched, "AsyncSessionLocal", _session_factory(session)
                            ):
                                await sched.search_missing()

        assert called["add"] is False


# ═════════════════════════════════════════════════════════════════════
# Fix 5 — retry path scheduled
# ═════════════════════════════════════════════════════════════════════
class TestRetryScheduling:
    def test_retry_job_registered(self):
        """start_scheduler registers retry_pending_downloads on an interval."""
        import app.services.scheduler as sched

        added = []

        class FakeScheduler:
            def add_job(self, func, *a, **k):
                added.append(func.__name__)

            def start(self):
                pass

        with patch.object(sched, "scheduler", FakeScheduler()):
            sched.start_scheduler()

        assert "retry_pending_downloads" in added

    @pytest.mark.asyncio
    async def test_retry_pending_downloads_wrapper(self, session, author):
        """The scheduler wrapper opens a session and retries pending rows."""
        import app.services.scheduler as sched

        book = Book(title="Stormlight", author_id=author.id, status=BookStatus.downloading)
        session.add(book)
        await session.flush()
        dl = Download(
            type=DownloadType.book,
            book_id=book.id,
            title="Stormlight",
            nzb_url="http://x/storm.nzb",
            status=DownloadStatus.queued,
            downloader="sabnzbd",
            downloader_id=None,
        )
        session.add(dl)
        await session.flush()
        await session.refresh(dl)

        with patch("app.services.download.send_to_sab.SabznzbClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.add_nzb_url.return_value = "nzo_back_online"
            mock_client.close = AsyncMock()
            mock_cls.return_value = mock_client
            with patch.object(sched, "AsyncSessionLocal", _session_factory(session)):
                await sched.retry_pending_downloads()

        await session.refresh(dl)
        assert dl.downloader_id == "nzo_back_online"


# ═════════════════════════════════════════════════════════════════════
# Fix 6 — blocklist by title in the scorer
# ═════════════════════════════════════════════════════════════════════
class TestBlocklistByTitle:
    def _result(self, title, guid="g1"):
        r = MagicMock()
        r.title = title
        r.guid = guid
        r.size = 2 * 1024 * 1024  # 2MB — inside the size window
        r.grabs = 5
        r.nzb_url = "http://x/r.nzb"
        return r

    def test_blocked_title_rejected(self):
        from app.services.scoring import score_book_release

        res = self._result("Mistborn The Final Empire EPUB", guid="not-blocked")
        scored = score_book_release(
            res,
            book_title="Mistborn The Final Empire",
            blocked_titles={"mistborn the final empire epub"},
        )
        assert scored.blocked is True
        assert scored.score == float("-inf")
        assert any("title" in label for label, _ in scored.reasons)

    def test_unblocked_title_passes(self):
        from app.services.scoring import score_book_release

        res = self._result("Mistborn The Final Empire EPUB", guid="ok")
        scored = score_book_release(
            res,
            book_title="Mistborn The Final Empire",
            blocked_titles={"some other release"},
        )
        assert scored.blocked is False
        assert scored.score > 0

    def test_sort_by_score_threads_blocked_titles(self):
        from app.services.scoring import sort_by_score

        good = self._result("Elantris EPUB", guid="good")
        bad = self._result("Elantris EPUB", guid="bad")
        # Block by title hits BOTH (same normalized title) — everything blocked.
        scored = sort_by_score(
            [good, bad],
            book_title="Elantris",
            blocked_titles={"elantris epub"},
        )
        assert all(s.blocked for s in scored)


# ═════════════════════════════════════════════════════════════════════
# Fix 7 — ebook metadata embedding (graceful skip)
# ═════════════════════════════════════════════════════════════════════
class TestEbookMetadataEmbed:
    @pytest.mark.asyncio
    async def test_embed_skips_when_calibre_absent(self, author):
        """ebook-meta missing => returns True (skip), import not failed."""
        from app.services.postprocess import _embed_ebook_metadata

        book = Book(title="Oathbringer", author_id=author.id)
        book.author = author
        download = Mock(spec=Download)
        download.title = "Oathbringer"
        download.book = book

        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "oath.epub"
            f.write_text("data")
            with patch("shutil.which", return_value=None):
                ok = await _embed_ebook_metadata(download, f)
        assert ok is True

    @pytest.mark.asyncio
    async def test_embed_invokes_ebook_meta_when_present(self, author):
        """When the binary exists, it's invoked with title + authors."""
        from app.services.postprocess import _embed_ebook_metadata

        book = Book(title="Oathbringer", author_id=author.id)
        book.author = author
        download = Mock(spec=Download)
        download.title = "Oathbringer"
        download.book = book

        proc = AsyncMock()
        proc.communicate.return_value = (b"", b"")
        proc.returncode = 0

        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "oath.epub"
            f.write_text("data")
            with patch("shutil.which", return_value="/usr/bin/ebook-meta"):
                with patch(
                    "asyncio.create_subprocess_exec",
                    new_callable=AsyncMock,
                    return_value=proc,
                ) as mock_exec:
                    ok = await _embed_ebook_metadata(download, f)

        assert ok is True
        # Confirm we passed the title + author through to the CLI.
        args = mock_exec.call_args[0]
        assert "--title" in args
        assert "Oathbringer" in args
        assert "--authors" in args
        assert "Brandon Sanderson" in args


# ═════════════════════════════════════════════════════════════════════
# Adversarial-review fixes (2026-06-12)
# ═════════════════════════════════════════════════════════════════════


# ── Fix A — nzb_url column migration on an existing table ────────────
class TestEnsureColumnsMigration:
    """`init_db` must backfill `downloads.nzb_url` on a pre-existing table.

    The production DB already had a `downloads` table from before the
    column shipped. `Base.metadata.create_all` never ALTERs an existing
    table, so without an explicit ensure-columns step every Download
    insert/select raises 'no such column: downloads.nzb_url'. This builds
    that legacy table (no nzb_url) and asserts the ensure step adds it.
    """

    @pytest.mark.asyncio
    async def test_ensure_adds_missing_nzb_url_column(self):
        from sqlalchemy import text
        from app.database import _ensure_columns_sync

        engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            poolclass=StaticPool,
            echo=False,
        )

        def _has_nzb_url(conn) -> bool:
            rows = conn.execute(text("PRAGMA table_info(downloads)")).fetchall()
            return any(r[1] == "nzb_url" for r in rows)

        async with engine.begin() as conn:
            # Build a legacy `downloads` table WITHOUT nzb_url — mimics the
            # bind-mounted prod DB created before the column existed.
            await conn.run_sync(
                lambda c: c.execute(
                    text(
                        "CREATE TABLE downloads ("
                        "id INTEGER PRIMARY KEY, "
                        "title VARCHAR(1000), "
                        "status VARCHAR(50)"
                        ")"
                    )
                )
            )
            assert (await conn.run_sync(_has_nzb_url)) is False

            # Run the ensure step — it should ALTER in the missing column.
            await conn.run_sync(_ensure_columns_sync)
            assert (await conn.run_sync(_has_nzb_url)) is True

            # Idempotent: a second run is a no-op (no duplicate-column error).
            await conn.run_sync(_ensure_columns_sync)
            assert (await conn.run_sync(_has_nzb_url)) is True

        await engine.dispose()

    @pytest.mark.asyncio
    async def test_init_db_yields_usable_nzb_url_column(self, author):
        """End-to-end: after the ensure step a Download with nzb_url round-trips."""
        from sqlalchemy import select, text
        from app.database import _ensure_columns_sync

        engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            poolclass=StaticPool,
            echo=False,
        )
        # Legacy table without nzb_url, plus the FK targets the Download needs.
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(
                lambda c: c.execute(text("ALTER TABLE downloads DROP COLUMN nzb_url"))
            )
            await conn.run_sync(_ensure_columns_sync)

        Local = async_sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )
        async with Local() as s:
            a = Author(name="Test Author")
            s.add(a)
            await s.flush()
            book = Book(title="Migrated", author_id=a.id, status=BookStatus.wanted)
            s.add(book)
            await s.flush()
            dl = Download(
                type=DownloadType.book,
                book_id=book.id,
                title="Migrated",
                nzb_url="http://x/migrated.nzb",
                status=DownloadStatus.queued,
            )
            s.add(dl)
            await s.flush()
            await s.refresh(dl)
            # Selecting the column must not raise OperationalError.
            got = (
                await s.execute(
                    select(Download.nzb_url).where(Download.id == dl.id)
                )
            ).scalar_one()
            assert got == "http://x/migrated.nzb"
        await engine.dispose()


# ── Fix B — blocklist title normalization round-trip ────────────────
class TestBlocklistTitleRoundTrip:
    """A punctuated title stored via the router must match in the scorer.

    The router previously stripped punctuation but left double spaces
    ('dune  part one'), while the scorer collapses runs ('dune part one'),
    so punctuated blocklist entries never matched. This round-trips a
    punctuated title through add_to_blocklist -> get_blocked_titles ->
    score_book_release and asserts the release is actually blocked.
    """

    @pytest.mark.asyncio
    async def test_punctuated_title_blocks_release(self, session):
        from app.routers.blocklist import (
            BlocklistCreate,
            add_to_blocklist,
            get_blocked_titles,
        )
        from app.services.scoring import score_book_release

        punctuated = "Dune - Part One (Unabridged)"

        await add_to_blocklist(
            BlocklistCreate(release_title=punctuated, reason="test"),
            db=session,
        )
        await session.commit()

        blocked_titles = await get_blocked_titles(session)
        # Stored form must be run-collapsed (no double spaces) so it lines
        # up with the scorer's normalization.
        assert "dune part one unabridged" in blocked_titles
        assert not any("  " in t for t in blocked_titles)

        # A release whose normalized title equals the stored one is blocked.
        res = MagicMock()
        res.title = "Dune: Part One [Unabridged]"
        res.guid = "not-the-blocked-guid"
        res.size = 3 * 1024 * 1024  # inside size window
        res.grabs = 4
        res.nzb_url = "http://x/dune.nzb"

        scored = score_book_release(
            res,
            book_title="Dune Part One",
            blocked_titles=blocked_titles,
        )
        assert scored.blocked is True
        assert scored.score == float("-inf")


# ── Fix C — failed download reverts the linked entity to 'wanted' ────
class TestFailedDownloadRevertsToWanted:
    """A failed download must flip its linked Book/Audiobook back to wanted.

    search_missing only re-searches status == 'wanted'. Before this fix a
    failed grab left the entity stranded in 'downloading' forever. These
    drive the real webhook handler so the whole failed code path is
    exercised (the old tests bypassed it by returning download=None).
    """

    @pytest.mark.asyncio
    async def test_failed_webhook_reverts_book(self, session, author):
        import app.services.postprocess as pp

        book = Book(
            title="Words of Radiance",
            author_id=author.id,
            status=BookStatus.downloading,
        )
        session.add(book)
        await session.flush()
        dl = Download(
            type=DownloadType.book,
            book_id=book.id,
            title="Words of Radiance",
            status=DownloadStatus.downloading,
            downloader="sabnzbd",
            downloader_id="nzo_fail_book",
        )
        session.add(dl)
        await session.flush()
        await session.refresh(dl)

        # SAB history reports this job failed.
        fail_entry = MagicMock()
        fail_entry.nzo_id = "nzo_fail_book"
        fail_entry.name = "Words of Radiance"
        fail_entry.status = "Failed"
        fail_entry.fail_message = "Repair failed, not enough blocks"

        fake_sab = AsyncMock()
        fake_sab.get_history.return_value = [fail_entry]
        fake_sab.close = AsyncMock()

        with patch.object(pp, "SabznzbClient", return_value=fake_sab):
            result = await pp.handle_sabnzbd_webhook(
                nzo_id="nzo_fail_book",
                job_name="Words of Radiance",
                status="failed",
                db_session=session,
            )

        assert result["status"] == "ok"
        await session.refresh(dl)
        await session.refresh(book)
        assert dl.status == DownloadStatus.failed
        assert dl.error_message == "Repair failed, not enough blocks"
        # The whole point: book is back to wanted so it re-enters the loop.
        assert book.status == BookStatus.wanted
        # And completed_at is stamped for /downloads/history ordering.
        assert dl.completed_at is not None

    @pytest.mark.asyncio
    async def test_failed_webhook_reverts_audiobook(self, session, author):
        import app.services.postprocess as pp

        ab = Audiobook(
            title="Rhythm of War",
            author_id=author.id,
            status=AudiobookStatus.downloading,
        )
        session.add(ab)
        await session.flush()
        dl = Download(
            type=DownloadType.audiobook,
            audiobook_id=ab.id,
            title="Rhythm of War",
            status=DownloadStatus.downloading,
            downloader="sabnzbd",
            downloader_id="nzo_fail_ab",
        )
        session.add(dl)
        await session.flush()
        await session.refresh(dl)

        fail_entry = MagicMock()
        fail_entry.nzo_id = "nzo_fail_ab"
        fail_entry.name = "Rhythm of War"
        fail_entry.status = "Failed"
        fail_entry.fail_message = "Download failed"

        fake_sab = AsyncMock()
        fake_sab.get_history.return_value = [fail_entry]
        fake_sab.close = AsyncMock()

        with patch.object(pp, "SabznzbClient", return_value=fake_sab):
            await pp.handle_sabnzbd_webhook(
                nzo_id="nzo_fail_ab",
                job_name="Rhythm of War",
                status="failed",
                db_session=session,
            )

        await session.refresh(ab)
        assert ab.status == AudiobookStatus.wanted


# ── Fix D — /system/config exposes auto_download_wanted top-level ────
class TestConfigExposesAutoDownload:
    """get_config() must include top-level auto_download_wanted.

    The Settings 'Auto-Download Wanted' pill reads config.auto_download_wanted;
    without this field it rendered 'Unknown'.
    """

    @pytest.mark.asyncio
    async def test_config_includes_auto_download_wanted(self, session):
        from app.routers.system import get_config

        with patch("app.routers.system.settings.auto_download_wanted", True):
            cfg = await get_config(db=session)
        assert "auto_download_wanted" in cfg
        assert cfg["auto_download_wanted"] is True

        with patch("app.routers.system.settings.auto_download_wanted", False):
            cfg = await get_config(db=session)
        assert cfg["auto_download_wanted"] is False


# ─────────────────────────────────────────────────────────────────────
# Helper: a context-manager factory that hands sync_downloads /
# search_missing / retry_pending_downloads our test session without it
# being closed out from under the assertions.
# ─────────────────────────────────────────────────────────────────────
def _session_factory(session):
    class _Ctx:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *exc):
            # Don't close — the test still needs the session for refresh().
            return False

    def factory():
        return _Ctx()

    return factory
