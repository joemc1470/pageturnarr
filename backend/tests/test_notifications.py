"""Tests for DB-configured notification channels (Readarr-parity).

Covers:
  1. CRUD router (create/list/get/patch/delete) incl. JSON<->text + events CSV
  2. Per-channel senders: discord / webhook / telegram (httpx mocked),
     email (smtplib mocked)
  3. /test endpoint reports ok + stamps last_error
  4. dispatch_event: only enabled + event-subscribed channels fire; failures
     captured in last_error, never raised
  5. notify_on_import fan-out integration (import + fail events)
  6. New-table presence (create_all)
"""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.download import Download, DownloadStatus, DownloadType
from app.models.notification import NotificationConfig, NotificationType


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


def _httpx_ok(status=200, text="", json_body=None):
    """A fake httpx.AsyncClient context manager whose post() returns `resp`."""
    resp = MagicMock()
    resp.status_code = status
    resp.text = text
    resp.json = MagicMock(return_value=json_body or {})

    client = AsyncMock()
    client.post = AsyncMock(return_value=resp)
    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=False)
    return cm, client


# ═════════════════════════════════════════════════════════════════════
# 1 — CRUD
# ═════════════════════════════════════════════════════════════════════
class TestNotificationCRUD:
    @pytest.mark.asyncio
    async def test_create_roundtrips_config_and_events(self, session):
        from app.routers.notifications import create_notification, get_notification
        from app.schemas.responses import NotificationCreate

        resp = await create_notification(
            NotificationCreate(
                name="My Discord",
                type=NotificationType.discord,
                config={"webhook_url": "http://hook"},
                events=["import", "fail"],
            ),
            db=session,
        )
        await session.flush()
        assert resp.config == {"webhook_url": "http://hook"}
        assert resp.events == ["import", "fail"]  # 'grab' not included

        row = await session.get(NotificationConfig, resp.id)
        assert json.loads(row.config) == {"webhook_url": "http://hook"}
        assert row.events == "import,fail"

        fetched = await get_notification(resp.id, db=session)
        assert fetched.name == "My Discord"

    @pytest.mark.asyncio
    async def test_default_events_is_all(self, session):
        from app.routers.notifications import create_notification
        from app.schemas.responses import NotificationCreate

        resp = await create_notification(
            NotificationCreate(
                name="W",
                type=NotificationType.webhook,
                config={"url": "http://x"},
                events=[],  # empty => all three
            ),
            db=session,
        )
        assert set(resp.events) == {"grab", "import", "fail"}

    @pytest.mark.asyncio
    async def test_patch_and_delete(self, session):
        from app.routers.notifications import (
            create_notification,
            update_notification,
            delete_notification,
        )
        from app.schemas.responses import NotificationCreate, NotificationUpdate

        n = await create_notification(
            NotificationCreate(
                name="N", type=NotificationType.webhook, config={"url": "http://a"}
            ),
            db=session,
        )
        await session.flush()

        updated = await update_notification(
            n.id,
            NotificationUpdate(enabled=False, config={"url": "http://b"}, events=["grab"]),
            db=session,
        )
        assert updated.enabled is False
        assert updated.config == {"url": "http://b"}
        assert updated.events == ["grab"]

        await delete_notification(n.id, db=session)
        await session.flush()
        assert await session.get(NotificationConfig, n.id) is None

    @pytest.mark.asyncio
    async def test_get_missing_404(self, session):
        from fastapi import HTTPException
        from app.routers.notifications import get_notification

        with pytest.raises(HTTPException) as exc:
            await get_notification(999, db=session)
        assert exc.value.status_code == 404


