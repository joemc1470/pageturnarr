"""Protocol routing policy — the single source of truth for whether
usenet and/or torrent results participate in search, given the user's
``protocol_preference`` and which downloader clients are configured.

Kept intentionally tiny and pure so every call site (Prowlarr search,
the book/audiobook search services, scoring) derives inclusion the same
way instead of each re-reading ``prowlarr_include_torrents`` ad hoc.

Semantics table (client-configured gates applied on top):

    protocol_preference   usenet in search   torrent in search
    ------------------------------------------------------------
    prefer-usenet         yes                yes (if torrent client)
    prefer-torrent        yes                yes (if torrent client)
    usenet-only           yes                no
    torrent-only          no                 yes (if torrent client)

"prefer-*" changes only SCORING order (see app.services.scoring); the
"-only" modes are hard filters applied here at the search layer.
"""
from __future__ import annotations

from app.config import settings as _settings

PREFER_USENET = "prefer-usenet"
PREFER_TORRENT = "prefer-torrent"
USENET_ONLY = "usenet-only"
TORRENT_ONLY = "torrent-only"

USENET = "usenet"
TORRENT = "torrent"


def torrent_client_configured(settings=None) -> bool:
    """True when a torrent downloader is actually wired up.

    qBittorrent: ``qbittorrent_url`` is a real signal (no default).
    Deluge: ``deluge_url`` carries a compose default, so the genuine
    signal is a set ``deluge_password``.
    """
    if settings is not None:
        return bool(settings.qbittorrent_url) or bool(settings.deluge_password)
    from app.services.runtime_settings import rt

    return bool(rt("qbittorrent_url")) or bool(rt("deluge_password"))


def usenet_client_configured(settings=None) -> bool:
    """True when SABnzbd is wired up. ``sabnzbd_url`` has a compose default
    so it is effectively always configured — mirrors historical behavior
    where usenet was always searched."""
    s = settings or _settings
    return bool(s.sabnzbd_url)


def _preference(settings=None) -> str:
    if settings is not None:
        return settings.protocol_preference
    from app.services.runtime_settings import rt

    return rt("protocol_preference")


def torrents_included(settings=None) -> bool:
    """Whether torrent results should be included in search results."""
    return (
        _preference(settings) != USENET_ONLY
        and torrent_client_configured(settings)
    )


def usenet_included(settings=None) -> bool:
    """Whether usenet results should be included in search results."""
    return (
        _preference(settings) != TORRENT_ONLY
        and usenet_client_configured(settings)
    )


def protocol_allowed(protocol: str | None, settings=None) -> bool:
    """Final per-result gate: is a result of this protocol allowed through?

    Used by the search services to drop results the effective policy
    excludes (e.g. usenet results under ``torrent-only``). Unknown/empty
    protocol is treated as usenet (the historical default).
    """
    p = (protocol or USENET).lower()
    if p == TORRENT:
        return torrents_included(settings)
    return usenet_included(settings)


__all__ = [
    "PREFER_USENET",
    "PREFER_TORRENT",
    "USENET_ONLY",
    "TORRENT_ONLY",
    "USENET",
    "TORRENT",
    "torrent_client_configured",
    "usenet_client_configured",
    "torrents_included",
    "usenet_included",
    "protocol_allowed",
]
