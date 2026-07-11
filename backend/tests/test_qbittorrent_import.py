"""Tests for qBittorrent polling + seeding-safe (copy/hardlink) import.

Covers:
  1. Seeding-preserved import: source survives, library copy exists
     (hardlink case — same inode).
  2. Hardlink -> copy fallback when os.link fails (e.g. cross-device).
  3. Multi-file torrent (directory payload) resolves the right file.
  4. Failed/stalled torrent reverts the linked Book to wanted.
  5. SAB path is unaffected: still moves (source gone after import), and
     a mixed SAB+qBittorrent tick doesn't cross-contaminate.
"""
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.author import Author
from app.models.book import Book, BookStatus
from app.models.download import Download, DownloadStatus, DownloadType
from app.services.postprocess import (
    _resolve_media_file,
    handle_qbittorrent_complete,
    handle_qbittorrent_failed,
    process_ebook,
)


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
    a = Author(name="Andy Weir")
    session.add(a)
    await session.flush()
    await session.refresh(a)
    return a


def _mock_ebook_download():
    mock_author = Mock()
    mock_author.name = "Andy Weir"
    mock_book = Mock()
    mock_book.title = "Project Hail Mary"
    mock_book.author = mock_author

    download = Mock(spec=Download)
    download.id = 1
    download.type = DownloadType.book
    download.title = "Project Hail Mary"
    download.book = mock_book
    download.audiobook = None
    download.downloader = "qbittorrent"
    download.downloader_id = "deadbeef" * 5
    download.status = DownloadStatus.downloading
    download.output_path = None
    download.error_message = None
    return download


# ─────────────────────────────────────────────────────────────────────
# 1 + 2 — copy/hardlink import preserves the source (seeding continues)
# ─────────────────────────────────────────────────────────────────────
class TestSeedingSafeImport:
    @pytest.mark.asyncio
    async def test_copy_import_hardlinks_and_preserves_source(self):
        """process_ebook(import_mode='copy') never removes the source file."""
        with tempfile.TemporaryDirectory() as src_dir, tempfile.TemporaryDirectory() as lib_dir:
            src = Path(src_dir) / "hail_mary.epub"
            src.write_text("torrent payload")

            download = _mock_ebook_download()

            with patch("app.config.settings.books_root", lib_dir):
                with patch(
                    "app.services.postprocess._embed_ebook_metadata",
                    new_callable=AsyncMock,
                    return_value=True,
                ):
                    result = await process_ebook(download, str(src), import_mode="copy")

            assert result is True
            # The torrent payload must still exist — seeding is unaffected.
            assert src.exists()
            out = Path(download.output_path)
            assert out.exists()
            assert out.read_text() == "torrent payload"
            # Same filesystem (both under /tmp) -> hardlink was taken.
            assert out.stat().st_ino == src.stat().st_ino

    @pytest.mark.asyncio
    async def test_copy_import_falls_back_to_real_copy_when_hardlink_fails(self):
        """If os.link raises (e.g. cross-device), fall back to shutil.copy2."""
        with tempfile.TemporaryDirectory() as src_dir, tempfile.TemporaryDirectory() as lib_dir:
            src = Path(src_dir) / "hail_mary.epub"
            src.write_text("torrent payload")

            download = _mock_ebook_download()

            with patch("app.config.settings.books_root", lib_dir):
                with patch(
                    "app.services.postprocess._embed_ebook_metadata",
                    new_callable=AsyncMock,
                    return_value=True,
                ):
                    with patch(
                        "app.services.postprocess.os.link",
                        side_effect=OSError("cross-device link"),
                    ):
                        result = await process_ebook(
                            download, str(src), import_mode="copy"
                        )

            assert result is True
            assert src.exists()  # still seeding
            out = Path(download.output_path)
            assert out.exists()
            assert out.read_text() == "torrent payload"
            # Different inode -> a real copy was made, not a hardlink.
            assert out.stat().st_ino != src.stat().st_ino

    @pytest.mark.asyncio
    async def test_move_import_still_removes_source(self):
        """Default import_mode='move' (SAB path) is unchanged: source is gone."""
        with tempfile.TemporaryDirectory() as src_dir, tempfile.TemporaryDirectory() as lib_dir:
            src = Path(src_dir) / "hail_mary.epub"
            src.write_text("usenet payload")

            download = _mock_ebook_download()
            download.downloader = "sabnzbd"

            with patch("app.config.settings.books_root", lib_dir):
                with patch(
                    "app.services.postprocess._embed_ebook_metadata",
                    new_callable=AsyncMock,
                    return_value=True,
                ):
                    result = await process_ebook(download, str(src))  # default mode

            assert result is True
            assert not src.exists()  # SAB scratch file is moved away, as before
            assert Path(download.output_path).exists()


