"""The runtime-settings bridge: UI-saved values (settings table) must win
over env config for the torrent client block, with env as fallback."""
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.setting import Setting
from app.services import runtime_settings as rts
from app.services.download import dispatch
from app.services.protocol import torrents_included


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


@pytest.fixture(autouse=True)
def _clean_cache():
    rts.clear_runtime_settings()
    yield
    rts.clear_runtime_settings()


@pytest.mark.asyncio
async def test_db_override_wins_and_empty_falls_back(session):
    session.add(Setting(key="qbittorrent_url", value="http://qbit:9999"))
    session.add(Setting(key="deluge_password", value=""))  # empty = no override
    await session.flush()

    await rts.load_runtime_settings(session)

    assert rts.rt("qbittorrent_url") == "http://qbit:9999"
    # empty DB row falls through to env default ("")
    assert rts.rt("deluge_password") == ""
    assert rts.override_active("qbittorrent_url")
    assert not rts.override_active("deluge_password")


@pytest.mark.asyncio
async def test_bridge_drives_dispatch_and_search_inclusion(session):
    # Nothing configured -> no torrent client, torrents excluded
    assert dispatch._client_for("qbittorrent") is None
    assert torrents_included() is False

    session.add(Setting(key="qbittorrent_url", value="http://qbit:9999"))
    await session.flush()
    await rts.load_runtime_settings(session)

    # UI-saved URL alone must flip both gates with no env change
    assert dispatch._client_for("qbittorrent") is not None
    assert torrents_included() is True


@pytest.mark.asyncio
async def test_deluge_password_override_selects_deluge(session):
    session.add(Setting(key="deluge_password", value="secret"))
    await session.flush()
    await rts.load_runtime_settings(session)

    assert dispatch._preferred_torrent_downloader() == "deluge"
    client = dispatch._client_for("deluge")
    assert client is not None
    assert client.password == "secret"
