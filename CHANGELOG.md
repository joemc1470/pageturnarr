# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
once it reaches 1.0.

## [0.1.0] — 2026-07-11

Initial public release — nothing earlier was ever published, so the
first tag carries the whole story, torrents included.

### Torrents

- qBittorrent (Web API v2) and Deluge (Web JSON-RPC) as torrent download
  clients alongside SABnzbd. Configure either or both; when both torrent
  clients are configured, qBittorrent takes new grabs. Downloads are
  queued even if a client is briefly unreachable, and retried
  automatically (including recovery when the torrent already exists in
  the client).
- Protocol preference (`PROTOCOL_PREFERENCE`): `prefer-usenet` (default),
  `prefer-torrent`, `usenet-only`, or `torrent-only`. When both protocols
  are available, releases are scored together and the preference breaks
  ties; among otherwise equal torrents, more seeders win.
- Torrent results from Prowlarr/torznab indexers enter the same search
  and scoring pipeline as Usenet results.
- Seed-safe imports: torrent downloads are copied or hardlinked into the
  library (never moved or deleted), so seeding continues after import.
- Torrent client settings are editable in the web UI (values saved there
  override environment values).

### Known limitations

Transmission is not yet supported, and torrent-specific quality knobs
(per-protocol size/format preferences, seed floors) are not yet exposed.
See [ROADMAP.md](ROADMAP.md).

### Core (initial release)

Initial public release. Pageturnarr has a working FastAPI backend and
React frontend for ebook and audiobook acquisition, with a tested core
pipeline: metadata search → indexer search → scoring → grab → SABnzbd →
post-process → organize → notify.

### Added

- Metadata search and monitoring against OpenLibrary and Google Books.
- Newznab indexer search (direct, or via Prowlarr) with a scoring engine
  for ranking releases by format, size, and preferred/blocked keywords.
- SABnzbd download integration, including offline resilience (downloads
  queue even if SABnzbd is briefly unreachable, with automatic retry) and
  category routing (books vs. audiobooks).
- Download lifecycle tracking: status transitions, progress/speed/ETA,
  retry of failed grabs, and title-based blocklisting.
- Post-processing pipeline: ebook organization by author/title, and
  audiobook ID3v2/MP4 tagging (title, author, series, narrator, cover art)
  with organization by author/series/title.
- Send-to-Kindle: converts and emails successful ebook imports to a
  registered Kindle address via SMTP.
- Quality profiles with per-profile cutoffs and automatic upgrades
  (re-grab when a better release appears).
- Database-backed indexer configuration, replacing the previous env-only
  setup, as the single source of truth for search.
- Import lists with exclusions, for auto-adding from external sources.
- Calendar view and iCal feed for upcoming releases.
- Notification channels: Discord webhook and Obsidian vault notes, with
  a shared per-media (books/audiobooks) template.
- Unified Library, Wanted, Add, Activity, Calendar, and Settings UI,
  replacing earlier duplicated per-media screens.
- Docker Compose deployment (backend + frontend containers).

### Known limitations

See [ROADMAP.md](ROADMAP.md) for the full list. Highlights: no torrent
client support, no tags or per-item overrides, hardcoded naming/folder
layout, no built-in authentication, and no database migration tooling yet
(schema changes require a fresh database).
