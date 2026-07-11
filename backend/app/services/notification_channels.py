"""DB-configured notification channels — delivery + event fan-out.

Complements the env-driven Discord/Obsidian path in notifier.py with
first-class, per-user channels stored as NotificationConfig rows. Each row
is one channel (discord/email/telegram/webhook) with a JSON `config` and an
`events` subset of (grab, import, fail).

`dispatch_event(event, payload, db)` loads every enabled channel subscribed
to `event` and delivers to each, swallowing errors per channel (a broken
Telegram token must never fail an import). `send_to_channel` does the actual
per-type delivery and is reused by the router's /test endpoint.

Email reuses kindle.py's SMTP approach (starttls + login + send_message),
running the blocking send in a thread.
"""
from __future__ import annotations

import asyncio
import json
import logging
import smtplib
import ssl
from email.message import EmailMessage

import httpx

from app.config import settings
from app.models.notification import NotificationConfig, NotificationType

logger = logging.getLogger("pageturnarr.notifications")


def parse_config(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else {}
    except (ValueError, TypeError):
        return {}


def parse_events(raw: str | None) -> list[str]:
    valid = {"grab", "import", "fail"}
    parts = [p.strip().lower() for p in (raw or "").split(",") if p.strip()]
    return [p for p in parts if p in valid]


# ── Message shaping ──────────────────────────────────────────────────────


def _event_title(event: str, payload: dict) -> str:
    media = payload.get("media_label", "Item")
    if event == "grab":
        return f"{media} grabbed"
    if event == "fail":
        return f"{media} import failed"
    return f"{media} imported"


def _plain_message(event: str, payload: dict) -> str:
    """A one-line, channel-agnostic message body."""
    title = payload.get("title", "Unknown")
    author = payload.get("author", "Unknown Author")
    head = _event_title(event, payload)
    line = f"{head}: {title} by {author}"
    if event == "fail" and payload.get("error"):
        line += f" — {payload['error']}"
    elif payload.get("output_path"):
        line += f"\n{payload['output_path']}"
    return line


# ── Per-channel senders (each returns (ok, detail)) ──────────────────────


async def _send_discord(config: dict, event: str, payload: dict) -> tuple[bool, str]:
    url = config.get("webhook_url") or config.get("url")
    if not url:
        return False, "discord channel missing webhook_url"
    color = {
        "grab": 0x3B82F6,   # blue
        "import": 0x22C55E,  # green
        "fail": 0xEF4444,    # red
    }.get(event, 0x6B7280)
    embed = {
        "title": _event_title(event, payload),
        "description": _plain_message(event, payload),
        "color": color,
    }
    if payload.get("cover_url"):
        embed["thumbnail"] = {"url": payload["cover_url"]}
    body = {"username": "Pageturnarr", "embeds": [embed]}
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(url, json=body)
        if resp.status_code not in (200, 204):
            return False, f"discord returned {resp.status_code}: {resp.text[:200]}"
    return True, "delivered"


async def _send_webhook(config: dict, event: str, payload: dict) -> tuple[bool, str]:
    url = config.get("url")
    if not url:
        return False, "webhook channel missing url"
    headers = config.get("headers") or {}
    body = {
        "event": event,
        "title": payload.get("title"),
        "author": payload.get("author"),
        "media": payload.get("media"),
        "status": payload.get("file_status"),
        "output_path": payload.get("output_path"),
        "error": payload.get("error"),
        "cover_url": payload.get("cover_url"),
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(url, json=body, headers=headers)
        if resp.status_code >= 400:
            return False, f"webhook returned {resp.status_code}: {resp.text[:200]}"
    return True, f"delivered ({resp.status_code})"


async def _send_telegram(config: dict, event: str, payload: dict) -> tuple[bool, str]:
    token = config.get("bot_token")
    chat_id = config.get("chat_id")
    if not token or not chat_id:
        return False, "telegram channel missing bot_token or chat_id"
    text = f"{_event_title(event, payload)}\n{_plain_message(event, payload)}"
    api = f"https://api.telegram.org/bot{token}/sendMessage"
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(api, json={"chat_id": chat_id, "text": text})
        if resp.status_code != 200:
            return False, f"telegram returned {resp.status_code}: {resp.text[:200]}"
        data = resp.json()
        if not data.get("ok", False):
            return False, f"telegram error: {data.get('description', 'unknown')}"
    return True, "delivered"


def _send_email_sync(config: dict, event: str, payload: dict) -> tuple[bool, str]:
    """Blocking SMTP send mirroring kindle.py's approach. Threaded by caller."""
    to_addr = config.get("to") or settings.kindle_email
    host = config.get("smtp_host") or settings.smtp_host
    if not to_addr:
        return False, "email channel missing 'to'"
    if not host:
        return False, "no SMTP host configured (set smtp_host or config.smtp_host)"

    port = int(config.get("smtp_port") or settings.smtp_port or 587)
    username = config.get("smtp_username") or settings.smtp_username
    password = config.get("smtp_password") or settings.smtp_password
    from_addr = (
        config.get("from")
        or settings.smtp_from
        or username
        or "pageturnarr@localhost"
    )
    use_tls = config.get("smtp_use_tls")
    if use_tls is None:
        use_tls = settings.smtp_use_tls

    msg = EmailMessage()
    msg["Subject"] = f"Pageturnarr: {_event_title(event, payload)}"
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.set_content(_plain_message(event, payload))

    try:
        if use_tls:
            ctx = ssl.create_default_context()
            with smtplib.SMTP(host, port, timeout=60) as s:
                s.ehlo()
                s.starttls(context=ctx)
                s.ehlo()
                if username and password:
                    s.login(username, password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=60) as s:
                s.ehlo()
                if username and password:
                    s.login(username, password)
                s.send_message(msg)
        return True, f"emailed {to_addr}"
    except Exception as e:  # noqa: BLE001
        return False, f"SMTP send failed: {e}"


async def send_to_channel(
    channel: NotificationConfig, event: str, payload: dict
) -> tuple[bool, str]:
    """Deliver one event to one channel. Returns (ok, detail). Never raises."""
    config = parse_config(channel.config)
    try:
        if channel.type == NotificationType.discord:
            return await _send_discord(config, event, payload)
        if channel.type == NotificationType.webhook:
            return await _send_webhook(config, event, payload)
        if channel.type == NotificationType.telegram:
            return await _send_telegram(config, event, payload)
        if channel.type == NotificationType.email:
            return await asyncio.to_thread(_send_email_sync, config, event, payload)
        return False, f"unknown channel type {channel.type}"
    except Exception as e:  # noqa: BLE001 — fan-out must never raise
        return False, f"{type(e).__name__}: {e}"


# ── Event fan-out ────────────────────────────────────────────────────────


async def dispatch_event(event: str, payload: dict, db) -> None:
    """Deliver `event` to every enabled channel subscribed to it.

    Fire-and-forget: each channel's failure is logged + stamped on the row
    (last_error) but never raised, so notification problems can't fail an
    import. `db` is an AsyncSession; the caller owns its commit/rollback.
    """
    from sqlalchemy import select

    channels = (
        await db.execute(
            select(NotificationConfig).where(
                NotificationConfig.enabled == True  # noqa: E712
            )
        )
    ).scalars().all()
    if not channels:
        return

    targets = [c for c in channels if event in parse_events(c.events)]
    if not targets:
        return

    results = await asyncio.gather(
        *(send_to_channel(c, event, payload) for c in targets),
        return_exceptions=True,
    )
    for channel, res in zip(targets, results):
        if isinstance(res, Exception):
            ok, detail = False, str(res)
        else:
            ok, detail = res
        if ok:
            channel.last_error = None
        else:
            channel.last_error = detail
            logger.warning(
                "notification channel '%s' (%s) failed on %s: %s",
                channel.name,
                channel.type.value,
                event,
                detail,
            )
