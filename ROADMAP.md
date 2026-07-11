# Roadmap

Pageturnarr is a young project (v0.1.0) with a solid, tested acquisition core:
metadata search → indexer search → scoring → grab → SABnzbd → post-process →
organize → notify. This document lists the known gaps versus a mature
*arr-style tool, so contributors can see where help is most useful.

Nothing here is scheduled or promised. Items are ordered roughly by how often
they come up as blockers for real usage, not by difficulty. Complexity labels
are a rough guide for picking a first issue, not a commitment.

If you want to pick something up, open an issue first (or comment on an
existing one) so effort doesn't collide, then see
[CONTRIBUTING.md](CONTRIBUTING.md) for dev setup.

## Release gates (before calling this production-ready)

These are the things standing between "works for the maintainer" and "safe
for a stranger to self-host". Three of the original four shipped in the
v0.1.0 release prep: durable **Alembic migrations** (with backup/restore),
***arr-style API-key authentication** on all `/api/*` routes, and a **clean
lint baseline** (ruff + frontend ESLint, both enforced by CI). One remains:

- **End-to-end dogfood of both media types** — a full ebook and audiobook
  run from metadata search through SABnzbd import, organization, and
  notification, including a failed/retried download and one quality
  upgrade. *(Complexity: medium — mostly manual verification + bugfixes.)*

## Feature gaps (help wanted)

> **Shipped in v0.2.0:** qBittorrent torrent support. Torrents now download
> alongside SABnzbd (Usenet) — `PROTOCOL_PREFERENCE` controls which protocol
> wins, seeders break ties, and imports are copied or hardlinked so seeding
> continues. Torrent results from Prowlarr/torznab indexers are no longer
> filtered out.

- **More torrent clients and torrent-specific quality knobs** — qBittorrent
  and Deluge are supported today; Transmission is not.
  Per-protocol size/format preferences and seed floors would help heavy
  torrent users. *(Complexity: medium–large.)*
- **Tags and per-item configuration** — everything is governed by global
  settings right now. Per-book/per-author tags and overrides (quality
  profile, monitored state, root folder) are a common *arr-suite feature
  this doesn't have yet. *(Complexity: medium.)*
- **Naming and folder templates** — output layout
  (`{author}/{title}/{title}.{ext}` for books, plus a series folder for
  audiobooks) is hardcoded in the post-processing service. Configurable
  naming tokens, like Sonarr/Radarr's, would let people match their
  existing library layout instead of adopting this one.
  *(Complexity: medium.)*
- **Richer history and manual import** — download status transitions
  exist, but there's no immutable event history, no manual import UI for
  fixing a mis-matched or partially-organized download, and no
  "blocklist and search again" action from history. *(Complexity: large.)*
- **Readarr database import** — a migration tool to pull an existing
  Readarr library, wanted list, and history into Pageturnarr would lower
  the switching cost for anyone leaving Readarr. *(Complexity: large.)*
- **Broader notification channels** — Discord webhook and Obsidian vault
  notes exist today. Email, Telegram, generic webhook, and
  Apprise/Gotify support would cover more setups. *(Complexity: small per
  channel.)*
- **Ebook metadata embedding** — the `calibre_path` setting exists but
  metadata embedding into EPUB (ISBN, publisher, author) via `calibredb`
  is not yet implemented. *(Complexity: small.)*
- **Audio format conversion** — M4A/MP3 audiobooks are tagged in place but
  not converted to M4B. *(Complexity: medium — needs an ffmpeg dependency
  and re-encoding logic.)*
- **Chapter extraction** — parsing M4B chapter markers into the database
  for a richer audiobook detail view. *(Complexity: medium.)*

## Won't fix / out of scope for now

- Goodreads as a metadata source — this is the dependency that broke
  Readarr when Goodreads locked down its API. Pageturnarr intentionally
  uses OpenLibrary and Google Books instead, and isn't looking to add it
  back.

## How to help

Check open issues labeled `help wanted` and `good first issue` on GitHub.
Small, well-scoped fixes (a single notification channel, a single missing
config knob) are easier to review and land than large ones — if you want to
take on something in the "large" bucket, open an issue to talk through the
approach first.
