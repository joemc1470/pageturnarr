"""Quality-profile service: seeding, lookup, and upgrade math.

This is the application layer over the QualityProfile model. It owns:

  * `seed_default_profiles` — create the canonical DEFAULT `book` and
    `audio` profiles on startup from the env defaults (idempotent).
  * `get_profile_for_book` / `get_profile_for_audiobook` — resolve the
    effective profile for an item (its own override, else its author's,
    else the kind default).
  * `is_quality_allowed`, `rank_of`, `is_upgrade`, `is_cutoff_unmet` —
    the pure-function predicates the scorer + upgrade pass call.

Kept deliberately small and synchronous where it can be (the predicates
take an already-loaded profile object), with thin async resolvers for the
DB lookups.
"""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.quality_profile import (
    QualityProfile,
    QualityProfileItem,
    MediaKind,
    BOOK_QUALITIES,
    AUDIO_QUALITIES,
)

logger = logging.getLogger("pageturnarr.quality")

DEFAULT_BOOK_PROFILE_NAME = "Default (eBook)"
DEFAULT_AUDIO_PROFILE_NAME = "Default (Audiobook)"

# Audio ladder ordered best -> worst (FLAC is lossless; M4B is the
# preferred container; MP3/AAC below). Used to seed the audio default.
DEFAULT_AUDIO_ORDER = ["m4b", "flac", "mp3", "m4a", "aac"]


def _build_items(ordered_best_first: list[str], kind: MediaKind) -> list[QualityProfileItem]:
    """Turn a best-first list into ladder items.

    Position is assigned so the BEST format gets the HIGHEST position
    (Readarr-style: bigger position == more preferred). Every seeded item
    is `allowed` — users can toggle later via the CRUD API.
    """
    n = len(ordered_best_first)
    items: list[QualityProfileItem] = []
    for idx, q in enumerate(ordered_best_first):
        items.append(
            QualityProfileItem(
                quality=q.lower(),
                allowed=True,
                # idx 0 (best) -> position n-1 (highest)
                position=n - 1 - idx,
                media_kind=kind,
            )
        )
    return items


async def seed_default_profiles(session: AsyncSession) -> dict[str, QualityProfile]:
    """Create the DEFAULT book + audio profiles if they don't exist.

    Idempotent: looks up by the canonical default names and the
    `is_default` + `media_kind` pair; only creates what's missing. Returns
    a {"book": ..., "audio": ...} map of the (existing or new) defaults.

    The book ladder mirrors `settings.preferred_book_formats` order so the
    pre-quality-profile behavior carries over exactly. The audio ladder
    uses a sensible built-in default order.
    """
    out: dict[str, QualityProfile] = {}

    # ── Book default ────────────────────────────────────────────────
    existing_book = (
        await session.execute(
            select(QualityProfile).where(
                QualityProfile.media_kind == MediaKind.book,
                QualityProfile.is_default == True,  # noqa: E712
            )
        )
    ).scalars().first()
    if existing_book is None:
        # Order from env, then append any known book qualities not listed
        # so every legal format has a (lower) rank rather than being
        # silently un-rankable.
        env_order = [f.lower() for f in settings.preferred_book_formats]
        full_order = env_order + [q for q in BOOK_QUALITIES if q not in env_order]
        prof = QualityProfile(
            name=DEFAULT_BOOK_PROFILE_NAME,
            media_kind=MediaKind.book,
            # Cutoff defaults to the single best format — i.e. only an EPUB
            # (or whatever ranks #1) satisfies the cutoff, so anything worse
            # is upgrade-eligible. Conservative + matches "want the best".
            cutoff=full_order[0] if full_order else None,
            upgrade_allowed=True,
            is_default=True,
            items=_build_items(full_order, MediaKind.book),
        )
        session.add(prof)
        await session.flush()
        out["book"] = prof
        logger.info("seed_default_profiles: created book default '%s'", prof.name)
    else:
        out["book"] = existing_book

    # ── Audio default ───────────────────────────────────────────────
    existing_audio = (
        await session.execute(
            select(QualityProfile).where(
                QualityProfile.media_kind == MediaKind.audio,
                QualityProfile.is_default == True,  # noqa: E712
            )
        )
    ).scalars().first()
    if existing_audio is None:
        order = DEFAULT_AUDIO_ORDER + [
            q for q in AUDIO_QUALITIES if q not in DEFAULT_AUDIO_ORDER
        ]
        prof = QualityProfile(
            name=DEFAULT_AUDIO_PROFILE_NAME,
            media_kind=MediaKind.audio,
            cutoff=order[0] if order else None,
            upgrade_allowed=True,
            is_default=True,
            items=_build_items(order, MediaKind.audio),
        )
        session.add(prof)
        await session.flush()
        out["audio"] = prof
        logger.info("seed_default_profiles: created audio default '%s'", prof.name)
    else:
        out["audio"] = existing_audio

    return out