# ═════════════════════════════════════════════════════════════════════
# 2 — Per-channel senders
# ═════════════════════════════════════════════════════════════════════
class TestChannelSenders:
    @pytest.mark.asyncio
    async def test_discord_sender_posts_embed(self, session):
        from app.services.notification_channels import send_to_channel

        chan = NotificationConfig(
            name="D",
            type=NotificationType.discord,
            config=json.dumps({"webhook_url": "http://hook"}),
            events="import",
        )
        cm, client = _httpx_ok(status=204)
        payload = {"title": "T", "author": "A", "media_label": "Book"}
        with patch(
            "app.services.notification_channels.httpx.AsyncClient", return_value=cm
        ):
            ok, detail = await send_to_channel(chan, "import", payload)
        assert ok is True
        client.post.assert_awaited_once()
        # Posted an embeds payload.
        _, kwargs = client.post.call_args
        assert "embeds" in kwargs["json"]

    @pytest.mark.asyncio
    async def test_discord_missing_webhook_fails_cleanly(self, session):
        from app.services.notification_channels import send_to_channel

        chan = NotificationConfig(
            name="D", type=NotificationType.discord, config=json.dumps({})
        )
        ok, detail = await send_to_channel(chan, "import", {"title": "T"})
        assert ok is False
        assert "webhook_url" in detail

    @pytest.mark.asyncio
    async def test_webhook_sender_posts_json(self, session):
        from app.services.notification_channels import send_to_channel

        chan = NotificationConfig(
            name="W",
            type=NotificationType.webhook,
            config=json.dumps({"url": "http://x", "headers": {"X-Test": "1"}}),
        )
        cm, client = _httpx_ok(status=200)
        with patch(
            "app.services.notification_channels.httpx.AsyncClient", return_value=cm
        ):
            ok, detail = await send_to_channel(
                chan, "grab", {"title": "T", "author": "A", "media": "book"}
            )
        assert ok is True
        _, kwargs = client.post.call_args
        assert kwargs["json"]["event"] == "grab"
        assert kwargs["headers"] == {"X-Test": "1"}

    @pytest.mark.asyncio
    async def test_telegram_sender(self, session):
        from app.services.notification_channels import send_to_channel

        chan = NotificationConfig(
            name="T",
            type=NotificationType.telegram,
            config=json.dumps({"bot_token": "abc", "chat_id": "42"}),
        )
        cm, client = _httpx_ok(status=200, json_body={"ok": True})
        with patch(
            "app.services.notification_channels.httpx.AsyncClient", return_value=cm
        ):
            ok, detail = await send_to_channel(
                chan, "import", {"title": "T", "author": "A", "media_label": "Book"}
            )
        assert ok is True
        url = client.post.call_args[0][0]
        assert "/botabc/sendMessage" in url

    @pytest.mark.asyncio
    async def test_telegram_api_error_captured(self, session):
        from app.services.notification_channels import send_to_channel

        chan = NotificationConfig(
            name="T",
            type=NotificationType.telegram,
            config=json.dumps({"bot_token": "abc", "chat_id": "42"}),
        )
        cm, client = _httpx_ok(
            status=200, json_body={"ok": False, "description": "chat not found"}
        )
        with patch(
            "app.services.notification_channels.httpx.AsyncClient", return_value=cm
        ):
            ok, detail = await send_to_channel(chan, "import", {"title": "T"})
        assert ok is False
        assert "chat not found" in detail

    @pytest.mark.asyncio
    async def test_email_sender_uses_smtp(self, session):
        from app.services.notification_channels import send_to_channel

        chan = NotificationConfig(
            name="E",
            type=NotificationType.email,
            config=json.dumps(
                {
                    "to": "me@example.com",
                    "smtp_host": "smtp.example.com",
                    "smtp_username": "u",
                    "smtp_password": "p",
                    "smtp_use_tls": True,
                }
            ),
        )
        smtp_instance = MagicMock()
        smtp_cm = MagicMock()
        smtp_cm.__enter__ = MagicMock(return_value=smtp_instance)
        smtp_cm.__exit__ = MagicMock(return_value=False)
        with patch(
            "app.services.notification_channels.smtplib.SMTP", return_value=smtp_cm
        ):
            ok, detail = await send_to_channel(
                chan, "import", {"title": "Book Title", "author": "A", "media_label": "Book"}
            )
        assert ok is True
        smtp_instance.starttls.assert_called_once()
        smtp_instance.login.assert_called_once_with("u", "p")
        smtp_instance.send_message.assert_called_once()

    @pytest.mark.asyncio
    async def test_email_missing_to_fails(self, session):
        from app.services.notification_channels import send_to_channel

        chan = NotificationConfig(
            name="E", type=NotificationType.email, config=json.dumps({})
        )
        # No 'to' in config and (in tests) no settings.kindle_email.
        with patch("app.services.notification_channels.settings") as s:
            s.kindle_email = ""
            s.smtp_host = ""
            ok, detail = await send_to_channel(chan, "import", {"title": "T"})
        assert ok is False


