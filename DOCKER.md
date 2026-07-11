# Running Pageturnarr with Docker

Pageturnarr ships as one multi-architecture-ready image. The image builds the
React frontend and serves it from FastAPI, so no separate web server or
external Docker network is required.

## Quickstart

```sh
cp .env.example .env
docker compose up --build -d
```

Open `http://localhost:8000`. The default configuration starts without any
API keys; downloader and indexer features remain unavailable until their
optional settings are configured.

The Compose example uses named volumes, which Docker creates automatically.
To use host directories instead, replace a volume name with an absolute host
path, for example `./config:/config`. Ensure the configured `PUID` and `PGID`
can write to bind-mounted directories.

The commented SABnzbd service in `docker-compose.yml` demonstrates the shared
network and `/downloads` volume. Uncomment the service and its config volume,
then add the SABnzbd API key to `.env`. Configure SABnzbd's completed-download
folder beneath `/downloads` so its reported paths are also visible to
Pageturnarr.

## Volumes

| Container path | Purpose |
| --- | --- |
| `/config` | Persistent SQLite database, settings directory, and backups |
| `/books` | Managed ebook and audiobook libraries |
| `/downloads` | Download-client handoff and completed downloads |

All application state defaults beneath `/config`; preserving that one volume
preserves the database and container-side configuration. Library media and
download payloads remain on their dedicated volumes because they can be much
larger and often have different backup policies.

## Environment reference

| Variable | Default | Purpose |
| --- | --- | --- |
| `PUID` | `1000` | Numeric UID used by the non-root runtime process |
| `PGID` | `1000` | Numeric GID used by the non-root runtime process |
| `TZ` | `Etc/UTC` | IANA timezone name |
| `PAGETURNARR_IMAGE` | `pageturnarr:local` | Image name used by Compose |
| `PAGETURNARR_PORT` | `8000` | Host HTTP port |
| `APP_VERSION` | `dev` | OCI image version label at build time |
| `APP_NAME` | `Pageturnarr` | Display/API application name |
| `DEBUG` | `false` | Enable debug behavior and SQL logging |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `DATABASE_URL` | `sqlite+aiosqlite:////config/pageturnarr.db` | SQLAlchemy database URL |
| `BOOKS_ROOT` | `/books/ebooks` | Ebook library path |
| `AUDIOBOOKS_ROOT` | `/books/audiobooks` | Audiobook library path |
| `AUTO_DOWNLOAD_WANTED` | `false` | Automatically grab monitored wanted items |
| `SEARCH_INTERVAL_HOURS` | `6` | Wanted-search schedule interval |
| `IMPORT_INTERVAL_MINUTES` | `15` | Import schedule interval |
| `SABNZBD_URL` | `http://sabnzbd:8080` | SABnzbd URL on the Compose network |
| `SABNZBD_API_KEY` | blank | SABnzbd API key; blank disables successful handoff |
| `SABNZBD_PORT` | `8080` | Host port for the optional SABnzbd example |
| `PROWLARR_URL` | blank | Optional Prowlarr base URL |
| `PROWLARR_API_KEY` | blank | Optional Prowlarr API key |
| `GOOGLE_BOOKS_API_KEY` | blank | Optional Google Books API key |

`.env.example` contains every variable referenced by the Compose deployment.
Its values are portable defaults or empty placeholders; it contains no
credentials or host-specific addresses.

## Upgrade

For a locally built checkout:

```sh
git pull --ff-only
docker compose build --pull
docker compose up -d
```

For a published image, set `PAGETURNARR_IMAGE` to its versioned tag, then run:

```sh
docker compose pull
docker compose up -d
```

Compose recreates only this project when its image changes. Review release
notes before upgrading and avoid floating tags when repeatable deployments
matter.

## Backup and restore

Back up `/config` and `/books`; `/downloads` is normally transient. Stop the
Pageturnarr container before copying the SQLite database so the backup is
transactionally consistent:

```sh
docker compose stop pageturnarr
# Back up the pageturnarr_config and pageturnarr_books volumes with your volume tool.
docker compose start pageturnarr
```

Restore those volumes while the container is stopped. The image creates
`/config/backups` for backup tooling, but does not silently schedule or rotate
backups on the operator's behalf.

## Health and multi-architecture builds

The image healthcheck calls `GET /api/system/health`. Inspect it with
`docker compose ps` or query it directly.

The base images support both `linux/amd64` and `linux/arm64`. A registry build
can be produced with Buildx:

```sh
docker buildx build --platform linux/amd64,linux/arm64 --tag example/pageturnarr:VERSION --push .
```
