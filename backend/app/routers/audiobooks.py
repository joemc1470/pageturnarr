from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database import get_db
from app.models.audiobook import Audiobook, AudiobookStatus
from app.schemas.responses import AudiobookCreate, AudiobookResponse, PaginatedResponse
from app.services.search.audiobook_search import search_audiobook_nzbs
from app.services.authors import upsert_author_by_name
from app.services.download.dispatch import grab as dispatch_grab

router = APIRouter(prefix="/audiobooks", tags=["audiobooks"])


@router.get("", response_model=PaginatedResponse)
async def list_audiobooks(
    status: AudiobookStatus | None = None,
    author_id: int | None = None,
    monitored: bool | None = None,
    search: str | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
):
    q = select(Audiobook)
    if status:
        q = q.where(Audiobook.status == status)
    if author_id:
        q = q.where(Audiobook.author_id == author_id)
    if monitored is not None:
        q = q.where(Audiobook.monitored == monitored)
    if search:
        q = q.where(Audiobook.title.ilike(f"%{search}%"))

    total_q = select(func.count()).select_from(q.subquery())
    total = (await db.execute(total_q)).scalar_one()

    q = q.offset((page - 1) * per_page).limit(per_page)
    result = await db.execute(q)
    audiobooks = result.scalars().all()

    return PaginatedResponse(
        items=[AudiobookResponse.model_validate(a) for a in audiobooks],
        total=total,
        page=page,
        per_page=per_page,
        pages=(total + per_page - 1) // per_page if total else 0,
    )


@router.get("/{ab_id}", response_model=AudiobookResponse)
async def get_audiobook(ab_id: int, db: AsyncSession = Depends(get_db)):
    ab = await db.get(Audiobook, ab_id)
    if not ab:
        raise HTTPException(status_code=404, detail="Audiobook not found")
    return ab


@router.post("", response_model=AudiobookResponse, status_code=201)
async def create_audiobook(data: AudiobookCreate, db: AsyncSession = Depends(get_db)):
    payload = data.model_dump()
    author_name = payload.pop("author_name", None)
    if payload.get("author_id") is None and author_name:
        author = await upsert_author_by_name(db, author_name)
        payload["author_id"] = author.id
    ab = Audiobook(**payload)
    db.add(ab)
    await db.flush()
    await db.refresh(ab)
    return ab


@router.patch("/{ab_id}", response_model=AudiobookResponse)
async def update_audiobook(ab_id: int, data: dict, db: AsyncSession = Depends(get_db)):
    ab = await db.get(Audiobook, ab_id)
    if not ab:
        raise HTTPException(status_code=404, detail="Audiobook not found")
    for key, value in data.items():
        if hasattr(ab, key):
            setattr(ab, key, value)
    await db.flush()
    await db.refresh(ab)
    return ab


@router.delete("/{ab_id}", status_code=204)
async def delete_audiobook(ab_id: int, db: AsyncSession = Depends(get_db)):
    ab = await db.get(Audiobook, ab_id)
    if not ab:
        raise HTTPException(status_code=404, detail="Audiobook not found")
    await db.delete(ab)