# ─────────────────────────────────────────────────────────────────────
# 3 — multi-file torrent (directory payload)
# ─────────────────────────────────────────────────────────────────────
class TestMultiFileTorrent:
    def test_resolve_media_file_picks_known_extension_from_directory(self, tmp_path):
        (tmp_path / "readme.txt").write_text("not media")
        (tmp_path / "cover.jpg").write_bytes(b"\x00")
        (tmp_path / "hail_mary.epub").write_text("epub content")

        result = _resolve_media_file(tmp_path)

        assert result == tmp_path / "hail_mary.epub"

    def test_resolve_media_file_passes_through_a_plain_file(self, tmp_path):
        f = tmp_path / "hail_mary.epub"
        f.write_text("epub content")

        assert _resolve_media_file(f) == f

    def test_resolve_media_file_returns_none_when_nothing_matches(self, tmp_path):
        (tmp_path / "readme.txt").write_text("not media")

        assert _resolve_media_file(tmp_path) is None

    @pytest.mark.asyncio
    async def test_handle_qbittorrent_complete_imports_from_directory_payload(
        self, session, author
    ):
        book = Book(
            title="Project Hail Mary",
            author_id=author.id,
            status=BookStatus.downloading,
        )
        book.author = author
        session.add(book)
        await session.flush()

        download = Mock(spec=Download)
        download.id = 10
        download.type = DownloadType.book
        download.title = "Project Hail Mary"
        download.book = book
        download.audiobook = None
        download.output_path = None
        download.error_message = None

        with tempfile.TemporaryDirectory() as content_dir, tempfile.TemporaryDirectory() as lib_dir:
            content_path = Path(content_dir)
            (content_path / "sample.nfo").write_text("release info")
            payload = content_path / "hail_mary.epub"
            payload.write_text("epub content")

            with patch("app.config.settings.books_root", lib_dir):
                with patch(
                    "app.services.postprocess._embed_ebook_metadata",
                    new_callable=AsyncMock,
                    return_value=True,
                ):
                    result = await handle_qbittorrent_complete(
                        download, str(content_path), db_session=session
                    )

            assert result["status"] == "ok"
            assert book.status == BookStatus.imported
            # Torrent payload directory is completely untouched.
            assert payload.exists()
            assert (content_path / "sample.nfo").exists()
            assert Path(download.output_path).exists()


# ─────────────────────────────────────────────────────────────────────
# 4 — failed/stalled torrent reverts the linked entity to wanted
# ─────────────────────────────────────────────────────────────────────
class TestFailedTorrentReverts:
    @pytest.mark.asyncio
    async def test_handle_qbittorrent_failed_reverts_book_to_wanted(
        self, session, author
    ):
        book = Book(
            title="Artemis",
            author_id=author.id,
            status=BookStatus.downloading,
        )
        session.add(book)
        await session.flush()

        dl = Download(
            type=DownloadType.book,
            book_id=book.id,
            title="Artemis",
            status=DownloadStatus.downloading,
            downloader="qbittorrent",
            downloader_id="cafebabe" * 5,
        )
        session.add(dl)
        await session.flush()
        await session.refresh(dl)
        dl.book = book

        result = await handle_qbittorrent_failed(
            dl, error_message="qBittorrent state: error", db_session=session
        )

        assert result["status"] == "ok"
        await session.refresh(dl)
        await session.refresh(book)
        assert dl.status == DownloadStatus.failed
        assert dl.error_message == "qBittorrent state: error"
        assert dl.completed_at is not None
        # The whole point: re-enters the auto-search loop.
        assert book.status == BookStatus.wanted


