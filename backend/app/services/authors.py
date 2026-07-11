"""Author helpers — upsert by name for the Add to Library flow."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.author import Author


def _sort_name(name: str) -> str:
    """Convert 'Andy Weir' → 'Weir, Andy' for sort_name."""
    parts = name.strip().split()
    if len(parts) < 2:
        return name.strip()
    return f"{parts[-1]}, {' '.join(parts[:-1])}"


async def upsert_author_by_name(db: AsyncSession, name: str) -> Author:
    """Return an existing Author with this name, or create one.

    Case-insensitive match on Author.name. Creates sort_name as
    'Last, First' when the name has at least two tokens.
    """
    clean = name.strip()
    if not clean:
        raise ValueError("author name cannot be empty")

    q = select(Author).where(Author.name.ilike(clean))
    existing = (await db.execute(q)).scalar_one_or_none()
    if existing is not None:
        return existing

    author = Author(name=clean, sort_name=_sort_name(clean))
    db.add(author)
    await db.flush()
    await db.refresh(author)
    return author
