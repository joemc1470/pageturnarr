"""Tests for the Deluge Web JSON-RPC client."""
import json

import httpx
import pytest

from app.services.downloaders.deluge import DelugeClient, DelugeTorrent

MAGNET = (
    "magnet:?xt=urn:btih:ABCDEF0123456789ABCDEF0123456789ABCDEF01"
    "&dn=Some+Book"
)
HASH = "abcdef0123456789abcdef0123456789abcdef01"


def _ok(request_id, result):
    return httpx.Response(200, json={"result": result, "error": None, "id": request_id})


def _err(request_id, message="failure"):
    return httpx.Response(
        200, json={"result": None, "error": {"message": message, "code": 1}, "id": request_id}
    )


def make_client(handler) -> DelugeClient:
    transport = httpx.MockTransport(handler)
    client = DelugeClient(url="http://deluge:8112", password="secret")
    client._client = httpx.AsyncClient(transport=transport, timeout=20.0)
    return client


def connected_handler(extra_methods):
    """Handler that satisfies auth.login + web.connected (already-connected
    daemon) and dispatches every other method to ``extra_methods``, keyed
    by method name, each receiving the parsed request payload.
    """

    def handler(request: httpx.Request):
        payload = json.loads(request.read())
        method = payload["method"]
        req_id = payload["id"]
        if method == "auth.login":
            return _ok(req_id, True)
        if method == "web.connected":
            return _ok(req_id, True)
        if method in extra_methods:
            return extra_methods[method](payload)
        raise AssertionError(f"unexpected method: {method}")

    return handler


@pytest.mark.asyncio
async def test_login_and_connect_flow_daemon_already_connected():
    calls = []

    def handler(request: httpx.Request):
        payload = json.loads(request.read())
        calls.append(payload["method"])
        if payload["method"] == "auth.login":
            return _ok(payload["id"], True)
        if payload["method"] == "web.connected":
            return _ok(payload["id"], True)
        raise AssertionError(f"unexpected method: {payload['method']}")

    client = make_client(handler)
    ok = await client.test_connection()
    assert ok is True
    assert calls == ["auth.login", "web.connected"]
    await client.close()


@pytest.mark.asyncio
async def test_daemon_disconnected_then_connects():
    calls = []

    def handler(request: httpx.Request):
        payload = json.loads(request.read())
        method = payload["method"]
        calls.append(method)
        if method == "auth.login":
            return _ok(payload["id"], True)
        if method == "web.connected":
            # First check: not connected. After web.connect: connected.
            connected = calls.count("web.connected") > 1
            return _ok(payload["id"], connected)
        if method == "web.get_hosts":
            return _ok(payload["id"], [["host-1", "127.0.0.1", 58846, "default"]])
        if method == "web.connect":
            assert payload["params"] == ["host-1"]
            return _ok(payload["id"], True)
        raise AssertionError(f"unexpected method: {method}")

    client = make_client(handler)
    ok = await client.test_connection()
    assert ok is True
    assert calls == [
        "auth.login",
        "web.connected",
        "web.get_hosts",
        "web.connect",
        "web.connected",
    ]
    await client.close()


@pytest.mark.asyncio
async def test_daemon_disconnected_no_hosts_fails():
    def handler(request: httpx.Request):
        payload = json.loads(request.read())
        method = payload["method"]
        if method == "auth.login":
            return _ok(payload["id"], True)
        if method == "web.connected":
            return _ok(payload["id"], False)
        if method == "web.get_hosts":
            return _ok(payload["id"], [])
        raise AssertionError(f"unexpected method: {method}")

    client = make_client(handler)
    ok = await client.test_connection()
    assert ok is False
    await client.close()


@pytest.mark.asyncio
async def test_session_established_once_per_client():
    """auth.login/web.connected should only run on the first call."""
    calls = []

    def handler(request: httpx.Request):
        payload = json.loads(request.read())
        calls.append(payload["method"])
        if payload["method"] == "auth.login":
            return _ok(payload["id"], True)
        if payload["method"] == "web.connected":
            return _ok(payload["id"], True)
        if payload["method"] == "core.get_torrents_status":
            return _ok(payload["id"], {})
        raise AssertionError(f"unexpected method: {payload['method']}")

    client = make_client(handler)
    await client.test_connection()
    await client.get_torrents()
    await client.get_torrents()
    await client.close()

    assert calls.count("auth.login") == 1
    assert calls.count("web.connected") == 1
    assert calls.count("core.get_torrents_status") == 2


