"""
Tests for SABnzbd offline resilience and smart category routing.

Tests verify:
1. Download records are created even when SABnzbd is offline (downloader_id=None)
2. Smart category routing (audiobooks vs books)
3. retry_failed_downloads() successfully retries pending downloads
4. sab_send_attempts field increments on failures
"""
import pytest
from unittest.mock import AsyncMock, patch
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.download import Download, DownloadStatus, DownloadType
from app.models.book import Book, BookStatus
from app.models.author import Author
from app.services.download.send_to_sab import (
    add_nzb_to_sab,
    retry_failed_downloads,
    get_category_for_download,
)


@pytest.fixture
async def test_db():
    """Create an in-memory test database."""
    # Create in-memory SQLite engine
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        echo=False,
    )

    # Create all tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Create session factory
    AsyncSessionLocal = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with AsyncSessionLocal() as session:
        yield session
        await session.close()

    await engine.dispose()


@pytest.fixture
async def test_author(test_db: AsyncSession):
    """Create a test author."""
    author = Author(name="Test Author")
    test_db.add(author)
    await test_db.flush()
    await test_db.refresh(author)
    return author


@pytest.fixture
async def test_book(test_db: AsyncSession, test_author: Author):
    """Create a test book."""
    book = Book(
        title="Test Book",
        author_id=test_author.id,
        status=BookStatus.wanted,
    )
    test_db.add(book)
    await test_db.flush()
    await test_db.refresh(book)
    return book


@pytest.mark.asyncio
async def test_add_nzb_to_sab_success(test_db: AsyncSession, test_book: Book):
    """Test successful NZB add to SABnzbd."""
    with patch("app.services.download.send_to_sab.SabznzbClient") as mock_client_class:
        mock_client = AsyncMock()
        mock_client.add_nzb_url.return_value = "job_12345"
        mock_client.close = AsyncMock()
        mock_client_class.return_value = mock_client

        download = await add_nzb_to_sab(
            db=test_db,
            nzb_url="http://example.com/test.nzb",
            book_id=test_book.id,
            title="Test Download",
            category="books",
        )

        # Verify download record was created
        assert download is not None
        assert download.id is not None
        assert download.book_id == test_book.id
        assert download.title == "Test Download"
        assert download.status == DownloadStatus.queued
        assert download.downloader == "sabnzbd"
        assert download.downloader_id == "job_12345"  # Successfully added
        assert download.sab_send_attempts == 0
        assert download.type == DownloadType.book
        # The real NZB URL is persisted so a later retry can re-send it.
        assert download.nzb_url == "http://example.com/test.nzb"

        # Verify client was called
        mock_client.add_nzb_url.assert_called_once()


@pytest.mark.asyncio
async def test_add_nzb_to_sab_offline(test_db: AsyncSession, test_book: Book):
    """Test NZB add when SABnzbd is offline (offline resilience)."""
    with patch("app.services.download.send_to_sab.SabznzbClient") as mock_client_class:
        mock_client = AsyncMock()
        # Simulate SABnzbd being offline
        mock_client.add_nzb_url.side_effect = ConnectionError("SABnzbd offline")
        mock_client.close = AsyncMock()
        mock_client_class.return_value = mock_client

        download = await add_nzb_to_sab(
            db=test_db,
            nzb_url="http://example.com/test.nzb",
            book_id=test_book.id,
            title="Test Download",
            category="books",
        )

        # Verify download record WAS STILL CREATED even though SABnzbd failed
        assert download is not None
        assert download.id is not None
        assert download.book_id == test_book.id
        assert download.status == DownloadStatus.queued
        assert download.downloader == "sabnzbd"
        assert download.downloader_id is None  # Not added to SABnzbd
        assert download.sab_send_attempts == 0  # Not yet attempted in retry


@pytest.mark.asyncio
async def test_add_nzb_to_sab_audiobook(test_db: AsyncSession):
    """Test smart category routing for audiobooks."""
    with patch("app.services.download.send_to_sab.SabznzbClient") as mock_client_class:
        mock_client = AsyncMock()
        mock_client.add_nzb_url.return_value = "job_audio_123"
        mock_client.close = AsyncMock()
        mock_client_class.return_value = mock_client

        download = await add_nzb_to_sab(
            db=test_db,
            nzb_url="http://example.com/audiobook.nzb",
            audiobook_id=1,
            title="Test Audiobook",
            category="audiobooks",  # Explicit category
        )

        # Verify download record has correct type and category
        assert download is not None
        assert download.audiobook_id == 1
        assert download.type == DownloadType.audiobook
        assert download.downloader_id == "job_audio_123"

        # Verify client was called with audiobooks category
        mock_client.add_nzb_url.assert_called_once()
        call_args = mock_client.add_nzb_url.call_args
        assert call_args[1]["category"] == "audiobooks"


@pytest.mark.asyncio
async def test_get_category_for_download():
    """Test get_category_for_download helper function."""
    # Test book download
    book_download = Download(
        type=DownloadType.book,
        title="Book",
        status=DownloadStatus.queued,
        downloader="sabnzbd",
    )
    assert get_category_for_download(book_download) == "books"

    # Test audiobook download
    audiobook_download = Download(
        type=DownloadType.audiobook,
        title="Audiobook",
        status=DownloadStatus.queued,
        downloader="sabnzbd",
    )
    assert get_category_for_download(audiobook_download) == "audiobooks"