@router.get("/{ab_id}/search-downloads")
async def search_audiobook_downloads(
    ab_id: int,
    limit: int = Query(30, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """Search NZB indexers for this audiobook using audiobook categories."""
    ab = await db.get(Audiobook, ab_id)
    if not ab:
        raise HTTPException(status_code=404, detail="Audiobook not found")

    query = ab.title
    narrator = ab.narrator

    results = await search_audiobook_nzbs(query, narrator=narrator, limit=limit)
    return {
        "audiobook_id": ab_id,
        "title": ab.title,
        "narrator": narrator,
        "results": [
            {
                "title": r.title,
                "guid": r.guid,
                "size": r.size,
                "indexer": r.indexer,
                "grabs": r.grabs,
                "nzb_url": r.nzb_url,
                "category": r.category,
                "score": round(r.score, 2),
                "protocol": r.protocol,
                "seeders": r.seeders,
            }
            for r in results
        ],
    }


class AudiobookGrabRequest(BaseModel):
    """Request to grab an audiobook release; ``protocol`` picks the client."""
    nzb_url: str
    title: str | None = None
    protocol: str = "usenet"


@router.post("/backfill-authors")
async def backfill_audiobook_authors(
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    """Backfill author_id on Audiobook rows that have it null.

    Mirrors /api/books/backfill-authors. Uses OpenLibrary as the
    metadata source (audiobook-specific metadata isn't needed for
    the author link — the author string is what matters).
    """
    from app.services.metadata.openlibrary import OpenLibraryClient

    result = await db.execute(
        select(Audiobook).where(Audiobook.author_id.is_(None)).limit(limit)
    )
    audiobooks = result.scalars().all()

    if not audiobooks:
        return {"scanned": 0, "linked": 0, "unmatched": [], "items": []}

    ol = OpenLibraryClient()
    linked = 0
    items = []
    unmatched: list[str] = []

    try:
        for ab in audiobooks:
            try:
                results = await ol.search_books(ab.title, limit=1)
            except Exception as e:
                items.append(
                    {"id": ab.id, "title": ab.title, "status": "error", "error": str(e)}
                )
                continue

            if not results or not results[0].author:
                unmatched.append(ab.title)
                items.append(
                    {"id": ab.id, "title": ab.title, "status": "no_match"}
                )
                continue

            author_name = results[0].author
            author = await upsert_author_by_name(db, author_name)
            ab.author_id = author.id
            linked += 1
            items.append(
                {
                    "id": ab.id,
                    "title": ab.title,
                    "status": "linked",
                    "author": author_name,
                    "author_id": author.id,
                }
            )
    finally:
        if hasattr(ol, "_client") and ol._client is not None:
            await ol._client.aclose()

    await db.flush()
    return {
        "scanned": len(audiobooks),
        "linked": linked,
        "unmatched": unmatched,
        "items": items,
    }


@router.post("/{ab_id}/grab")
async def grab_audiobook(
    ab_id: int,
    request: AudiobookGrabRequest,
    db: AsyncSession = Depends(get_db),
):
    """Send an audiobook NZB to SABnzbd for download.

    Matches the books grab path: accepts a specific nzb_url + title
    chosen from a prior search-downloads call, creates a Download
    row, forwards to SABnzbd with category=audiobooks. Always returns
    200 with the Download info, even if SABnzbd is offline (the row
    is queued for retry).
    """
    ab = await db.get(Audiobook, ab_id)
    if not ab:
        raise HTTPException(status_code=404, detail="Audiobook not found")

    try:
        title = request.title or ab.title
        download = await dispatch_grab(
            db=db,
            result=request,
            audiobook_id=ab_id,
            title=title,
            category="audiobooks",
        )

        # Reflect that the audiobook is now in flight (or queued for
        # retry). Final transition to imported happens on import.
        if ab.status == AudiobookStatus.wanted:
            ab.status = AudiobookStatus.downloading

        await db.commit()
        return {
            "message": "Download queued"
            if not download.downloader_id
            else "NZB sent to SABnzbd",
            "audiobook_id": ab_id,
            "download_id": download.id,
            "downloader_id": download.downloader_id,
            "status": download.status,
            "queued_for_retry": download.downloader_id is None,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to grab audiobook: {str(e)}")


@router.post("/{ab_id}/monitor")
async def toggle_monitor(ab_id: int, monitored: bool, db: AsyncSession = Depends(get_db)):
    ab = await db.get(Audiobook, ab_id)
    if not ab:
        raise HTTPException(status_code=404, detail="Audiobook not found")
    ab.monitored = monitored
    await db.flush()
    return {"audiobook_id": ab_id, "monitored": monitored}
