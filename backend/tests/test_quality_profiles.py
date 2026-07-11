"""Tests for the Readarr-parity quality engine (2026-06-13).

Sections:
  1. Default-profile seeding (book + audio ladders, idempotent)
  2. Quality-profile CRUD router (create/list/get/patch/delete + guards)
  3. Profile-driven scoring + ranking (allowed-set reject, ladder order,
     is_upgrade flag)
  4. Cutoff-unmet detection + the upgrade grab pass (books + audiobooks)
  5. Indexer rows driving search (DB is source of truth; env seed)
  6. Column migration for the new Book/Audiobook/Author columns
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.database import Base, _ensure_columns_sync, _ENSURED_COLUMNS
from app.models.audiobook import Audiobook, AudiobookStatus
from app.models.author import Author
from app.models.book import Book, BookStatus
from app.models.download import Download, DownloadStatus, DownloadType
from app.models.indexer import Indexer, IndexerType, IndexerProtocol
from app.models.quality_profile import (
    QualityProfile,
    QualityProfileItem,
    MediaKind,
)
from app.services.search.nzb_search import SearchResult


# ─────────────────────────────────────────────────────────────────────
# Shared in-memory DB fixtures
# ─────────────────────────────────────────────────────────────────────
@pytest.fixture
async def session():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        echo=False,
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
    a = Author(name="Brandon Sanderson")
    session.add(a)
    await session.flush()
    await session.refresh(a)
    return a


def _make_book_profile(
    session,
    *,
    name="Test Book Profile",
    order=("epub", "azw3", "mobi", "pdf"),
    allowed=None,
    cutoff="epub",
    upgrade_allowed=True,
    is_default=False,
):
    """Helper: build + add a book QualityProfile with a best-first ladder."""
    allowed = allowed or set(order)
    n = len(order)
    items = [
        QualityProfileItem(
            quality=q,
            allowed=q in allowed,
            position=n - 1 - idx,  # best gets highest position
            media_kind=MediaKind.book,
        )
        for idx, q in enumerate(order)
    ]
    prof = QualityProfile(
        name=name,
        media_kind=MediaKind.book,
        cutoff=cutoff,
        upgrade_allowed=upgrade_allowed,
        is_default=is_default,
        items=items,
    )
    session.add(prof)
    return prof


# ═════════════════════════════════════════════════════════════════════
# 1 — Default-profile seeding
# ═════════════════════════════════════════════════════════════════════
class TestSeedDefaultProfiles:
    @pytest.mark.asyncio
    async def test_seed_creates_book_and_audio_defaults(self, session):
        from app.services.quality import seed_default_profiles

        out = await seed_default_profiles(session)
        await session.flush()

        assert out["book"].media_kind == MediaKind.book
        assert out["audio"].media_kind == MediaKind.audio
        assert out["book"].is_default is True
        assert out["audio"].is_default is True

        # Book ladder mirrors env order (epub best). EPUB has the highest
        # position of all book items.
        bp = out["book"]
        epub_pos = bp.position_of("epub")
        pdf_pos = bp.position_of("pdf")
        assert epub_pos is not None and pdf_pos is not None
        assert epub_pos > pdf_pos  # epub ranks above pdf

        # Audio default: m4b is top of the ladder.
        ap = out["audio"]
        assert ap.position_of("m4b") == max(i.position for i in ap.items)

    @pytest.mark.asyncio
    async def test_seed_is_idempotent(self, session):
        from app.services.quality import seed_default_profiles

        await seed_default_profiles(session)
        await session.flush()
        await seed_default_profiles(session)
        await session.flush()

        # Exactly one default per kind — no duplicates on a second call.
        books = (
            await session.execute(
                select(QualityProfile).where(
                    QualityProfile.media_kind == MediaKind.book
                )
            )
        ).scalars().all()
        audios = (
            await session.execute(
                select(QualityProfile).where(
                    QualityProfile.media_kind == MediaKind.audio
                )
            )
        ).scalars().all()
        assert len(books) == 1
        assert len(audios) == 1


# ═════════════════════════════════════════════════════════════════════
# 2 — Quality-profile CRUD router
# ═════════════════════════════════════════════════════════════════════
class TestQualityProfileCRUD:
    @pytest.mark.asyncio
    async def test_create_with_default_ladder(self, session):
        from app.routers.quality_profiles import create_quality_profile
        from app.schemas.responses import QualityProfileCreate

        prof = await create_quality_profile(
            QualityProfileCreate(name="My eBooks", media_kind=MediaKind.book),
            db=session,
        )
        # No items supplied => router seeds the default book ladder.
        assert prof.name == "My eBooks"
        assert len(prof.items) >= 4
        assert "epub" in {i.quality for i in prof.items}

    @pytest.mark.asyncio
    async def test_create_with_explicit_items_and_get(self, session):
        from app.routers.quality_profiles import (
            create_quality_profile,
            get_quality_profile,
        )
        from app.schemas.responses import QualityProfileCreate, QualityItemBase

        prof = await create_quality_profile(
            QualityProfileCreate(
                name="EPUB only",
                media_kind=MediaKind.book,
                cutoff="epub",
                items=[
                    QualityItemBase(quality="epub", allowed=True, position=1),
                    QualityItemBase(quality="pdf", allowed=False, position=0),
                ],
            ),
            db=session,
        )
        await session.flush()

        fetched = await get_quality_profile(prof.id, db=session)
        assert {i.quality for i in fetched.items} == {"epub", "pdf"}
        assert fetched.allowed_qualities() == {"epub"}  # pdf disallowed

    @pytest.mark.asyncio
    async def test_list_profiles(self, session):
        from app.routers.quality_profiles import (
            create_quality_profile,
            list_quality_profiles,
        )
        from app.schemas.responses import QualityProfileCreate

        await create_quality_profile(
            QualityProfileCreate(name="A", media_kind=MediaKind.book), db=session
        )
        await create_quality_profile(
            QualityProfileCreate(name="B", media_kind=MediaKind.audio), db=session
        )
        await session.flush()
        rows = await list_quality_profiles(db=session)
        names = {p.name for p in rows}
        assert {"A", "B"}.issubset(names)

    @pytest.mark.asyncio
    async def test_patch_replaces_ladder_and_cutoff(self, session):
        from app.routers.quality_profiles import (
            create_quality_profile,
            update_quality_profile,
        )
        from app.schemas.responses import (
            QualityProfileCreate,
            QualityProfileUpdate,
            QualityItemBase,
        )

        prof = await create_quality_profile(
            QualityProfileCreate(name="P", media_kind=MediaKind.book),
            db=session,
        )
        await session.flush()

        updated = await update_quality_profile(
            prof.id,
            QualityProfileUpdate(
                cutoff="azw3",
                upgrade_allowed=False,
                items=[
                    QualityItemBase(quality="azw3", allowed=True, position=1),
                    QualityItemBase(quality="mobi", allowed=True, position=0),
                ],
            ),
            db=session,
        )
        assert updated.cutoff == "azw3"
        assert updated.upgrade_allowed is False
        assert {i.quality for i in updated.items} == {"azw3", "mobi"}

    @pytest.mark.asyncio
    async def test_patch_is_default_unsets_siblings(self, session):
        from app.services.quality import seed_default_profiles
        from app.routers.quality_profiles import (
            create_quality_profile,
            update_quality_profile,
        )
        from app.schemas.responses import QualityProfileCreate, QualityProfileUpdate

        defaults = await seed_default_profiles(session)
        await session.flush()
        old_default_id = defaults["book"].id

        new = await create_quality_profile(
            QualityProfileCreate(name="New Default", media_kind=MediaKind.book),
            db=session,
        )
        await session.flush()

        await update_quality_profile(
            new.id, QualityProfileUpdate(is_default=True), db=session
        )
        await session.flush()

        # Only the new one should be default now.
        old = await session.get(QualityProfile, old_default_id)
        assert old.is_default is False
        assert new.is_default is True

    @pytest.mark.asyncio
    async def test_delete_non_default(self, session):
        from app.routers.quality_profiles import (
            create_quality_profile,
            delete_quality_profile,
        )
        from app.schemas.responses import QualityProfileCreate

        prof = await create_quality_profile(
            QualityProfileCreate(name="Disposable", media_kind=MediaKind.book),
            db=session,
        )
        await session.flush()
        await delete_quality_profile(prof.id, db=session)
        await session.flush()
        assert await session.get(QualityProfile, prof.id) is None

    @pytest.mark.asyncio
    async def test_delete_default_is_refused(self, session):
        from fastapi import HTTPException
        from app.services.quality import seed_default_profiles
        from app.routers.quality_profiles import delete_quality_profile

        defaults = await seed_default_profiles(session)
        await session.flush()

        with pytest.raises(HTTPException) as exc:
            await delete_quality_profile(defaults["book"].id, db=session)
        assert exc.value.status_code == 409

    @pytest.mark.asyncio
    async def test_get_missing_404(self, session):
        from fastapi import HTTPException
        from app.routers.quality_profiles import get_quality_profile

        with pytest.raises(HTTPException) as exc:
            await get_quality_profile(99999, db=session)
        assert exc.value.status_code == 404


# ═════════════════════════════════════════════════════════════════════
# 6 — Column migration (kept near the schema tests)
# ═════════════════════════════════════════════════════════════════════
class TestQualityColumnMigration:
    """The new columns must be in `_ENSURED_COLUMNS` AND actually backfill
    on a pre-existing books/audiobooks/authors table (the prod DB case)."""

    def test_new_columns_registered(self):
        registered = {(t, c) for t, c, _ in _ENSURED_COLUMNS}
        assert ("books", "quality") in registered
        assert ("books", "quality_profile_id") in registered
        assert ("audiobooks", "quality") in registered
        assert ("audiobooks", "quality_profile_id") in registered
        assert ("authors", "quality_profile_id") in registered

    @pytest.mark.asyncio
    async def test_ensure_adds_quality_columns_to_legacy_tables(self):
        engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            poolclass=StaticPool,
            echo=False,
        )

        def _cols(conn, table) -> set[str]:
            rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            return {r[1] for r in rows}

        async with engine.begin() as conn:
            # Legacy books/audiobooks/authors WITHOUT the quality columns.
            await conn.run_sync(
                lambda c: c.execute(
                    text(
                        "CREATE TABLE books (id INTEGER PRIMARY KEY, "
                        "title VARCHAR(1000))"
                    )
                )
            )
            await conn.run_sync(
                lambda c: c.execute(
                    text(
                        "CREATE TABLE audiobooks (id INTEGER PRIMARY KEY, "
                        "title VARCHAR(1000))"
                    )
                )
            )
            await conn.run_sync(
                lambda c: c.execute(
                    text(
                        "CREATE TABLE authors (id INTEGER PRIMARY KEY, "
                        "name VARCHAR(500))"
                    )
                )
            )

            await conn.run_sync(_ensure_columns_sync)

            book_cols = await conn.run_sync(lambda c: _cols(c, "books"))
            ab_cols = await conn.run_sync(lambda c: _cols(c, "audiobooks"))
            author_cols = await conn.run_sync(lambda c: _cols(c, "authors"))

            assert {"quality", "quality_profile_id"}.issubset(book_cols)
            assert {"quality", "quality_profile_id"}.issubset(ab_cols)
            assert "quality_profile_id" in author_cols

            # Idempotent — a second run must not raise duplicate-column.
            await conn.run_sync(_ensure_columns_sync)

        await engine.dispose()


# ═════════════════════════════════════════════════════════════════════
# 3 — Profile-driven scoring + ranking
# ═════════════════════════════════════════════════════════════════════
def _result(title, guid="g1", size=2 * 1024 * 1024, grabs=5):
    r = MagicMock()
    r.title = title
    r.guid = guid
    r.size = size
    r.grabs = grabs
    r.nzb_url = "http://x/r.nzb"
    return r


class TestProfileScoring:
    @pytest.mark.asyncio
    async def test_disallowed_quality_rejected(self, session):
        from app.services.scoring import score_book_release

        # PDF disallowed in this profile.
        prof = _make_book_profile(
            session, order=("epub", "pdf"), allowed={"epub"}, cutoff="epub"
        )
        await session.flush()

        res = _result("Mistborn The Final Empire PDF")
        scored = score_book_release(
            res, book_title="Mistborn The Final Empire", profile=prof
        )
        assert scored.blocked is True
        assert scored.score == float("-inf")
        assert scored.quality == "pdf"
        assert any("not allowed" in label for label, _ in scored.reasons)

    @pytest.mark.asyncio
    async def test_allowed_quality_passes(self, session):
        from app.services.scoring import score_book_release

        prof = _make_book_profile(session, cutoff="epub")
        await session.flush()

        res = _result("Mistborn The Final Empire EPUB")
        scored = score_book_release(
            res, book_title="Mistborn The Final Empire", profile=prof
        )
        assert scored.blocked is False
        assert scored.quality == "epub"
        assert scored.score > 0

    @pytest.mark.asyncio
    async def test_ranking_follows_profile_order_not_env(self, session):
        """A profile that prefers AZW3 over EPUB must rank AZW3 first even
        though the env default prefers EPUB. Proves ranking is profile-driven."""
        from app.services.scoring import sort_by_score

        # Ladder best-first = azw3, epub  => azw3 has the higher position.
        prof = _make_book_profile(
            session, order=("azw3", "epub", "mobi", "pdf"), cutoff="azw3"
        )
        await session.flush()

        epub = _result("Elantris EPUB", guid="epub", grabs=5)
        azw3 = _result("Elantris AZW3", guid="azw3", grabs=5)
        scored = sort_by_score(
            [epub, azw3], book_title="Elantris", profile=prof
        )
        # Highest score first — must be the AZW3 because the profile ranks
        # it above EPUB.
        assert scored[0].quality == "azw3"
        assert scored[0].score > scored[1].score

    def test_env_fallback_unchanged_without_profile(self):
        """With no profile, the legacy env-order 20/15/10/5 bonus still
        applies (EPUB beats PDF under the default env order)."""
        from app.services.scoring import sort_by_score

        epub = _result("Elantris EPUB", guid="epub", grabs=5)
        pdf = _result("Elantris PDF", guid="pdf", grabs=5)
        scored = sort_by_score([pdf, epub], book_title="Elantris")
        assert scored[0].result.title.endswith("EPUB")

    @pytest.mark.asyncio
    async def test_is_upgrade_flag(self, session):
        from app.services.scoring import score_book_release

        prof = _make_book_profile(
            session, order=("epub", "azw3", "mobi", "pdf"), cutoff="epub"
        )
        await session.flush()

        # We currently have MOBI; an EPUB release is an upgrade.
        epub = _result("Warbreaker EPUB")
        scored = score_book_release(
            epub, book_title="Warbreaker", profile=prof, current_quality="mobi"
        )
        assert scored.is_upgrade is True

        # A PDF release is NOT an upgrade over MOBI (pdf ranks below mobi).
        pdf = _result("Warbreaker PDF")
        scored_pdf = score_book_release(
            pdf, book_title="Warbreaker", profile=prof, current_quality="mobi"
        )
        assert scored_pdf.is_upgrade is False

    @pytest.mark.asyncio
    async def test_audio_format_parsing_and_ranking(self, session):
        """Audio vocabulary is parsed (m4b/mp3/flac) and ranked by an audio
        profile; the ebook regex would miss these entirely."""
        from app.services.scoring import score_book_release

        items = [
            QualityProfileItem(quality="m4b", allowed=True, position=2, media_kind=MediaKind.audio),
            QualityProfileItem(quality="mp3", allowed=True, position=1, media_kind=MediaKind.audio),
            QualityProfileItem(quality="flac", allowed=True, position=0, media_kind=MediaKind.audio),
        ]
        prof = QualityProfile(
            name="Audio P",
            media_kind=MediaKind.audio,
            cutoff="m4b",
            upgrade_allowed=True,
            items=items,
        )
        session.add(prof)
        await session.flush()

        res = _result(
            "Skyward by Brandon Sanderson M4B", size=500_000_000, grabs=10
        )
        scored = score_book_release(
            res, book_title="Skyward", profile=prof, audio=True
        )
        assert scored.quality == "m4b"
        assert scored.blocked is False
        # Audio sizes are large — must NOT be penalized/rejected by the
        # ebook size sweet-spot heuristic.
        assert scored.score > 0


# ═════════════════════════════════════════════════════════════════════
# 3b — Quality predicates (pure functions)
# ═════════════════════════════════════════════════════════════════════
class TestQualityPredicates:
    @pytest.mark.asyncio
    async def test_cutoff_unmet_below_cutoff(self, session):
        from app.services.quality import is_cutoff_unmet

        prof = _make_book_profile(
            session, order=("epub", "azw3", "mobi", "pdf"), cutoff="azw3"
        )
        await session.flush()

        # Current = mobi (below azw3 cutoff) => unmet.
        assert is_cutoff_unmet(prof, "mobi") is True
        # Current = azw3 (== cutoff) => met.
        assert is_cutoff_unmet(prof, "azw3") is False
        # Current = epub (above cutoff) => met.
        assert is_cutoff_unmet(prof, "epub") is False
        # Unknown current quality => NOT unmet (skip): we don't re-grab an item
        # already on disk whose quality we haven't recorded. Manual search still works.
        assert is_cutoff_unmet(prof, None) is False

    @pytest.mark.asyncio
    async def test_cutoff_met_when_upgrades_disabled(self, session):
        from app.services.quality import is_cutoff_unmet

        prof = _make_book_profile(
            session, order=("epub", "pdf"), cutoff="epub", upgrade_allowed=False
        )
        await session.flush()
        # Even though pdf < epub cutoff, upgrades are off => never unmet.
        assert is_cutoff_unmet(prof, "pdf") is False

    @pytest.mark.asyncio
    async def test_is_upgrade_predicate(self, session):
        from app.services.quality import is_upgrade

        prof = _make_book_profile(
            session, order=("epub", "azw3", "mobi", "pdf"), cutoff="epub"
        )
        await session.flush()
        assert is_upgrade(prof, "epub", "mobi") is True   # better
        assert is_upgrade(prof, "pdf", "mobi") is False   # worse
        assert is_upgrade(prof, "mobi", "mobi") is False  # equal
        assert is_upgrade(prof, "epub", None) is True     # nothing -> something
        # Disallowed candidate is never an upgrade.
        prof2 = _make_book_profile(
            session, name="P2", order=("epub", "pdf"), allowed={"epub"}, cutoff="epub"
        )
        await session.flush()
        assert is_upgrade(prof2, "pdf", None) is False

    @pytest.mark.asyncio
    async def test_resolution_chain_book(self, session, author):
        """get_profile_for_book: item override -> author default -> global."""
        from app.services.quality import (
            seed_default_profiles,
            get_profile_for_book,
        )

        defaults = await seed_default_profiles(session)
        await session.flush()

        # 1. No overrides => global book default.
        book = Book(title="X", author_id=author.id)
        session.add(book)
        await session.flush()
        prof = await get_profile_for_book(session, book)
        assert prof.id == defaults["book"].id

        # 2. Author default takes precedence over global.
        author_prof = _make_book_profile(session, name="AuthorDefault")
        await session.flush()
        author.quality_profile_id = author_prof.id
        await session.flush()
        prof = await get_profile_for_book(session, book)
        assert prof.id == author_prof.id

        # 3. Book's own override beats the author default.
        book_prof = _make_book_profile(session, name="BookOverride")
        await session.flush()
        book.quality_profile_id = book_prof.id
        await session.flush()
        prof = await get_profile_for_book(session, book)
        assert prof.id == book_prof.id


# ─────────────────────────────────────────────────────────────────────
# Helper: hand the scheduler our test session without it being closed.
# ─────────────────────────────────────────────────────────────────────
def _session_factory(session):
    class _Ctx:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *exc):
            return False

    def factory():
        return _Ctx()

    return factory


# ═════════════════════════════════════════════════════════════════════
# 4 — Cutoff-unmet upgrade pass (integration through search_upgrades)
# ═════════════════════════════════════════════════════════════════════
class TestUpgradePass:
    @pytest.mark.asyncio
    async def test_imported_book_below_cutoff_is_upgraded(self, session, author):
        """A book imported at MOBI, cutoff EPUB, gets an EPUB upgrade grabbed."""
        import app.services.scheduler as sched
        from app.services.search.nzb_search import SearchResult

        # Book is imported with a sub-cutoff quality.
        book = Book(
            title="Mistborn",
            author_id=author.id,
            status=BookStatus.imported,
            monitored=True,
            quality="mobi",
        )
        book.author = author
        session.add(book)
        await session.flush()

        # Profile: epub best, cutoff epub, upgrades on, default for book kind.
        _make_book_profile(
            session,
            name="UpgradeProfile",
            order=("epub", "azw3", "mobi", "pdf"),
            cutoff="epub",
            is_default=True,
        )
        await session.flush()

        epub_release = SearchResult(
            title="Mistborn EPUB", guid="g-epub", link="http://x/e.nzb",
            nzb_url="http://x/e.nzb", size=3 * 1024 * 1024, indexer="NZBgeek",
            pub_date=None, files=1, grabs=20,
        )

        grabbed = {}

        async def fake_add(db, result, book_id=None, audiobook_id=None, title="", category=""):
            grabbed["nzb_url"] = result.nzb_url
            grabbed["book_id"] = book_id
            d = Download(
                type=DownloadType.book, book_id=book_id, title=title,
                status=DownloadStatus.queued, downloader="sabnzbd",
            )
            db.add(d)
            await db.flush()
            await db.refresh(d)
            return d

        with patch.object(sched.settings, "auto_download_wanted", True):
            with patch.object(
                sched, "search_indexers", new_callable=AsyncMock,
                return_value=[epub_release],
            ):
                with patch.object(sched, "dispatch_grab", side_effect=fake_add):
                    with patch.object(
                        sched, "AsyncSessionLocal", _session_factory(session)
                    ):
                        await sched.search_upgrades()

        await session.refresh(book)
        assert grabbed.get("book_id") == book.id
        assert grabbed.get("nzb_url") == "http://x/e.nzb"
        # Flipped back to downloading so the import path overwrites the file.
        assert book.status == BookStatus.downloading

    @pytest.mark.asyncio
    async def test_book_at_cutoff_not_upgraded(self, session, author):
        """A book already at the cutoff quality is left alone."""
        import app.services.scheduler as sched
        from app.services.search.nzb_search import SearchResult

        book = Book(
            title="Elantris",
            author_id=author.id,
            status=BookStatus.imported,
            monitored=True,
            quality="epub",  # already at cutoff
        )
        book.author = author
        session.add(book)
        await session.flush()
        _make_book_profile(
            session, name="P", order=("epub", "pdf"), cutoff="epub", is_default=True
        )
        await session.flush()

        # Even if a (better-or-equal) release exists, nothing should grab.
        better = SearchResult(
            title="Elantris EPUB", guid="g", link="http://x/e.nzb",
            nzb_url="http://x/e.nzb", size=3 * 1024 * 1024, indexer="NZBgeek",
            pub_date=None, files=1, grabs=20,
        )
        called = {"add": False}

        async def fake_add(*a, **k):
            called["add"] = True

        with patch.object(sched.settings, "auto_download_wanted", True):
            with patch.object(
                sched, "search_indexers", new_callable=AsyncMock, return_value=[better]
            ):
                with patch.object(sched, "dispatch_grab", side_effect=fake_add):
                    with patch.object(
                        sched, "AsyncSessionLocal", _session_factory(session)
                    ):
                        await sched.search_upgrades()

        assert called["add"] is False

    @pytest.mark.asyncio
    async def test_upgrade_only_when_strictly_better(self, session, author):
        """A book at MOBI is NOT upgraded by a PDF release (pdf ranks lower)."""
        import app.services.scheduler as sched
        from app.services.search.nzb_search import SearchResult

        book = Book(
            title="Warbreaker",
            author_id=author.id,
            status=BookStatus.imported,
            monitored=True,
            quality="mobi",
        )
        book.author = author
        session.add(book)
        await session.flush()
        _make_book_profile(
            session, name="P", order=("epub", "azw3", "mobi", "pdf"),
            cutoff="epub", is_default=True,
        )
        await session.flush()

        pdf = SearchResult(
            title="Warbreaker PDF", guid="g-pdf", link="http://x/p.nzb",
            nzb_url="http://x/p.nzb", size=3 * 1024 * 1024, indexer="NZBgeek",
            pub_date=None, files=1, grabs=5,
        )
        called = {"add": False}

        async def fake_add(*a, **k):
            called["add"] = True

        with patch.object(sched.settings, "auto_download_wanted", True):
            with patch.object(
                sched, "search_indexers", new_callable=AsyncMock, return_value=[pdf]
            ):
                with patch.object(sched, "dispatch_grab", side_effect=fake_add):
                    with patch.object(
                        sched, "AsyncSessionLocal", _session_factory(session)
                    ):
                        await sched.search_upgrades()

        assert called["add"] is False

    @pytest.mark.asyncio
    async def test_upgrade_audiobook_below_cutoff(self, session, author):
        """An audiobook imported at MP3, cutoff M4B, gets an M4B upgrade."""
        import app.services.scheduler as sched
        from app.services.search.audiobook_search import AudiobookNzbResult

        ab = Audiobook(
            title="Skyward",
            author_id=author.id,
            status=AudiobookStatus.imported,
            monitored=True,
            quality="mp3",
        )
        ab.author = author
        session.add(ab)
        await session.flush()

        items = [
            QualityProfileItem(quality="m4b", allowed=True, position=2, media_kind=MediaKind.audio),
            QualityProfileItem(quality="mp3", allowed=True, position=1, media_kind=MediaKind.audio),
            QualityProfileItem(quality="flac", allowed=True, position=0, media_kind=MediaKind.audio),
        ]
        prof = QualityProfile(
            name="AudioUpgrade", media_kind=MediaKind.audio, cutoff="m4b",
            upgrade_allowed=True, is_default=True, items=items,
        )
        session.add(prof)
        await session.flush()

        m4b = AudiobookNzbResult(
            title="Skyward by Brandon Sanderson M4B", guid="g-m4b",
            link="http://x/sky.nzb", size=500_000_000, indexer="NZBgeek",
            grabs=12, nzb_url="http://x/sky.nzb", category="3030", score=20.0,
        )

        grabbed = {}

        async def fake_add(db, result, book_id=None, audiobook_id=None, title="", category=""):
            grabbed["audiobook_id"] = audiobook_id
            grabbed["category"] = category
            d = Download(
                type=DownloadType.audiobook, audiobook_id=audiobook_id, title=title,
                status=DownloadStatus.queued, downloader="sabnzbd",
            )
            db.add(d)
            await db.flush()
            await db.refresh(d)
            return d

        with patch.object(sched.settings, "auto_download_wanted", True):
            with patch.object(
                sched, "search_audiobook_nzbs", new_callable=AsyncMock,
                return_value=[m4b],
            ):
                with patch.object(sched, "dispatch_grab", side_effect=fake_add):
                    with patch.object(
                        sched, "AsyncSessionLocal", _session_factory(session)
                    ):
                        await sched.search_upgrades()

        await session.refresh(ab)
        assert grabbed.get("audiobook_id") == ab.id
        assert grabbed.get("category") == "audiobooks"
        assert ab.status == AudiobookStatus.downloading

    @pytest.mark.asyncio
    async def test_upgrade_respects_auto_download_off(self, session, author):
        """With auto_download_wanted off, the pass logs but never grabs."""
        import app.services.scheduler as sched
        from app.services.search.nzb_search import SearchResult

        book = Book(
            title="Mistborn", author_id=author.id, status=BookStatus.imported,
            monitored=True, quality="mobi",
        )
        book.author = author
        session.add(book)
        await session.flush()
        _make_book_profile(
            session, name="P", order=("epub", "mobi"), cutoff="epub", is_default=True
        )
        await session.flush()

        epub = SearchResult(
            title="Mistborn EPUB", guid="g", link="http://x/e.nzb",
            nzb_url="http://x/e.nzb", size=3 * 1024 * 1024, indexer="NZBgeek",
            pub_date=None, files=1, grabs=20,
        )
        called = {"add": False}

        async def fake_add(*a, **k):
            called["add"] = True

        with patch.object(sched.settings, "auto_download_wanted", False):
            with patch.object(
                sched, "search_indexers", new_callable=AsyncMock, return_value=[epub]
            ):
                with patch.object(sched, "dispatch_grab", side_effect=fake_add):
                    with patch.object(
                        sched, "AsyncSessionLocal", _session_factory(session)
                    ):
                        await sched.search_upgrades()

        assert called["add"] is False
        await session.refresh(book)
        assert book.status == BookStatus.imported  # untouched

    def test_search_upgrades_job_registered(self):
        """start_scheduler registers the upgrade pass on an interval."""
        import app.services.scheduler as sched

        added = []

        class FakeScheduler:
            def add_job(self, func, *a, **k):
                added.append(func.__name__)

            def start(self):
                pass

        with patch.object(sched, "scheduler", FakeScheduler()):
            sched.start_scheduler()
        assert "search_upgrades" in added


# ═════════════════════════════════════════════════════════════════════
# 5 — Indexer rows drive search (DB is source of truth)
# ═════════════════════════════════════════════════════════════════════
class TestIndexerUnification:
    @pytest.mark.asyncio
    async def test_seed_indexers_from_env_when_empty(self, session):
        from app.services.indexer_config import seed_indexers_from_env

        with patch("app.services.indexer_config.settings") as s:
            s.prowlarr_url = ""
            s.prowlarr_api_key = ""
            s.nzbgeek_url = "https://api.nzbgeek.info"
            s.nzbgeek_api_key = "GEEKKEY"
            s.nzbplanet_url = "https://api.nzbplanet.net"
            s.nzbplanet_api_key = ""
            created = await seed_indexers_from_env(session)
        await session.flush()

        assert created == 1  # only NZBgeek had a key
        rows = (await session.execute(select(Indexer))).scalars().all()
        assert {r.name for r in rows} == {"NZBgeek"}
        assert rows[0].api_key == "GEEKKEY"

    @pytest.mark.asyncio
    async def test_seed_is_noop_when_rows_exist(self, session):
        from app.services.indexer_config import seed_indexers_from_env

        session.add(
            Indexer(name="Existing", url="http://x", api_key="k", enabled=True)
        )
        await session.flush()

        with patch("app.services.indexer_config.settings") as s:
            s.prowlarr_url = ""
            s.prowlarr_api_key = ""
            s.nzbgeek_api_key = "GEEKKEY"
            s.nzbgeek_url = "https://api.nzbgeek.info"
            s.nzbplanet_api_key = "PLANETKEY"
            s.nzbplanet_url = "https://api.nzbplanet.net"
            created = await seed_indexers_from_env(session)

        assert created == 0  # table not empty => no seeding
        rows = (await session.execute(select(Indexer))).scalars().all()
        assert {r.name for r in rows} == {"Existing"}

    @pytest.mark.asyncio
    async def test_seed_prowlarr_row_marked(self, session):
        from app.services.indexer_config import (
            seed_indexers_from_env,
            load_enabled_indexers,
            PROWLARR_MARKER,
        )

        with patch("app.services.indexer_config.settings") as s:
            s.prowlarr_url = "http://prowlarr:9696"
            s.prowlarr_api_key = "PROWKEY"
            s.nzbgeek_api_key = ""
            s.nzbplanet_api_key = ""
            await seed_indexers_from_env(session)
        await session.flush()

        cfgs = await load_enabled_indexers(session)
        assert len(cfgs) == 1
        assert cfgs[0].is_prowlarr is True
        assert cfgs[0].api_path == PROWLARR_MARKER

    @pytest.mark.asyncio
    async def test_disabled_rows_excluded(self, session):
        from app.services.indexer_config import load_enabled_indexers

        session.add(Indexer(name="On", url="http://a", api_key="k1", enabled=True))
        session.add(Indexer(name="Off", url="http://b", api_key="k2", enabled=False))
        await session.flush()

        cfgs = await load_enabled_indexers(session)
        assert {c.name for c in cfgs} == {"On"}

    @pytest.mark.asyncio
    async def test_rows_without_api_key_dropped(self, session):
        from app.services.indexer_config import load_enabled_indexers

        session.add(Indexer(name="NoKey", url="http://a", api_key=None, enabled=True))
        await session.flush()
        cfgs = await load_enabled_indexers(session)
        assert cfgs == []

    @pytest.mark.asyncio
    async def test_search_indexers_reads_db_rows(self, session):
        """search_indexers(session=...) routes through the DB rows, NOT env."""
        import app.services.search.nzb_search as ns

        session.add(
            Indexer(
                name="MyGeek", url="https://api.nzbgeek.info", api_key="K",
                api_path="/api", type=IndexerType.newznab,
                protocol=IndexerProtocol.usenet, supports_books=True,
                enabled=True, priority=10,
            )
        )
        await session.flush()

        seen = {}

        async def fake_search_one(cfg, query, limit):
            seen["name"] = cfg.name
            seen["api_key"] = cfg.api_key
            return [
                SearchResult(
                    title="Dune EPUB", guid="g", link="l", nzb_url="http://x/d.nzb",
                    size=2 * 1024 * 1024, indexer="MyGeek", pub_date=None, files=1, grabs=3,
                )
            ]

        # Ensure the env fallback would NOT be taken: patch both fallbacks to
        # blow up if called.
        async def boom(*a, **k):
            raise AssertionError("env fallback should not be used")

        with patch.object(ns, "_search_one_db_indexer", side_effect=fake_search_one):
            with patch.object(ns, "_search_via_prowlarr", side_effect=boom):
                with patch.object(ns, "_search_via_direct_newznab", side_effect=boom):
                    results = await ns.search_indexers(
                        "Dune", author="", limit=5, session=session
                    )

        assert seen["name"] == "MyGeek"
        assert seen["api_key"] == "K"
        assert any(r.title == "Dune EPUB" for r in results)

    @pytest.mark.asyncio
    async def test_search_indexers_falls_back_to_env_without_rows(self, session):
        """No enabled DB rows => env fallback path runs."""
        import app.services.search.nzb_search as ns
        from app.services.search.nzb_search import SearchResult

        async def fake_direct(query, limit):
            return [
                SearchResult(
                    title="Dune EPUB", guid="g", link="l", nzb_url="http://x/d.nzb",
                    size=2 * 1024 * 1024, indexer="NZBgeek", pub_date=None,
                    files=1, grabs=3,
                )
            ]

        with patch.object(ns.settings, "prowlarr_url", ""):
            with patch.object(ns.settings, "prowlarr_api_key", ""):
                with patch.object(ns, "_search_via_direct_newznab", side_effect=fake_direct):
                    # Empty Indexer table => fallback.
                    results = await ns.search_indexers(
                        "Dune", author="", limit=5, session=session
                    )
        assert any(r.title == "Dune EPUB" for r in results)
