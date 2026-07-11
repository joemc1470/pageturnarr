"""Tests for import lists (Readarr-parity, OpenLibrary-native).

Covers:
  1. CRUD router (create/list/get/patch/delete) incl. JSON<->text mapping
  2. Exclusions CRUD + dedup
  3. Resolver registry: subject / list / pageturnarr_instance (network mocked)
  4. Sync engine: adds wanted+monitored, stamps profile, respects monitor
     level, dedups vs existing, honors exclusions, honors auto_add=False
  5. New-table presence (create_all) + scheduler job registration
"""
import json
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.audiobook import Audiobook
from app.models.book import Book, BookStatus
from app.models.import_list import (
    ImportList,
    ImportListExclusion,
    ImportListType,
    ImportListMonitor,
)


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


# ═════════════════════════════════════════════════════════════════════
# 1 — CRUD router
# ═════════════════════════════════════════════════════════════════════
class TestImportListCRUD:
    @pytest.mark.asyncio
    async def test_create_roundtrips_config_and_media_types(self, session):
        from app.routers.import_lists import create_import_list, get_import_list
        from app.schemas.responses import ImportListCreate

        resp = await create_import_list(
            ImportListCreate(
                name="SciFi Subject",
                type=ImportListType.openlibrary_subject,
                source_config={"subject": "science_fiction"},
                media_types=["books", "audiobooks"],
                monitor=ImportListMonitor.all,
            ),
            db=session,
        )
        await session.flush()
        assert resp.id is not None
        assert resp.source_config == {"subject": "science_fiction"}
        assert set(resp.media_types) == {"books", "audiobooks"}

        # Stored as TEXT JSON / CSV under the hood.
        row = await session.get(ImportList, resp.id)
        assert json.loads(row.source_config) == {"subject": "science_fiction"}
        assert row.media_types in ("books,audiobooks", "audiobooks,books")

        fetched = await get_import_list(resp.id, db=session)
        assert fetched.name == "SciFi Subject"

    @pytest.mark.asyncio
    async def test_list_and_patch_and_delete(self, session):
        from app.routers.import_lists import (
            create_import_list,
            list_import_lists,
            update_import_list,
            delete_import_list,
        )
        from app.schemas.responses import ImportListCreate, ImportListUpdate

        a = await create_import_list(
            ImportListCreate(
                name="A",
                type=ImportListType.openlibrary_subject,
                source_config={"subject": "fantasy"},
            ),
            db=session,
        )
        await session.flush()

        rows = await list_import_lists(db=session)
        assert any(r.name == "A" for r in rows)

        updated = await update_import_list(
            a.id,
            ImportListUpdate(
                enabled=False,
                source_config={"subject": "horror"},
                auto_add=False,
            ),
            db=session,
        )
        assert updated.enabled is False
        assert updated.source_config == {"subject": "horror"}
        assert updated.auto_add is False

        await delete_import_list(a.id, db=session)
        await session.flush()
        assert await session.get(ImportList, a.id) is None

    @pytest.mark.asyncio
    async def test_get_missing_404(self, session):
        from fastapi import HTTPException
        from app.routers.import_lists import get_import_list

        with pytest.raises(HTTPException) as exc:
            await get_import_list(123456, db=session)
        assert exc.value.status_code == 404


# ═════════════════════════════════════════════════════════════════════
# 2 — Exclusions
# ═════════════════════════════════════════════════════════════════════
class TestExclusions:
    @pytest.mark.asyncio
    async def test_create_normalizes_and_dedups(self, session):
        from app.routers.import_lists import create_exclusion, list_exclusions
        from app.schemas.responses import ImportListExclusionCreate

        first = await create_exclusion(
            ImportListExclusionCreate(title="  The Martian  ", author="Andy Weir"),
            db=session,
        )
        await session.flush()
        assert first.normalized_title == "the martian"

        # Same title (different casing/space) → dedups to the same row.
        again = await create_exclusion(
            ImportListExclusionCreate(title="the martian"), db=session
        )
        assert again.id == first.id

        rows = await list_exclusions(db=session)
        assert len([r for r in rows if r.normalized_title == "the martian"]) == 1

    @pytest.mark.asyncio
    async def test_delete_exclusion(self, session):
        from app.routers.import_lists import create_exclusion, delete_exclusion
        from app.schemas.responses import ImportListExclusionCreate

        e = await create_exclusion(
            ImportListExclusionCreate(title="Artemis"), db=session
        )
        await session.flush()
        await delete_exclusion(e.id, db=session)
        await session.flush()
        assert await session.get(ImportListExclusion, e.id) is None


