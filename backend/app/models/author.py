from datetime import datetime
from sqlalchemy import String, Text, DateTime, Boolean, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class Author(Base):
    __tablename__ = "authors"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(500), index=True)
    sort_name: Mapped[str | None] = mapped_column(String(500), index=True)
    biography: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(2000))

    # External IDs
    openlibrary_id: Mapped[str | None] = mapped_column(String(100), unique=True, index=True)
    goodreads_id: Mapped[str | None] = mapped_column(String(100))
    wikipedia_url: Mapped[str | None] = mapped_column(String(2000))

    # Library path
    path: Mapped[str | None] = mapped_column(String(2000))

    # Default quality profile applied to books/audiobooks seeded under this
    # author (sync_monitored_authors stamps new rows with it). NULL => the
    # global default profile for each media kind is used at scoring time.
    quality_profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("quality_profiles.id"), index=True
    )

    # Monitoring
    monitored: Mapped[bool] = mapped_column(Boolean, default=True)
    # Which media types to seed from this author's bibliography.
    # Comma-separated string so we don't need a JSON column on
    # SQLite. Legal tokens: "books", "audiobooks". Default "books"
    # for backwards compatibility with rows created before this
    # column existed.
    monitor_media_types: Mapped[str] = mapped_column(
        String(100), default="books", server_default="books"
    )
    # When sync_monitored_authors last fetched this author's
    # bibliography from OpenLibrary. NULL means it has never been
    # synced (i.e. we only have the books the user already added).
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    books: Mapped[list["Book"]] = relationship(  # noqa: F821
        "Book", back_populates="author", lazy="selectin"
    )
    audiobooks: Mapped[list["Audiobook"]] = relationship(  # noqa: F821
        "Audiobook", back_populates="author", lazy="selectin"
    )