@pytest.mark.asyncio
async def test_add_torrent_magnet_returns_hash():
    def add_magnet(payload):
        assert payload["params"][0] == MAGNET
        assert payload["params"][1] == {}
        return _ok(payload["id"], HASH)

    def label(payload):
        assert payload["params"] == [HASH, "pageturnarr"]
        return _ok(payload["id"], None)

    handler = connected_handler(
        {"core.add_torrent_magnet": add_magnet, "label.set_torrent": label}
    )
    client = make_client(handler)
    result = await client.add_torrent(MAGNET, category="pageturnarr")
    assert result == HASH
    await client.close()


@pytest.mark.asyncio
async def test_add_torrent_magnet_duplicate_recovers_hash_from_btih():
    def add_magnet(payload):
        # Deluge returns a null result (no error) for an already-added torrent.
        return _ok(payload["id"], None)

    def label(payload):
        return _ok(payload["id"], None)

    handler = connected_handler(
        {"core.add_torrent_magnet": add_magnet, "label.set_torrent": label}
    )
    client = make_client(handler)
    result = await client.add_torrent(MAGNET, category="pageturnarr")
    assert result == HASH
    await client.close()


@pytest.mark.asyncio
async def test_add_torrent_url():
    url = "http://example.com/some.torrent"

    def add_url(payload):
        assert payload["params"][0] == url
        assert payload["params"][1] == {"download_location": "/downloads"}
        return _ok(payload["id"], HASH)

    def label(payload):
        return _ok(payload["id"], None)

    handler = connected_handler({"core.add_torrent_url": add_url, "label.set_torrent": label})
    client = make_client(handler)
    result = await client.add_torrent(url, category="pageturnarr", save_path="/downloads")
    assert result == HASH
    await client.close()


@pytest.mark.asyncio
async def test_add_torrent_url_duplicate_with_no_btih_soft_fails_none():
    url = "http://example.com/some.torrent"

    def add_url(payload):
        return _ok(payload["id"], None)

    handler = connected_handler({"core.add_torrent_url": add_url})
    client = make_client(handler)
    result = await client.add_torrent(url, category="pageturnarr")
    assert result is None
    await client.close()


@pytest.mark.asyncio
async def test_add_torrent_label_failure_is_swallowed():
    def add_magnet(payload):
        return _ok(payload["id"], HASH)

    def label(payload):
        return _err(payload["id"], "Label plugin not enabled")

    handler = connected_handler(
        {"core.add_torrent_magnet": add_magnet, "label.set_torrent": label}
    )
    client = make_client(handler)
    result = await client.add_torrent(MAGNET, category="pageturnarr")
    assert result == HASH
    await client.close()


@pytest.mark.asyncio
async def test_get_torrents_normalizes_progress_and_state():
    def status(payload):
        assert payload["params"][0] == {}
        return _ok(
            payload["id"],
            {
                HASH: {
                    "name": "Some Book",
                    "state": "Seeding",
                    "progress": 100.0,
                    "save_path": "/downloads",
                    "eta": 0,
                    "ratio": 1.5,
                    "label": "pageturnarr",
                }
            },
        )

    handler = connected_handler({"core.get_torrents_status": status})
    client = make_client(handler)
    torrents = await client.get_torrents()
    assert torrents == [
        DelugeTorrent(
            hash=HASH,
            name="Some Book",
            state="seeding",
            progress=1.0,
            save_path="/downloads",
            content_path="/downloads/Some Book",
            eta=0,
            ratio=1.5,
            category="pageturnarr",
        )
    ]
    await client.close()


