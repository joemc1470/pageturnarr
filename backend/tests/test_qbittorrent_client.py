"""
Tests for the qBittorrent Web API v2 client.

Uses httpx.MockTransport to simulate the qBittorrent server without any
real network calls: login/cookie flow, 403 re-login, magnet vs. URL
adds (including the hash-resolution-by-polling quirk), get/delete, and
soft-fail behavior when qBittorrent is unreachable.
"""
import httpx
import pytest

from app.services.downloaders.qbittorrent import QbittorrentClient, _parse_magnet_hash

TEST_MAGNET_HEX = (
    "magnet:?xt=urn:btih:abcdef0123456789abcdef0123456789abcdef01"
    "&dn=Some+Test+Torrent"
)
# Base32 encoding of the same 20 raw bytes as TEST_MAGNET_HEX's hex hash.
TEST_MAGNET_BASE32 = (
    "magnet:?xt=urn:btih:VPG66AJDIVTYTK6N54ASGRLHRGV433YB"
    "&dn=Some+Test+Torrent"
)


def _client_with_transport(handler) -> QbittorrentClient:
    client = QbittorrentClient(
        url="http://qbit.test:8080", username="admin", password="adminadmin"
    )
    client._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), timeout=20.0
    )
    client._poll_delay = 0.01
    return client


def _torrent_json(hash_: str, **overrides) -> dict:
    payload = {
        "hash": hash_,
        "name": "Some Test Torrent",
        "state": "downloading",
        "progress": 0.5,
        "save_path": "/downloads",
        "content_path": "/downloads/Some Test Torrent",
        "eta": 120,
        "ratio": 0.0,
        "category": "pageturnarr",
    }
    payload.update(overrides)
    return payload


def test_parse_magnet_hash_hex():
    assert _parse_magnet_hash(TEST_MAGNET_HEX) == "abcdef0123456789abcdef0123456789abcdef01"


def test_parse_magnet_hash_base32():
    assert _parse_magnet_hash(TEST_MAGNET_BASE32) == "abcdef0123456789abcdef0123456789abcdef01"


def test_parse_magnet_hash_missing():
    assert _parse_magnet_hash("magnet:?dn=no+hash+here") is None


