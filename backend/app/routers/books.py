from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database import get_db
from app.models.book import Book, BookStatus
from app.schemas.responses import BookCreate, BookResponse, PaginatedResponse
from app.services.search.nzb_search import search_indexers, SearchResult
from app.services.download.dispatch import grab as dispatch_grab
from app.services.authors import upsert_author_by_name
from app.services.scoring import sort_by_score
from app.routers.blocklist import get_blocked_guids, get_blocked_titles

router = APIRouter(prefix="/books", tags=["books"])


class NzbGrabRequest(BaseModel):
    """Request to grab a release. ``protocol`` routes it to the right
    download client (usenet → SABnzbd, torrent → qBittorrent/Deluge)."""
    nzb_url: str
    title: str | None = None
    protocol: str = "usenet"


class SearchDownloadsResponse(BaseModel):
    """Response containing NZB search results."""
    book_id: int
    book_title: str
    author: str | None
    results: list[SearchResult]


@router.get("", response_model=PaginatedResponse)
async def list_books(
    status: BookStatus | None = None,
    author_id: int | None = None,
    monitored: bool | None = None,
    search: str | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
):
    q = select(Book)
    if status:
        q = q.where(Book.status == status)
    if author_id:
        q = q.where(Book.author_id == author_id)
    if monitored is not None:
        q = q.where(Book.monitored == monitored)
    if search:
        q = q.where(Book.title.ilike(f"%{search}%"))

    total_q = select(func.count()).select_from(q.subquery())
    total = (await db.execute(total_q)).scalar_one()

    q = q.offset((page - 1) * per_page).limit(per_page)
    result = await db.execute(q)
    books = result.scalars().all()

    return PaginatedResponse(
        items=[BookResponse.model_validate(b) for b in books],
        total=total,
        page=page,
        per_page=per_page,
        pages=(total + per_page - 1) // per_page if total else 0,
    )


@router.get("/{book_id}", response_model=BookResponse)
async def get_book(book_id: int, db: AsyncSession = Depends(get_db)):
    book = await db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    return book


@router.post("", response_model=BookResponse, status_code=201)
async def create_book(data: BookCreate, db: AsyncSession = Depends(get_db)):
    payload = data.model_dump()
    author_name = payload.pop("author_name", None)
    # If no explicit author_id, upsert by name so books land under the
    # right author folder in the library rather than ebooks/Unknown/.
    if payload.get("author_id") is None and author_name:
        author = await upsert_author_by_name(db, author_name)
        payload["author_id"] = author.id
    book = Book(**payload)
    db.add(book)
    await db.flush()
    await db.refresh(book)
    return book


