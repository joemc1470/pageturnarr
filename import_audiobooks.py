#!/usr/bin/env python3
"""
Import audiobooks from /data/media/audiobooks into Pageturnarr.
Run this INSIDE the pageturnarr-backend container:
  docker cp import_audiobooks.py pageturnarr-backend:/tmp/
  docker exec pageturnarr-backend python3 /tmp/import_audiobooks.py
"""

import os
import re
import sys
import json
import urllib.request
import urllib.error

BASE_URL = "http://localhost:8000/api"
AUDIOBOOKS_ROOT = "/data/media/audiobooks"

AUTHOR_NORMALIZATIONS = {
    "sun eater series": "Christopher Ruocchio",
    "sun eater": "Christopher Ruocchio",
}

# Patterns to strip from title folder names
STRIP_SUFFIXES = [
    r"\s*_BROKEN_BACKUP\s*$",
    r"\s*_BACKUP\s*$",
    r"\s*\(m4b\)\s*$",
    r"\s*\(M4B\)\s*$",
]


def clean_title(name: str) -> str:
    for pattern in STRIP_SUFFIXES:
        name = re.sub(pattern, "", name)
    return name.strip()


def normalize_author(name: str) -> str:
    lower = name.lower().strip()
    return AUTHOR_NORMALIZATIONS.get(lower, name)


def api_get(path: str):
    url = f"{BASE_URL}{path}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())


def api_post(path: str, payload: dict):
    url = f"{BASE_URL}{path}"
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json", "Accept": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read()), resp.status
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        return {"error": body, "code": e.code}, e.code


def get_or_create_author(name: str) -> int | None:
    """Find existing author by name or create one."""
    # List all authors (paginated up to 500)
    try:
        result = api_get("/authors?per_page=500")
        items = result.get("items", [])
        for author in items:
            if author["name"].lower() == name.lower():
                return author["id"]
        # Create new author
        payload = {"name": name, "sort_name": name}
        resp, status = api_post("/authors", payload)
        if status in (200, 201):
            print(f"  ✓ Created author: {name} (id={resp['id']})")
            return resp["id"]
        else:
            print(f"  ✗ Failed to create author {name}: {resp}")
            return None
    except Exception as e:
        print(f"  ✗ Error with author {name}: {e}")
        return None


def get_existing_audiobooks() -> dict:
    """Return dict of (title_lower, author_id) -> audiobook_id for dedup."""
    existing = {}
    page = 1
    while True:
        try:
            result = api_get(f"/audiobooks?per_page=200&page={page}")
            items = result.get("items", [])
            if not items:
                break
            for ab in items:
                key = (ab["title"].lower(), ab.get("author_id"))
                existing[key] = ab["id"]
            if page >= result.get("pages", 1):
                break
            page += 1
        except Exception as e:
            print(f"  ✗ Error fetching audiobooks page {page}: {e}")
            break
    return existing


def main():
    print(f"Scanning {AUDIOBOOKS_ROOT}...")

    if not os.path.isdir(AUDIOBOOKS_ROOT):
        print(f"ERROR: {AUDIOBOOKS_ROOT} not found")
        sys.exit(1)

    # Prefetch existing audiobooks for dedup
    print("Loading existing audiobooks...")
    existing = get_existing_audiobooks()
    print(f"  Found {len(existing)} existing audiobooks")

    # Cache authors
    author_cache: dict[str, int | None] = {}

    imported = 0
    skipped = 0
    errors = 0

    author_dirs = sorted(os.listdir(AUDIOBOOKS_ROOT))
    for author_dir in author_dirs:
        author_path = os.path.join(AUDIOBOOKS_ROOT, author_dir)
        if not os.path.isdir(author_path):
            continue
        if author_dir.startswith("."):
            continue

        author_name = normalize_author(author_dir)
        print(f"\nAuthor: {author_dir}" + (f" → {author_name}" if author_name != author_dir else ""))

        # Get or create author
        if author_name not in author_cache:
            author_cache[author_name] = get_or_create_author(author_name)
        author_id = author_cache[author_name]

        title_dirs = sorted(os.listdir(author_path))
        for title_dir in title_dirs:
            title_path = os.path.join(author_path, title_dir)
            if not os.path.isdir(title_path):
                continue
            if title_dir.startswith("."):
                continue

            title = clean_title(title_dir)
            container_path = f"{AUDIOBOOKS_ROOT}/{author_dir}/{title_dir}"

            # Dedup check
            key = (title.lower(), author_id)
            if key in existing:
                print(f"  ↷ Skip (exists): {title}")
                skipped += 1
                continue

            payload = {
                "title": title,
                "author_id": author_id,
                "path": container_path,
                "status": "imported",
                "monitored": True,
            }

            resp, status = api_post("/audiobooks", payload)
            if status in (200, 201):
                ab_id = resp.get("id")
                print(f"  ✓ Imported: {title} (id={ab_id})")
                imported += 1
                # Add to existing cache to prevent within-run dupes
                existing[key] = ab_id
            else:
                print(f"  ✗ Error importing '{title}': {resp}")
                errors += 1

    print(f"\n{'='*50}")
    print(f"Done. Imported: {imported} | Skipped: {skipped} | Errors: {errors}")

    # Final count
    try:
        result = api_get("/audiobooks?per_page=1")
        print(f"Total audiobooks in DB: {result.get('total', '?')}")
    except Exception as e:
        print(f"Could not verify total: {e}")


if __name__ == "__main__":
    main()
