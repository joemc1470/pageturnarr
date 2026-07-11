"""Import-list resolution + sync engine (Readarr-parity, OpenLibrary-native).

An ImportList resolves to a list of *candidate works* — normalized dicts of
``{title, author, covers, external_id}`` — via a per-type resolver. The sync
engine then, for each candidate:

  1. skips it if its normalized title is on the ImportListExclusion list;
  2. skips it if a Book/Audiobook with that title already exists (dedup);
  3. otherwise, when ``auto_add`` is on, creates Book and/or Audiobook rows
     stamped with the list's monitor level + quality profile, as ``wanted``.

The resolver layer is intentionally a small registry so new sources are one
function. The three shipped sources are:

  * openlibrary_list    — OL list seeds        (source_config: list_id, username)
  * openlibrary_subject — OL subject works      (source_config: subject)
  * pageturnarr_instance — another PT's /api/books (source_config: url, api_key)

All network access is injected through the OpenLibraryClient / httpx so the
sync engine is unit-testable by patching the resolver.
"""
from __future__ import annotations

import json
import logging
from typing import Awaitable, Callable

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audiobook import Audiobook, AudiobookStatus
from app.models.book import Book, BookStatus
from app.models.import_list import (
    ImportList,
    ImportListExclusion,
    ImportListMonitor,
    ImportListType,
)
from app.services.authors import upsert_author_by_name
from app.services.metadata.openlibrary import OpenLibraryClient

logger = logging.getLogger("pageturnarr.import_lists")


# A candidate work is a dict with at least: title (str), and optionally
# author (str|None), covers (list[int]), external_id (str|None).
Candidate = dict


def normalize_title(title: str) -> str:
    """Lower-case + collapse whitespace — the dedup/exclusion key."""
    return " ".join((title or "").strip().lower().split())


def parse_source_config(raw: str | None) -> dict:
    """Decode the JSON source_config text column into a dict (safe)."""
    if not raw:
        return {}
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else {}
    except (ValueError, TypeError):
        return {}


def parse_media_types(raw: str | None) -> list[str]:
    """Split the comma-separated media_types into a deduped list."""
    valid = {"books", "audiobooks"}
    parts = [p.strip().lower() for p in (raw or "books").split(",") if p.strip()]
    out: list[str] = []
    for p in parts:
        if p in valid and p not in out:
            out.append(p)
    return out or ["books"]


# ── Resolvers ────────────────────────────────────────────────────────────


async def _resolve_openlibrary_subject(
    config: dict, limit: int, ol: OpenLibraryClient
) -> list[Candidate]:
    subject = config.get("subject")
    if not subject:
        raise ValueError("openlibrary_subject requires 'subject' in source_config")
    return await ol.fetch_subject_works(subject, limit=limit)


async def _resolve_openlibrary_list(
    config: dict, limit: int, ol: OpenLibraryClient
) -> list[Candidate]:
    list_id = config.get("list_id")
    if not list_id:
        raise ValueError("openlibrary_list requires 'list_id' in source_config")
    return await ol.fetch_list_seeds(
        list_id, username=config.get("username"), limit=limit
    )


async def _resolve_pageturnarr_instance(
    config: dict, limit: int, ol: OpenLibraryClient
) -> list[Candidate]:
    """Pull another PageTurnarr's /api/books and map rows to candidates."""
    base = (config.get("url") or "").rstrip("/")
    if not base:
        raise ValueError("pageturnarr_instance requires 'url' in source_config")
    api_key = config.get("api_key")
    headers = {"User-Agent": "Pageturnarr-ImportList/0.1"}
    if api_key:
        # Sent as both a header and a query param — different PT deployments
        # may key auth either way; harmless when auth is off.
        headers["X-Api-Key"] = api_key
    params = {"per_page": min(limit, 2000), "page": 1}
    if api_key:
        params["api_key"] = api_key

    async with httpx.AsyncClient(timeout=30.0, headers=headers) as client:
        resp = await client.get(f"{base}/api/books", params=params)
        resp.raise_for_status()
        data = resp.json()

    rows = data.get("items", []) if isinstance(data, dict) else []
    out: list[Candidate] = []
    for row in rows[:limit]:
        title = (row.get("title") or "").strip()
        if not title:
            continue
        out.append(
            {
                "title": title,
                "author": row.get("author") or row.get("author_name"),
                "covers": [],
                "cover_url": row.get("cover_url"),
                "external_id": str(row.get("id")) if row.get("id") else title,
            }
        )
    return out


# type -> resolver. New sources are one entry here + one function above.
_RESOLVERS: dict[
    ImportListType,
    Callable[[dict, int, OpenLibraryClient], Awaitable[list[Candidate]]],
] = {
    ImportListType.openlibrary_subject: _resolve_openlibrary_subject,
    ImportListType.openlibrary_list: _resolve_openlibrary_list,
    ImportListType.pageturnarr_instance: _resolve_pageturnarr_instance,
}


async def resolve_import_list(
    import_list: ImportList, limit: int, ol: OpenLibraryClient
) -> list[Candidate]:
    """Resolve a list to candidate works via its registered resolver."""
    resolver = _RESOLVERS.get(import_list.type)
    if resolver is None:
        raise ValueError(f"No resolver for import-list type {import_list.type}")
    config = parse_source_config(import_list.source_config)
    return await resolver(config, limit, ol)