@pytest.mark.asyncio
async def test_login_cookie_flow():
    """Login sets an SID cookie that subsequent calls reuse."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=testsid; Path=/"})
        if request.url.path == "/api/v2/torrents/info":
            assert "SID=testsid" in request.headers.get("cookie", "")
            return httpx.Response(200, json=[_torrent_json("abc123")])
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    torrents = await client.get_torrents()

    assert len(torrents) == 1
    assert torrents[0].hash == "abc123"
    login_calls = [c for c in calls if c.url.path == "/api/v2/auth/login"]
    assert len(login_calls) == 1
    await client.close()


@pytest.mark.asyncio
async def test_403_triggers_relogin_once():
    """A 403 mid-session re-logs in once and retries the request."""
    login_count = 0
    info_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal login_count, info_count
        if request.url.path == "/api/v2/auth/login":
            login_count += 1
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=fresh; Path=/"})
        if request.url.path == "/api/v2/torrents/info":
            info_count += 1
            if info_count == 1:
                return httpx.Response(403, text="Forbidden")
            return httpx.Response(200, json=[_torrent_json("def456")])
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    client._logged_in = True  # simulate a stale session with an expired cookie

    torrents = await client.get_torrents()

    assert len(torrents) == 1
    assert torrents[0].hash == "def456"
    assert login_count == 1
    assert info_count == 2
    await client.close()


@pytest.mark.asyncio
async def test_add_torrent_magnet_returns_hash_from_uri():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=x; Path=/"})
        if request.url.path == "/api/v2/torrents/add":
            assert "urls" in (request.content.decode() or "")
            return httpx.Response(200, text="Ok.")
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    result = await client.add_torrent(TEST_MAGNET_HEX, category="pageturnarr")

    assert result == "abcdef0123456789abcdef0123456789abcdef01"
    await client.close()


@pytest.mark.asyncio
async def test_add_torrent_url_resolves_hash_by_polling():
    """Adding a .torrent URL has no hash in the response — the client
    must snapshot torrents/info before the add, then poll after until
    a new hash (not in the snapshot) shows up."""
    info_responses = [
        [_torrent_json("preexisting")],  # pre-add snapshot
        [_torrent_json("preexisting")],  # first poll: nothing new yet
        [_torrent_json("preexisting"), _torrent_json("newhash999")],  # second poll: found it
    ]
    info_call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal info_call_count
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=x; Path=/"})
        if request.url.path == "/api/v2/torrents/add":
            return httpx.Response(200, text="Ok.")
        if request.url.path == "/api/v2/torrents/info":
            payload = info_responses[min(info_call_count, len(info_responses) - 1)]
            info_call_count += 1
            return httpx.Response(200, json=payload)
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    result = await client.add_torrent(
        "http://indexer.example/some.torrent", category="pageturnarr"
    )

    assert result == "newhash999"
    await client.close()


@pytest.mark.asyncio
async def test_add_torrent_url_polling_gives_up_after_bounded_retries():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=x; Path=/"})
        if request.url.path == "/api/v2/torrents/add":
            return httpx.Response(200, text="Ok.")
        if request.url.path == "/api/v2/torrents/info":
            return httpx.Response(200, json=[])
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    client._poll_attempts = 2
    result = await client.add_torrent(
        "http://indexer.example/some.torrent", category="pageturnarr"
    )

    assert result is None
    await client.close()


@pytest.mark.asyncio
async def test_add_torrent_add_call_fails():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=x; Path=/"})
        if request.url.path == "/api/v2/torrents/add":
            return httpx.Response(415, text="Unsupported Media Type")
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    result = await client.add_torrent(TEST_MAGNET_HEX, category="pageturnarr")

    assert result is None
    await client.close()


@pytest.mark.asyncio
async def test_get_torrents_parses_state_and_progress():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=x; Path=/"})
        if request.url.path == "/api/v2/torrents/info":
            assert request.url.params.get("category") == "pageturnarr"
            return httpx.Response(
                200,
                json=[
                    _torrent_json("hash1", state="downloading", progress=0.37),
                    _torrent_json("hash2", state="stalledUP", progress=1.0, ratio=2.5),
                ],
            )
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    torrents = await client.get_torrents(category="pageturnarr")

    assert len(torrents) == 2
    assert torrents[0].state == "downloading"
    assert torrents[0].progress == 0.37
    assert torrents[1].state == "stalledUP"
    assert torrents[1].progress == 1.0
    assert torrents[1].ratio == 2.5
    await client.close()


@pytest.mark.asyncio
async def test_get_torrents_by_hashes_joins_with_pipe():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=x; Path=/"})
        if request.url.path == "/api/v2/torrents/info":
            assert request.url.params.get("hashes") == "hash1|hash2"
            return httpx.Response(200, json=[_torrent_json("hash1"), _torrent_json("hash2")])
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    torrents = await client.get_torrents(hashes=["hash1", "hash2"])

    assert {t.hash for t in torrents} == {"hash1", "hash2"}
    await client.close()


@pytest.mark.asyncio
async def test_delete_torrent_success():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=x; Path=/"})
        if request.url.path == "/api/v2/torrents/delete":
            body = request.content.decode()
            assert "hashes=abc123" in body
            assert "deleteFiles=true" in body
            return httpx.Response(200, text="Ok.")
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    result = await client.delete_torrent("abc123", delete_files=True)

    assert result is True
    await client.close()


@pytest.mark.asyncio
async def test_delete_torrent_failure():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=x; Path=/"})
        if request.url.path == "/api/v2/torrents/delete":
            return httpx.Response(500, text="Internal Server Error")
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    result = await client.delete_torrent("abc123")

    assert result is False
    await client.close()


@pytest.mark.asyncio
async def test_test_connection_success():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.", headers={"set-cookie": "SID=x; Path=/"})
        if request.url.path == "/api/v2/app/version":
            return httpx.Response(200, text="v4.6.0")
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    assert await client.test_connection() is True
    await client.close()


@pytest.mark.asyncio
async def test_test_connection_bad_credentials():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Fails.")
        raise AssertionError(f"unexpected request to {request.url.path}")

    client = _client_with_transport(handler)
    assert await client.test_connection() is False
    await client.close()


@pytest.mark.asyncio
async def test_network_down_soft_fails():
    """Every public method must soft-fail (None/False/[]) rather than
    raise when qBittorrent is completely unreachable."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = _client_with_transport(handler)

    assert await client.test_connection() is False
    assert await client.get_torrents() == []
    assert await client.delete_torrent("abc123") is False
    assert await client.add_torrent(TEST_MAGNET_HEX, category="pageturnarr") is None
    await client.close()
