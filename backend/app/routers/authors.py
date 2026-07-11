from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.database import get_db
from app.models.audiobook import Audiobook, AudiobookStatus
from app.models.author import Author
from app.models.book import Book, BookStatus
from app.schemas.responses import AuthorCreate, AuthorResponse, PaginatedResponse
from app.services.metadata.openlibrary import OpenLibraryClient

router = APIRouter(prefix="/authors", tags=["authors"])


# Parsed from comma-separated `monitor_media_types` on Author.
VALID_MEDIA_TYPES = {"books", "audiobooks"}


def _parse_media_types(csv: str | None) -> list[str]:
    """Split comma-separated media types into a deduped list."""
    if not csv:
        return ["books"]
    parts = [p.strip().lower() for p in csv.split(",") if p.strip()]
    out: list[str] = []
    for p in parts:
        if p in VALID_MEDIA_TYPES and p not in out:
            out.append(p)
    return out or ["books"]


def _serialize_media_types(types: list[str]) -> str:
    return ",".join(t for t in types if t in VALID_MEDIA_TYPES) or "books"


class AddAuthorFromOpenLibraryRequest(BaseModel):
    """Add an author by OpenLibrary OLID and seed their bibliography."""
    olid: str
    monitored: bool = True
    seed_bibliography: bool = True
    seed_limit: int = 200
    # Which media types to seed + track. Legal values: "books",
    # "audiobooks". Order doesn't matter. Default: just books.
    media_types: list[str] = ["books"]


@router.get("", response_model=PaginatedResponse)
async def list_authors(
    search: str | None = None,
    monitored: bool | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
):
    q = select(Author)
    if search:
        q = q.where(Author.name.ilike(f"%{search}%"))
    if monitored is not None:
        q = q.where(Author.monitored == monitored)

    total_q = select(func.count()).select_from(q.subquery())
    total = (await db.execute(total_q)).scalar_one()

    q = q.offset((page - 1) * per_page).limit(per_page)
    result = await db.execute(q)
    authors = result.scalars().all()

    return PaginatedResponse(
        items=[AuthorResponse.model_validate(a) for a in authors],
        total=total,
        page=page,
        per_page=per_page,
        pages=(total + per_page - 1) // per_page if total else 0,
    )


@router.get("/{author_id}", response_model=AuthorResponse)
async def get_author(author_id: int, db: AsyncSession = Depends(get_db)):
    author = await db.get(Author, author_id)
    if not author:
        raise HTTPException(status_code=404, detail="Author not found")
    return author


@router.post("", response_model=AuthorResponse, status_code=201)
async def create_author(data: AuthorCreate, db: AsyncSession = Depends(get_db)):
    author = Author(**data.model_dump())
    db.add(author)
    await db.flush()
    await db.refresh(author)
    return author


@router.delete("/{author_id}", status_code=204)
async def delete_author(author_id: int, db: AsyncSession = Depends(get_db)):
    author = await db.get(Author, author_id)
    if not author:
        raise HTTPException(status_code=404, detail="Author not found")
    await db.delete(author)


@router.post("/{author_id}/monitor")
async def toggle_author_monitor(
    author_id: int,
    monitored: bool,
    db: AsyncSession = Depends(get_db),
):
    author = await db.get(Author, author_id)
    if not author:
        raise HTTPException(status_code=404, detail="Author not found")
    author.monitored = monitored
    await db.flush()
    return {"author_id": author_id, "monitored": monitored}


