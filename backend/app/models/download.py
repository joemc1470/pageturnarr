import enum
from datetime import datetime
from sqlalchemy import String, Integer, Float, DateTime, ForeignKey, Enum, func, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class DownloadStatus(str, enum.Enum):
    queued = "queued"
    downloading = "downloading"
    completed = "completed"
    failed = "failed"
    importing = "importing"
    imported = "imported"
    removed = "removed"


class DownloadType(str, enum.Enum):
    book = "book"
    audiobook = "audiobook"


class Download(Base):
    __tablename__ = "downloads"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    # What we're downloading
    type: Mapped[DownloadType] = mapped_column(Enum(DownloadType), index=True)
    book_id: Mapped[int | None] = mapped_column(ForeignKey("books.id"), index=True)
    audiobook_id: Mapped[int | None] = mapped_column(ForeignKey("audiobooks.id"), index=True)

    # NZB/Torrent info
    title: Mapped[str] = mapped_column(String(1000))
    indexer: Mapped[str | None] = mapped_column(String(200))
    nzb_id: Mapped[str | None] = mapped_column(String(500))  # SABnzbd or torrent hash
    guid: Mapped[str | None] = mapped_column(String(500))
    # The actual NZB URL/link we sent (or tried to send) to the
    # downloader. Persisted so retry_failed_downloads() can re-send the
    # real URL after SAB comes back online — previously this was never
    # stored, so retries fell back to the title string (a bug).
    nzb_url: Mapped[str | None] = mapped_column(String(2000))
    size_bytes: Mapped[int | None] = mapped_column(Integer)

    # Which acquisition protocol this row was grabbed over. Set at grab
    # time by the dispatch layer; drives retry routing (usenet rows go to
    # SABnzbd, torrent rows to qBittorrent/Deluge). Defaults to "usenet"
    # so existing rows and the SABnzbd path need no changes.
    protocol: Mapped[str] = mapped_column(
        String(20), default="usenet", server_default="usenet", nullable=False
    )

    # Downloader tracking
    downloader: Mapped[str | None] = mapped_column(String(50))  # sabnzbd, qbittorrent, deluge
    downloader_id: Mapped[str | None] = mapped_column(String(500))  # job id / torrent hash in downloader
    sab_send_attempts: Mapped[int] = mapped_column(Integer, default=0)  # retry attempt count for SABnzbd

    # Progress
    status: Mapped[DownloadStatus] = mapped_column(
        Enum(DownloadStatus), default=DownloadStatus.queued, index=True
    )
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    download_speed: Mapped[float | None] = mapped_column(Float)  # bytes/sec
    eta_seconds: Mapped[int | None] = mapped_column(Integer)

    # Post-process
    output_path: Mapped[str | None] = mapped_column(String(2000))
    error_message: Mapped[str | None] = mapped_column(Text)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)

    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    book: Mapped["Book"] = relationship("Book", back_populates="downloads")  # noqa: F821
    audiobook: Mapped["Audiobook"] = relationship(  # noqa: F821
        "Audiobook", back_populates="downloads"
    )
