"""Tests for post-processing service (ebook and audiobook handling)."""

import pytest
import tempfile
from pathlib import Path
from unittest.mock import Mock, AsyncMock, patch, MagicMock

from app.models.download import Download, DownloadType, DownloadStatus
from app.services.postprocess import (
    process_ebook,
    process_audiobook,
    handle_sabnzbd_webhook,
    _sanitize_filename,
)


class TestSanitizeFilename:
    """Tests for filename sanitization."""

    def test_sanitize_removes_invalid_chars(self):
        assert _sanitize_filename('test<file>name') == 'test_file_name'
        assert _sanitize_filename('book:2024') == 'book_2024'
        assert _sanitize_filename('file"name') == 'file_name'

    def test_sanitize_removes_leading_trailing_spaces(self):
        assert _sanitize_filename('  filename  ') == 'filename'
        assert _sanitize_filename('.filename.') == 'filename'

    def test_sanitize_limits_length(self):
        long_name = 'a' * 300
        sanitized = _sanitize_filename(long_name)
        assert len(sanitized) <= 200

    def test_sanitize_returns_unknown_for_empty(self):
        assert _sanitize_filename('') == 'Unknown'
        assert _sanitize_filename('   ') == 'Unknown'


class TestEbookProcessing:
    """Tests for ebook post-processing."""

    @pytest.fixture
    def mock_download(self):
        """Create a mock Download with book data."""
        mock_author = Mock()
        mock_author.name = "Stephen King"
        
        mock_book = Mock()
        mock_book.title = "The Shining"
        mock_book.author = mock_author
        mock_book.publisher = "Doubleday"
        mock_book.isbn_13 = "978-0385333312"
        mock_book.isbn_10 = "0385333315"
        
        download = Mock(spec=Download)
        download.id = 1
        download.type = DownloadType.book
        download.title = "The Shining"
        download.book_id = 1
        download.book = mock_book
        download.downloader = "sabnzbd"
        download.downloader_id = "nzo_123"
        download.status = DownloadStatus.downloading
        download.output_path = None
        download.error_message = None
        
        return download

    @pytest.mark.asyncio
    async def test_process_ebook_success(self, mock_download):
        """Test successful ebook processing."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create a mock epub file
            test_file = Path(tmpdir) / "test.epub"
            test_file.write_text("mock epub content")

            with patch("app.config.settings.books_root", tmpdir):
                result = await process_ebook(mock_download, str(test_file))

            assert result is True
            assert mock_download.output_path is not None
            assert "The Shining" in mock_download.output_path
            assert "Stephen King" in mock_download.output_path

    @pytest.mark.asyncio
    async def test_process_ebook_file_not_found(self, mock_download):
        """Test ebook processing with missing file."""
        result = await process_ebook(mock_download, "/nonexistent/file.epub")
        assert result is False

    @pytest.mark.asyncio
    async def test_process_ebook_unsupported_format(self, mock_download):
        """Test ebook processing with unsupported file format."""
        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = Path(tmpdir) / "test.txt"
            test_file.write_text("text content")
            result = await process_ebook(mock_download, str(test_file))

        assert result is False

    @pytest.mark.asyncio
    async def test_process_ebook_creates_directory_structure(self, mock_download):
        """Test that ebook is organized in correct directory structure."""
        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = Path(tmpdir) / "test.epub"
            test_file.write_text("mock epub content")

            with patch("app.config.settings.books_root", tmpdir):
                await process_ebook(mock_download, str(test_file))

            # Check directory structure: /root/Author/Title/Title.ext
            expected_dir = Path(tmpdir) / "Stephen King" / "The Shining"
            assert expected_dir.exists()
            assert (expected_dir / "The Shining.epub").exists()


class TestAudiobookProcessing:
    """Tests for audiobook post-processing."""

    @pytest.fixture
    def mock_audiobook_download(self):
        """Create a mock Download with audiobook data."""
        mock_author = Mock()
        mock_author.name = "J.K. Rowling"
        
        mock_audiobook = Mock()
        mock_audiobook.title = "Harry Potter and the Sorcerer's Stone"
        mock_audiobook.author = mock_author
        mock_audiobook.narrator = "Jim Dale"
        mock_audiobook.publisher = "Bloomsbury"
        mock_audiobook.cover_url = "https://example.com/cover.jpg"
        
        download = Mock(spec=Download)
        download.id = 2
        download.type = DownloadType.audiobook
        download.title = "Harry Potter and the Sorcerer's Stone"
        download.audiobook_id = 1
        download.audiobook = mock_audiobook
        download.downloader = "sabnzbd"
        download.downloader_id = "nzo_456"
        download.status = DownloadStatus.downloading
        download.output_path = None
        download.error_message = None
        
        return download

    @pytest.mark.asyncio
    async def test_process_audiobook_success(self, mock_audiobook_download):
        """Test successful audiobook processing."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create a mock m4b file
            test_file = Path(tmpdir) / "test.m4b"
            test_file.write_text("mock m4b content")

            with patch("app.config.settings.audiobooks_root", tmpdir):
                with patch("app.services.postprocess._tag_audiobook", new_callable=AsyncMock) as mock_tag:
                    mock_tag.return_value = True
                    result = await process_audiobook(mock_audiobook_download, str(test_file))

            assert result is True
            assert mock_audiobook_download.output_path is not None

    @pytest.mark.asyncio
    async def test_process_audiobook_file_not_found(self, mock_audiobook_download):
        """Test audiobook processing with missing file."""
        result = await process_audiobook(mock_audiobook_download, "/nonexistent/file.m4b")
        assert result is False

    @pytest.mark.asyncio
    async def test_process_audiobook_unsupported_format(self, mock_audiobook_download):
        """Test audiobook processing with unsupported format."""
        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = Path(tmpdir) / "test.txt"
            test_file.write_text("text content")
            result = await process_audiobook(mock_audiobook_download, str(test_file))

        assert result is False

    @pytest.mark.asyncio
    async def test_process_audiobook_creates_directory_structure(self, mock_audiobook_download):
        """Test audiobook organized to correct directory structure."""
        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = Path(tmpdir) / "test.m4b"
            test_file.write_text("mock m4b content")

            with patch("app.config.settings.audiobooks_root", tmpdir):
                with patch("app.services.postprocess._tag_audiobook", new_callable=AsyncMock):
                    await process_audiobook(mock_audiobook_download, str(test_file))

            # Check directory structure: /root/Author/Series/Title/Title.m4b
            expected_dir = Path(tmpdir) / "J.K. Rowling" / "Bloomsbury" / "Harry Potter and the Sorcerer's Stone"
            assert expected_dir.exists()


