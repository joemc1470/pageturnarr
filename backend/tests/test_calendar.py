"""Tests for the calendar / upcoming-releases surface + iCal feed.

Covers:
  1. Window filtering (past_days / future_days) + monitored_only
  2. file_status derivation (imported => has-file, else missing)
  3. Media-kind coverage (books + audiobooks both appear)
  4. iCal feed: valid VCALENDAR structure, all-day VEVENTs, escaping, folding
"""
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.audiobook import Audiobook, AudiobookStatus
from app.models.author import Author
from app.models.book import Book, BookStatus


@pytest.fixture
async def session():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:", poolclass=StaticPool, echo=False
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Local = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Local() as s:
        yield s
        await s.close()
    await engine.dispose()


@pytest.fixture
async def author(session: AsyncSession):
    a = Author(name="Andy Weir")
    session.add(a)
    await session.flush()
    await session.refresh(a)
    return a


class TestCalendarWindow:
    @pytest.mark.asyncio
    async def test_items_in_window_returned(self, session, author):
        from app.routers.calendar import get_calendar

        today = date.today()
        # In window (future).
        session.add(
            Book(
                title="Project Hail Mary",
                author_id=author.id,
                publish_date=today + timedelta(days=10),
                status=BookStatus.wanted,
                monitored=True,
            )
        )
        # Out of window (far future).
        session.add(
            Book(
                title="Way Future",
                author_id=author.id,
                publish_date=today + timedelta(days=500),
                status=BookStatus.wanted,
                monitored=True,
            )
        )
        # No publish_date => excluded entirely.
        session.add(
            Book(
                title="Undated",
                author_id=author.id,
                publish_date=None,
                status=BookStatus.wanted,
                monitored=True,
            )
        )
        await session.flush()

        resp = await get_calendar(
            past_days=7, future_days=90, monitored_only=True, db=session
        )
        titles = {i.title for i in resp.items}
        assert "Project Hail Mary" in titles
        assert "Way Future" not in titles
        assert "Undated" not in titles
        assert resp.count == len(resp.items)

    @pytest.mark.asyncio
    async def test_monitored_only_filter(self, session, author):
        from app.routers.calendar import get_calendar

        today = date.today()
        session.add(
            Book(
                title="Monitored",
                author_id=author.id,
                publish_date=today + timedelta(days=5),
                monitored=True,
            )
        )
        session.add(
            Book(
                title="Unmonitored",
                author_id=author.id,
                publish_date=today + timedelta(days=5),
                monitored=False,
            )
        )
        await session.flush()

        only = await get_calendar(
            past_days=7, future_days=90, monitored_only=True, db=session
        )
        assert {i.title for i in only.items} == {"Monitored"}

        both = await get_calendar(
            past_days=7, future_days=90, monitored_only=False, db=session
        )
        assert {"Monitored", "Unmonitored"}.issubset({i.title for i in both.items})

    @pytest.mark.asyncio
    async def test_file_status_and_media_kinds(self, session, author):
        from app.routers.calendar import get_calendar

        today = date.today()
        session.add(
            Book(
                title="Imported Book",
                author_id=author.id,
                publish_date=today + timedelta(days=3),
                status=BookStatus.imported,
                monitored=True,
            )
        )
        session.add(
            Book(
                title="Wanted Book",
                author_id=author.id,
                publish_date=today + timedelta(days=3),
                status=BookStatus.wanted,
                monitored=True,
            )
        )
        session.add(
            Audiobook(
                title="Imported Audio",
                author_id=author.id,
                publish_date=today + timedelta(days=4),
                status=AudiobookStatus.imported,
                monitored=True,
            )
        )
        await session.flush()

        resp = await get_calendar(
            past_days=7, future_days=90, monitored_only=True, db=session
        )
        by_title = {i.title: i for i in resp.items}
        assert by_title["Imported Book"].file_status == "has-file"
        assert by_title["Imported Book"].media == "book"
        assert by_title["Wanted Book"].file_status == "missing"
        assert by_title["Imported Audio"].file_status == "has-file"
        assert by_title["Imported Audio"].media == "audiobook"
        # Sorted by (date, title): the two day-3 books precede the day-4 audio.
        dates = [i.release_date for i in resp.items]
        assert dates == sorted(dates)


class TestICalFeed:
    def test_build_ics_structure(self):
        from app.routers.calendar import build_ics
        from app.schemas.responses import CalendarItem

        items = [
            CalendarItem(
                id=1,
                media="book",
                title="Project Hail Mary",
                author="Andy Weir",
                author_id=1,
                release_date=date(2026, 5, 4),
                status="wanted",
                file_status="missing",
                monitored=True,
            )
        ]
        ics = build_ics(items, now=datetime(2026, 1, 1, 12, 0, 0))

        assert ics.startswith("BEGIN:VCALENDAR\r\n")
        assert ics.rstrip().endswith("END:VCALENDAR")
        assert "VERSION:2.0" in ics
        assert "BEGIN:VEVENT" in ics and "END:VEVENT" in ics
        # All-day VEVENT: DTSTART date-valued, DTEND = next day (exclusive).
        assert "DTSTART;VALUE=DATE:20260504" in ics
        assert "DTEND;VALUE=DATE:20260505" in ics
        assert "UID:pageturnarr-book-1@pageturnarr" in ics
        assert "DTSTAMP:20260101T120000Z" in ics
        # Summary carries title + author + kind.
        assert "Project Hail Mary" in ics
        assert "Andy Weir" in ics
        # CRLF line endings throughout.
        assert "\r\n" in ics and ics.count("\n") == ics.count("\r\n")

    def test_ics_escaping(self):
        from app.routers.calendar import build_ics
        from app.schemas.responses import CalendarItem

        items = [
            CalendarItem(
                id=2,
                media="audiobook",
                title="Comma, semicolon; and back\\slash",
                author=None,
                release_date=date(2026, 6, 1),
                status="imported",
                file_status="has-file",
                monitored=True,
            )
        ]
        ics = build_ics(items)
        # Special chars are backslash-escaped per RFC 5545.
        assert "\\," in ics
        assert "\\;" in ics
        assert "\\\\" in ics

    def test_ics_line_folding(self):
        from app.routers.calendar import build_ics
        from app.schemas.responses import CalendarItem

        long_title = "A" * 200
        items = [
            CalendarItem(
                id=3,
                media="book",
                title=long_title,
                author="B" * 50,
                release_date=date(2026, 7, 1),
                status="wanted",
                file_status="missing",
                monitored=True,
            )
        ]
        ics = build_ics(items)
        # No single physical line exceeds 75 octets (folding inserts CRLF + space).
        for line in ics.split("\r\n"):
            assert len(line) <= 75

    @pytest.mark.asyncio
    async def test_feed_endpoint_content_type(self, session, author):
        from app.routers.calendar import calendar_feed

        session.add(
            Book(
                title="Feed Book",
                author_id=author.id,
                publish_date=date.today() + timedelta(days=2),
                monitored=True,
            )
        )
        await session.flush()

        resp = await calendar_feed(
            past_days=30, future_days=365, monitored_only=True, db=session
        )
        assert resp.media_type.startswith("text/calendar")
        body = resp.body.decode()
        assert "BEGIN:VCALENDAR" in body
        assert "Feed Book" in body
