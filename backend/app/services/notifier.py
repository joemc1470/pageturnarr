"""Notification fan-out — Discord webhook + Obsidian vault writer.

Both are fire-and-forget: called from post-process after a download
flips to imported or failed. Any error is logged and swallowed so a
failing notification path can never break a successful import.

Configured entirely via env — if neither is set, notify() is a
no-op. Each transport is independently toggleable.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from pathlib import Path

import httpx

from app.config import settings
from app.models.download import Download, DownloadType

logger = logging.getLogger(__name__)


# ── helpers ────────────────────────────────────────────────────────


def _rel(obj, attr):
    """Read a (possibly un-loaded async) relationship attr safely.

    In async SQLAlchemy, touching an unloaded relationship outside a
    greenlet raises MissingGreenlet. Callers here are best-effort
    notification helpers, so we swallow that and return None rather than
    let a lazy-load blow up a fire-and-forget notify.
    """
    try:
        return getattr(obj, attr)
    except Exception:  # noqa: BLE001 — incl. sqlalchemy MissingGreenlet
        return None


def _download_title(download: Download) -> str:
    """Pick the best human-readable title for a download."""
    if download.type == DownloadType.book:
        book = _rel(download, "book")
        if book is not None:
            return book.title
    if download.type == DownloadType.audiobook:
        ab = _rel(download, "audiobook")
        if ab is not None:
            return ab.title
    return download.title or "Unknown"


def _download_author(download: Download) -> str:
    """Return the author name if we can reach it without lazy-load."""
    if download.type == DownloadType.book:
        book = _rel(download, "book")
        author = _rel(book, "author") if book is not None else None
        if author is not None:
            return author.name
    if download.type == DownloadType.audiobook:
        ab = _rel(download, "audiobook")
        author = _rel(ab, "author") if ab is not None else None
        if author is not None:
            return author.name
    return "Unknown Author"


def _download_cover(download: Download) -> str | None:
    if download.type == DownloadType.book:
        book = _rel(download, "book")
        if book is not None:
            return book.cover_url
    if download.type == DownloadType.audiobook:
        ab = _rel(download, "audiobook")
        if ab is not None:
            return ab.cover_url
    return None


def _safe_filename(s: str) -> str:
    """Turn any string into a valid Obsidian note filename.

    Obsidian allows most characters but we keep it conservative:
    strip forward slashes, colons, and other problem chars; collapse
    whitespace; trim length.
    """
    s = re.sub(r"[\\/:*?\"<>|]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:120] or "untitled"


# ── Discord webhook ────────────────────────────────────────────────


async def _post_discord_webhook(payload: dict) -> None:
    url = settings.discord_webhook_url
    if not url:
        return
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code not in (200, 204):
                logger.warning(
                    f"discord webhook returned {resp.status_code}: "
                    f"{resp.text[:200]}"
                )
    except Exception as e:
        logger.warning(f"discord webhook post failed: {e}")


async def notify_discord_import(download: Download, success: bool) -> None:
    """Post an import-complete or import-failed embed to Discord."""
    if not settings.discord_webhook_url:
        return

    title = _download_title(download)
    author = _download_author(download)
    cover = _download_cover(download)
    media_label = (
        "Audiobook" if download.type == DownloadType.audiobook else "Book"
    )

    if success:
        color = 0x22C55E  # green-500
        status_text = f"{media_label} imported"
        description = f"**{title}** by {author}"
        if download.output_path:
            description += f"\n`{download.output_path}`"
    else:
        color = 0xEF4444  # red-500
        status_text = f"{media_label} import failed"
        err = download.error_message or "unknown error"
        description = f"**{title}** by {author}\n*{err}*"

    embed: dict = {
        "title": status_text,
        "description": description,
        "color": color,
        "timestamp": datetime.utcnow().isoformat(),
        "footer": {"text": f"pageturnarr · download #{download.id}"},
    }
    if cover:
        embed["thumbnail"] = {"url": cover}

    await _post_discord_webhook(
        {
            "username": "Pageturnarr",
            "embeds": [embed],
        }
    )


# ── Obsidian vault ─────────────────────────────────────────────────


def _render_note(download: Download, success: bool) -> str:
    """Build the markdown body for an Obsidian note."""
    title = _download_title(download)
    author = _download_author(download)
    cover = _download_cover(download)
    media_label = (
        "audiobook" if download.type == DownloadType.audiobook else "ebook"
    )
    now_iso = datetime.utcnow().strftime("%Y-%m-%d")

    tags = ["pageturnarr", media_label]
    if success:
        tags.append("imported")
    else:
        tags.append("failed")

    frontmatter_lines = [
        "---",
        f'title: "{title}"',
        f'author: "{author}"',
        f'media: {media_label}',
        f'status: {"imported" if success else "failed"}',
        f'added: {now_iso}',
        f"tags: [{', '.join(tags)}]",
    ]
    if download.output_path:
        frontmatter_lines.append(f'file: "{download.output_path}"')
    if cover:
        frontmatter_lines.append(f'cover: "{cover}"')
    frontmatter_lines.append("---")

    body_lines: list[str] = []
    if cover:
        body_lines.append(f"![cover]({cover})")
        body_lines.append("")
    body_lines.append(f"# {title}")
    body_lines.append("")
    body_lines.append(f"By [[{author}]]")
    body_lines.append("")
    if success:
        body_lines.append(f"Imported as {media_label} on {now_iso}.")
        if download.output_path:
            body_lines.append("")
            body_lines.append(f"`{download.output_path}`")
    else:
        body_lines.append(f"Import **failed** on {now_iso}.")
        if download.error_message:
            body_lines.append("")
            body_lines.append(f"> {download.error_message}")

    return "\n".join(frontmatter_lines + [""] + body_lines) + "\n"


async def _write_obsidian_note(download: Download, success: bool) -> None:
    vault_path = settings.obsidian_vault_path
    if not vault_path:
        return

    # Pageturnarr writes under <vault>/Pageturnarr/<media>/<title>.md so
    # notes are easy to wikilink and filter by media type.
    title = _safe_filename(_download_title(download))
    media_folder = (
        "Audiobooks" if download.type == DownloadType.audiobook else "Books"
    )
    target_dir = Path(vault_path) / "Pageturnarr" / media_folder
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        logger.warning(f"obsidian: could not create {target_dir}: {e}")
        return

    target_file = target_dir / f"{title}.md"
    note = _render_note(download, success)

    def _sync_write():
        try:
            target_file.write_text(note, encoding="utf-8")
        except Exception as e:
            logger.warning(f"obsidian: could not write {target_file}: {e}")

    # File IO off the event loop
    await asyncio.to_thread(_sync_write)
    logger.info(f"obsidian: wrote note {target_file}")


# ── Fan-out ────────────────────────────────────────────────────────


def _build_payload(download: Download, event: str) -> dict:
    """Channel-agnostic payload for the DB notification fan-out."""
    media_label = (
        "Audiobook" if download.type == DownloadType.audiobook else "Book"
    )
    file_status = "has-file" if event == "import" else "missing"
    return {
        "event": event,
        "media": "audiobook" if download.type == DownloadType.audiobook else "book",
        "media_label": media_label,
        "title": _download_title(download),
        "author": _download_author(download),
        "cover_url": _download_cover(download),
        "output_path": download.output_path,
        "error": download.error_message,
        "file_status": file_status,
    }


async def _dispatch_db_channels(download: Download, event: str, db_session) -> None:
    """Fan out to DB-configured channels (best-effort)."""
    if db_session is None:
        return
    try:
        from app.services.notification_channels import dispatch_event

        await dispatch_event(event, _build_payload(download, event), db_session)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"db notification dispatch raised: {e}")


async def notify_on_import(
    download: Download, success: bool, db_session=None
) -> None:
    """Fire all notification channels in parallel, swallow errors.

    Called from postprocess right after the Download status flips. Fans out
    to the env Discord webhook + Obsidian writer (legacy, always) AND, when
    a db_session is supplied, to every enabled DB NotificationConfig
    subscribed to the import/fail event. Safe to call with no channels
    configured. Never raises — a failing notifier must not fail an import.
    """
    event = "import" if success else "fail"
    try:
        await asyncio.gather(
            notify_discord_import(download, success),
            _write_obsidian_note(download, success),
            _dispatch_db_channels(download, event, db_session),
            return_exceptions=True,
        )
    except Exception as e:
        logger.warning(f"notify_on_import: unexpected error: {e}")


async def notify_on_grab(download: Download, db_session=None) -> None:
    """Fire the 'grab' event to DB-configured channels (best-effort).

    The legacy env Discord/Obsidian path only covered import/fail; grab is a
    DB-channels-only event. No-op when no db_session is supplied.
    """
    try:
        await _dispatch_db_channels(download, "grab", db_session)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"notify_on_grab: unexpected error: {e}")