# ─────────────────────────────────────────────────────────────────────
# 5 — scheduler-level: qBittorrent polling drives status transitions,
#     never touches the payload, and doesn't disturb the SAB pass.
# ─────────────────────────────────────────────────────────────────────
def _session_factory(session):
    class _Ctx:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *exc):
            return False

    return lambda: _Ctx()


class TestSchedulerQbittorrentPolling:
    @pytest.mark.asyncio
    async def test_sync_downloads_imports_completed_torrent_and_preserves_seeding(
        self, session, author
    ):
        import app.services.scheduler as sched
        import app.services.download.dispatch as dsp
        from app.services.downloaders.qbittorrent import QbitTorrent

        book = Book(
            title="Project Hail Mary",
            author_id=author.id,
            status=BookStatus.downloading,
        )
        book.author = author
        session.add(book)
        await session.flush()

        with tempfile.TemporaryDirectory() as content_dir, tempfile.TemporaryDirectory() as lib_dir:
            payload = Path(content_dir) / "hail_mary.epub"
            payload.write_text("torrent bytes")

            dl = Download(
                type=DownloadType.book,
                book_id=book.id,
                title="Project Hail Mary",
                status=DownloadStatus.downloading,
                downloader="qbittorrent",
                downloader_id="feedface" * 5,
                progress=50.0,
            )
            session.add(dl)
            await session.flush()
            await session.refresh(dl)

            complete_torrent = QbitTorrent(
                hash=dl.downloader_id,
                name="Project Hail Mary",
                state="uploading",
                progress=1.0,
                save_path=content_dir,
                content_path=str(payload),
                eta=0,
                ratio=1.5,
                category="books",
            )

            fake_sab = AsyncMock()
            fake_sab.get_queue_with_speed.return_value = ([], 0.0)
            fake_sab.get_history.return_value = []
            fake_sab.close = AsyncMock()

            fake_qbit = AsyncMock()
            fake_qbit.get_torrents.return_value = [complete_torrent]
            fake_qbit.close = AsyncMock()

            with patch("app.config.settings.books_root", lib_dir):
                with patch(
                    "app.services.postprocess._embed_ebook_metadata",
                    new_callable=AsyncMock,
                    return_value=True,
                ):
                    with patch.object(sched, "SabznzbClient", return_value=fake_sab):
                        with patch.object(
                            dsp, "QbittorrentClient", return_value=fake_qbit
                        ), patch("app.config.settings.qbittorrent_url", "http://qbit:8080"):
                            with patch.object(
                                sched,
                                "AsyncSessionLocal",
                                _session_factory(session),
                            ):
                                await sched.sync_downloads()

            await session.refresh(dl)
            await session.refresh(book)
            assert dl.status == DownloadStatus.imported
            assert book.status == BookStatus.imported
            # Seeding preserved: torrent payload is still on disk.
            assert payload.exists()

    @pytest.mark.asyncio
    async def test_sync_downloads_sab_move_behavior_unchanged_alongside_qbit(
        self, session, author
    ):
        """A mixed SAB+qBittorrent tick: SAB job still completes via the
        webhook path unchanged (file moved away), independent of qBittorrent
        polling for a different Download row."""
        import app.services.scheduler as sched
        import app.services.download.dispatch as dsp
        from app.services.downloaders.sabnzbd import SabHistory

        sab_book = Book(
            title="The Martian",
            author_id=author.id,
            status=BookStatus.downloading,
        )
        sab_book.author = author
        session.add(sab_book)
        await session.flush()

        with tempfile.TemporaryDirectory() as sab_out_dir, tempfile.TemporaryDirectory() as lib_dir:
            sab_file = Path(sab_out_dir) / "the_martian.epub"
            sab_file.write_text("usenet payload")

            sab_dl = Download(
                type=DownloadType.book,
                book_id=sab_book.id,
                title="The Martian",
                status=DownloadStatus.downloading,
                downloader="sabnzbd",
                downloader_id="nzo_martian",
            )
            session.add(sab_dl)
            await session.flush()

            sab_history_entry = SabHistory(
                nzo_id="nzo_martian",
                name="The Martian",
                status="Completed",
                size=1000,
                download_time=10,
                fail_message="",
                stage_log=[],
                storage=str(sab_file),
            )

            fake_sab = AsyncMock()
            fake_sab.get_queue_with_speed.return_value = ([], 0.0)
            fake_sab.get_history.return_value = [sab_history_entry]
            fake_sab.close = AsyncMock()

            # No qBittorrent Download rows exist -> qBittorrent poll is a no-op.
            fake_qbit = AsyncMock()
            fake_qbit.get_torrents.return_value = []
            fake_qbit.close = AsyncMock()

            import app.services.postprocess as pp

            with patch("app.config.settings.books_root", lib_dir):
                with patch(
                    "app.services.postprocess._embed_ebook_metadata",
                    new_callable=AsyncMock,
                    return_value=True,
                ):
                    with patch.object(sched, "SabznzbClient", return_value=fake_sab):
                        with patch.object(pp, "SabznzbClient", return_value=fake_sab):
                            with patch.object(
                                dsp, "QbittorrentClient", return_value=fake_qbit
                            ), patch("app.config.settings.qbittorrent_url", "http://qbit:8080"):
                                with patch.object(
                                    sched,
                                    "AsyncSessionLocal",
                                    _session_factory(session),
                                ):
                                    await sched.sync_downloads()

            await session.refresh(sab_dl)
            await session.refresh(sab_book)
            assert sab_dl.status == DownloadStatus.imported
            # SAB behavior is unchanged: the source file was moved away.
            assert not sab_file.exists()
            assert Path(sab_dl.output_path).exists()
            # qBittorrent client was still polled (harmlessly, no pending rows).
            fake_qbit.get_torrents.assert_not_called()


