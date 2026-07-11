from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/apikey")
async def get_api_key(db: AsyncSession = Depends(get_db)):
    """Current API key. Reachable only by a caller who already has it —
    like every other /api/* route, this sits behind the auth middleware."""
    key = auth_service.get_cached_api_key() or await auth_service.ensure_api_key(db)
    return {"api_key": key}


@router.post("/apikey/regenerate")
async def regenerate_api_key(db: AsyncSession = Depends(get_db)):
    """Issue a new API key. Old key stops working immediately."""
    key = await auth_service.regenerate_api_key(db)
    return {"api_key": key}
