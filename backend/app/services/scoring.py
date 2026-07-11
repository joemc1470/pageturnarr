"""Release scoring for book NZB results.

Given an NZB result (from search_indexers) and a Book, return a score.
Higher = better. `-math.inf` = blocked. search_missing picks the top-
scoring result, and the search-downloads endpoint can sort by this to
push the best candidates to the top of the UI drawer.

The scoring philosophy is intentionally simple and readable. Every
component is configurable via app.config.settings — if a particular
weight feels wrong after a week of real use, twiddle the setting.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Iterable

from app.config import settings


@dataclass
class ScoredResult:
    """Wraps a raw result with a score + the reasons we gave that score.

    `reasons` is a list of (label, delta) tuples so the UI can show
    "why was this ranked first" without running the scorer twice.

    When a quality profile drove the score, `quality` carries the parsed
    format token and `is_upgrade` says whether this release would be a
    strict upgrade over the `current_quality` that was passed in.
    """
    result: object  # SearchResult / NzbResult — duck-typed
    score: float
    reasons: list[tuple[str, float]]
    blocked: bool = False
    quality: str | None = None
    is_upgrade: bool = False


# ── Helpers ─────────────────────────────────────────────────────────


def _normalize(s: str) -> str:
    """Lowercase + strip punctuation so token checks are robust."""
    return re.sub(r"[^a-z0-9\s]", " ", s.lower())


def _title_tokens(title: str) -> set[str]:
    return {t for t in _normalize(title).split() if len(t) > 2}


def _contains_all(haystack_tokens: set[str], needle_tokens: Iterable[str]) -> bool:
    needle = {t for t in needle_tokens if len(t) > 2}
    return bool(needle) and needle.issubset(haystack_tokens)


# Every quality token the parser can recognize, across both media kinds.
# Book + audio are disjoint vocabularies (see models.quality_profile).
_BOOK_FORMAT_RE = r"epub|azw3|mobi|pdf|cbz|cbr"
_AUDIO_FORMAT_RE = r"m4b|m4a|flac|mp3|aac"


def _detect_format(release_title: str, audio: bool = False) -> str | None:
    """Pull the file format/quality token out of a release title.

    Looks for both bracketed tokens ([EPUB], [M4B]) and bare extensions
    (.epub, epub). When `audio` is True the audio vocabulary is searched;
    otherwise the ebook vocabulary. Returns the lowercase token or None.
    """
    pattern = _AUDIO_FORMAT_RE if audio else _BOOK_FORMAT_RE
    m = re.search(rf"\b({pattern})\b", release_title, re.IGNORECASE)
    return m.group(1).lower() if m else None


def parse_quality(release_title: str, audio: bool = False) -> str | None:
    """Public alias for format detection (used by the upgrade pass)."""
    return _detect_format(release_title, audio=audio)


# ── Scorer ──────────────────────────────────────────────────────────


def score_book_release(
    result,
    book_title: str,
    author_name: str = "",
    blocked_guids: set[str] | None = None,
    blocked_titles: set[str] | None = None,
    profile=None,
    current_quality: str | None = None,
    audio: bool = False,
) -> ScoredResult:
    """Score a single NZB result for a given book.

    Args:
        result: An object with .title, .size, .grabs, .guid, .nzb_url.
            Works with both services/search/nzb_search.SearchResult
            and services/indexers/newznab.NzbResult.
        book_title: The wanted book title (from Book.title).
        author_name: Optional author string — adds a bonus if matched.
        blocked_guids: Optional set of guids to hard-reject. Used by
            the blocklist integration.
        blocked_titles: Optional set of normalized release titles to
            hard-reject. Matches Blocklist.normalized_title, so a user
            can block "any Foobar 2023 rip" without knowing its guid.
            Titles are compared after the same normalization the
            blocklist router applies (lowercase, punctuation stripped).
        profile: Optional QualityProfile. When given, the release's parsed
            quality MUST be in the profile's allowed set (else rejected),
            and ranking is driven by the profile's ladder position rather
            than the env `preferred_book_formats` order.
        current_quality: The item's current on-disk quality, if any. Used
            to compute `ScoredResult.is_upgrade` against the profile.
        audio: Parse the audio format vocabulary instead of the ebook one.

    Returns:
        ScoredResult with score, reasons, blocked flag, parsed quality, and
        an is_upgrade flag (vs current_quality, when a profile is given).
    """
    # Local import to avoid a circular import at module load (quality.py
    # imports nothing from scoring, but keep the dependency one-directional
    # and lazy regardless).
    from app.services import quality as quality_svc

    reasons: list[tuple[str, float]] = []
    score = 0.0

    title_norm = _normalize(result.title)
    title_tokens = set(title_norm.split())
    detected = _detect_format(result.title, audio=audio)

    # ── Hard rejects ────────────────────────────────────────────
    if blocked_guids and result.guid and result.guid in blocked_guids:
        return ScoredResult(result=result, score=-math.inf, reasons=[("blocklisted guid", -math.inf)], blocked=True)

    # Blocklist by normalized title. The router stores normalized_title
    # as lowercase + punctuation-collapsed-to-spaces + stripped; mirror
    # that here (our _normalize leaves internal whitespace, so collapse
    # runs of spaces before comparing).
    if blocked_titles:
        result_title_key = " ".join(title_norm.split())
        if result_title_key and result_title_key in blocked_titles:
            return ScoredResult(
                result=result,
                score=-math.inf,
                reasons=[("blocklisted title", -math.inf)],
                blocked=True,
            )

    # Reject if title doesn't contain every wanted token
    wanted_tokens = _title_tokens(book_title)
    if wanted_tokens and not _contains_all(title_tokens, wanted_tokens):
        return ScoredResult(
            result=result,
            score=-math.inf,
            reasons=[("title token mismatch", -math.inf)],
            blocked=True,
        )

    # Reject on blocked words. The default blocklist is ebook-oriented and
    # includes audio markers ("audiobook", "m4b", "mp3") so the BOOK pipeline
    # rejects audio rips. When scoring in audio mode those very tokens are
    # what we WANT, so skip any blocked word that is a valid audio quality.
    from app.models.quality_profile import AUDIO_QUALITIES

    _audio_skip = set(AUDIO_QUALITIES) | {"audiobook"} if audio else set()
    for word in settings.blocked_release_words:
        if not word:
            continue
        wl = word.lower()
        if wl in _audio_skip:
            continue
        if wl in title_norm:
            return ScoredResult(
                result=result,
                score=-math.inf,
                reasons=[(f"blocked word: {word}", -math.inf)],
                blocked=True,
                quality=detected,
            )

    # Size window (in KB). The min/max window is ebook-tuned (100KB..100MB);
    # audiobooks legitimately run hundreds of MB to multiple GB, so the
    # window is skipped in audio mode (the audiobook search path applies its
    # own size sanity in _score_result).
    size_kb = (result.size or 0) / 1024
    if not audio:
        if size_kb < settings.min_book_size_kb:
            return ScoredResult(
                result=result,
                score=-math.inf,
                reasons=[(f"too small: {int(size_kb)}KB", -math.inf)],
                blocked=True,
                quality=detected,
            )
        if size_kb > settings.max_book_size_kb:
            return ScoredResult(
                result=result,
                score=-math.inf,
                reasons=[(f"too large: {int(size_kb)}KB", -math.inf)],
                blocked=True,
                quality=detected,
            )

    # ── Quality-profile gate (Readarr-parity) ───────────────────
    # When a profile is supplied, the parsed quality must be in its
    # allowed set or the release is rejected outright. A detectable
    # quality that isn't allowed -> hard reject. (No detectable quality
    # is left to the other gates — see is_quality_allowed's leniency.)
    if profile is not None:
        if detected and not quality_svc.is_quality_allowed(profile, detected):
            return ScoredResult(
                result=result,
                score=-math.inf,
                reasons=[(f"quality {detected} not allowed by profile", -math.inf)],
                blocked=True,
                quality=detected,
            )

    # ── Positive scoring ────────────────────────────────────────
    # Format preference. With a profile, rank by ladder POSITION (higher
    # position == more preferred). Without one, fall back to the env
    # `preferred_book_formats` order (legacy 20/15/10/5 behavior).
    if profile is not None:
        pos = quality_svc.rank_of(profile, detected)
        if pos is not None:
            # Scale position into a bonus comparable to the old 0..20 band
            # so the rest of the weights stay meaningful. Top of an N-item
            # ladder lands at 20; each step down loses 20/N.
            ladder = max(len(profile.items), 1)
            bonus = round(20.0 * (pos + 1) / ladder, 2)
            score += bonus
            reasons.append((f"quality {detected} (rank {pos})", bonus))
        elif detected:
            reasons.append((f"quality {detected} (not in profile)", 0))
        else:
            reasons.append(("no quality in title", 0))
    elif detected:
        formats = [f.lower() for f in settings.preferred_book_formats]
        if detected in formats:
            rank = formats.index(detected)
            bonus = 20.0 - (rank * 5.0)  # 20/15/10/5 for top 4
            score += bonus
            reasons.append((f"format {detected}", bonus))
        else:
            reasons.append((f"format {detected} (not preferred)", 0))
    else:
        reasons.append(("no format in title", 0))

    # Author token bonus
    if author_name:
        author_tokens = _title_tokens(author_name)
        matched = author_tokens & title_tokens
        if matched:
            bonus = 8.0 * (len(matched) / max(len(author_tokens), 1))
            score += bonus
            reasons.append((f"author match ({len(matched)}/{len(author_tokens)})", bonus))

    # Preferred words
    for word in settings.preferred_release_words:
        if word and word.lower() in title_norm:
            score += 3.0
            reasons.append((f"preferred word: {word}", 3.0))

    # Popularity signal (grabs)
    if getattr(result, "grabs", 0):
        bonus = min(result.grabs / 5.0, 10.0)
        score += bonus
        reasons.append((f"grabs={result.grabs}", bonus))

    # Protocol preference. A MODEST nudge toward the preferred protocol so
    # near-ties break the right way without protocol overriding a clearly
    # better release (see settings.protocol_score_bonus). The "-only" modes
    # never reach here — they're hard-filtered at the search layer.
    proto = (getattr(result, "protocol", "usenet") or "usenet").lower()
    from app.services.runtime_settings import rt

    pref = rt("protocol_preference")
    if (pref == "prefer-usenet" and proto == "usenet") or (
        pref == "prefer-torrent" and proto == "torrent"
    ):
        bonus = settings.protocol_score_bonus
        score += bonus
        reasons.append((f"protocol {proto} preferred", bonus))

    # Gentle preference for smaller-but-not-tiny files (reading text
    # is rarely over 5MB; huge files are usually packs or scans). This
    # heuristic only makes sense for ebooks — skip it for audio, whose
    # files are legitimately hundreds of MB.
    if not audio:
        size_mb = size_kb / 1024
        if size_mb < 5:
            score += 4.0
            reasons.append(("size sweet spot (<5MB)", 4.0))
        elif size_mb < 20:
            score += 1.0
            reasons.append(("size ok (<20MB)", 1.0))

    # Upgrade flag: is this release strictly better than what we have?
    upgrade = False
    if profile is not None:
        upgrade = quality_svc.is_upgrade(profile, detected, current_quality)

    return ScoredResult(
        result=result,
        score=score,
        reasons=reasons,
        blocked=False,
        quality=detected,
        is_upgrade=upgrade,
    )


def sort_by_score(
    results: list,
    book_title: str,
    author_name: str = "",
    blocked_guids: set[str] | None = None,
    blocked_titles: set[str] | None = None,
    profile=None,
    current_quality: str | None = None,
    audio: bool = False,
) -> list[ScoredResult]:
    """Score every result and return them sorted best-first.

    Blocked results are still returned (so the UI can show "we
    rejected these and why") but sink to the bottom. When `profile` is
    given, scoring + ranking + upgrade detection are profile-driven.
    """
    scored = [
        score_book_release(
            r,
            book_title,
            author_name,
            blocked_guids,
            blocked_titles,
            profile=profile,
            current_quality=current_quality,
            audio=audio,
        )
        for r in results
    ]

    def _seeders(s) -> int:
        # Tie-break toward healthier torrents (more seeders). Only trust a
        # real int (usenet results have seeders=None → 0; duck-typed/mock
        # results without a numeric seeders are treated as 0 too).
        v = getattr(s.result, "seeders", None)
        return v if isinstance(v, int) and not isinstance(v, bool) else 0

    # Primary key: score; secondary: seeders (so "more seeders > fewer"
    # holds among otherwise-equal candidates).
    return sorted(scored, key=lambda s: (s.score, _seeders(s)), reverse=True)
