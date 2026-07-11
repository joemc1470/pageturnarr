"""Blocklist routes — manage rejected releases.

Scoring integration in services/scoring.py checks the guid set on
every search — anything in the blocklist gets a score of -inf and is
filtered out of auto-grab / UI listings.
"""
import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.blocklist import BlocklistEntry

router = APIRouter(prefix="/blocklist", tags=["blocklist"])


def _normalize_title(title: str) -> str:
    # Lowercase + punctuation->space + collapse internal whitespace runs to
    # single spaces. The collapse (via split()/join) is load-bearing: the
    # comparison sites (scheduler._normalize_title, scoring._normalize) also
    # collapse runs, so a punctuated title like "Dune - Part One" must be
    # stored as "dune part one", NOT "dune  part one" — otherwise it never
    # matches and the blocklist gate silently fails.
    return " ".join(re.sub(r"[^a-z0-9\s]", " ", title.lower()).split())


class BlocklistCreate(BaseModel):
    """Add a release to the blocklist.

    Either `guid` or `release_title` (or both) must be provided.
    """
    guid: str | None = None
    release_title: str
    reason: str | None = None


class BlocklistEntryResponse(BaseModel):
    id: int
    guid: str | None
    normalized_title: str | None
    release_title: str
    reason: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("", response_model=list[BlocklistEntryResponse])
async def list_blocklist(
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    q = select(BlocklistEntry).order_by(BlocklistEntry.created_at.desc()).limit(limit)
    return (await db.execute(q)).scalars().all()


@router.post("", response_model=BlocklistEntryResponse, status_code=201)
async def add_to_blocklist(
    data: BlocklistCreate,
    db: AsyncSession = Depends(get_db),
):
    entry = BlocklistEntry(
        guid=data.guid,
        release_title=data.release_title,
        normalized_title=_normalize_title(data.release_title),
        reason=data.reason,
    )
    db.add(entry)
    await db.flush()
    await db.refresh(entry)
    return entry


@router.delete("/{entry_id}", status_code=204)
async def remove_from_blocklist(
    entry_id: int,
    db: AsyncSession = Depends(get_db),
):
    entry = await db.get(BlocklistEntry, entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Blocklist entry not found")
    await db.delete(entry)


async def get_blocked_guids(db: AsyncSession) -> set[str]:
    """Return the set of blocklisted guids for the scoring gate.

    Cheap — one SELECT. Called once per search_downloads / search_missing
    iteration, not per-result.
    """
    q = select(BlocklistEntry.guid).where(BlocklistEntry.guid.is_not(None))
    rows = (await db.execute(q)).scalars().all()
    return {g for g in rows if g}


async def get_blocked_titles(db: AsyncSession) -> set[str]:
    """Return the set of blocklisted normalized titles for the scoring gate.

    Companion to get_blocked_guids — lets the scorer reject a release by
    its normalized title even when the exact guid isn't known. Same
    normalization the add route applies (lowercase + punctuation
    collapsed to spaces + stripped). One SELECT, called once per search.
    """
    q = select(BlocklistEntry.normalized_title).where(
        BlocklistEntry.normalized_title.is_not(None)
    )
    rows = (await db.execute(q)).scalars().all()
    return {t for t in rows if t}
