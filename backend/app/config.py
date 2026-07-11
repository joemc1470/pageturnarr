from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import AliasChoices, Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    app_name: str = "Pageturnarr"
    debug: bool = False
    log_level: str = "INFO"

    # Database
    database_url: str = "sqlite+aiosqlite:////config/pageturnarr.db"

    # ── Migrations & backups ─────────────────────────────────────
    # Run Alembic on startup: fresh DBs are created at the current
    # schema head; a pre-existing DB whose schema matches baseline
    # 0001 is auto-stamped and then upgraded. Turn this off to manage
    # migrations manually (e.g. `alembic upgrade head` in an init
    # container). Env: PAGETURNARR_AUTO_MIGRATE=0/1.
    auto_migrate: bool = Field(
        default=True,
        validation_alias=AliasChoices("PAGETURNARR_AUTO_MIGRATE", "AUTO_MIGRATE"),
    )
    # Directory SQLite backups are written to. Relative paths resolve
    # against the process working directory (same as database_url).
    backup_dir: str = Field(
        default="./backups",
        validation_alias=AliasChoices("PAGETURNARR_BACKUP_DIR", "BACKUP_DIR"),
    )
    # How many backups to keep. Older snapshots beyond this count are
    # pruned (oldest first) after each new backup.
    backup_retention: int = Field(
        default=7,
        validation_alias=AliasChoices("PAGETURNARR_BACKUP_RETENTION", "BACKUP_RETENTION"),
    )

    # Library paths
    books_root: str = "/books/ebooks"
    audiobooks_root: str = "/books/audiobooks"

    # Post-processing
    enable_postprocess: bool = True
    calibre_path: str = "calibredb"  # Path to calibre tools or "calibredb" if in PATH

    # SABnzbd — set via env (SABNZBD_URL, SABNZBD_API_KEY).
    # Default URL assumes a docker-compose deploy where SAB is on the
    # same network with container name `sabnzbd`. Secrets have no
    # default — they MUST come from env.
    sabnzbd_url: str = "http://sabnzbd:8080"
    sabnzbd_api_key: str = ""

    # Deluge (torrent downloader). deluge_url carries a docker-compose
    # default so it's non-empty even when unused; the real "Deluge is
    # wired up" signal is a set deluge_password (the web JSON-RPC needs
    # auth). Protocol routing treats Deluge as available iff the password
    # is set — see app.services.protocol.
    deluge_url: str = "http://deluge:8112"
    deluge_password: str = ""

    # qBittorrent (torrent downloader). Unlike sabnzbd_url/deluge_url this
    # has NO default, so bool(qbittorrent_url) is a genuine "configured"
    # signal used to gate torrent inclusion in search.
    qbittorrent_url: str = ""
    qbittorrent_username: str = "admin"
    qbittorrent_password: str = ""
    # Category/label applied to torrents added to qBittorrent. Empty =
    # fall back to the type-based category ("books"/"audiobooks"), mirroring
    # the SABnzbd category convention.
    qbittorrent_category: str = ""

    # ── Protocol routing ─────────────────────────────────────────
    # How search/scoring/grab treat usenet vs torrent results:
    #   prefer-usenet  — include both; nudge usenet ahead in scoring
    #   prefer-torrent — include both; nudge torrent ahead in scoring
    #   usenet-only    — drop torrent results at the search layer
    #   torrent-only   — drop usenet results at the search layer
    # Effective inclusion also requires the matching client to be
    # configured (see app.services.protocol). Default preserves the
    # historical usenet-first behavior.
    protocol_preference: str = "prefer-usenet"
    # Scoring nudge for the preferred protocol. Deliberately MODEST on the
    # scorer's scale: format bonuses span 20→5 and popularity caps at 10,
    # so a full-band-ish 10.0 reliably breaks near-ties toward the
    # preferred protocol WITHOUT letting protocol override a clearly better
    # release (a large +50 would swamp quality entirely — not what "prefer"
    # means). Tunable per deployment.
    protocol_score_bonus: float = 10.0

    # Plex (optional)
    plex_url: str = ""
    plex_token: str = ""

    # Audiobookshelf integration (optional).
    # When both are set, pageturnarr fires a targeted library scan after
    # each successful import so new books appear in abs immediately.
    audiobookshelf_url: str = ""
    audiobookshelf_token: str = ""

    # Wanted-list automation
    # When True, the search_missing scheduler will auto-grab the top
    # indexer result for any book/audiobook that is both wanted AND
    # monitored. Defaults to False — user must opt in.
    auto_download_wanted: bool = False

    # ── Notifications ────────────────────────────────────────────
    # Discord webhook URL for import success/failure pings. Create
    # one in Discord: Server Settings → Integrations → Webhooks →
    # New Webhook → copy URL. Empty = disabled.
    discord_webhook_url: str = ""

    # Absolute path to an Obsidian vault. When set, pageturnarr
    # writes a markdown note per imported book/audiobook under
    # <vault>/Pageturnarr/Books/ or /Audiobooks/. Empty = disabled.
    # The vault must be writable by the pageturnarr container, so
    # you'll need a bind mount in docker-compose pointing at it.
    obsidian_vault_path: str = ""

    # ── Send-to-Kindle ───────────────────────────────────────────
    # When kindle_email + smtp_host are both set, every successful
    # ebook import is converted (via calibre's ebook-convert) to the
    # configured kindle_format and emailed as an attachment to
    # kindle_email. Amazon then receives it on the registered Kindle
    # device.
    #
    # Setup on Amazon's side:
    # 1. Find your @kindle.com address in Account → Manage Your Content
    #    and Devices → Preferences → Personal Document Settings.
    # 2. Add `smtp_from` (or whatever Reply-To you use) to the
    #    "Approved Personal Document E-mail List" — Amazon rejects
    #    attachments from unapproved senders.
    # 3. Files come through as Personal Documents and sync to all
    #    your registered Kindles within a few minutes.
    kindle_email: str = ""
    kindle_send_enabled: bool = False
    # Amazon's Send-to-Kindle now accepts epub natively (added late 2022)
    # and handles conversion server-side. Default = epub means we don't
    # need calibre installed in the container — just SMTP. Set to "azw3"
    # only if you want pre-conversion (requires `ebook-convert` on PATH).
    kindle_format: str = "epub"

    # SMTP — used by Send-to-Kindle. App passwords are the right
    # answer for Gmail (Settings → 2-step verification → App passwords).
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool = True

    # ── Release quality rules ────────────────────────────────────
    # Used by services/scoring.py to score and rank NZB results for
    # books. Comma-separated strings in env parse into lists via
    # Pydantic's default JSON/list handling.
    #
    # Preferred formats, ordered best → worst. Result gets a bonus
    # proportional to its rank (format at position 0 scores highest).
    preferred_book_formats: list[str] = Field(
        default=["epub", "azw3", "mobi", "pdf"]
    )
    # Acceptable ebook size window. Results outside [min, max] get a
    # hard penalty. Ebooks are usually 200KB to 50MB; sizes over 100MB
    # are almost always scan PDFs or bundled packs.
    min_book_size_kb: int = 100
    max_book_size_kb: int = 100_000
    # Tokens that, if found in the release title, score -inf (rejected).
    blocked_release_words: list[str] = Field(
        default=["comic", "magazine", "manga", "audiobook", "m4b", "mp3"]
    )
    # Tokens that add a small positive bonus when present.
    preferred_release_words: list[str] = Field(
        default=["retail", "proper", "repack"]
    )

    # Metadata providers
    google_books_api_key: str = ""
    openlibrary_base_url: str = "https://openlibrary.org"
    google_books_base_url: str = "https://www.googleapis.com/books/v1"

    # Prowlarr — preferred indexer aggregator. When prowlarr_api_key is
    # set, search routes its query through Prowlarr's /api/v1/search
    # endpoint and the per-indexer Newznab fallbacks below are skipped.
    prowlarr_url: str = ""
    prowlarr_api_key: str = ""
    # Legacy master switch for torrent inclusion. Kept for backward compat
    # but no longer consulted directly by the search path — effective
    # torrent inclusion is now DERIVED from protocol_preference + whether a
    # torrent client (qBittorrent/Deluge) is configured. See
    # app.services.protocol.torrents_included().
    prowlarr_include_torrents: bool = False

    # Newznab indexers — direct fallback when Prowlarr isn't configured.
    nzbgeek_url: str = "https://api.nzbgeek.info"
    nzbgeek_api_key: str = ""
    nzbplanet_url: str = "https://api.nzbplanet.net"
    nzbplanet_api_key: str = ""

    # Scheduler
    search_interval_hours: int = 6
    import_interval_minutes: int = 15

    # CORS
    cors_origins: list[str] = Field(
        default=["http://localhost:5173", "http://localhost:3000", "http://localhost:8000"]
    )

    # ── Auth ─────────────────────────────────────────────────────
    # Every /api/* request must carry the generated API key (X-Api-Key
    # header or ?apikey= query param) — Sonarr/Radarr-style. Set to True
    # only for trusted LAN-only deployments; the repo is public and
    # self-hosters WILL end up exposing this on the internet.
    pageturnarr_auth_disabled: bool = False


settings = Settings()