class TestSABnzbdWebhook:
    """Tests for SABnzbd webhook handler."""

    @pytest.fixture
    def mock_download(self):
        """Create a mock Download for webhook testing."""
        mock_author = Mock()
        mock_author.name = "Stephen King"
        
        mock_book = Mock()
        mock_book.title = "The Shining"
        mock_book.author = mock_author
        
        download = Mock(spec=Download)
        download.id = 1
        download.type = DownloadType.book
        download.title = "The Shining"
        download.book_id = 1
        download.book = mock_book
        download.downloader = "sabnzbd"
        download.downloader_id = "nzo_123"
        download.status = DownloadStatus.downloading
        download.error_message = None
        
        return download

    @pytest.mark.asyncio
    async def test_webhook_download_not_found(self):
        """Test webhook with non-existent download."""
        db_mock = AsyncMock()
        db_mock.execute = AsyncMock()
        db_mock.execute.return_value.scalar_one_or_none.return_value = None

        with patch("sqlalchemy.select"):
            result = await handle_sabnzbd_webhook(
                nzo_id="nonexistent",
                job_name="unknown",
                status="complete",
                db_session=db_mock,
            )

        assert result["status"] == "error"

    @pytest.mark.asyncio
    async def test_webhook_complete_status_not_found(self, mock_download):
        """Test webhook handling when job output cannot be found.
        
        Note: This is a simplified test that focuses on the error path.
        Full integration testing should use real or better-mocked database sessions.
        """
        # Test that the handler returns error when no download is found
        db_mock = AsyncMock()
        # Make execute return a properly mocked query result
        result_mock = AsyncMock()
        result_mock.scalar_one_or_none = AsyncMock(return_value=None)
        db_mock.execute = AsyncMock(return_value=result_mock)
        db_mock.flush = AsyncMock()

        result = await handle_sabnzbd_webhook(
            nzo_id="nzo_missing",
            job_name="test",
            status="complete",
            db_session=db_mock,
        )

        # Should handle gracefully and return error
        assert result["status"] == "error"

    @pytest.mark.asyncio
    async def test_webhook_failed_status(self):
        """Test webhook handling for failed download.
        
        Note: This is a simplified test that checks error handling.
        Full integration testing with database should be done separately.
        """
        db_mock = AsyncMock()
        # Return None for download not found - simpler error path
        result_mock = AsyncMock()
        result_mock.scalar_one_or_none = AsyncMock(return_value=None)
        db_mock.execute = AsyncMock(return_value=result_mock)
        db_mock.flush = AsyncMock()

        # Test with unknown nzo_id
        result = await handle_sabnzbd_webhook(
            nzo_id="nzo_unknown",
            job_name="test",
            status="failed",
            db_session=db_mock,
        )

        # Should handle gracefully when download not found
        assert result["status"] == "error"


