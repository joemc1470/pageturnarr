# Post-processing pipeline

How Pageturnarr turns a completed SABnzbd download into an organized,
tagged file in your library.

## Overview

The post-processing service handles:

1. **Ebook post-processing** — organizes downloaded `.epub`/`.pdf`/`.mobi`/`.azw3` files.
2. **Audiobook post-processing** — tags metadata and organizes downloaded `.m4b`/`.mp3`/`.m4a`/`.aac`/`.flac` files.
3. **SABnzbd webhook integration** — triggers post-processing automatically when a download completes.

## Architecture

- **`app/services/postprocess.py`** — core post-processing logic
  (`process_ebook`, `process_audiobook`, `handle_sabnzbd_webhook`, plus
  helpers for tagging, organization, and cover art).
- **`app/routers/downloads.py`** — exposes `POST /api/downloads/webhook/sabnzbd`.
- **`app/config.py`** — `books_root`, `audiobooks_root`, `enable_postprocess`,
  `calibre_path` (see the [README configuration table](../README.md#configuration)).

## Ebook post-processing

1. SABnzbd downloads an `.epub`/`.pdf`/`.mobi`/`.azw3` file.
2. The webhook triggers `POST /api/downloads/webhook/sabnzbd`.
3. `process_ebook(download, file_path)` runs.
4. The file is organized to `{books_root}/{author}/{title}/{title}.{ext}`.
5. `download.output_path` is set and status becomes `imported` (or `failed`
   on error).

Metadata is currently preserved through filename convention only — embedding
ISBN/publisher/author into the EPUB itself via `calibredb` is not yet
implemented (see [ROADMAP.md](../ROADMAP.md)).

## Audiobook post-processing

1. SABnzbd downloads an `.m4b`/`.m4a`/`.mp3`/`.aac`/`.flac` file.
2. The webhook triggers `POST /api/downloads/webhook/sabnzbd`.
3. `process_audiobook(download, file_path)` runs.
4. ID3v2 (MP3) or MP4 (M4B/M4A) tags are embedded: title, author, series
   (album), narrator (album artist), and cover art fetched from the
   audiobook's `cover_url`.
5. The file is organized to
   `{audiobooks_root}/{author}/{series}/{title}/{title}.m4b`.
6. `download.output_path` is set and status becomes `imported` (or `failed`
   on error).

Cover art fetch has a 10-second timeout; if it fails, the audiobook is still
processed without a cover.

### Tag mapping

| Ebook/MP3 field | MP4 (M4B/M4A) field | Source |
| --- | --- | --- |
| `TIT2` (title) | `©nam` | `audiobook.title` |
| `TPE1` (artist/author) | `©ART` | `audiobook.author.name` |
| `TALB` (album/series) | `©alb` | `audiobook.publisher` |
| `TPE2` (album artist/narrator) | `aART` / `soaa` | `audiobook.narrator` |
| `APIC` (cover) | `covr` | fetched from `audiobook.cover_url` |

## SABnzbd webhook setup

1. In SABnzbd: **Settings → Notifications → Webhook**.
2. Set the URL to `http://<pageturnarr-host>:8000/api/downloads/webhook/sabnzbd`.
3. Trigger on **Job Completed** and **Job Failed**.

Request body:

```json
{
  "nzo_id": "SABnzbd job ID",
  "job_name": "Download name from SABnzbd",
  "status": "complete or failed",
  "fail_message": "(optional) failure reason"
}
```

## Download status flow

```
queued → downloading → importing → imported   (success)
                     ↘ failed                  (download or post-process error)
```

## Troubleshooting

- **Post-processing hangs** — check whether the file is still locked by
  SABnzbd; make sure extraction has finished.
- **Cover art not embedding** — verify `cover_url` is reachable, returns a
  valid JPEG, and responds within 10 seconds.
- **Directory creation fails** — verify `books_root`/`audiobooks_root` exist
  and are writable by the container, and check filesystem permissions.
- **Webhook not triggering** — confirm the webhook URL and that SABnzbd can
  reach the Pageturnarr host on its port; check Pageturnarr logs for incoming
  webhook requests.
