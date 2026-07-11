"""Blocklist — refuse to grab releases the user has rejected.

Scoring integration: if a release's guid is in the blocklist, it's
rejected (score -inf) regardless of how good it otherwise looks.
"""
from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class BlocklistEntry(Base):
    __tablename__ = "blocklist"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    # NZB guid — used by the scoring gate. Can be null if we're only
    # blocking by title.
    guid: Mapped[str | None] = mapped_column(String(1000), index=True)
    # Normalized title — makes it easy to block "any Foobar 2023 rip"
    # without knowing the exact guid. Stored lowercased + stripped
    # of punctuation.
    normalized_title: Mapped[str | None] = mapped_column(String(500), index=True)
    # Original release title as presented to the user — just for UI.
    release_title: Mapped[str] = mapped_column(String(1000))
    # Why this was blocked — optional, free-form.
    reason: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
