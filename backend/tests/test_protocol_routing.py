"""Protocol-aware search / scoring / grab routing.

Covers the ws/protocol-routing workstream:
  * app.services.protocol — inclusion policy semantics table
  * Prowlarr parse — protocol/seeders threading + 0-seeder torrent drop
  * scoring — protocol preference order + seeder tie-break
  * dispatch.grab — usenet→SAB, torrent→qBittorrent/Deluge, failure→retry
  * migration 0002 — protocol backfill on a seeded DB

Torrent clients are mocked; their internals are never imported.
"""
import pytest
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base
from app.models.author import Author
from app.models.book import Book, BookStatus
from app.models.download import Download, DownloadStatus, DownloadType
from app.services import protocol as proto
from app.services import migrations
from app.services.download import dispatch
from app.services.indexers.prowlarr import ProwlarrClient
from app.services.scoring import sort_by_score
from app.services.search.nzb_search import SearchResult


# ── fixtures ─────────────────────────────────────────────────────────
@pytest.fixture
async def test_db():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:", poolclass=StaticPool, echo=False
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with maker() as session:
        yield session
        await session.close()
    await engine.dispose()


@pytest.fixture
async def test_book(test_db):
    author = Author(name="Test Author")
    test_db.add(author)
    await test_db.flush()
    book = Book(title="Test Book", author_id=author.id, status=BookStatus.wanted)
    test_db.add(book)
    await test_db.flush()
    await test_db.refresh(book)
    return book


def _search_result(title="Test Book epub", protocol="usenet", seeders=None, grabs=0):
    return SearchResult(
        title=title,
        guid=f"g-{title}-{protocol}-{seeders}",
        link="http://x/r",
        nzb_url="http://x/r.nzb" if protocol == "usenet" else "magnet:?xt=urn:btih:abc",
        size=3 * 1024 * 1024,
        indexer="Prowlarr",
        pub_date=None,
        files=1,
        grabs=grabs,
        protocol=protocol,
        seeders=seeders,
    )


# ── protocol policy semantics ────────────────────────────────────────
class TestInclusionPolicy:
    @pytest.mark.parametrize(
        "pref,qbit_url,deluge_pw,exp_usenet,exp_torrent",
        [
            # default: usenet always (sab_url has a default), torrent only if client
            ("prefer-usenet", "", "", True, False),
            ("prefer-usenet", "http://qbit:8080", "", True, True),
            ("prefer-usenet", "", "secret", True, True),  # Joe's Deluge
            ("prefer-torrent", "http://qbit:8080", "", True, True),
            ("usenet-only", "http://qbit:8080", "", True, False),
            ("torrent-only", "http://qbit:8080", "", False, True),
            ("torrent-only", "", "", False, False),  # no torrent client → nothing
        ],
    )
    def test_semantics_table(
        self, monkeypatch, pref, qbit_url, deluge_pw, exp_usenet, exp_torrent
    ):
        monkeypatch.setattr(settings, "protocol_preference", pref)
        monkeypatch.setattr(settings, "qbittorrent_url", qbit_url)
        monkeypatch.setattr(settings, "deluge_password", deluge_pw)
        assert proto.usenet_included(settings) is exp_usenet
        assert proto.torrents_included(settings) is exp_torrent
        assert proto.protocol_allowed("usenet", settings) is exp_usenet
        assert proto.protocol_allowed("torrent", settings) is exp_torrent
        # Unknown/empty protocol is treated as usenet.
        assert proto.protocol_allowed(None, settings) is exp_usenet


# ── Prowlarr parse ───────────────────────────────────────────────────
class _FakeResp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


class _FakeHttp:
    def __init__(self, data):
        self._data = data

    async def get(self, url, params=None):
        return _FakeResp(self._data)


@pytest.mark.asyncio
async def test_prowlarr_threads_protocol_and_drops_dead_torrents(monkeypatch):
    payload = [
        {"title": "Book A", "guid": "a", "downloadUrl": "http://n/a.nzb",
         "protocol": "usenet", "size": 1000},
        {"title": "Book B", "guid": "b", "magnetUrl": "magnet:b",
         "protocol": "torrent", "seeders": 12, "size": 2000},
        {"title": "Book C dead", "guid": "c", "magnetUrl": "magnet:c",
         "protocol": "torrent", "seeders": 0, "size": 2000},
        {"title": "Book D noseed", "guid": "d", "magnetUrl": "magnet:d",
         "protocol": "torrent", "size": 2000},
    ]
    client = ProwlarrClient(base_url="http://prowlarr", api_key="k")
    monkeypatch.setattr(client, "_get", lambda: _FakeHttp(payload))

    results = await client.search("q", categories=[7020], include_torrents=True)

    by_title = {r.title: r for r in results}
    # Usenet kept with protocol usenet, seeders None.
    assert by_title["Book A"].protocol == "usenet"
    assert by_title["Book A"].seeders is None
    # Healthy torrent kept with protocol + seeders.
    assert by_title["Book B"].protocol == "torrent"
    assert by_title["Book B"].seeders == 12
    # 0-seeder and missing-seeder torrents dropped as dead.
    assert "Book C dead" not in by_title
    assert "Book D noseed" not in by_title


