"""CRUD API for quality profiles.

Endpoints (mounted under /api):
    GET    /quality-profiles            list all
    POST   /quality-profiles            create
    GET    /quality-profiles/{id}       fetch one
    PATCH  /quality-profiles/{id}       update (items REPLACE the ladder)
    DELETE /quality-profiles/{id}       delete (blocked if it's a default)

The default profiles (one per media kind) are seeded on startup and are
what items with no explicit profile fall back to. Deleting a default is
refused — re-point the default via PATCH (is_default) first.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.quality_profile import (
    QualityProfile,
    QualityProfileItem,
    MediaKind,
    BOOK_QUALITIES,
    AUDIO_QUALITIES,
)
from app.schemas.responses import (
    QualityProfileCreate,
    QualityProfileUpdate,
    QualityProfileResponse,
)
from app.services.quality import DEFAULT_AUDIO_ORDER

router = APIRouter(prefix="/quality-profiles", tags=["quality-profiles"])


def _default_ladder(kind: MediaKind) -> list[QualityProfileItem]:
    """Build a sensible best-first ladder for a media kind (all allowed)."""
    if kind == MediaKind.audio:
        order = DEFAULT_AUDIO_ORDER + [
            q for q in AUDIO_QUALITIES if q not in DEFAULT_AUDIO_ORDER
        ]
    else:
        order = list(BOOK_QUALITIES)
    n = len(order)
    return [
        QualityProfileItem(
            quality=q.lower(),
            allowed=True,
            position=n - 1 - idx,
            media_kind=kind,
        )
        for idx, q in enumerate(order)
    ]


async def _unset_other_defaults(
    db: AsyncSession, kind: MediaKind, keep_id: int | None
) -> None:
    """Ensure at most one default per media kind by clearing the others."""
    rows = (
        await db.execute(
            select(QualityProfile).where(
                QualityProfile.media_kind == kind,
                QualityProfile.is_default == True,  # noqa: E712
            )
        )
    ).scalars().all()
    for r in rows:
        if keep_id is None or r.id != keep_id:
            r.is_default = False


@router.get("", response_model=list[QualityProfileResponse])
async def list_quality_profiles(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(select(QualityProfile).order_by(QualityProfile.id))
    ).scalars().all()
    return rows


@router.get("/{profile_id}", response_model=QualityProfileResponse)
async def get_quality_profile(profile_id: int, db: AsyncSession = Depends(get_db)):
    prof = await db.get(QualityProfile, profile_id)
    if not prof:
        raise HTTPException(status_code=404, detail="Quality profile not found")
    return prof


@router.post("", response_model=QualityProfileResponse, status_code=201)
async def create_quality_profile(
    data: QualityProfileCreate, db: AsyncSession = Depends(get_db)
):
    # Build the ladder: explicit items if given, else a default ladder for
    # the media kind.
    if data.items is not None:
        items = [
            QualityProfileItem(
                quality=i.quality.lower(),
                allowed=i.allowed,
                position=i.position,
                media_kind=i.media_kind,
            )
            for i in data.items
        ]
    else:
        items = _default_ladder(data.media_kind)

    prof = QualityProfile(
        name=data.name,
        media_kind=data.media_kind,
        cutoff=(data.cutoff.lower() if data.cutoff else None),
        upgrade_allowed=data.upgrade_allowed,
        is_default=data.is_default,
        items=items,
    )
    if data.is_default:
        await _unset_other_defaults(db, data.media_kind, keep_id=None)
    db.add(prof)
    try:
        await db.flush()
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=409, detail=f"Could not create profile: {e}")
    await db.refresh(prof)
    return prof


@router.patch("/{profile_id}", response_model=QualityProfileResponse)
async def update_quality_profile(
    profile_id: int,
    data: QualityProfileUpdate,
    db: AsyncSession = Depends(get_db),
):
    prof = await db.get(QualityProfile, profile_id)
    if not prof:
        raise HTTPException(status_code=404, detail="Quality profile not found")

    fields = data.model_dump(exclude_unset=True)

    if "name" in fields and fields["name"] is not None:
        prof.name = fields["name"]
    if "media_kind" in fields and fields["media_kind"] is not None:
        prof.media_kind = fields["media_kind"]
    if "cutoff" in fields:
        prof.cutoff = fields["cutoff"].lower() if fields["cutoff"] else None
    if "upgrade_allowed" in fields and fields["upgrade_allowed"] is not None:
        prof.upgrade_allowed = fields["upgrade_allowed"]

    # Replace the ladder wholesale when items are provided.
    if "items" in fields and fields["items"] is not None:
        prof.items.clear()
        await db.flush()
        for i in data.items:
            prof.items.append(
                QualityProfileItem(
                    quality=i.quality.lower(),
                    allowed=i.allowed,
                    position=i.position,
                    media_kind=i.media_kind,
                )
            )

    if "is_default" in fields and fields["is_default"] is not None:
        prof.is_default = fields["is_default"]
        if prof.is_default:
            await _unset_other_defaults(db, prof.media_kind, keep_id=prof.id)

    try:
        await db.flush()
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=409, detail=f"Could not update profile: {e}")
    await db.refresh(prof)
    return prof


@router.delete("/{profile_id}", status_code=204)
async def delete_quality_profile(profile_id: int, db: AsyncSession = Depends(get_db)):
    prof = await db.get(QualityProfile, profile_id)
    if not prof:
        raise HTTPException(status_code=404, detail="Quality profile not found")
    if prof.is_default:
        raise HTTPException(
            status_code=409,
            detail=(
                "Refusing to delete the default profile for "
                f"{prof.media_kind.value}. Point the default at another "
                "profile first (PATCH is_default)."
            ),
        )
    await db.delete(prof)
