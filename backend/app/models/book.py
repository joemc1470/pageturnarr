import enum
from datetime import datetime, date
from sqlalchemy import String, Text, DateTime, Boolean, Date, Integer, ForeignKey, Enum, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class BookStatus(str, enum.Enum):
    wanted = "wanted"
    downloading = "downloading"
    imported = "imported"
    missing = "missing"
    unmonitored = "unmonitored"


class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(1000), index=True)
    sort_title: Mapped[str | None] = mapped_column(String(1000), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("authors.id"), index=True)

    # Metadata
    description: Mapped[str | None] = mapped_column(Text)
    cover_url: Mapped[str | None] = mapped_column(String(2000))
    publisher: Mapped[str | None] = mapped_column(String(500))
    publish_date: Mapped[date | None] = mapped_column(Date)
    page_count: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[str | None] = mapped_column(String(10))
    genres: Mapped[str | None] = mapped_column(Text)  # JSON array stored as string
    rating: Mapped[float | None] = mapped_column()
    ratings_count: Mapped[int | None] = mapped_column(Integer)

    # External IDs
    isbn_10: Mapped[str | None] = mapped_column(String(20), index=True)
    isbn_13: Mapped[str | None] = mapped_column(String(20), index=True)
    openlibrary_id: Mapped[str | None] = mapped_column(String(100), index=True)
    goodreads_id: Mapped[str | None] = mapped_column(String(100))
    google_books_id: Mapped[str | None] = mapped_column(String(100))

    # Status
    status: Mapped[BookStatus] = mapped_column(
        Enum(BookStatus), default=BookStatus.wanted, index=True
    )
    monitored: Mapped[bool] = mapped_column(Boolean, default=True)

    # Library
    path: Mapped[str | None] = mapped_column(String(2000))
    file_size: Mapped[int | None] = mapped_column(Integer)
    # Current on-disk quality/format (e.g. "epub", "azw3"). Set at import
    # from the imported file's extension. Drives cutoff/upgrade decisions:
    # an imported book whose quality ranks below its profile's cutoff is
    # "cutoff unmet" and eligible for an upgrade search. NULL until imported.
    quality: Mapped[str | None] = mapped_column(String(50))

    # Quality profile override. NULL => use the default `book` profile.
    quality_profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("quality_profiles.id"), index=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    author: Mapped["Author"] = relationship(  # noqa: F821
        "Author", back_populates="books"
    )
    editions: Mapped[list["Edition"]] = relationship(  # noqa: F821
        "Edition", back_populates="book", cascade="all, delete-orphan"
    )
    downloads: Mapped[list["Download"]] = relationship(  # noqa: F821
        "Download", back_populates="book"
    )
