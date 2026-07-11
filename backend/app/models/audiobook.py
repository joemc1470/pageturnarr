import enum
from datetime import datetime, date
from sqlalchemy import String, Text, DateTime, Boolean, Date, Integer, ForeignKey, Enum, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class AudiobookStatus(str, enum.Enum):
    wanted = "wanted"
    downloading = "downloading"
    imported = "imported"
    missing = "missing"
    unmonitored = "unmonitored"


class Audiobook(Base):
    __tablename__ = "audiobooks"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(1000), index=True)
    sort_title: Mapped[str | None] = mapped_column(String(1000), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("authors.id"), index=True)

    # Audiobook-specific
    narrator: Mapped[str | None] = mapped_column(String(500))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)  # total duration in seconds
    abridged: Mapped[bool] = mapped_column(Boolean, default=False)
    chapter_count: Mapped[int | None] = mapped_column(Integer)

    # Metadata
    description: Mapped[str | None] = mapped_column(Text)
    cover_url: Mapped[str | None] = mapped_column(String(2000))
    publisher: Mapped[str | None] = mapped_column(String(500))
    publish_date: Mapped[date | None] = mapped_column(Date)
    language: Mapped[str | None] = mapped_column(String(10))
    genres: Mapped[str | None] = mapped_column(Text)  # JSON array
    rating: Mapped[float | None] = mapped_column()
    ratings_count: Mapped[int | None] = mapped_column(Integer)

    # External IDs
    asin: Mapped[str | None] = mapped_column(String(20), unique=True, index=True)
    isbn_13: Mapped[str | None] = mapped_column(String(20))
    audible_id: Mapped[str | None] = mapped_column(String(100), index=True)
    openlibrary_id: Mapped[str | None] = mapped_column(String(100))

    # Status
    status: Mapped[AudiobookStatus] = mapped_column(
        Enum(AudiobookStatus), default=AudiobookStatus.wanted, index=True
    )
    monitored: Mapped[bool] = mapped_column(Boolean, default=True)

    # Library
    path: Mapped[str | None] = mapped_column(String(2000))
    file_size: Mapped[int | None] = mapped_column(Integer)
    format: Mapped[str | None] = mapped_column(String(20))  # mp3, m4b, flac, etc.
    bitrate: Mapped[int | None] = mapped_column(Integer)
    # Current on-disk quality/format, mirroring `format` but named to match
    # the QualityProfile vocabulary (the cutoff/upgrade engine reads
    # `quality`, not `format`). Set at import. NULL until imported.
    quality: Mapped[str | None] = mapped_column(String(50))

    # Quality profile override. NULL => use the default `audio` profile.
    quality_profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("quality_profiles.id"), index=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    author: Mapped["Author"] = relationship(  # noqa: F821
        "Author", back_populates="audiobooks"
    )
    downloads: Mapped[list["Download"]] = relationship(  # noqa: F821
        "Download", back_populates="audiobook"
    )
