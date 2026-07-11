import enum
from datetime import datetime, date
from sqlalchemy import String, Integer, Date, DateTime, ForeignKey, Enum, func, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class EditionFormat(str, enum.Enum):
    epub = "epub"
    mobi = "mobi"
    pdf = "pdf"
    azw3 = "azw3"
    djvu = "djvu"
    fb2 = "fb2"
    cbr = "cbr"
    cbz = "cbz"
    other = "other"


class Edition(Base):
    __tablename__ = "editions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id"), index=True)

    # Edition details
    title: Mapped[str | None] = mapped_column(String(1000))
    format: Mapped[EditionFormat] = mapped_column(Enum(EditionFormat), default=EditionFormat.epub)
    publisher: Mapped[str | None] = mapped_column(String(500))
    publish_date: Mapped[date | None] = mapped_column(Date)
    language: Mapped[str | None] = mapped_column(String(10))
    page_count: Mapped[int | None] = mapped_column(Integer)

    # IDs
    isbn_10: Mapped[str | None] = mapped_column(String(20), index=True)
    isbn_13: Mapped[str | None] = mapped_column(String(20), index=True)
    openlibrary_edition_id: Mapped[str | None] = mapped_column(String(100), index=True)

    # File
    path: Mapped[str | None] = mapped_column(String(2000))
    file_size: Mapped[int | None] = mapped_column(Integer)

    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    book: Mapped["Book"] = relationship("Book", back_populates="editions")  # noqa: F821