@pytest.mark.asyncio
async def test_prowlarr_excludes_torrents_when_flag_off(monkeypatch):
    payload = [
        {"title": "U", "guid": "u", "downloadUrl": "http://n/u.nzb", "protocol": "usenet"},
        {"title": "T", "guid": "t", "magnetUrl": "magnet:t", "protocol": "torrent",
         "seeders": 5},
    ]
    client = ProwlarrClient(base_url="http://prowlarr", api_key="k")
    monkeypatch.setattr(client, "_get", lambda: _FakeHttp(payload))
    results = await client.search("q", categories=[7020], include_torrents=False)
    assert [r.title for r in results] == ["U"]


# ── scoring order ────────────────────────────────────────────────────
class TestScoringOrder:
    def test_prefer_usenet_ranks_usenet_first(self, monkeypatch):
        monkeypatch.setattr(settings, "protocol_preference", "prefer-usenet")
        results = [
            _search_result(protocol="torrent", seeders=100),
            _search_result(protocol="usenet"),
        ]
        ranked = sort_by_score(results, book_title="Test Book")
        assert ranked[0].result.protocol == "usenet"

    def test_prefer_torrent_ranks_torrent_first(self, monkeypatch):
        monkeypatch.setattr(settings, "protocol_preference", "prefer-torrent")
        results = [
            _search_result(protocol="usenet"),
            _search_result(protocol="torrent", seeders=1),
        ]
        ranked = sort_by_score(results, book_title="Test Book")
        assert ranked[0].result.protocol == "torrent"

    def test_torrent_seeder_tiebreak(self, monkeypatch):
        # Two equal torrents; the one with more seeders ranks first.
        monkeypatch.setattr(settings, "protocol_preference", "prefer-usenet")
        low = _search_result(protocol="torrent", seeders=3)
        high = _search_result(protocol="torrent", seeders=500)
        ranked = sort_by_score([low, high], book_title="Test Book")
        assert ranked[0].result.seeders == 500


# ── dispatch routing ─────────────────────────────────────────────────
def _mock_client(add_return):
    client = AsyncMock()
    client.add_torrent = AsyncMock(return_value=add_return)
    client.close = AsyncMock()
    return client


@pytest.mark.asyncio
async def test_grab_usenet_routes_to_sab(test_db, test_book):
    with patch("app.services.download.send_to_sab.SabznzbClient") as sab_cls:
        sab = AsyncMock()
        sab.add_nzb_url.return_value = "sab_job_1"
        sab.close = AsyncMock()
        sab_cls.return_value = sab

        result = _search_result(protocol="usenet")
        dl = await dispatch.grab(
            test_db, result, book_id=test_book.id, title=result.title, category="books"
        )

    assert dl.downloader == "sabnzbd"
    assert dl.protocol == "usenet"
    assert dl.downloader_id == "sab_job_1"
    assert dl.nzb_url == "http://x/r.nzb"


@pytest.mark.asyncio
async def test_grab_torrent_routes_to_qbit(test_db, test_book, monkeypatch):
    monkeypatch.setattr(settings, "qbittorrent_url", "http://qbit:8080")
    monkeypatch.setattr(settings, "deluge_password", "")
    monkeypatch.setattr(settings, "qbittorrent_category", "")
    client = _mock_client("HASHQBIT")
    with patch("app.services.download.dispatch.QbittorrentClient", return_value=client):
        result = _search_result(protocol="torrent", seeders=10)
        dl = await dispatch.grab(
            test_db, result, book_id=test_book.id, title=result.title, category="books"
        )

    assert dl.downloader == "qbittorrent"
    assert dl.protocol == "torrent"
    assert dl.downloader_id == "HASHQBIT"
    assert dl.nzb_url == "magnet:?xt=urn:btih:abc"
    # Client was asked to add the magnet with the resolved category.
    client.add_torrent.assert_awaited_once()
    assert client.add_torrent.await_args.kwargs["category"] == "books"