@router.post("/backfill-authors")
async def backfill_authors(
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    """Backfill author_id on Book rows that have it null.

    Walks null-author books, queries OpenLibrary for each title,
    takes the top result's author string, upserts an Author row,
    and links it. One-shot operation, safe to re-run. Returns a
    summary of which books were linked and which still have no
    match.
    """
    from app.services.metadata.openlibrary import OpenLibraryClient

    result = await db.execute(
        select(Book).where(Book.author_id.is_(None)).limit(limit)
    )
    books = result.scalars().all()

    if not books:
        return {"scanned": 0, "linked": 0, "unmatched": [], "items": []}

    ol = OpenLibraryClient()
    linked = 0
    items = []
    unmatched: list[str] = []

    try:
        for book in books:
            try:
                results = await ol.search_books(book.title, limit=1)
            except Exception as e:
                items.append(
                    {"id": book.id, "title": book.title, "status": "error", "error": str(e)}
                )
                continue

            if not results or not results[0].author:
                unmatched.append(book.title)
                items.append(
                    {"id": book.id, "title": book.title, "status": "no_match"}
                )
                continue

            author_name = results[0].author
            author = await upsert_author_by_name(db, author_name)
            book.author_id = author.id
            linked += 1
            items.append(
                {
                    "id": book.id,
                    "title": book.title,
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
        "scanned": len(books),
        "linked": linked,
        "unmatched": unmatched,
        "items": items,
    }


@router.patch("/{book_id}", response_model=BookResponse)
async def update_book(book_id: int, data: dict, db: AsyncSession = Depends(get_db)):
    book = await db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    for key, value in data.items():
        if hasattr(book, key):
            setattr(book, key, value)
    await db.flush()
    await db.refresh(book)
    return book


@router.delete("/{book_id}", status_code=204)
async def delete_book(book_id: int, db: AsyncSession = Depends(get_db)):
    book = await db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    await db.delete(book)


@router.get("/{book_id}/search-downloads", response_model=SearchDownloadsResponse)
async def search_downloads(book_id: int, db: AsyncSession = Depends(get_db)):
    """Search for NZB downloads of a book from configured indexers."""
    # Eager-load author to avoid the async lazy-load trap.
    from sqlalchemy.orm import selectinload

    result = await db.execute(
        select(Book)
        .where(Book.id == book_id)
        .options(selectinload(Book.author))
    )
    book = result.scalar_one_or_none()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")

    author_name = book.author.name if book.author else ""
    
    # Search indexers, then score + sort so the UI drawer shows the
    # highest-quality matches first. Blocklisted guids and anything
    # rejected by quality rules are filtered out.
    try:
        results = await search_indexers(
            book_title=book.title,
            author=author_name,
            limit=10,
            session=db,
        )
        blocked_guids = await get_blocked_guids(db)
        blocked_titles = await get_blocked_titles(db)
        from app.services.quality import get_profile_for_book

        profile = await get_profile_for_book(db, book)
        scored = sort_by_score(
            results,
            book_title=book.title,
            author_name=author_name,
            blocked_guids=blocked_guids,
            blocked_titles=blocked_titles,
            profile=profile,
            current_quality=book.quality,
        )
        return SearchDownloadsResponse(
            book_id=book_id,
            book_title=book.title,
            author=author_name,
            results=[s.result for s in scored if not s.blocked],
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search failed: {str(e)}")


@router.post("/{book_id}/grab")
async def grab_book(
    book_id: int,
    request: NzbGrabRequest,
    category: str = Query("books", description="SABnzbd category (books or audiobooks)"),
    db: AsyncSession = Depends(get_db),
):
    """
    Send an NZB to SABnzbd for download.
    
    Always returns 200 with the Download record, even if SABnzbd is offline.
    Offline downloads are queued and will be retried automatically.
    """
    book = await db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    
    try:
        # Use provided title or book title
        title = request.title or book.title
        
        # Add to SABnzbd (always creates Download record)
        download = await dispatch_grab(
            db=db,
            result=request,
            book_id=book_id,
            title=title,
            category=category,
        )

        # The book is now in flight (queued to SAB, or queued for retry
        # if SAB was offline). Move it off "wanted" so the library can
        # tell the difference. The final wanted/downloading -> imported
        # transition happens in the post-process import path.
        if book.status == BookStatus.wanted:
            book.status = BookStatus.downloading

        await db.commit()
        
        # Return 200 with download info regardless of SABnzbd status
        return {
            "message": "Download queued" if not download.downloader_id else "NZB sent to SABnzbd",
            "book_id": book_id,
            "download_id": download.id,
            "downloader_id": download.downloader_id,
            "status": download.status,
            "queued_for_retry": download.downloader_id is None,
        }
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to grab book: {str(e)}")


@router.post("/{book_id}/monitor")
async def toggle_monitor(book_id: int, monitored: bool, db: AsyncSession = Depends(get_db)):
    book = await db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    book.monitored = monitored
    await db.flush()
    return {"book_id": book_id, "monitored": monitored}


@router.post("/{book_id}/send-to-kindle")
async def send_to_kindle(book_id: int, db: AsyncSession = Depends(get_db)):
    """Manually email an imported book to the configured Kindle address.

    Mirrors the auto-send flow on import, but driven by a UI click.
    Returns 400 if the book hasn't been imported yet, or 503 if the
    Kindle integration isn't configured.
    """
    import asyncio
    from app.config import settings
    from app.services.kindle import (
        _is_configured,
        _find_ebook_file,
        _convert_to_kindle_format,
        _send_email_with_attachment,
        _ext,
        _KINDLE_NATIVE,
    )

    book = await db.get(Book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    if not book.path:
        raise HTTPException(
            status_code=400,
            detail="Book has no imported file path — only imported books can be sent to Kindle.",
        )
    if not _is_configured():
        raise HTTPException(
            status_code=503,
            detail=(
                "Send-to-Kindle isn't configured. Set KINDLE_EMAIL, "
                "SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD, SMTP_FROM, and "
                "KINDLE_SEND_ENABLED=true in the backend env."
            ),
        )

    src = _find_ebook_file(book.path)
    if not src:
        raise HTTPException(
            status_code=404,
            detail=f"No ebook file found at {book.path}",
        )

    target_ext = (settings.kindle_format or "epub").lstrip(".").lower()
    converted = await asyncio.to_thread(_convert_to_kindle_format, src, target_ext)
    if converted is None:
        if _ext(src) in _KINDLE_NATIVE or _ext(src) == "epub":
            converted = src  # fall back to source format
        else:
            raise HTTPException(
                status_code=500,
                detail="Conversion failed and source format isn't Kindle-compatible.",
            )

    subject = converted.stem
    sent = await asyncio.to_thread(_send_email_with_attachment, converted, subject)
    if not sent:
        raise HTTPException(
            status_code=502,
            detail="SMTP send failed — check backend logs for details.",
        )
    return {
        "book_id": book.id,
        "title": book.title,
        "to": settings.kindle_email,
        "format": converted.suffix.lstrip("."),
        "size_bytes": converted.stat().st_size,
    }
