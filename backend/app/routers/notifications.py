"""CRUD + test API for notification channels.

Endpoints (mounted under /api):
    GET    /notifications              list all channels
    POST   /notifications             create a channel
    GET    /notifications/{id}         fetch one
    PATCH  /notifications/{id}         update
    DELETE /notifications/{id}         delete
    POST   /notifications/{id}/test    send a sample event to the channel

`config` is exposed as a JSON object and `events` as a list; both are
persisted in SQLite-friendly columns (TEXT JSON / CSV), translated at the
router boundary.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.notification import NotificationConfig
from app.schemas.responses import (
    NotificationCreate,
    NotificationUpdate,
    NotificationResponse,
    NotificationTestResult,
)
from app.services.notification_channels import (
    parse_config,
    parse_events,
    send_to_channel,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _serialize(n: NotificationConfig) -> NotificationResponse:
    return NotificationResponse(
        id=n.id,
        name=n.name,
        type=n.type,
        enabled=n.enabled,
        config=parse_config(n.config),
        events=parse_events(n.events),
        last_error=n.last_error,
        created_at=n.created_at,
        updated_at=n.updated_at,
    )


def _normalize_events(events: list[str] | None) -> str:
    valid = ["grab", "import", "fail"]
    if not events:
        return ",".join(valid)
    picked = [e for e in valid if e in {x.strip().lower() for x in events}]
    return ",".join(picked) if picked else ",".join(valid)


@router.get("", response_model=list[NotificationResponse])
async def list_notifications(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(select(NotificationConfig).order_by(NotificationConfig.id))
    ).scalars().all()
    return [_serialize(r) for r in rows]


@router.post("", response_model=NotificationResponse, status_code=201)
async def create_notification(
    data: NotificationCreate, db: AsyncSession = Depends(get_db)
):
    n = NotificationConfig(
        name=data.name,
        type=data.type,
        enabled=data.enabled,
        config=json.dumps(data.config or {}),
        events=_normalize_events(data.events),
    )
    db.add(n)
    await db.flush()
    await db.refresh(n)
    return _serialize(n)


@router.get("/{notification_id}", response_model=NotificationResponse)
async def get_notification(notification_id: int, db: AsyncSession = Depends(get_db)):
    n = await db.get(NotificationConfig, notification_id)
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found")
    return _serialize(n)


@router.patch("/{notification_id}", response_model=NotificationResponse)
async def update_notification(
    notification_id: int,
    data: NotificationUpdate,
    db: AsyncSession = Depends(get_db),
):
    n = await db.get(NotificationConfig, notification_id)
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found")

    fields = data.model_dump(exclude_unset=True)
    if "name" in fields and fields["name"] is not None:
        n.name = fields["name"]
    if "type" in fields and fields["type"] is not None:
        n.type = fields["type"]
    if "enabled" in fields and fields["enabled"] is not None:
        n.enabled = fields["enabled"]
    if "config" in fields and fields["config"] is not None:
        n.config = json.dumps(fields["config"])
    if "events" in fields and fields["events"] is not None:
        n.events = _normalize_events(fields["events"])

    await db.flush()
    await db.refresh(n)
    return _serialize(n)


@router.delete("/{notification_id}", status_code=204)
async def delete_notification(
    notification_id: int, db: AsyncSession = Depends(get_db)
):
    n = await db.get(NotificationConfig, notification_id)
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found")
    await db.delete(n)


@router.post("/{notification_id}/test", response_model=NotificationTestResult)
async def test_notification(
    notification_id: int, db: AsyncSession = Depends(get_db)
):
    """Send a sample 'import' event to the channel and report the result."""
    n = await db.get(NotificationConfig, notification_id)
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found")

    sample = {
        "event": "import",
        "media": "book",
        "media_label": "Book",
        "title": "Test Notification",
        "author": "PageTurnarr",
        "cover_url": None,
        "output_path": "/data/media/ebooks/PageTurnarr/Books/Test.epub",
        "error": None,
        "file_status": "has-file",
    }
    ok, detail = await send_to_channel(n, "import", sample)
    # Persist the outcome so the UI can show last_error without a re-test.
    n.last_error = None if ok else detail
    await db.flush()
    return NotificationTestResult(
        notification_id=n.id, type=n.type, ok=ok, detail=detail
    )
