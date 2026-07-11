"""
Shared test configuration and fixtures.

The critical import below ensures all SQLAlchemy models are registered
in the class registry BEFORE any test creates a database.  Without it,
relationship lookups (e.g. Book.editions -> Edition) raise KeyError at
the point where Base.metadata.create_all() tries to wire up foreign keys.
"""

# noqa: F401 — side-effect imports that register models with SQLAlchemy
import app.models  # registers Author, Book, Edition, Audiobook, Download, Indexer, Setting

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.services import auth as auth_service

# Fixed key for tests that need a valid one — not a real secret.
TEST_API_KEY = "test-api-key-0123456789abcdef"


@pytest_asyncio.fixture
async def api_client():
    """AsyncClient against the real FastAPI app + middleware stack, wired
    to an isolated in-memory DB. Does NOT run the app lifespan (no real
    DB file, no scheduler) — the API key cache is set directly instead.

    Use with `auth_headers` / `TEST_API_KEY` / `?apikey=` to exercise the
    auth middleware end-to-end.
    """
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with session_maker() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    auth_service._set_cached_api_key(TEST_API_KEY)

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        auth_service._set_cached_api_key(None)
        await engine.dispose()


@pytest.fixture
def auth_headers():
    return {"X-Api-Key": TEST_API_KEY}