# ═════════════════════════════════════════════════════════════════════
# 3 — /test endpoint
# ═════════════════════════════════════════════════════════════════════
class TestTestEndpoint:
    @pytest.mark.asyncio
    async def test_test_endpoint_ok_clears_error(self, session):
        from app.routers.notifications import test_notification

        chan = NotificationConfig(
            name="D",
            type=NotificationType.discord,
            config=json.dumps({"webhook_url": "http://hook"}),
            events="import",
            last_error="previous failure",
        )
        session.add(chan)
        await session.flush()

        cm, _ = _httpx_ok(status=204)
        with patch(
            "app.services.notification_channels.httpx.AsyncClient", return_value=cm
        ):
            result = await test_notification(chan.id, db=session)
        assert result.ok is True
        await session.refresh(chan)
        assert chan.last_error is None

    @pytest.mark.asyncio
    async def test_test_endpoint_failure_stamps_error(self, session):
        from app.routers.notifications import test_notification

        chan = NotificationConfig(
            name="D", type=NotificationType.discord, config=json.dumps({})
        )
        session.add(chan)
        await session.flush()

        result = await test_notification(chan.id, db=session)
        assert result.ok is False
        await session.refresh(chan)
        assert chan.last_error is not None

    @pytest.mark.asyncio
    async def test_test_missing_404(self, session):
        from fastapi import HTTPException
        from app.routers.notifications import test_notification

        with pytest.raises(HTTPException) as exc:
            await test_notification(424242, db=session)
        assert exc.value.status_code == 404


# ═════════════════════════════════════════════════════════════════════
# 4 — dispatch_event fan-out
# ═════════════════════════════════════════════════════════════════════
class TestDispatch:
    @pytest.mark.asyncio
    async def test_only_subscribed_and_enabled_fire(self, session):
        from app.services import notification_channels as nc

        # Subscribed to import, enabled.
        a = NotificationConfig(
            name="A", type=NotificationType.webhook,
            config=json.dumps({"url": "http://a"}), events="import", enabled=True,
        )
        # Subscribed to grab only — must NOT fire on import.
        b = NotificationConfig(
            name="B", type=NotificationType.webhook,
            config=json.dumps({"url": "http://b"}), events="grab", enabled=True,
        )
        # Subscribed to import but disabled — must NOT fire.
        c = NotificationConfig(
            name="C", type=NotificationType.webhook,
            config=json.dumps({"url": "http://c"}), events="import", enabled=False,
        )
        session.add_all([a, b, c])
        await session.flush()

        sent = []

        async def fake_send(channel, event, payload):
            sent.append(channel.name)
            return True, "ok"

        with patch.object(nc, "send_to_channel", side_effect=fake_send):
            await nc.dispatch_event("import", {"title": "T"}, session)

        assert sent == ["A"]  # only the enabled, import-subscribed channel

    @pytest.mark.asyncio
    async def test_failure_captured_not_raised(self, session):
        from app.services import notification_channels as nc

        a = NotificationConfig(
            name="A", type=NotificationType.webhook,
            config=json.dumps({"url": "http://a"}), events="import", enabled=True,
        )
        session.add(a)
        await session.flush()

        async def fake_send(channel, event, payload):
            return False, "boom"

        with patch.object(nc, "send_to_channel", side_effect=fake_send):
            # Must not raise.
            await nc.dispatch_event("import", {"title": "T"}, session)

        # dispatch_event stamps last_error on the live object and leaves the
        # commit to the caller (fire-and-forget). Assert the in-memory value
        # — a refresh() would discard the not-yet-committed mutation.
        assert a.last_error == "boom"

    @pytest.mark.asyncio
    async def test_dispatch_noop_when_no_channels(self, session):
        from app.services import notification_channels as nc

        # No channels at all → returns without error.
        await nc.dispatch_event("import", {"title": "T"}, session)