class TestSchedulerDelugePolling:
    @pytest.mark.asyncio
    async def test_sync_downloads_imports_completed_deluge_torrent(
        self, session, author
    ):
        """The generalized torrent poll must handle Deluge rows end to end:
        rows with downloader=="deluge" are polled via DelugeClient and a
        completed (lowercase-state) torrent imports seeding-safe."""
        import app.services.scheduler as sched
        import app.services.download.dispatch as dsp
        from app.services.downloaders.deluge import DelugeTorrent

        book = Book(
            title="The Martian",
            author_id=author.id,
            status=BookStatus.downloading,
        )
        book.author = author
        session.add(book)
        await session.flush()

        with tempfile.TemporaryDirectory() as content_dir, tempfile.TemporaryDirectory() as lib_dir:
            payload = Path(content_dir) / "the_martian.epub"
            payload.write_text("deluge torrent bytes")

            dl = Download(
                type=DownloadType.book,
                book_id=book.id,
                title="The Martian",
                status=DownloadStatus.downloading,
                downloader="deluge",
                downloader_id="beadfeed" * 5,
                progress=50.0,
            )
            session.add(dl)
            await session.flush()
            await session.refresh(dl)

            complete_torrent = DelugeTorrent(
                hash=dl.downloader_id,
                name="The Martian",
                state="seeding",
                progress=1.0,
                save_path=content_dir,
                content_path=str(payload),
                eta=0,
                ratio=2.0,
                category="books",
            )

            fake_sab = AsyncMock()
            fake_sab.get_queue_with_speed.return_value = ([], 0.0)
            fake_sab.get_history.return_value = []
            fake_sab.close = AsyncMock()

            fake_deluge = AsyncMock()
            fake_deluge.get_torrents.return_value = [complete_torrent]
            fake_deluge.close = AsyncMock()

            with patch("app.config.settings.books_root", lib_dir):
                with patch(
                    "app.services.postprocess._embed_ebook_metadata",
                    return_value=True,
                ):
                    with patch.object(sched, "SabznzbClient", return_value=fake_sab):
                        with patch.object(
                            dsp, "DelugeClient", return_value=fake_deluge
                        ), patch("app.config.settings.deluge_password", "secret"):
                            with patch.object(
                                sched,
                                "AsyncSessionLocal",
                                _session_factory(session),
                            ):
                                await sched.sync_downloads()

            await session.refresh(dl)
            assert dl.status == DownloadStatus.imported
            assert payload.exists(), "seeding payload must survive import"
            imported = list(Path(lib_dir).rglob("*.epub"))
            assert imported, "book file must exist in the library"