@pytest.mark.asyncio
async def test_get_torrents_filters_by_hash_and_category():
    def status(payload):
        assert payload["params"][0] == {"id": [HASH]}
        return _ok(
            payload["id"],
            {
                HASH: {
                    "name": "A",
                    "state": "Downloading",
                    "progress": 42.5,
                    "save_path": "/dl",
                    "eta": 120,
                    "ratio": 0.0,
                    "label": "other",
                }
            },
        )

    handler = connected_handler({"core.get_torrents_status": status})
    client = make_client(handler)
    torrents = await client.get_torrents(hashes=[HASH], category="pageturnarr")
    assert torrents == []
    await client.close()


@pytest.mark.asyncio
async def test_delete_torrent():
    def remove(payload):
        assert payload["params"] == [HASH, True]
        return _ok(payload["id"], True)

    handler = connected_handler({"core.remove_torrent": remove})
    client = make_client(handler)
    ok = await client.delete_torrent(HASH, delete_files=True)
    assert ok is True
    await client.close()


@pytest.mark.asyncio
async def test_delete_torrent_failure():
    def remove(payload):
        return _err(payload["id"], "torrent not found")

    handler = connected_handler({"core.remove_torrent": remove})
    client = make_client(handler)
    ok = await client.delete_torrent(HASH)
    assert ok is False
    await client.close()


@pytest.mark.asyncio
async def test_auth_login_failure():
    def handler(request: httpx.Request):
        payload = json.loads(request.read())
        assert payload["method"] == "auth.login"
        return _ok(payload["id"], False)

    client = make_client(handler)
    ok = await client.test_connection()
    assert ok is False
    await client.close()


@pytest.mark.asyncio
async def test_network_down_soft_fails():
    def handler(request: httpx.Request):
        raise httpx.ConnectError("connection refused", request=request)

    client = make_client(handler)
    assert await client.test_connection() is False
    assert await client.add_torrent(MAGNET, category="pageturnarr") is None
    assert await client.get_torrents() == []
    assert await client.delete_torrent(HASH) is False
    await client.close()


@pytest.mark.asyncio
async def test_settings_fallback(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "deluge_url", "http://deluge:8112")
    monkeypatch.setattr(settings, "deluge_password", "from-settings")
    client = DelugeClient()
    assert client.url == "http://deluge:8112"
    assert client.password == "from-settings"
    await client.close()


@pytest.mark.asyncio
async def test_close_is_idempotent():
    client = DelugeClient(url="http://deluge:8112", password="secret")
    await client.close()
    await client.close()


@pytest.mark.asyncio
async def test_add_torrent_duplicate_recovers_hash(monkeypatch):
    """Deluge raises AddTorrentError (RPC code 4) for duplicate adds; the
    client must recover the hash instead of soft-failing the grab."""
    client = DelugeClient(url="http://deluge:8112", password="pw")

    async def fake_ensure(self):
        return True

    async def fake_rpc(self, method, params):
        if method == "core.add_torrent_magnet":
            raise RuntimeError(
                "core.add_torrent_magnet: {'message': \"Failure: "
                "<class 'deluge.error.AddTorrentError'>: Torrent already "
                "in session (78A8989B193D2E2331BCD1F2C5B2843AA8592450).\", "
                "'code': 4}"
            )
        if method == "label.set_torrent":
            return None
        raise AssertionError(f"unexpected rpc {method}")

    monkeypatch.setattr(DelugeClient, "_ensure_session", fake_ensure)
    monkeypatch.setattr(DelugeClient, "_rpc", fake_rpc)

    h = await client.add_torrent(
        "magnet:?xt=urn:btih:78a8989b193d2e2331bcd1f2c5b2843aa8592450&dn=x",
        category="books",
    )
    assert h == "78a8989b193d2e2331bcd1f2c5b2843aa8592450"


@pytest.mark.asyncio
async def test_add_torrent_nonduplicate_error_still_fails(monkeypatch):
    client = DelugeClient(url="http://deluge:8112", password="pw")

    async def fake_ensure(self):
        return True

    async def fake_rpc(self, method, params):
        raise RuntimeError("connection reset")

    monkeypatch.setattr(DelugeClient, "_ensure_session", fake_ensure)
    monkeypatch.setattr(DelugeClient, "_rpc", fake_rpc)

    h = await client.add_torrent("magnet:?xt=urn:btih:" + "a" * 40, category="books")
    assert h is None