@router.post("/add-from-openlibrary")
async def add_from_openlibrary(
    data: AddAuthorFromOpenLibraryRequest,
    db: AsyncSession = Depends(get_db),
):
    """Add an author by OpenLibrary OLID and seed their bibliography.

    Looks up the author on OpenLibrary, upserts a local Author row
    keyed on openlibrary_id (so re-calling is idempotent), and
    optionally fetches every published work and creates Book rows
    marked wanted + monitored.

    Returns a summary: author info, number of works seeded, number
    already present (dedup by title).
    """
    ol = OpenLibraryClient()
    try:
        # Fetch the author details by OLID
        client = ol._get_client()
        olid = data.olid
        if olid.startswith("/authors/"):
            olid = olid.removeprefix("/authors/")
        try:
            resp = await client.get(f"/authors/{olid}.json")
            resp.raise_for_status()
            author_doc = resp.json()
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail=f"Could not fetch author {olid} from OpenLibrary: {e}",
            )

        name = author_doc.get("name") or olid
        bio_raw = author_doc.get("bio")
        if isinstance(bio_raw, dict):
            biography = bio_raw.get("value")
        else:
            biography = bio_raw

        photos = author_doc.get("photos", [])
        image_url = (
            f"https://covers.openlibrary.org/a/id/{photos[0]}-L.jpg"
            if photos
            else None
        )

        # Upsert order:
        # 1. Match by openlibrary_id (exact — already added from OL)
        # 2. Match by case-insensitive name and adopt the OLID
        #    (covers the case where an author was created by the
        #    `upsert_author_by_name` helper during Add to Library
        #    and hasn't been linked to OpenLibrary yet).
        existing = (
            await db.execute(
                select(Author).where(Author.openlibrary_id == olid)
            )
        ).scalar_one_or_none()

        if existing is None:
            existing = (
                await db.execute(
                    select(Author).where(Author.name.ilike(name.strip()))
                )
            ).scalar_one_or_none()
            if existing is not None and not existing.openlibrary_id:
                existing.openlibrary_id = olid

        # Normalize + persist the requested media types on the
        # author row so the daily sync scheduler knows what to do.
        requested_media_types = _parse_media_types(
            ",".join(data.media_types) if data.media_types else "books"
        )

        if existing is not None:
            author = existing
            author.monitored = data.monitored
            author.monitor_media_types = _serialize_media_types(requested_media_types)
            if biography and not author.biography:
                author.biography = biography
            if image_url and not author.image_url:
                author.image_url = image_url
        else:
            # Build sort_name "Last, First" when possible
            parts = name.strip().split()
            sort_name = (
                f"{parts[-1]}, {' '.join(parts[:-1])}"
                if len(parts) >= 2
                else name.strip()
            )
            author = Author(
                name=name.strip(),
                sort_name=sort_name,
                biography=biography,
                image_url=image_url,
                openlibrary_id=olid,
                monitored=data.monitored,
                monitor_media_types=_serialize_media_types(requested_media_types),
            )
            db.add(author)
            await db.flush()
            await db.refresh(author)

        if not data.seed_bibliography:
            await db.flush()
            return {
                "author": {
                    "id": author.id,
                    "name": author.name,
                    "openlibrary_id": olid,
                    "monitored": author.monitored,
                    "media_types": requested_media_types,
                },
                "seeded": 0,
                "seeded_audiobooks": 0,
                "already_present": 0,
                "total_works": 0,
            }

        # Fetch bibliography
        try:
            works = await ol.fetch_bibliography(olid, limit=data.seed_limit)
        except Exception as e:
            raise HTTPException(
                status_code=502,
                detail=f"Could not fetch bibliography for {olid}: {e}",
            )

        # Diff against existing Book / Audiobook rows for this author
        # separately — a work might exist as one but not the other.
        seed_books = "books" in requested_media_types
        seed_audiobooks = "audiobooks" in requested_media_types

        existing_book_titles: set[str] = set()
        if seed_books:
            rows = (
                await db.execute(
                    select(Book).where(Book.author_id == author.id)
                )
            ).scalars().all()
            existing_book_titles = {(b.title or "").strip().lower() for b in rows}

        existing_audiobook_titles: set[str] = set()
        if seed_audiobooks:
            rows = (
                await db.execute(
                    select(Audiobook).where(Audiobook.author_id == author.id)
                )
            ).scalars().all()
            existing_audiobook_titles = {
                (a.title or "").strip().lower() for a in rows
            }

        seeded_books = 0
        seeded_audiobooks = 0
        already_present = 0

        for work in works:
            title = (work.get("title") or "").strip()
            if not title:
                continue
            tl = title.lower()

            covers = work.get("covers") or []
            cover_url = (
                f"https://covers.openlibrary.org/b/id/{covers[0]}-L.jpg"
                if covers
                else None
            )

            work_already = True

            if seed_books:
                if tl in existing_book_titles:
                    pass  # already have this book
                else:
                    db.add(
                        Book(
                            title=title,
                            author_id=author.id,
                            cover_url=cover_url,
                            status=BookStatus.wanted,
                            monitored=True,
                        )
                    )
                    existing_book_titles.add(tl)
                    seeded_books += 1
                    work_already = False

            if seed_audiobooks:
                if tl in existing_audiobook_titles:
                    pass  # already have this audiobook
                else:
                    db.add(
                        Audiobook(
                            title=title,
                            author_id=author.id,
                            cover_url=cover_url,
                            status=AudiobookStatus.wanted,
                            monitored=True,
                        )
                    )
                    existing_audiobook_titles.add(tl)
                    seeded_audiobooks += 1
                    work_already = False

            if work_already:
                already_present += 1

        author.last_synced_at = datetime.utcnow()
        await db.flush()

        return {
            "author": {
                "id": author.id,
                "name": author.name,
                "openlibrary_id": olid,
                "monitored": author.monitored,
                "media_types": requested_media_types,
            },
            "seeded": seeded_books,
            "seeded_audiobooks": seeded_audiobooks,
            "already_present": already_present,
            "total_works": len(works),
        }
    finally:
        await ol.close()
