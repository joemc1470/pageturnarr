"""Tests for author upsert helper used by the Add to Library flow."""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

import app.models  # noqa: F401 — register all models
from app.database import Base
from app.services.authors import upsert_author_by_name, _sort_name


class TestSortName:
    def test_two_tokens(self):
        assert _sort_name("Andy Weir") == "Weir, Andy"

    def test_three_tokens(self):
        assert _sort_name("George R R Martin") == "Martin, George R R"

    def test_single_token(self):
        assert _sort_name("Homer") == "Homer"

    def test_whitespace(self):
        assert _sort_name("  Andy Weir  ") == "Weir, Andy"


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with maker() as s:
        yield s
    await engine.dispose()


class TestUpsertAuthorByName:
    @pytest.mark.asyncio
    async def test_creates_new_author(self, session):
        a = await upsert_author_by_name(session, "Andy Weir")
        assert a.id is not None
        assert a.name == "Andy Weir"
        assert a.sort_name == "Weir, Andy"

    @pytest.mark.asyncio
    async def test_returns_existing_author(self, session):
        first = await upsert_author_by_name(session, "Andy Weir")
        await session.commit()
        second = await upsert_author_by_name(session, "Andy Weir")
        assert first.id == second.id

    @pytest.mark.asyncio
    async def test_case_insensitive_match(self, session):
        first = await upsert_author_by_name(session, "Andy Weir")
        await session.commit()
        second = await upsert_author_by_name(session, "andy weir")
        assert first.id == second.id

    @pytest.mark.asyncio
    async def test_rejects_empty_name(self, session):
        with pytest.raises(ValueError):
            await upsert_author_by_name(session, "   ")
