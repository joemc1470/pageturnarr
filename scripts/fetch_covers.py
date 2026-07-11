#!/usr/bin/env python3
"""
Pageturnarr cover art fetcher.
Fetches missing cover art for audiobooks and books from OpenLibrary (primary) and Google Books (fallback).
Run inside the pageturnarr-backend container on Unraid.
"""
import httpx
import time
import json

BASE_URL = "http://localhost:8000/api"
OL_SEARCH = "https://openlibrary.org/search.json"
OL_COVER = "https://covers.openlibrary.org/b/id/{cover_i}-L.jpg"
GB_SEARCH = "https://www.googleapis.com/books/v1/volumes"


def get_author_map():
    """Fetch all authors keyed by id."""
    r = httpx.get(f"{BASE_URL}/authors?per_page=200", timeout=15)
    r.raise_for_status()
    data = r.json()
    items = data.get("items", data) if isinstance(data, dict) else data
    return {a["id"]: a["name"] for a in items}


def search_openlibrary(title: str, author: str) -> str | None:
    params = {"q": f"{title} {author}", "limit": 1, "fields": "cover_i"}
    try:
        r = httpx.get(OL_SEARCH, params=params, timeout=10)
        r.raise_for_status()
        docs = r.json().get("docs", [])
        if docs and docs[0].get("cover_i"):
            return OL_COVER.format(cover_i=docs[0]["cover_i"])
    except Exception as e:
        print(f"  OpenLibrary error: {e}")
    return None


def search_google_books(title: str, author: str) -> str | None:
    params = {"q": f"{title} inauthor:{author}", "maxResults": 1}
    try:
        r = httpx.get(GB_SEARCH, params=params, timeout=10)
        r.raise_for_status()
        items = r.json().get("items", [])
        if items:
            vi = items[0].get("volumeInfo", {})
            links = vi.get("imageLinks", {})
            url = links.get("thumbnail") or links.get("smallThumbnail")
            if url:
                # Bump zoom for higher res
                url = url.replace("zoom=1", "zoom=2")
                # Use https
                url = url.replace("http://", "https://")
                return url
    except Exception as e:
        print(f"  Google Books error: {e}")
    return None


def patch_item(endpoint: str, item_id: int, cover_url: str):
    r = httpx.patch(
        f"{BASE_URL}/{endpoint}/{item_id}",
        json={"cover_url": cover_url},
        timeout=10,
    )
    r.raise_for_status()
    return r


def process_collection(endpoint: str, author_map: dict):
    print(f"\n{'='*60}")
    print(f"Processing {endpoint}...")
    print(f"{'='*60}")

    # Fetch all items
    r = httpx.get(f"{BASE_URL}/{endpoint}?per_page=200", timeout=15)
    r.raise_for_status()
    data = r.json()
    items = data.get("items", [])
    total = data.get("total", len(items))
    print(f"  Total items: {total}, fetched: {len(items)}")

    missing = [b for b in items if not b.get("cover_url")]
    print(f"  Missing covers: {len(missing)}")

    updated = 0
    failed = 0

    for i, item in enumerate(missing, 1):
        title = item.get("title", "Unknown")
        author_id = item.get("author_id")
        author = author_map.get(author_id, "") if author_id else ""

        print(f"\n[{i}/{len(missing)}] {title!r} (author: {author or 'unknown'})")

        # Try OpenLibrary first
        cover_url = search_openlibrary(title, author)
        if cover_url:
            print(f"  ✓ OpenLibrary: {cover_url[:60]}...")
        else:
            print(f"  ✗ OpenLibrary miss, trying Google Books...")
            cover_url = search_google_books(title, author)
            if cover_url:
                print(f"  ✓ Google Books: {cover_url[:60]}...")
            else:
                print(f"  ✗ No cover found for {title!r}")
                failed += 1
                time.sleep(0.5)
                continue

        # PATCH the item
        try:
            patch_item(endpoint, item["id"], cover_url)
            print(f"  ✓ Patched id={item['id']}")
            updated += 1
        except Exception as e:
            print(f"  ✗ PATCH failed: {e}")
            failed += 1

        # Rate limit delay
        time.sleep(0.5)

    print(f"\n{endpoint} summary: {updated} updated, {failed} failed, {len(missing)-updated-failed} skipped")
    return updated, failed


def main():
    print("Fetching author map...")
    try:
        author_map = get_author_map()
        print(f"  Loaded {len(author_map)} authors")
    except Exception as e:
        print(f"  Warning: could not load authors: {e}")
        author_map = {}

    total_updated = 0
    total_failed = 0

    for endpoint in ["audiobooks", "books"]:
        u, f = process_collection(endpoint, author_map)
        total_updated += u
        total_failed += f

    print(f"\n{'='*60}")
    print(f"DONE: {total_updated} covers fetched, {total_failed} failed")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