# ═════════════════════════════════════════════════════════════════════
# 3 — Resolvers (network mocked at the OpenLibraryClient boundary)
# ═════════════════════════════════════════════════════════════════════
class TestResolvers:
    @pytest.mark.asyncio
    async def test_subject_resolver_calls_client(self, session):
        from app.services.import_lists import resolve_import_list
        from app.services.metadata.openlibrary import OpenLibraryClient

        il = ImportList(
            name="S",
            type=ImportListType.openlibrary_subject,
            source_config=json.dumps({"subject": "science_fiction"}),
        )
        ol = OpenLibraryClient()
        with patch.object(
            ol, "fetch_subject_works", new_callable=AsyncMock,
            return_value=[{"title": "Dune", "author": "Frank Herbert"}],
        ) as m:
            out = await resolve_import_list(il, limit=50, ol=ol)
        m.assert_awaited_once()
        assert out[0]["title"] == "Dune"

    @pytest.mark.asyncio
    async def test_list_resolver_requires_username(self, session):
        from app.services.metadata.openlibrary import OpenLibraryClient

        ol = OpenLibraryClient()
        with pytest.raises(ValueError):
            await ol.fetch_list_seeds("OL123L", username=None)

    @pytest.mark.asyncio
    async def test_pageturnarr_instance_resolver_maps_books(self, session):
        from app.services.import_lists import _resolve_pageturnarr_instance

        captured = {}

        class FakeResp:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "items": [
                        {"id": 1, "title": "Wool", "author": "Hugh Howey"},
                        {"id": 2, "title": "", "author": "Nobody"},  # skipped
                    ]
                }

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get(self, url, params=None):
                captured["url"] = url
                captured["params"] = params
                return FakeResp()

        with patch("app.services.import_lists.httpx.AsyncClient", FakeClient):
            out = await _resolve_pageturnarr_instance(
                {"url": "http://other:8000/", "api_key": "K"}, 100, None
            )
        assert captured["url"] == "http://other:8000/api/books"
        # Empty-title row dropped; Wool mapped through.
        assert [c["title"] for c in out] == ["Wool"]
        assert out[0]["author"] == "Hugh Howey"