# ═════════════════════════════════════════════════════════════════════
# 5 — notify_on_import / notify_on_grab integration
# ═════════════════════════════════════════════════════════════════════
class TestNotifierIntegration:
    @pytest.mark.asyncio
    async def test_notify_on_import_dispatches_import_event(self, session):
        from app.services import notifier

        dl = Download(
            type=DownloadType.book, title="Some Book",
            status=DownloadStatus.imported, output_path="/x/y.epub",
        )
        session.add(dl)
        await session.flush()

        seen = {}

        async def fake_dispatch(event, payload, db):
            seen["event"] = event
            seen["title"] = payload["title"]

        # Env Discord/Obsidian off; only the DB dispatch path under test.
        with patch.object(notifier.settings, "discord_webhook_url", ""):
            with patch.object(notifier.settings, "obsidian_vault_path", ""):
                with patch(
                    "app.services.notification_channels.dispatch_event",
                    side_effect=fake_dispatch,
                ):
                    await notifier.notify_on_import(dl, success=True, db_session=session)

        assert seen["event"] == "import"
        assert seen["title"] == "Some Book"

    @pytest.mark.asyncio
    async def test_notify_on_import_fail_event(self, session):
        from app.services import notifier

        dl = Download(
            type=DownloadType.book, title="Bad Book",
            status=DownloadStatus.failed, error_message="nope",
        )
        session.add(dl)
        await session.flush()

        seen = {}

        async def fake_dispatch(event, payload, db):
            seen["event"] = event

        with patch.object(notifier.settings, "discord_webhook_url", ""):
            with patch.object(notifier.settings, "obsidian_vault_path", ""):
                with patch(
                    "app.services.notification_channels.dispatch_event",
                    side_effect=fake_dispatch,
                ):
                    await notifier.notify_on_import(dl, success=False, db_session=session)

        assert seen["event"] == "fail"

    @pytest.mark.asyncio
    async def test_notify_on_import_without_session_is_safe(self, session):
        """No db_session => DB channels skipped, no crash (legacy callers)."""
        from app.services import notifier

        dl = Download(
            type=DownloadType.book, title="X", status=DownloadStatus.imported
        )
        session.add(dl)
        await session.flush()

        with patch.object(notifier.settings, "discord_webhook_url", ""):
            with patch.object(notifier.settings, "obsidian_vault_path", ""):
                # Should not raise even with db_session omitted.
                await notifier.notify_on_import(dl, success=True)

    @pytest.mark.asyncio
    async def test_notify_on_grab_dispatches_grab(self, session):
        from app.services import notifier

        dl = Download(
            type=DownloadType.audiobook, title="Audio",
            status=DownloadStatus.queued,
        )
        session.add(dl)
        await session.flush()

        seen = {}

        async def fake_dispatch(event, payload, db):
            seen["event"] = event
            seen["media"] = payload["media"]

        with patch(
            "app.services.notification_channels.dispatch_event",
            side_effect=fake_dispatch,
        ):
            await notifier.notify_on_grab(dl, db_session=session)

        assert seen["event"] == "grab"
        assert seen["media"] == "audiobook"


# ═════════════════════════════════════════════════════════════════════
# 6 — Table presence
# ═════════════════════════════════════════════════════════════════════
class TestNotificationTable:
    @pytest.mark.asyncio
    async def test_table_created(self, session):
        from sqlalchemy import text

        rows = (
            await session.execute(text("PRAGMA table_info(notification_configs)"))
        ).fetchall()
        assert rows