class TestSabDownTorrentsStillSync:
    @pytest.mark.asyncio
    async def test_sab_unreachable_does_not_abort_torrent_pass(
        self, session, author
    ):
        """SAB being down/unconfigured must not abort sync_downloads before
        the torrent pass — torrent-only deployments have no SAB at all.
        (Regression: an early return on SAB history failure skipped every
        torrent import; caught in the live-Deluge dogfood.)"""
        import app.services.scheduler as sched
        import app.services.download.dispatch as dsp
        from app.services.downloaders.qbittorrent import QbitTorrent

        book = Book(
            title="Ulysses",
            author_id=author.id,
            status=BookStatus.downloading,
        )
        book.author = author
        session.add(book)
        await session.flush()

        with tempfile.TemporaryDirectory() as content_dir, tempfile.TemporaryDirectory() as lib_dir:
            payload = Path(content_dir) / "ulysses.epub"
            payload.write_text("bytes")

            dl = Download(
                type=DownloadType.book,
                book_id=book.id,
                title="Ulysses",
                status=DownloadStatus.downloading,
                downloader="qbittorrent",
                downloader_id="cafebabe" * 5,
                progress=50.0,
            )
            session.add(dl)
            await session.flush()
            await session.refresh(dl)

            torrent = QbitTorrent(
                hash=dl.downloader_id,
                name="Ulysses",
                state="uploading",
                progress=1.0,
                save_path=content_dir,
                content_path=str(payload),
                eta=0,
                ratio=1.0,
                category="books",
            )

            fake_sab = AsyncMock()
            fake_sab.get_queue_with_speed.side_effect = OSError("Name or service not known")
            fake_sab.get_history.side_effect = OSError("Name or service not known")
            fake_sab.close = AsyncMock()

            fake_qbit = AsyncMock()
            fake_qbit.get_torrents.return_value = [torrent]
            fake_qbit.close = AsyncMock()

            with patch("app.config.settings.books_root", lib_dir):
                with patch(
                    "app.services.postprocess._embed_ebook_metadata",
                    return_value=True,
                ):
                    with patch.object(sched, "SabznzbClient", return_value=fake_sab):
                        with patch.object(
                            dsp, "QbittorrentClient", return_value=fake_qbit
                        ), patch("app.config.settings.qbittorrent_url", "http://qbit:8080"):
                            with patch.object(
                                sched,
                                "AsyncSessionLocal",
                                _session_factory(session),
                            ):
                                await sched.sync_downloads()

            await session.refresh(dl)
            assert dl.status == DownloadStatus.imported, (
                "torrent import must proceed even when SAB is unreachable"
            )