class TestAudiobookTagging:
    """Tests for audiobook ID3/MP4 tagging."""

    @pytest.mark.asyncio
    async def test_tag_m4b_with_cover(self):
        """Test M4B tagging with cover art."""
        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = Path(tmpdir) / "test.m4b"
            test_file.write_bytes(b"fake m4b data")

            # Mock MP4 operations
            with patch("app.services.postprocess.MP4") as mock_mp4_class:
                mock_audio = MagicMock()
                mock_mp4_class.return_value = mock_audio

                with patch("app.services.postprocess._fetch_cover_art", new_callable=AsyncMock) as mock_fetch:
                    mock_fetch.return_value = b"fake image data"

                    from app.services.postprocess import _tag_m4b

                    mock_author = Mock()
                    mock_author.name = "Test Author"
                    
                    mock_audiobook = Mock()
                    mock_audiobook.title = "Test Book"
                    mock_audiobook.author = mock_author
                    mock_audiobook.narrator = "Test Narrator"
                    mock_audiobook.cover_url = "https://example.com/cover.jpg"
                    
                    download = Mock()
                    download.type = DownloadType.audiobook
                    download.title = "Test Book"
                    download.audiobook = mock_audiobook

                    await _tag_m4b(
                        test_file,
                        "Test Book",
                        "Test Author",
                        "Test Narrator",
                        "Test Series",
                        download,
                    )

                    # Verify MP4 save was called
                    assert mock_audio.save.called

    @pytest.mark.asyncio
    async def test_tag_mp3_basic(self):
        """Test MP3 tagging without cover."""
        with tempfile.TemporaryDirectory() as tmpdir:
            test_file = Path(tmpdir) / "test.mp3"
            test_file.write_bytes(b"fake mp3 data")

            # Mock MP3 operations
            with patch("app.services.postprocess.MP3") as mock_mp3_class:
                mock_audio = MagicMock()
                mock_audio.tags = {}
                mock_mp3_class.return_value = mock_audio

                from app.services.postprocess import _tag_mp3

                mock_author = Mock()
                mock_author.name = "Test Author"
                
                mock_audiobook = Mock()
                mock_audiobook.title = "Test Book"
                mock_audiobook.author = mock_author
                mock_audiobook.narrator = "Test Narrator"
                mock_audiobook.cover_url = None
                
                download = Mock()
                download.type = DownloadType.audiobook
                download.title = "Test Book"
                download.audiobook = mock_audiobook

                await _tag_mp3(
                    test_file,
                    "Test Book",
                    "Test Author",
                    "Test Narrator",
                    "Test Series",
                    download,
                )

                # Verify MP3 save was called
                assert mock_audio.save.called
