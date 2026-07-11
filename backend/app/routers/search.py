from fastapi import APIRouter, Query
from app.schemas.responses import SearchResult
from app.services.metadata.openlibrary import OpenLibraryClient
from app.services.metadata.google_books import GoogleBooksClient
from app.services.metadata.audible import AudibleClient
from app.services.search.audiobook_search import search_audiobook_nzbs

router = APIRouter(prefix="/search", tags=["search"])

_ol = OpenLibraryClient()
_gb = GoogleBooksClient()
_audible = AudibleClient()


@router.get("/books", response_model=list[SearchResult])
async def search_books(
    q: str = Query(..., min_length=2),
    source: str = Query("all", description="all, openlibrary, google_books"),
    field: str = Query("title", description="title or author"),
    limit: int = Query(20, ge=1, le=50),
):
    """Search for book metadata across providers."""
    results: list[SearchResult] = []

    # Build query based on field
    search_query = f"author:{q}" if field == "author" else q

    if source in ("all", "openlibrary"):
        try:
            ol_results = await _ol.search_books(search_query, limit=limit)
            results.extend(ol_results)
        except Exception:
            pass

    if source in ("all", "google_books"):
        try:
            gb_query = f"inauthor:{q}" if field == "author" else q
            gb_results = await _gb.search_books(gb_query, limit=limit)
            results.extend(gb_results)
        except Exception:
            pass

    return results[:limit]


@router.get("/audiobooks", response_model=list[SearchResult])
async def search_audiobooks(
    q: str = Query(..., min_length=2),
    source: str = Query("all", description="all, audible, openlibrary, google_books"),
    limit: int = Query(20, ge=1, le=50),
):
    """Search for audiobook metadata.

    Tries Audnexus (community Audible API) first. Falls back to
    OpenLibrary + Google Books so users can still add audiobooks
    when Audnexus is unreachable or returns nothing — the search
    hits the NZB indexer later with title+author so bibliographic
    metadata (not narration) is what we need anyway.
    """
    results: list[SearchResult] = []

    if source in ("all", "audible"):
        try:
            audible_results = await _audible.search_audiobooks(q, limit=limit)
            results.extend(audible_results)
        except Exception:
            pass

    # Fallback: if Audnexus returned nothing (common — the endpoint
    # is flaky), use the same metadata providers the book search uses.
    if not results and source in ("all", "openlibrary"):
        try:
            ol_results = await _ol.search_books(q, limit=limit)
            results.extend(ol_results)
        except Exception:
            pass

    if not results and source in ("all", "google_books"):
        try:
            gb_results = await _gb.search_books(q, limit=limit)
            results.extend(gb_results)
        except Exception:
            pass

    return results[:limit]


@router.get("/authors")
async def search_authors(
    q: str = Query(..., min_length=2),
    limit: int = Query(10, ge=1, le=50),
):
    """Search OpenLibrary for authors by name.

    Returns the raw OL author results so the frontend can show a
    picker. Each result has an `olid` that can be POSTed to
    /api/authors/add-from-openlibrary to create a local Author
    row + seed their bibliography.
    """
    results = await _ol.search_authors(q, limit=limit)
    return results


@router.get("/audiobooks/nzb")
async def search_audiobook_nzb(
    q: str = Query(..., min_length=2),
    narrator: str | None = Query(None, description="Narrator name for better matching"),
    limit: int = Query(30, ge=1, le=100),
):
    """Search NZB indexers for audiobook downloads (audiobook categories only)."""
    results = await search_audiobook_nzbs(q, narrator=narrator, limit=limit)
    return [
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
    ]


@router.get("/books/{external_id}")
async def get_book_metadata(
    external_id: str,
    source: str = Query("openlibrary"),
):
    """Fetch detailed metadata for a specific external book ID."""
    if source == "openlibrary":
        try:
            return await _ol.get_book(external_id)
        except Exception as e:
            return {"error": str(e)}
    return {"error": f"Unknown source: {source}"}


@router.get("/audiobooks/{asin}")
async def get_audiobook_metadata(asin: str):
    """Fetch detailed metadata for an Audible ASIN via Audnexus."""
    result = await _audible.get_audiobook_by_asin(asin)
    if not result:
        return {"error": f"ASIN {asin} not found"}
    return result
