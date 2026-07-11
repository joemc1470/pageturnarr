from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database import get_db
from app.models.download import Download, DownloadStatus
from app.schemas.responses import DownloadResponse, PaginatedResponse
from app.services.postprocess import handle_sabnzbd_webhook
from app.services.download.dispatch import grab as dispatch_grab

router = APIRouter(prefix="/downloads", tags=["downloads"])


@router.get("/active", response_model=list[DownloadResponse])
async def get_active_downloads(db: AsyncSession = Depends(get_db)):
    """Get currently active downloads (queued + downloading + importing)."""
    q = select(Download).where(
        Download.status.in_([
            DownloadStatus.queued,
            DownloadStatus.downloading,
            DownloadStatus.importing,
        ])
    ).order_by(Download.created_at.desc())
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/history", response_model=PaginatedResponse)
async def get_download_history(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    q = select(Download).where(
        Download.status.in_([
            DownloadStatus.completed,
            DownloadStatus.imported,
            DownloadStatus.failed,
            DownloadStatus.removed,
        ])
    ).order_by(Download.completed_at.desc())

    total_q = select(func.count()).select_from(q.subquery())
    total = (await db.execute(total_q)).scalar_one()

    q = q.offset((page - 1) * per_page).limit(per_page)
    result = await db.execute(q)
    downloads = result.scalars().all()

    return PaginatedResponse(
        items=[DownloadResponse.model_validate(d) for d in downloads],
        total=total,
        page=page,
        per_page=per_page,
        pages=(total + per_page - 1) // per_page if total else 0,
    )


@router.delete("/{download_id}", status_code=204)
async def remove_download(download_id: int, db: AsyncSession = Depends(get_db)):
    dl = await db.get(Download, download_id)
    if not dl:
        raise HTTPException(status_code=404, detail="Download not found")
    dl.status = DownloadStatus.removed
    await db.flush()


class GrabNzbRequest(BaseModel):
    """Generic release grab — ``protocol`` routes to the right client."""
    nzb_url: str
    title: str | None = None
    category: str = "books"
    protocol: str = "usenet"


@router.post("/grab")
async def grab_nzb(request: GrabNzbRequest, db: AsyncSession = Depends(get_db)):
    """Send an NZB directly to SABnzbd without requiring a book/audiobook ID."""
    title = request.title or "Unknown"
    try:
        download = await dispatch_grab(
            db=db,
            result=request,
            book_id=None,
            title=title,
            category=request.category,
        )
        await db.commit()
        return {"status": "ok", "title": title, "download_id": download.id}
    except Exception as e:
        return {"status": "error", "message": str(e)}


class SABnzbdWebhookRequest(BaseModel):
    """SABnzbd completion webhook request payload."""
    nzo_id: str
    job_name: str
    status: str  # "complete" or "failed"
    fail_message: str | None = None


@router.post("/webhook/sabnzbd")
async def sabnzbd_webhook(
    request: SABnzbdWebhookRequest,
    db: AsyncSession = Depends(get_db),
):
    """Handle SABnzbd job completion webhook.

    SABnzbd calls this endpoint when a download completes or fails.
    Configure in SABnzbd Settings > Categories > Scripts, or Notifications.

    Webhook URL: POST /api/downloads/webhook/sabnzbd
    """
    result = await handle_sabnzbd_webhook(
        nzo_id=request.nzo_id,
        job_name=request.job_name,
        status=request.status,
        db_session=db,
    )
    
    # Commit changes to database
    await db.commit()
    
    return result