@pytest.mark.asyncio
async def test_grab_torrent_routes_to_deluge_when_only_deluge(test_db, test_book, monkeypatch):
    monkeypatch.setattr(settings, "qbittorrent_url", "")
    monkeypatch.setattr(settings, "deluge_password", "secret")
    client = _mock_client("HASHDELUGE")
    with patch("app.services.download.dispatch.DelugeClient", return_value=client):
        result = _search_result(protocol="torrent", seeders=10)
        dl = await dispatch.grab(
            test_db, result, book_id=test_book.id, title=result.title, category="books"
        )

    assert dl.downloader == "deluge"
    assert dl.protocol == "torrent"
    assert dl.downloader_id == "HASHDELUGE"


@pytest.mark.asyncio
async def test_grab_torrent_failure_leaves_row_queued_for_retry(test_db, test_book, monkeypatch):
    monkeypatch.setattr(settings, "qbittorrent_url", "http://qbit:8080")
    monkeypatch.setattr(settings, "deluge_password", "")
    # add_torrent returns None → failure (client offline analog).
    client = _mock_client(None)
    with patch("app.services.download.dispatch.QbittorrentClient", return_value=client):
        result = _search_result(protocol="torrent", seeders=10)
        dl = await dispatch.grab(
            test_db, result, book_id=test_book.id, title=result.title, category="books"
        )

    # Row created, but not yet added — the retry-pickup contract.
    assert dl.downloader == "qbittorrent"
    assert dl.protocol == "torrent"
    assert dl.downloader_id is None
    assert dl.nzb_url == "magnet:?xt=urn:btih:abc"

    # Now the retry succeeds and stamps the hash.
    client2 = _mock_client("HASHLATER")
    with patch("app.services.download.dispatch.QbittorrentClient", return_value=client2):
        count = await dispatch.retry_failed_torrents(test_db)
    assert count == 1
    await test_db.refresh(dl)
    assert dl.downloader_id == "HASHLATER"


@pytest.mark.asyncio
async def test_retry_torrents_ignores_sab_rows(test_db, test_book, monkeypatch):
    # A failed SAB row must NOT be picked up by the torrent retry sibling.
    monkeypatch.setattr(settings, "qbittorrent_url", "http://qbit:8080")
    sab_row = Download(
        type=DownloadType.book,
        book_id=test_book.id,
        title="Sab row",
        nzb_url="http://x/s.nzb",
        status=DownloadStatus.queued,
        downloader="sabnzbd",
        downloader_id=None,
        protocol="usenet",
    )
    test_db.add(sab_row)
    await test_db.flush()

    client = _mock_client("SHOULD_NOT_BE_USED")
    with patch("app.services.download.dispatch.QbittorrentClient", return_value=client):
        count = await dispatch.retry_failed_torrents(test_db)
    assert count == 0
    client.add_torrent.assert_not_awaited()


# ── migration on a seeded DB ─────────────────────────────────────────
def test_migration_backfills_protocol_on_seeded_db(tmp_path):
    """A DB at baseline 0001 with an existing download row upgrades to head
    and backfills protocol='usenet' for the legacy row."""
    db_path = tmp_path / "seeded.db"
    url = f"sqlite:///{db_path}"
    cfg = migrations.make_alembic_config(url)

    from alembic import command

    # Build only to baseline (pre-protocol), then seed a legacy row.
    command.upgrade(cfg, "0001")
    engine = create_engine(url)
    with engine.begin() as conn:
        cols = {c[1] for c in conn.execute(text("PRAGMA table_info(downloads)"))}
        assert "protocol" not in cols  # baseline has no protocol column
        conn.execute(
            text(
                "INSERT INTO downloads (type, title, status, progress, "
                "sab_send_attempts, is_manual) VALUES "
                "('book', 'Legacy Grab', 'completed', 100.0, 0, 0)"
            )
        )
    engine.dispose()

    # Upgrade to head — adds protocol + backfills.
    command.upgrade(cfg, "head")

    engine = create_engine(url)
    with engine.begin() as conn:
        cols = {c[1] for c in conn.execute(text("PRAGMA table_info(downloads)"))}
        assert "protocol" in cols
        row = conn.execute(text("SELECT protocol FROM downloads")).fetchone()
        assert row[0] == "usenet"
    engine.dispose()
    assert migrations.current_revision(url) == migrations.head_revision()
