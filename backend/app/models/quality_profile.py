"""Quality profiles — the Readarr-parity scoring backbone.

A QualityProfile is an ORDERED ladder of qualities/formats, each flagged
`allowed` or not, plus a `cutoff` (the quality at/above which no further
upgrade is sought) and an `upgrade_allowed` switch. Books and audiobooks
have different quality sets — a profile declares which media kind its
ladder targets via `media_kind`.

Readarr semantics we mirror:
  * Each quality item has an `allowed` flag. A release whose parsed
    quality is NOT allowed (or not in the ladder at all) is rejected.
  * The ladder is ORDERED by preference. We store `position` such that a
    HIGHER position == MORE preferred (Readarr's UI lists best-at-top but
    stores worst-first; we keep the storage rule "bigger position wins"
    and document it so the scorer can rank by position directly).
  * `cutoff` names the quality that is "good enough". Once the on-disk
    quality is at/above the cutoff's position, no upgrade is sought even
    when `upgrade_allowed` is true.
  * `upgrade_allowed` globally gates whether this profile ever upgrades.

One canonical DEFAULT profile is seeded on startup from the env defaults
(config.preferred_book_formats order + the size window). Books/audiobooks/
authors with no explicit profile fall back to the default for their kind.
"""
from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    String,
    Integer,
    Boolean,
    DateTime,
    ForeignKey,
    Enum,
    func,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class MediaKind(str, enum.Enum):
    """Which media a quality ladder applies to.

    `book` and `audio` are the two real ladders. `both` is allowed on a
    profile that carries entries for either kind in one row — the item's
    own `media_kind` then disambiguates which ladder an entry belongs to.
    """
    book = "book"
    audio = "audio"
    both = "both"


# Canonical quality vocabularies. These are the legal `quality` tokens an
# item / a release's parsed format may take. Kept lowercase to match the
# scorer's normalization. Books and audio are deliberately disjoint.
BOOK_QUALITIES = ["epub", "azw3", "mobi", "pdf", "cbz", "cbr"]
AUDIO_QUALITIES = ["flac", "m4b", "m4a", "mp3", "aac"]


class QualityProfile(Base):
    __tablename__ = "quality_profiles"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)

    # Which ladder this profile targets. A `book` profile is selectable by
    # Books; an `audio` profile by Audiobooks; `both` carries entries for
    # either (each item tagged with its own media_kind).
    media_kind: Mapped[MediaKind] = mapped_column(
        Enum(MediaKind), default=MediaKind.book, index=True
    )

    # The quality token that is "good enough". When the current on-disk
    # quality's position is >= the cutoff item's position, no upgrade is
    # sought. NULL cutoff means "never satisfied" (always try to reach the
    # top allowed quality while upgrade_allowed is on).
    cutoff: Mapped[str | None] = mapped_column(String(50))

    # Global upgrade switch. False == grab once, never upgrade.
    upgrade_allowed: Mapped[bool] = mapped_column(Boolean, default=True)

    # Exactly one profile per kind may be the default fallback. Enforced in
    # application code (seed + CRUD), not a DB constraint, so the default
    # can be re-pointed without a migration.
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    items: Mapped[list["QualityProfileItem"]] = relationship(
        "QualityProfileItem",
        back_populates="profile",
        cascade="all, delete-orphan",
        order_by="QualityProfileItem.position",
        lazy="selectin",
    )

    # ── Convenience accessors used by the scorer ────────────────────────
    def allowed_qualities(self) -> set[str]:
        """Lowercased set of qualities flagged allowed."""
        return {i.quality.lower() for i in self.items if i.allowed}

    def position_of(self, quality: str | None) -> int | None:
        """Return the ladder position of `quality`, or None if absent.

        Higher position == more preferred. Used both for ranking a release
        and for cutoff/upgrade comparisons.
        """
        if not quality:
            return None
        q = quality.lower()
        for i in self.items:
            if i.quality.lower() == q:
                return i.position
        return None

    def cutoff_position(self) -> int | None:
        """Position of the cutoff quality, or None when no cutoff is set."""
        return self.position_of(self.cutoff)


class QualityProfileItem(Base):
    __tablename__ = "quality_profile_items"
    __table_args__ = (
        UniqueConstraint("profile_id", "quality", name="uq_profile_quality"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("quality_profiles.id", ondelete="CASCADE"), index=True
    )

    # The format/quality token, e.g. "epub", "m4b". Lowercase by convention.
    quality: Mapped[str] = mapped_column(String(50))
    # Whether releases of this quality are accepted at all.
    allowed: Mapped[bool] = mapped_column(Boolean, default=True)
    # Preference rank — HIGHER == more preferred.
    position: Mapped[int] = mapped_column(Integer, default=0)
    # For `both`-kind profiles, which ladder this entry belongs to. For
    # single-kind profiles it just mirrors the profile's media_kind.
    media_kind: Mapped[MediaKind] = mapped_column(
        Enum(MediaKind), default=MediaKind.book
    )

    profile: Mapped["QualityProfile"] = relationship(
        "QualityProfile", back_populates="items"
    )
