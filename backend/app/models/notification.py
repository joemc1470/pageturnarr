"""Notification channels — Readarr-parity, DB-configured fan-out targets.

Today notifier.py fans out to a Discord webhook + an Obsidian vault, both
read from env. This adds first-class, per-user notification channels stored
in the DB so multiple targets of multiple kinds can be configured and
toggled without redeploying.

A NotificationConfig is one channel: a `type` (discord/email/telegram/
webhook), an `enabled` flag, a `config` JSON blob holding that channel's
delivery settings, and an `events` list selecting which notify events fire
it (grab / import / fail). The notifier reads enabled rows at fan-out time
and delivers to each whose `events` includes the current event.

The legacy env Discord webhook + Obsidian writer stay in place — DB channels
are additive.
"""
from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import String, Text, Boolean, DateTime, Enum, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class NotificationType(str, enum.Enum):
    discord = "discord"     # config: {"webhook_url": "..."}
    email = "email"         # config: {"to": "...", optional SMTP overrides}
    telegram = "telegram"   # config: {"bot_token": "...", "chat_id": "..."}
    webhook = "webhook"     # config: {"url": "...", optional "headers": {}}


# The notify events a channel can subscribe to. Mirrors the existing notifier
# trigger points (import success, import failure) plus an explicit grab event.
NOTIFICATION_EVENTS = ("grab", "import", "fail")


class NotificationConfig(Base):
    __tablename__ = "notification_configs"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    type: Mapped[NotificationType] = mapped_column(
        Enum(NotificationType), index=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    # Channel-specific delivery settings as a JSON object (text-stored).
    config: Mapped[str | None] = mapped_column(Text)

    # Comma-separated subset of NOTIFICATION_EVENTS this channel fires on.
    # Default: all three. Stored as a string for SQLite simplicity.
    events: Mapped[str] = mapped_column(
        String(200), default="grab,import,fail", server_default="grab,import,fail"
    )

    last_error: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
