from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models.indexer import Indexer
from app.schemas.responses import IndexerCreate, IndexerResponse
from app.services.indexers.newznab import NewznabClient

router = APIRouter(prefix="/indexers", tags=["indexers"])


@router.get("", response_model=list[IndexerResponse])
async def list_indexers(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Indexer).order_by(Indexer.priority))
    return result.scalars().all()


@router.get("/{indexer_id}", response_model=IndexerResponse)
async def get_indexer(indexer_id: int, db: AsyncSession = Depends(get_db)):
    indexer = await db.get(Indexer, indexer_id)
    if not indexer:
        raise HTTPException(status_code=404, detail="Indexer not found")
    return indexer


@router.post("", response_model=IndexerResponse, status_code=201)
async def create_indexer(data: IndexerCreate, db: AsyncSession = Depends(get_db)):
    indexer = Indexer(**data.model_dump())
    db.add(indexer)
    await db.flush()
    await db.refresh(indexer)
    return indexer


@router.patch("/{indexer_id}", response_model=IndexerResponse)
async def update_indexer(indexer_id: int, data: dict, db: AsyncSession = Depends(get_db)):
    indexer = await db.get(Indexer, indexer_id)
    if not indexer:
        raise HTTPException(status_code=404, detail="Indexer not found")
    for key, value in data.items():
        if key == "api_key" and value == "********":
            continue  # mask sentinel from the UI — key unchanged
        if hasattr(indexer, key):
            setattr(indexer, key, value)
    await db.flush()
    await db.refresh(indexer)
    return indexer


@router.delete("/{indexer_id}", status_code=204)
async def delete_indexer(indexer_id: int, db: AsyncSession = Depends(get_db)):
    indexer = await db.get(Indexer, indexer_id)
    if not indexer:
        raise HTTPException(status_code=404, detail="Indexer not found")
    await db.delete(indexer)


@router.post("/{indexer_id}/test")
async def test_indexer(indexer_id: int, db: AsyncSession = Depends(get_db)):
    """Test connectivity and capabilities of an indexer."""
    indexer = await db.get(Indexer, indexer_id)
    if not indexer:
        raise HTTPException(status_code=404, detail="Indexer not found")

    client = NewznabClient(
        base_url=indexer.url,
        api_key=indexer.api_key or "",
        api_path=indexer.api_path,
    )
    try:
        caps = await client.get_capabilities()
        return {"success": True, "capabilities": caps, "indexer_id": indexer_id}
    except Exception as e:
        return {"success": False, "error": str(e), "indexer_id": indexer_id}


@router.get("/{indexer_id}/search")
async def search_indexer(
    indexer_id: int,
    q: str,
    category: str = "7020",
    db: AsyncSession = Depends(get_db),
):
    """Search a specific indexer."""
    indexer = await db.get(Indexer, indexer_id)
    if not indexer:
        raise HTTPException(status_code=404, detail="Indexer not found")

    client = NewznabClient(
        base_url=indexer.url,
        api_key=indexer.api_key or "",
        api_path=indexer.api_path,
    )
    try:
        results = await client.search(q, categories=[category])
        return {"results": results, "count": len(results)}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Indexer error: {e}")