async def get_default_profile(
    session: AsyncSession, kind: MediaKind
) -> QualityProfile | None:
    """Fetch the default profile for a media kind (book|audio)."""
    return (
        await session.execute(
            select(QualityProfile).where(
                QualityProfile.media_kind == kind,
                QualityProfile.is_default == True,  # noqa: E712
            )
        )
    ).scalars().first()


async def _resolve(
    session: AsyncSession,
    explicit_id: int | None,
    author_id: int | None,
    kind: MediaKind,
) -> QualityProfile | None:
    """Resolution chain: item override -> author default -> kind default."""
    if explicit_id is not None:
        prof = await session.get(QualityProfile, explicit_id)
        if prof is not None:
            return prof
    if author_id is not None:
        from app.models.author import Author

        author = await session.get(Author, author_id)
        if author is not None and author.quality_profile_id is not None:
            prof = await session.get(QualityProfile, author.quality_profile_id)
            if prof is not None:
                return prof
    return await get_default_profile(session, kind)


async def get_profile_for_book(session: AsyncSession, book) -> QualityProfile | None:
    """Effective profile for a Book: its override, author's, else default."""
    return await _resolve(
        session, book.quality_profile_id, book.author_id, MediaKind.book
    )


async def get_profile_for_audiobook(session: AsyncSession, ab) -> QualityProfile | None:
    """Effective profile for an Audiobook: override, author's, else default."""
    return await _resolve(
        session, ab.quality_profile_id, ab.author_id, MediaKind.audio
    )


# ── Pure predicates (operate on an already-loaded profile) ──────────────


def is_quality_allowed(profile: QualityProfile | None, quality: str | None) -> bool:
    """True when `quality` is present in the ladder AND flagged allowed.

    A None profile means "no profile configured" — we don't reject on
    quality in that case (the scorer's other gates still apply), so this
    returns True to stay backwards-compatible.
    """
    if profile is None:
        return True
    if not quality:
        # No detectable quality in the release. Don't hard-reject on the
        # profile alone — let the rest of the scorer decide. (Readarr would
        # treat this as "Unknown"; we stay lenient.)
        return True
    return quality.lower() in profile.allowed_qualities()


def rank_of(profile: QualityProfile | None, quality: str | None) -> int | None:
    """Ladder position of `quality` (higher == better), or None."""
    if profile is None:
        return None
    return profile.position_of(quality)


def is_upgrade(
    profile: QualityProfile | None,
    candidate_quality: str | None,
    current_quality: str | None,
) -> bool:
    """Is `candidate_quality` a strict upgrade over `current_quality`?

    True only when both are ranked in the ladder and the candidate's
    position is strictly higher AND the candidate is allowed. If there's
    no current quality (item not yet imported), any allowed, ranked
    candidate counts as an upgrade (it's strictly better than "nothing").
    """
    if profile is None:
        return False
    if not is_quality_allowed(profile, candidate_quality):
        return False
    cand_pos = profile.position_of(candidate_quality)
    if cand_pos is None:
        return False
    if not current_quality:
        return True
    cur_pos = profile.position_of(current_quality)
    if cur_pos is None:
        # Current quality isn't in the ladder — treat any ranked candidate
        # as an upgrade.
        return True
    return cand_pos > cur_pos


def is_cutoff_unmet(profile: QualityProfile | None, current_quality: str | None) -> bool:
    """True when the current quality ranks BELOW the profile's cutoff.

    "Cutoff unmet" == we should still look for a better release. Rules:
      * No profile, or upgrades disabled -> never unmet (False).
      * No cutoff set -> unmet whenever a better-ranked allowed quality
        exists above the current one (i.e. current isn't already the top).
      * Cutoff set -> unmet when current position < cutoff position.
      * Unknown current quality (None / not in ladder) -> NOT unmet (skip):
        we never re-grab an item already on disk whose quality we haven't
        recorded. New imports record quality, so they upgrade normally.
    """
    if profile is None or not profile.upgrade_allowed:
        return False

    cutoff_pos = profile.cutoff_position()
    cur_pos = profile.position_of(current_quality)

    if cutoff_pos is None:
        # No explicit cutoff: unmet if there's headroom above current.
        allowed_positions = [
            i.position for i in profile.items if i.allowed
        ]
        if not allowed_positions:
            return False
        top = max(allowed_positions)
        if cur_pos is None:
            # Unknown current quality: don't chase an upgrade (avoid re-grabbing
            # an on-disk item whose quality we simply haven't recorded yet).
            return False
        return cur_pos < top

    if cur_pos is None:
        # Unknown current quality: don't chase an upgrade (avoid re-grabbing an
        # on-disk item whose quality we haven't recorded). Manual search still works.
        return False
    return cur_pos < cutoff_pos
