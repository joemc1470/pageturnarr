from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models.setting import Setting
from app.schemas.responses import SettingResponse
from app.services.runtime_settings import OVERRIDABLE_KEYS, load_runtime_settings

# Keys owned by dedicated services — generic writes would desync in-memory
# caches (the auth middleware would keep honoring the old key until restart).
RESERVED_KEYS = {"auth_api_key"}
_SECRET_HINTS = ("password", "api_key", "apikey", "token", "secret")
SECRET_MASK = "********"


def _masked(setting) -> SettingResponse:
    """Response copy with secrets masked. NEVER mutates the ORM row —
    a dirtied row would flush the mask back into the database."""
    resp = SettingResponse.model_validate(setting)
    if setting.key in RESERVED_KEYS or any(
        h in setting.key.lower() for h in _SECRET_HINTS
    ):
        if resp.value:
            resp.value = SECRET_MASK
    return resp

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=list[SettingResponse])
async def list_settings(
    section: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    q = select(Setting)
    if section:
        q = q.where(Setting.section == section)
    result = await db.execute(q.order_by(Setting.section, Setting.key))
    return [_masked(s) for s in result.scalars().all()]


@router.get("/{key}", response_model=SettingResponse)
async def get_setting(key: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Setting).where(Setting.key == key))
    setting = result.scalar_one_or_none()
    if not setting:
        raise HTTPException(status_code=404, detail=f"Setting '{key}' not found")
    return _masked(setting)


@router.put("/{key}", response_model=SettingResponse)
async def upsert_setting(
    key: str,
    value: str,
    section: str | None = None,
    description: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    if key in RESERVED_KEYS:
        raise HTTPException(
            status_code=400,
            detail=f"'{key}' is managed by its own endpoints and cannot be "
            "written through generic settings.",
        )
    if value == SECRET_MASK:
        raise HTTPException(
            status_code=400,
            detail="Refusing to store the mask sentinel as a value.",
        )
    result = await db.execute(select(Setting).where(Setting.key == key))
    setting = result.scalar_one_or_none()

    if setting:
        setting.value = value
        if section:
            setting.section = section
        if description:
            setting.description = description
    else:
        setting = Setting(key=key, value=value, section=section, description=description)
        db.add(setting)

    await db.flush()
    await db.refresh(setting)
    if key in OVERRIDABLE_KEYS:
        await load_runtime_settings(db)
    return setting


@router.delete("/{key}", status_code=204)
async def delete_setting(key: str, db: AsyncSession = Depends(get_db)):
    if key in RESERVED_KEYS:
        raise HTTPException(
            status_code=400,
            detail=f"'{key}' is managed by its own endpoints and cannot be "
            "deleted through generic settings.",
        )
    result = await db.execute(select(Setting).where(Setting.key == key))
    setting = result.scalar_one_or_none()
    if not setting:
        raise HTTPException(status_code=404, detail=f"Setting '{key}' not found")
    await db.delete(setting)
    if key in OVERRIDABLE_KEYS:
        await db.flush()
        await load_runtime_settings(db)