# ── Sync engine ──────────────────────────────────────────────────────────


def _cover_url_from_candidate(cand: Candidate) -> str | None:
    if cand.get("cover_url"):
        return cand["cover_url"]
    covers = cand.get("covers") or []
    if covers:
        return f"https://covers.openlibrary.org/b/id/{covers[0]}-L.jpg"
    return None


async def _load_exclusions(db: AsyncSession) -> set[str]:
    rows = (await db.execute(select(ImportListExclusion))).scalars().all()
    return {r.normalized_title for r in rows}


async def sync_import_list(
    db: AsyncSession,
    import_list: ImportList,
    *,
    limit: int = 100,
    ol: OpenLibraryClient | None = None,
) -> dict:
    """Resolve + apply one import list. Returns a result summary dict.

    Never raises for a source/network error — captures it in the returned
    ``error`` field and stamps it on the list's ``last_sync_status`` so a
    flaky list can't abort a sweep over many lists.
    """
    owns_ol = ol is None
    ol = ol or OpenLibraryClient()

    result = {
        "import_list_id": import_list.id,
        "name": import_list.name,
        "resolved": 0,
        "added_books": 0,
        "added_audiobooks": 0,
        "excluded": 0,
        "already_present": 0,
        "auto_add": import_list.auto_add,
        "error": None,
    }

    try:
        candidates = await resolve_import_list(import_list, limit, ol)
        result["resolved"] = len(candidates)

        exclusions = await _load_exclusions(db)
        media_types = parse_media_types(import_list.media_types)
        seed_books = "books" in media_types
        seed_audiobooks = "audiobooks" in media_types
        monitored = import_list.monitor == ImportListMonitor.all

        # Existing-title sets for dedup. Loaded once, updated as we add.
        existing_books: set[str] = set()
        if seed_books:
            rows = (await db.execute(select(Book.title))).scalars().all()
            existing_books = {normalize_title(t) for t in rows}
        existing_audiobooks: set[str] = set()
        if seed_audiobooks:
            rows = (await db.execute(select(Audiobook.title))).scalars().all()
            existing_audiobooks = {normalize_title(t) for t in rows}

        for cand in candidates:
            title = (cand.get("title") or "").strip()
            if not title:
                continue
            norm = normalize_title(title)

            if norm in exclusions:
                result["excluded"] += 1
                continue

            in_books = norm in existing_books
            in_audiobooks = norm in existing_audiobooks
            # "already present" if it exists for every media type we'd seed.
            present_everywhere = (
                (not seed_books or in_books)
                and (not seed_audiobooks or in_audiobooks)
            )
            if present_everywhere:
                result["already_present"] += 1
                continue

            if not import_list.auto_add:
                # Preview mode: count as a candidate we *would* add, but
                # write nothing. Treat as "would-add" via added_* counters
                # so a dry run still reports actionable totals — but do NOT
                # mutate the library. We tally into already_present's sibling
                # by leaving counters untouched and continuing.
                continue

            # Resolve/attach an author when we have a name.
            author_id = None
            author_name = cand.get("author")
            if author_name:
                author = await upsert_author_by_name(db, author_name)
                author_id = author.id

            cover_url = _cover_url_from_candidate(cand)

            if seed_books and not in_books:
                db.add(
                    Book(
                        title=title,
                        author_id=author_id,
                        cover_url=cover_url,
                        status=BookStatus.wanted,
                        monitored=monitored,
                        quality_profile_id=import_list.quality_profile_id,
                    )
                )
                existing_books.add(norm)
                result["added_books"] += 1

            if seed_audiobooks and not in_audiobooks:
                db.add(
                    Audiobook(
                        title=title,
                        author_id=author_id,
                        cover_url=cover_url,
                        status=AudiobookStatus.wanted,
                        monitored=monitored,
                        quality_profile_id=import_list.quality_profile_id,
                    )
                )
                existing_audiobooks.add(norm)
                result["added_audiobooks"] += 1

        from datetime import datetime

        import_list.last_synced_at = datetime.utcnow()
        import_list.last_sync_status = (
            f"ok: resolved={result['resolved']} "
            f"+books={result['added_books']} +audio={result['added_audiobooks']} "
            f"excluded={result['excluded']} present={result['already_present']}"
        )
        await db.flush()
        logger.info(
            "import_list '%s' sync: %s", import_list.name, import_list.last_sync_status
        )
    except Exception as e:  # noqa: BLE001 — never abort a multi-list sweep
        result["error"] = str(e)
        from datetime import datetime

        import_list.last_synced_at = datetime.utcnow()
        import_list.last_sync_status = f"error: {e}"
        logger.warning("import_list '%s' sync failed: %s", import_list.name, e)
        try:
            await db.flush()
        except Exception:
            logger.exception("import_list: failed to record sync error")
    finally:
        if owns_ol:
            await ol.close()

    return result


async def sync_all_import_lists(db: AsyncSession, *, limit: int = 100) -> list[dict]:
    """Sync every enabled import list. One shared OL client for the sweep."""
    lists = (
        await db.execute(select(ImportList).where(ImportList.enabled == True))  # noqa: E712
    ).scalars().all()
    if not lists:
        return []

    ol = OpenLibraryClient()
    try:
        results = []
        for il in lists:
            results.append(await sync_import_list(db, il, limit=limit, ol=ol))
        return results
    finally:
        await ol.close()