# ═════════════════════════════════════════════════════════════════════
# 4 — Sync engine
# ═════════════════════════════════════════════════════════════════════
class TestSyncEngine:
    @pytest.mark.asyncio
    async def test_sync_adds_wanted_monitored_with_profile(self, session):
        from app.services.import_lists import sync_import_list
        from app.services.metadata.openlibrary import OpenLibraryClient

        il = ImportList(
            name="SciFi",
            type=ImportListType.openlibrary_subject,
            source_config=json.dumps({"subject": "science_fiction"}),
            monitor=ImportListMonitor.all,
            quality_profile_id=7,
            auto_add=True,
            media_types="books",
        )
        session.add(il)
        await session.flush()

        ol = OpenLibraryClient()
        candidates = [
            {"title": "Dune", "author": "Frank Herbert", "covers": [42]},
            {"title": "Neuromancer", "author": "William Gibson"},
        ]
        with patch.object(
            ol, "fetch_subject_works", new_callable=AsyncMock, return_value=candidates
        ):
            result = await sync_import_list(session, il, limit=50, ol=ol)
        await session.flush()

        assert result["resolved"] == 2
        assert result["added_books"] == 2
        assert result["error"] is None

        books = (await session.execute(select(Book))).scalars().all()
        by_title = {b.title: b for b in books}
        assert set(by_title) == {"Dune", "Neuromancer"}
        assert by_title["Dune"].status == BookStatus.wanted
        assert by_title["Dune"].monitored is True
        assert by_title["Dune"].quality_profile_id == 7
        # Cover derived from the OL cover id.
        assert "42-L.jpg" in (by_title["Dune"].cover_url or "")
        # Author was upserted + linked.
        assert by_title["Dune"].author_id is not None

    @pytest.mark.asyncio
    async def test_sync_monitor_none_adds_unmonitored(self, session):
        from app.services.import_lists import sync_import_list
        from app.services.metadata.openlibrary import OpenLibraryClient

        il = ImportList(
            name="Preview",
            type=ImportListType.openlibrary_subject,
            source_config=json.dumps({"subject": "x"}),
            monitor=ImportListMonitor.none,
            auto_add=True,
            media_types="books",
        )
        session.add(il)
        await session.flush()

        ol = OpenLibraryClient()
        with patch.object(
            ol, "fetch_subject_works", new_callable=AsyncMock,
            return_value=[{"title": "Solaris", "author": "Stanislaw Lem"}],
        ):
            await sync_import_list(session, il, ol=ol)
        await session.flush()

        book = (await session.execute(select(Book))).scalars().one()
        assert book.monitored is False

    @pytest.mark.asyncio
    async def test_sync_dedups_against_existing(self, session):
        from app.services.import_lists import sync_import_list
        from app.services.metadata.openlibrary import OpenLibraryClient

        # Pre-existing book with the same (normalized) title.
        session.add(Book(title="dune", status=BookStatus.imported))
        await session.flush()

        il = ImportList(
            name="L",
            type=ImportListType.openlibrary_subject,
            source_config=json.dumps({"subject": "x"}),
            auto_add=True,
            media_types="books",
        )
        session.add(il)
        await session.flush()

        ol = OpenLibraryClient()
        with patch.object(
            ol, "fetch_subject_works", new_callable=AsyncMock,
            return_value=[
                {"title": "Dune"},  # dup (case-insensitive)
                {"title": "Hyperion"},  # new
            ],
        ):
            result = await sync_import_list(session, il, ol=ol)
        await session.flush()

        assert result["already_present"] == 1
        assert result["added_books"] == 1
        titles = {
            b.title for b in (await session.execute(select(Book))).scalars().all()
        }
        assert titles == {"dune", "Hyperion"}

    @pytest.mark.asyncio
    async def test_sync_honors_exclusions(self, session):
        from app.services.import_lists import sync_import_list
        from app.services.metadata.openlibrary import OpenLibraryClient

        session.add(
            ImportListExclusion(normalized_title="dune", title="Dune")
        )
        il = ImportList(
            name="L",
            type=ImportListType.openlibrary_subject,
            source_config=json.dumps({"subject": "x"}),
            auto_add=True,
            media_types="books",
        )
        session.add(il)
        await session.flush()

        ol = OpenLibraryClient()
        with patch.object(
            ol, "fetch_subject_works", new_callable=AsyncMock,
            return_value=[{"title": "Dune"}, {"title": "Ringworld"}],
        ):
            result = await sync_import_list(session, il, ol=ol)
        await session.flush()

        assert result["excluded"] == 1
        assert result["added_books"] == 1
        titles = {
            b.title for b in (await session.execute(select(Book))).scalars().all()
        }
        assert titles == {"Ringworld"}  # Dune excluded

    @pytest.mark.asyncio
    async def test_sync_auto_add_off_writes_nothing(self, session):
        from app.services.import_lists import sync_import_list
        from app.services.metadata.openlibrary import OpenLibraryClient

        il = ImportList(
            name="DryRun",
            type=ImportListType.openlibrary_subject,
            source_config=json.dumps({"subject": "x"}),
            auto_add=False,
            media_types="books",
        )
        session.add(il)
        await session.flush()

        ol = OpenLibraryClient()
        with patch.object(
            ol, "fetch_subject_works", new_callable=AsyncMock,
            return_value=[{"title": "Foundation"}],
        ):
            result = await sync_import_list(session, il, ol=ol)
        await session.flush()

        assert result["resolved"] == 1
        assert result["added_books"] == 0
        assert (await session.execute(select(Book))).scalars().first() is None

    @pytest.mark.asyncio
    async def test_sync_captures_source_error(self, session):
        from app.services.import_lists import sync_import_list
        from app.services.metadata.openlibrary import OpenLibraryClient

        il = ImportList(
            name="Broken",
            type=ImportListType.openlibrary_subject,
            source_config=json.dumps({"subject": "x"}),
            auto_add=True,
        )
        session.add(il)
        await session.flush()

        ol = OpenLibraryClient()
        with patch.object(
            ol, "fetch_subject_works", new_callable=AsyncMock,
            side_effect=RuntimeError("OL down"),
        ):
            result = await sync_import_list(session, il, ol=ol)

        assert result["error"] is not None
        assert "OL down" in result["error"]
        assert (il.last_sync_status or "").startswith("error:")

    @pytest.mark.asyncio
    async def test_sync_both_media_types(self, session):
        from app.services.import_lists import sync_import_list
        from app.services.metadata.openlibrary import OpenLibraryClient

        il = ImportList(
            name="Both",
            type=ImportListType.openlibrary_subject,
            source_config=json.dumps({"subject": "x"}),
            auto_add=True,
            media_types="books,audiobooks",
        )
        session.add(il)
        await session.flush()

        ol = OpenLibraryClient()
        with patch.object(
            ol, "fetch_subject_works", new_callable=AsyncMock,
            return_value=[{"title": "Snow Crash", "author": "Neal Stephenson"}],
        ):
            result = await sync_import_list(session, il, ol=ol)
        await session.flush()

        assert result["added_books"] == 1
        assert result["added_audiobooks"] == 1
        assert (await session.execute(select(Book))).scalars().one().title == "Snow Crash"
        assert (
            await session.execute(select(Audiobook))
        ).scalars().one().title == "Snow Crash"

    @pytest.mark.asyncio
    async def test_sync_all_only_enabled(self, session):
        from app.services.import_lists import sync_all_import_lists

        on = ImportList(
            name="On",
            type=ImportListType.openlibrary_subject,
            source_config=json.dumps({"subject": "x"}),
            enabled=True,
            auto_add=True,
        )
        off = ImportList(
            name="Off",
            type=ImportListType.openlibrary_subject,
            source_config=json.dumps({"subject": "y"}),
            enabled=False,
            auto_add=True,
        )
        session.add_all([on, off])
        await session.flush()

        async def fake_sync(db, il, **kw):
            return {
                "import_list_id": il.id, "name": il.name, "resolved": 0,
                "added_books": 0, "added_audiobooks": 0, "excluded": 0,
                "already_present": 0, "auto_add": il.auto_add, "error": None,
            }

        with patch("app.services.import_lists.sync_import_list", side_effect=fake_sync):
            results = await sync_all_import_lists(session)
        names = {r["name"] for r in results}
        assert names == {"On"}  # disabled list skipped


# ═════════════════════════════════════════════════════════════════════
# 5 — Tables + scheduler wiring
# ═════════════════════════════════════════════════════════════════════
class TestImportListWiring:
    @pytest.mark.asyncio
    async def test_tables_created(self, session):
        # create_all built the new tables (no _ENSURED_COLUMNS needed).
        from sqlalchemy import text

        for table in ("import_lists", "import_list_exclusions"):
            rows = (
                await session.execute(text(f"PRAGMA table_info({table})"))
            ).fetchall()
            assert rows, f"{table} should exist"

    def test_scheduler_registers_import_list_sync(self):
        import app.services.scheduler as sched

        added = []

        class FakeScheduler:
            def add_job(self, func, *a, **k):
                added.append(func.__name__)

            def start(self):
                pass

        with patch.object(sched, "scheduler", FakeScheduler()):
            sched.start_scheduler()
        assert "sync_import_lists" in added
