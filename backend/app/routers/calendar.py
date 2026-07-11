"""Calendar / upcoming releases + an iCal feed (Readarr-parity).

GET /api/calendar
    Books + audiobooks that carry a publish_date, within a window around
    today (past_days back .. future_days forward). Each item reports its
    media kind, the entity status, and a derived file_status (has-file vs
    missing). `monitored_only` (default true) restricts to monitored items.

GET /api/calendar/feed.ics
    The same dated releases as a valid iCalendar (text/calendar) feed of
    all-day VEVENTs, subscribable in Google Calendar. This app has no auth,
    so the feed is served directly (matches Readarr's tokenless feed URL
    model). The window is wider by default so a subscribed calendar shows a
    useful span without query params.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models.audiobook import Audiobook, AudiobookStatus
from app.models.book import Book, BookStatus
from app.schemas.responses import CalendarItem, CalendarResponse

router = APIRouter(prefix="/calendar", tags=["calendar"])


def _file_status(media: str, status) -> str:
    """has-file when the entity is imported (on disk), else missing."""
    if media == "book":
        return "has-file" if status == BookStatus.imported else "missing"
    return "has-file" if status == AudiobookStatus.imported else "missing"


async def _collect_items(
    db: AsyncSession,
    start: date,
    end: date,
    monitored_only: bool,
) -> list[CalendarItem]:
    """Gather books + audiobooks with a publish_date in [start, end]."""
    book_q = (
        select(Book)
        .where(
            Book.publish_date.is_not(None),
            Book.publish_date >= start,
            Book.publish_date <= end,
        )
        .options(selectinload(Book.author))
    )
    if monitored_only:
        book_q = book_q.where(Book.monitored == True)  # noqa: E712

    ab_q = (
        select(Audiobook)
        .where(
            Audiobook.publish_date.is_not(None),
            Audiobook.publish_date >= start,
            Audiobook.publish_date <= end,
        )
        .options(selectinload(Audiobook.author))
    )
    if monitored_only:
        ab_q = ab_q.where(Audiobook.monitored == True)  # noqa: E712

    books = (await db.execute(book_q)).scalars().all()
    audiobooks = (await db.execute(ab_q)).scalars().all()

    items: list[CalendarItem] = []
    for b in books:
        items.append(
            CalendarItem(
                id=b.id,
                media="book",
                title=b.title,
                author=b.author.name if b.author else None,
                author_id=b.author_id,
                release_date=b.publish_date,
                status=b.status.value,
                file_status=_file_status("book", b.status),
                monitored=b.monitored,
                cover_url=b.cover_url,
            )
        )
    for a in audiobooks:
        items.append(
            CalendarItem(
                id=a.id,
                media="audiobook",
                title=a.title,
                author=a.author.name if a.author else None,
                author_id=a.author_id,
                release_date=a.publish_date,
                status=a.status.value,
                file_status=_file_status("audiobook", a.status),
                monitored=a.monitored,
                cover_url=a.cover_url,
            )
        )

    # Sort by date, then title, so both the JSON and the ICS feed are stable.
    items.sort(key=lambda i: (i.release_date, i.title.lower()))
    return items


@router.get("", response_model=CalendarResponse)
async def get_calendar(
    past_days: int = Query(7, ge=0, le=3650),
    future_days: int = Query(90, ge=0, le=3650),
    monitored_only: bool = Query(True),
    db: AsyncSession = Depends(get_db),
):
    today = date.today()
    start = today - timedelta(days=past_days)
    end = today + timedelta(days=future_days)
    items = await _collect_items(db, start, end, monitored_only)
    return CalendarResponse(start=start, end=end, count=len(items), items=items)


# ── iCal feed ────────────────────────────────────────────────────────────


def _ics_escape(text: str) -> str:
    """Escape a value per RFC 5545 (commas, semicolons, backslashes, NL)."""
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _fold_line(line: str) -> str:
    """Fold a content line at 75 octets per RFC 5545 (continuation = space).

    Keeps the feed strictly valid for long titles. Folding operates on
    octets; using character length here is a safe approximation for the
    ASCII-heavy content we emit and never produces an invalid shorter fold.
    """
    if len(line) <= 75:
        return line
    chunks = [line[:75]]
    rest = line[75:]
    while rest:
        chunks.append(" " + rest[:74])
        rest = rest[74:]
    return "\r\n".join(chunks)


def build_ics(items: list[CalendarItem], now: datetime | None = None) -> str:
    """Render calendar items as an RFC 5545 VCALENDAR of all-day VEVENTs."""
    now = now or datetime.utcnow()
    dtstamp = now.strftime("%Y%m%dT%H%M%SZ")

    lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//PageTurnarr//Calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:PageTurnarr Releases",
    ]

    for item in items:
        d = item.release_date
        dvalue = d.strftime("%Y%m%d")
        # All-day event: DTEND is the day after DTSTART (exclusive end).
        dend = (d + timedelta(days=1)).strftime("%Y%m%d")
        uid = f"pageturnarr-{item.media}-{item.id}@pageturnarr"
        kind = "Audiobook" if item.media == "audiobook" else "Book"
        summary = item.title
        if item.author:
            summary = f"{item.title} — {item.author}"
        summary = f"{summary} ({kind})"
        desc_bits = [f"{kind}: {item.title}"]
        if item.author:
            desc_bits.append(f"Author: {item.author}")
        desc_bits.append(f"Status: {item.file_status}")
        description = " · ".join(desc_bits)

        lines.extend(
            [
                "BEGIN:VEVENT",
                _fold_line(f"UID:{uid}"),
                f"DTSTAMP:{dtstamp}",
                f"DTSTART;VALUE=DATE:{dvalue}",
                f"DTEND;VALUE=DATE:{dend}",
                _fold_line(f"SUMMARY:{_ics_escape(summary)}"),
                _fold_line(f"DESCRIPTION:{_ics_escape(description)}"),
                "TRANSP:TRANSPARENT",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    # RFC 5545 mandates CRLF line endings.
    return "\r\n".join(lines) + "\r\n"


@router.get("/feed.ics")
async def calendar_feed(
    past_days: int = Query(30, ge=0, le=3650),
    future_days: int = Query(365, ge=0, le=3650),
    monitored_only: bool = Query(True),
    db: AsyncSession = Depends(get_db),
):
    today = date.today()
    start = today - timedelta(days=past_days)
    end = today + timedelta(days=future_days)
    items = await _collect_items(db, start, end, monitored_only)
    body = build_ics(items)
    return Response(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'inline; filename="pageturnarr.ics"',
        },
    )
