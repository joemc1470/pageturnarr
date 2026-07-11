"""
Send-to-Kindle: emails imported ebooks to a registered @kindle.com address.

Trigger: called from the post-process success path right after the file lands
on disk (next to notify_abs_of_import / notify_on_import). Fire-and-forget;
errors are logged but never raised — a failed Kindle send must not roll back
an import that succeeded.

Flow per ebook:
  1. Resolve the imported file path (download.imported_path).
  2. If the file isn't already in `kindle_format`, convert via calibre's
     `ebook-convert` CLI to a sibling temp file.
  3. SMTP-send the file as an attachment to `kindle_email`.
  4. Log success/failure on the Download row.

Disabled (skipped, logged once at INFO) when any of these is false:
  - settings.kindle_send_enabled
  - settings.kindle_email
  - settings.smtp_host

Amazon side requires the sender (settings.smtp_from) to be in the user's
"Approved Personal Document E-mail List" or the email is silently dropped.
"""

from __future__ import annotations

import asyncio
import logging
import os
import smtplib
import ssl
import subprocess
import tempfile
from email.message import EmailMessage
from pathlib import Path

from app.config import settings
from app.models.download import Download, DownloadType

logger = logging.getLogger(__name__)


# Recognized ebook extensions, ordered by Kindle-readability.
# Anything in `_KINDLE_NATIVE` skips the conversion step entirely.
_KINDLE_NATIVE = {"azw3", "azw", "mobi", "kfx"}
_EBOOK_EXTS = _KINDLE_NATIVE | {"epub", "pdf"}


def _is_configured() -> bool:
    return bool(
        settings.kindle_send_enabled
        and settings.kindle_email
        and settings.smtp_host
    )


def _ext(path: str | os.PathLike) -> str:
    return Path(str(path)).suffix.lstrip(".").lower()


def _find_ebook_file(import_root: str) -> Path | None:
    """Return the first ebook file under `import_root` (file or dir)."""
    p = Path(import_root)
    if p.is_file() and _ext(p) in _EBOOK_EXTS:
        return p
    if p.is_dir():
        # Prefer kindle-native first, then epub, then pdf
        ranked = sorted(
            (f for f in p.rglob("*") if f.is_file() and _ext(f) in _EBOOK_EXTS),
            key=lambda f: (
                0 if _ext(f) in _KINDLE_NATIVE else (1 if _ext(f) == "epub" else 2),
                f.name,
            ),
        )
        if ranked:
            return ranked[0]
    return None


def _convert_to_kindle_format(src: Path, target_ext: str) -> Path | None:
    """Run `ebook-convert <src> <dst>` and return the output path, or None on failure."""
    if _ext(src) == target_ext:
        return src  # already the right format
    out_dir = Path(tempfile.mkdtemp(prefix="pt-kindle-"))
    dst = out_dir / (src.stem + f".{target_ext}")
    cmd = ["ebook-convert", str(src), str(dst)]
    try:
        # Ebook-convert can take 30-60s on large books; cap at 5 min so a
        # corrupt input doesn't hang the post-process worker forever.
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if result.returncode != 0:
            logger.warning(
                "kindle: ebook-convert failed (rc=%s) for %s\nstderr: %s",
                result.returncode,
                src,
                (result.stderr or "")[:500],
            )
            return None
        if not dst.exists():
            logger.warning("kindle: ebook-convert produced no output at %s", dst)
            return None
        return dst
    except FileNotFoundError:
        logger.warning(
            "kindle: ebook-convert not on PATH; install calibre or set "
            "kindle_format to the source format to skip conversion"
        )
        return None
    except subprocess.TimeoutExpired:
        logger.warning("kindle: ebook-convert timed out after 5min for %s", src)
        return None


def _send_email_with_attachment(file_path: Path, subject: str) -> bool:
    """Synchronous SMTP send. Returns True on success."""
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from or settings.smtp_username
    msg["To"] = settings.kindle_email
    # Amazon's Personal Document service ignores body text but uses the
    # subject as the document title — make it useful.
    msg.set_content(
        "Sent automatically by Pageturnarr. "
        "If you didn't expect this, your library may need its sender list checked."
    )

    data = file_path.read_bytes()
    msg.add_attachment(
        data,
        maintype="application",
        subtype="octet-stream",
        filename=file_path.name,
    )

    try:
        if settings.smtp_use_tls:
            ctx = ssl.create_default_context()
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=60) as s:
                s.ehlo()
                s.starttls(context=ctx)
                s.ehlo()
                if settings.smtp_username and settings.smtp_password:
                    s.login(settings.smtp_username, settings.smtp_password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=60) as s:
                s.ehlo()
                if settings.smtp_username and settings.smtp_password:
                    s.login(settings.smtp_username, settings.smtp_password)
                s.send_message(msg)
        return True
    except Exception as e:
        logger.warning(
            "kindle: SMTP send failed (host=%s file=%s): %s",
            settings.smtp_host,
            file_path.name,
            e,
        )
        return False


async def send_book_to_kindle(download: Download) -> bool:
    """
    Convert (if needed) and email an imported ebook to settings.kindle_email.
    Returns True on success, False otherwise. Always logs the result.
    """
    if not _is_configured():
        logger.debug(
            "kindle: skipped (enabled=%s email=%s smtp_host=%s)",
            settings.kindle_send_enabled,
            bool(settings.kindle_email),
            bool(settings.smtp_host),
        )
        return False

    if download.type != DownloadType.book:
        logger.debug("kindle: skipping non-book download %s", download.id)
        return False

    import_path = download.output_path
    if not import_path:
        logger.warning("kindle: download %s has no output_path", download.id)
        return False

    src = _find_ebook_file(import_path)
    if not src:
        logger.warning(
            "kindle: no ebook file found under %s for download %s",
            import_path,
            download.id,
        )
        return False

    target_ext = (settings.kindle_format or "azw3").lstrip(".").lower()

    # Heavy ops (subprocess + SMTP) → run in a thread so we don't block
    # the event loop. asyncio.to_thread returns the function's result.
    converted = await asyncio.to_thread(_convert_to_kindle_format, src, target_ext)
    if converted is None:
        # Conversion failed; fall back to sending the source format if
        # it's a kindle-native one. Otherwise bail.
        if _ext(src) in _KINDLE_NATIVE or _ext(src) == "epub":
            logger.info(
                "kindle: conversion failed, sending source %s as-is", src.suffix
            )
            converted = src
        else:
            return False

    # Subject = filename (Amazon uses this as the document title)
    subject = converted.stem
    sent = await asyncio.to_thread(_send_email_with_attachment, converted, subject)

    if sent:
        logger.info(
            "kindle: emailed %s (%d bytes) to %s",
            converted.name,
            converted.stat().st_size,
            settings.kindle_email,
        )
    return sent