@pytest.mark.asyncio
async def test_retry_failed_downloads(test_db: AsyncSession, test_book: Book):
    """Test retry_failed_downloads function."""
    # Create a download record that failed (downloader_id=None) but has
    # its real NZB URL stored, which is what the retry must re-send.
    failed_download = Download(
        type=DownloadType.book,
        book_id=test_book.id,
        title="Previously Failed Download",
        nzb_url="http://indexer.example/nzb/abc123.nzb",
        status=DownloadStatus.queued,
        downloader="sabnzbd",
        downloader_id=None,  # Not yet added to SABnzbd
        sab_send_attempts=0,
    )
    test_db.add(failed_download)
    await test_db.flush()
    await test_db.refresh(failed_download)

    # Mock successful retry
    with patch("app.services.download.send_to_sab.SabznzbClient") as mock_client_class:
        mock_client = AsyncMock()
        mock_client.add_nzb_url.return_value = "job_retry_123"
        mock_client.close = AsyncMock()
        mock_client_class.return_value = mock_client

        result = await retry_failed_downloads(test_db)

        # Verify retry was successful
        assert result == 1  # 1 successful retry

        # The retry must use the stored NZB URL — NOT the title (the bug
        # this fix closes was sending the title string as a URL).
        call_args = mock_client.add_nzb_url.call_args
        assert call_args[1]["nzb_url"] == "http://indexer.example/nzb/abc123.nzb"

        # Refresh the download and verify it was updated
        await test_db.refresh(failed_download)
        assert failed_download.downloader_id == "job_retry_123"
        assert failed_download.status == DownloadStatus.queued


@pytest.mark.asyncio
async def test_retry_skips_download_without_nzb_url(
    test_db: AsyncSession, test_book: Book
):
    """A queued row with no stored nzb_url must be skipped, not sent.

    Regression guard for the old bug where retry sent ``guid or title``
    as the URL. With guid always None and no nzb_url, there is nothing
    valid to send, so the row is left alone (no bogus SAB add).
    """
    no_url_download = Download(
        type=DownloadType.book,
        book_id=test_book.id,
        title="No URL Download",
        nzb_url=None,  # nothing to re-send
        status=DownloadStatus.queued,
        downloader="sabnzbd",
        downloader_id=None,
        sab_send_attempts=0,
    )
    test_db.add(no_url_download)
    await test_db.flush()
    await test_db.refresh(no_url_download)

    with patch("app.services.download.send_to_sab.SabznzbClient") as mock_client_class:
        mock_client = AsyncMock()
        mock_client.add_nzb_url.return_value = "should_not_be_used"
        mock_client.close = AsyncMock()
        mock_client_class.return_value = mock_client

        result = await retry_failed_downloads(test_db)

        # Nothing retried, and SAB was never asked to add the title.
        assert result == 0
        mock_client.add_nzb_url.assert_not_called()
        await test_db.refresh(no_url_download)
        assert no_url_download.downloader_id is None


@pytest.mark.asyncio
async def test_retry_failed_downloads_still_failing(
    test_db: AsyncSession, test_book: Book
):
    """Test retry_failed_downloads when SABnzbd still fails."""
    # Create a download record that failed (with a real stored URL so a
    # retry is actually attempted and the attempt counter increments).
    failed_download = Download(
        type=DownloadType.book,
        book_id=test_book.id,
        title="Still Failing Download",
        nzb_url="http://indexer.example/nzb/stillfailing.nzb",
        status=DownloadStatus.queued,
        downloader="sabnzbd",
        downloader_id=None,
        sab_send_attempts=0,
    )
    test_db.add(failed_download)
    await test_db.flush()
    await test_db.refresh(failed_download)

    # Mock another failure
    with patch("app.services.download.send_to_sab.SabznzbClient") as mock_client_class:
        mock_client = AsyncMock()
        mock_client.add_nzb_url.side_effect = ConnectionError("Still offline")
        mock_client.close = AsyncMock()
        mock_client_class.return_value = mock_client

        result = await retry_failed_downloads(test_db)

        # Verify retry attempt was logged (0 successful)
        assert result == 0

        # Refresh and verify sab_send_attempts incremented
        await test_db.refresh(failed_download)
        assert failed_download.sab_send_attempts == 1
        assert failed_download.downloader_id is None  # Still not added


@pytest.mark.asyncio
async def test_retry_failed_downloads_no_pending():
    """Test retry_failed_downloads when there are no pending downloads."""
    with patch("app.services.download.send_to_sab.SabznzbClient"):
        # Create an empty in-memory DB
        engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            poolclass=StaticPool,
            echo=False,
        )
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        AsyncSessionLocal = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        async with AsyncSessionLocal() as session:
            result = await retry_failed_downloads(session)
            # Should return 0 since there are no pending downloads
            assert result == 0

        await engine.dispose()


@pytest.mark.asyncio
async def test_sab_send_attempts_increments():
    """Test that sab_send_attempts field is properly incremented."""
    # Create in-memory SQLite engine
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        echo=False,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    AsyncSessionLocal = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with AsyncSessionLocal() as session:
        # Create a download with explicit sab_send_attempts
        download = Download(
            type=DownloadType.book,
            title="Test",
            status=DownloadStatus.queued,
            downloader="sabnzbd",
            sab_send_attempts=5,
        )
        session.add(download)
        await session.flush()
        await session.refresh(download)

        # Verify field persists
        assert download.sab_send_attempts == 5

        session.close()

    await engine.dispose()
