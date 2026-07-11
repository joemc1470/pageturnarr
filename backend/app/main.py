import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.config import settings
from app.database import init_db, AsyncSessionLocal
from app.middleware import ApiKeyAuthMiddleware
from app.routers import books, audiobooks, search, downloads, indexers, authors, settings as app_settings, system, blocklist, quality_profiles, calendar, import_lists, notifications, auth as auth_router
from app.services import auth as auth_service
from app.services.scheduler import start_scheduler, stop_scheduler

logging.basicConfig(level=settings.log_level)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await init_db()

    # Load UI-editable runtime overrides (torrent client config) so sync
    # reads via app.services.runtime_settings.rt() see DB values from the
    # first request onward.
    from app.services.runtime_settings import load_runtime_settings

    async with AsyncSessionLocal() as session:
        await load_runtime_settings(session)

    if settings.pageturnarr_auth_disabled:
        logging.getLogger("pageturnarr.auth").warning(
            "PAGETURNARR_AUTH_DISABLED=true — /api/* is reachable without a key. "
            "Only use this on a trusted LAN."
        )
    else:
        async with AsyncSessionLocal() as session:
            try:
                await auth_service.ensure_api_key(session)
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    start_scheduler()
    yield
    # Shutdown
    stop_scheduler()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Book & audiobook automation tool",
    lifespan=lifespan,
)

# Auth middleware added before CORS so CORS ends up outermost and handles
# preflight — belt-and-suspenders alongside the OPTIONS bypass in the
# middleware itself.
app.add_middleware(ApiKeyAuthMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(books.router, prefix="/api")
app.include_router(audiobooks.router, prefix="/api")
app.include_router(search.router, prefix="/api")
app.include_router(downloads.router, prefix="/api")
app.include_router(indexers.router, prefix="/api")
app.include_router(authors.router, prefix="/api")
app.include_router(app_settings.router, prefix="/api")
app.include_router(system.router, prefix="/api")
app.include_router(blocklist.router, prefix="/api")
app.include_router(quality_profiles.router, prefix="/api")
app.include_router(calendar.router, prefix="/api")
app.include_router(import_lists.router, prefix="/api")
app.include_router(notifications.router, prefix="/api")
app.include_router(auth_router.router, prefix="/api")

# The container image places the Vite build here. API routes remain explicit;
# built assets are mounted directly and all other paths get the SPA shell.
static_dir = Path(__file__).resolve().parent.parent / "static"
if static_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def serve_spa(path: str):
        candidate = (static_dir / path).resolve()
        if candidate.is_file() and static_dir in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(static_dir / "index.html")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
