"""CRUD + sync API for import lists and import-list exclusions.

Endpoints (mounted under /api):
    GET    /import-lists                 list all
    POST   /import-lists                 create
    GET    /import-lists/{id}            fetch one
    PATCH  /import-lists/{id}            update
    DELETE /import-lists/{id}            delete
    POST   /import-lists/{id}/sync       sync one now
    POST   /import-lists/sync-all        sync every enabled list now

    GET    /import-lists/exclusions          list exclusions
    POST   /import-lists/exclusions          add an exclusion
    DELETE /import-lists/exclusions/{id}     remove an exclusion

source_config is exposed as a JSON object and media_types as a list, but
both are persisted in SQLite-friendly columns (TEXT JSON / CSV) — the
router translates at the boundary.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.import_list import ImportList, ImportListExclusion
from app.schemas.responses import (
    ImportListCreate,
    ImportListUpdate,
    ImportListResponse,
    ImportListSyncResult,
    ImportListExclusionCreate,
    ImportListExclusionResponse,
)
from app.services.import_lists import (
    normalize_title,
    parse_media_types,
    parse_source_config,
    sync_all_import_lists,
    sync_import_list,
)

router = APIRouter(prefix="/import-lists", tags=["import-lists"])


def _serialize(il: ImportList) -> ImportListResponse:
    """Map an ImportList row to its API response (text -> dict/list)."""
    return ImportListResponse(
        id=il.id,
        name=il.name,
        type=il.type,
        enabled=il.enabled,
        source_config=parse_source_config(il.source_config),
        monitor=il.monitor,
        quality_profile_id=il.quality_profile_id,
        auto_add=il.auto_add,
        media_types=parse_media_types(il.media_types),
        last_synced_at=il.last_synced_at,
        last_sync_status=il.last_sync_status,
        created_at=il.created_at,
        updated_at=il.updated_at,
    )


# ── Exclusions (declared before /{id} so the path isn't shadowed) ─────────


@router.get("/exclusions", response_model=list[ImportListExclusionResponse])
async def list_exclusions(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(ImportListExclusion).order_by(ImportListExclusion.id)
        )
    ).scalars().all()
    return rows


@router.post(
    "/exclusions", response_model=ImportListExclusionResponse, status_code=201
)
async def create_exclusion(
    data: ImportListExclusionCreate, db: AsyncSession = Depends(get_db)
):
    norm = normalize_title(data.title)
    if not norm:
        raise HTTPException(status_code=400, detail="title cannot be empty")
    # Dedup: an exclusion for this normalized title already covers it.
    existing = (
        await db.execute(
            select(ImportListExclusion).where(
                ImportListExclusion.normalized_title == norm
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    excl = ImportListExclusion(
        normalized_title=norm,
        title=data.title.strip(),
        author=data.author,
        external_id=data.external_id,
    )
    db.add(excl)
    await db.flush()
    await db.refresh(excl)
    return excl


@router.delete("/exclusions/{exclusion_id}", status_code=204)
async def delete_exclusion(exclusion_id: int, db: AsyncSession = Depends(get_db)):
    excl = await db.get(ImportListExclusion, exclusion_id)
    if not excl:
        raise HTTPException(status_code=404, detail="Exclusion not found")
    await db.delete(excl)


# ── Sync-all (declared before /{id}/... so /sync-all isn't read as an id) ──


@router.post("/sync-all", response_model=list[ImportListSyncResult])
async def sync_all(
    limit: int = Query(100, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
):
    results = await sync_all_import_lists(db, limit=limit)
    return [ImportListSyncResult(**r) for r in results]


# ── CRUD ──────────────────────────────────────────────────────────────────


@router.get("", response_model=list[ImportListResponse])
async def list_import_lists(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(select(ImportList).order_by(ImportList.id))
    ).scalars().all()
    return [_serialize(r) for r in rows]


@router.post("", response_model=ImportListResponse, status_code=201)
async def create_import_list(
    data: ImportListCreate, db: AsyncSession = Depends(get_db)
):
    il = ImportList(
        name=data.name,
        type=data.type,
        enabled=data.enabled,
        source_config=json.dumps(data.source_config or {}),
        monitor=data.monitor,
        quality_profile_id=data.quality_profile_id,
        auto_add=data.auto_add,
        media_types=",".join(parse_media_types(",".join(data.media_types))),
    )
    db.add(il)
    try:
        await db.flush()
    except Exception as e:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail=f"Could not create import list: {e}"
        )
    await db.refresh(il)
    return _serialize(il)


@router.get("/{import_list_id}", response_model=ImportListResponse)
async def get_import_list(import_list_id: int, db: AsyncSession = Depends(get_db)):
    il = await db.get(ImportList, import_list_id)
    if not il:
        raise HTTPException(status_code=404, detail="Import list not found")
    return _serialize(il)


@router.patch("/{import_list_id}", response_model=ImportListResponse)
async def update_import_list(
    import_list_id: int,
    data: ImportListUpdate,
    db: AsyncSession = Depends(get_db),
):
    il = await db.get(ImportList, import_list_id)
    if not il:
        raise HTTPException(status_code=404, detail="Import list not found")

    fields = data.model_dump(exclude_unset=True)
    if "name" in fields and fields["name"] is not None:
        il.name = fields["name"]
    if "type" in fields and fields["type"] is not None:
        il.type = fields["type"]
    if "enabled" in fields and fields["enabled"] is not None:
        il.enabled = fields["enabled"]
    if "source_config" in fields and fields["source_config"] is not None:
        il.source_config = json.dumps(fields["source_config"])
    if "monitor" in fields and fields["monitor"] is not None:
        il.monitor = fields["monitor"]
    if "quality_profile_id" in fields:
        il.quality_profile_id = fields["quality_profile_id"]
    if "auto_add" in fields and fields["auto_add"] is not None:
        il.auto_add = fields["auto_add"]
    if "media_types" in fields and fields["media_types"] is not None:
        il.media_types = ",".join(
            parse_media_types(",".join(fields["media_types"]))
        )

    try:
        await db.flush()
    except Exception as e:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail=f"Could not update import list: {e}"
        )
    await db.refresh(il)
    return _serialize(il)


@router.delete("/{import_list_id}", status_code=204)
async def delete_import_list(
    import_list_id: int, db: AsyncSession = Depends(get_db)
):
    il = await db.get(ImportList, import_list_id)
    if not il:
        raise HTTPException(status_code=404, detail="Import list not found")
    await db.delete(il)


@router.post("/{import_list_id}/sync", response_model=ImportListSyncResult)
async def sync_one(
    import_list_id: int,
    limit: int = Query(100, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
):
    il = await db.get(ImportList, import_list_id)
    if not il:
        raise HTTPException(status_code=404, detail="Import list not found")
    result = await sync_import_list(db, il, limit=limit)
    return ImportListSyncResult(**result)
