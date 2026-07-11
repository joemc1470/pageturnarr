"""Tests for the /api/* API-key auth middleware (app/middleware.py).

Covers the Sonarr/Radarr-style contract:
  * no key -> 401
  * X-Api-Key header -> 200
  * ?apikey= query param -> 200
  * PAGETURNARR_AUTH_DISABLED kill-switch -> 200 without a key
  * download-client webhooks accept key-in-URL
  * health/ping stays exempt either way
"""

import pytest

from app.config import settings
from tests.conftest import TEST_API_KEY


@pytest.mark.asyncio
async def test_unauthenticated_request_returns_401(api_client):
    resp = await api_client.get("/api/settings")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_wrong_key_returns_401(api_client):
    resp = await api_client.get("/api/settings", headers={"X-Api-Key": "not-the-key"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_header_key_returns_200(api_client, auth_headers):
    resp = await api_client.get("/api/settings", headers=auth_headers)
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_query_param_key_returns_200(api_client):
    resp = await api_client.get(f"/api/settings?apikey={TEST_API_KEY}")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_health_endpoint_exempt_without_key(api_client):
    resp = await api_client.get("/api/system/health")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_auth_disabled_env_bypasses_key(api_client, monkeypatch):
    monkeypatch.setattr(settings, "pageturnarr_auth_disabled", True)
    resp = await api_client.get("/api/settings")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_sabnzbd_webhook_accepts_key_in_url(api_client):
    resp = await api_client.post(
        f"/api/downloads/webhook/sabnzbd?apikey={TEST_API_KEY}",
        json={"nzo_id": "SABnzbd_nzo_test", "job_name": "Some.Book", "status": "complete"},
    )
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_sabnzbd_webhook_without_key_returns_401(api_client):
    resp = await api_client.post(
        "/api/downloads/webhook/sabnzbd",
        json={"nzo_id": "SABnzbd_nzo_test", "job_name": "Some.Book", "status": "complete"},
    )
    assert resp.status_code == 401
