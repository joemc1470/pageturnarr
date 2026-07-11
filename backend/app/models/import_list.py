"""Import lists — Readarr-parity automatic-add sources.

An ImportList is a recurring source of works to pull into the library as
monitored + wanted. PageTurnarr's sources are OpenLibrary-native (NOT
Goodreads): an OpenLibrary list id, an OpenLibrary subject, or another
PageTurnarr instance's /api/books feed.

Each enabled list is synced on a 24h scheduler tick (and on demand via the
router). A sync resolves the source to a set of works, then for each work
that isn't already in the library — and isn't on the exclusion list — adds
a Book (and/or Audiobook) row stamped with the list's monitor level and
quality profile, respecting `auto_add`.

The ImportListExclusion table records titles a user removed so a later sync
doesn't silently re-add them (mirrors Readarr's "Exclusions" list).
"""
from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    String,
    Text,
    Boolean,
    DateTime,
    ForeignKey,
    Enum,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ImportListType(str, enum.Enum):
    """Supported import-list source kinds.

    * openlibrary_list    — an OpenLibrary list (source_config.list_id, and
                            optionally source_config.username for the
                            /people/{user}/lists/{id} path).
    * openlibrary_subject — an OpenLibrary subject (source_config.subject,
                            e.g. "science_fiction").
    * pageturnarr_instance — another PageTurnarr's /api/books
                            (source_config.url + source_config.api_key).
    """
    openlibrary_list = "openlibrary_list"
    openlibrary_subject = "openlibrary_subject"
    pageturnarr_instance = "pageturnarr_instance"


class ImportListMonitor(str, enum.Enum):
    """What monitor level newly added items get."""
    all = "all"          # add monitored
    none = "none"        # add unmonitored


class ImportList(Base):
    __tablename__ = "import_lists"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    type: Mapped[ImportListType] = mapped_column(
        Enum(ImportListType), index=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    # Source-specific config as a JSON object stored as text (SQLite-safe).
    # See ImportListType for the keys each source reads.
    source_config: Mapped[str | None] = mapped_column(Text)

    # New items are added with this monitor level.
    monitor: Mapped[ImportListMonitor] = mapped_column(
        Enum(ImportListMonitor), default=ImportListMonitor.all
    )

    # Quality profile stamped on items this list adds. NULL => the global
    # default for the media kind is used at scoring time.
    quality_profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("quality_profiles.id"), index=True
    )

    # When False, a sync resolves + reports candidates but adds nothing
    # (Readarr's "Add" vs. monitor-only behavior). Lets a user preview a
    # list before letting it write to the library.
    auto_add: Mapped[bool] = mapped_column(Boolean, default=True)

    # Which media kinds to create from each resolved work. Comma-separated
    # so we don't need a JSON column. Legal tokens: "books", "audiobooks".
    media_types: Mapped[str] = mapped_column(
        String(100), default="books", server_default="books"
    )

    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_sync_status: Mapped[str | None] = mapped_column(String(500))

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class ImportListExclusion(Base):
    """A title that must never be auto-added by an import-list sync.

    Keyed loosely on a normalized title (+ optional author) rather than a
    hard external id, because the same work can carry different OL keys
    across editions/sources. The sync lower-cases + strips the title and
    compares against `normalized_title`.
    """
    __tablename__ = "import_list_exclusions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    # Lower-cased, stripped title used for matching.
    normalized_title: Mapped[str] = mapped_column(String(1000), index=True)
    # Human-readable title as the user saw it (for the UI).
    title: Mapped[str] = mapped_column(String(1000))
    author: Mapped[str | None] = mapped_column(String(500))
    # Optional source key (OL work key etc.) for provenance/debugging.
    external_id: Mapped[str | None] = mapped_column(String(200), index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
