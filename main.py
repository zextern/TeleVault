from __future__ import annotations

import logging
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.formparsers import MultiPartParser

from app.config import get_settings
from app.database import init_db
from app.jobs.scheduler import start_scheduler, stop_scheduler
from app.routers import auth, users, media, feed, search, collections, folders, tags, admin
from app.routers import keys, public_api
from app.routers.channels import bootstrap_public_channels, sync_all_active_channels
from app.services.media_access import visible_media
from app.services.request_limits import UploadConcurrencyLimit

settings = get_settings()
logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"


# â”€â”€ Lifespan â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    log.info("TeleVault starting up ...")
    if not settings.debug:
        if settings.admin_password == "ChangeMe123!":
            log.warning("Default ADMIN_PASSWORD is active; change ADMIN_PASSWORD in .env.")
    await init_db()
    await _bootstrap_admin()
    await bootstrap_public_channels()
    start_scheduler()
    asyncio.create_task(sync_all_active_channels(limit_per_channel=120))
    log.info("TeleVault ready on %s:%d", settings.app_host, settings.app_port)
    yield
    # Shutdown
    stop_scheduler()
    from app.storage.factory import get_storage_provider
    await get_storage_provider().close()
    log.info("TeleVault shut down.")


async def _bootstrap_admin() -> None:
    """Create the admin account if it doesn't already exist."""
    from sqlalchemy import select
    from app.auth import hash_password
    from app.database import async_session_factory
    from app.models.user import User, UserRole

    async with async_session_factory() as db:
        result = await db.execute(
            select(User).where(User.email == settings.admin_email)
        )
        if result.scalar_one_or_none():
            return

        admin = User(
            username=settings.admin_username,
            email=settings.admin_email,
            hashed_password=hash_password(settings.admin_password),
            role=UserRole.admin,
        )
        db.add(admin)
        await db.commit()
        log.info("Admin account created: %s", settings.admin_email)


# â”€â”€ App â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

# The request body limit bounds memory before multipart parsing can spill photos to disk.
MultiPartParser.spool_max_size = settings.max_upload_request_bytes
app = FastAPI(
    max_body_size=1024 * 1024,
    title="TeleVault API",
    description="Telegram-backed media platform with REST API, API keys and on-demand media delivery.",
    version="3.0.0",
    lifespan=lifespan,
    docs_url="/api/docs" if settings.debug else None,
    redoc_url="/api/redoc" if settings.debug else None,
)

app.add_middleware(UploadConcurrencyLimit)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    resp = await call_next(request)
    if (
        request.url.path.startswith("/api/")
        and resp.headers.get("Content-Type", "").startswith("application/json")
        and ("Authorization" in request.headers or "X-API-Key" in request.headers)
    ):
        resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith(("/api/media/", "/api/v1/file/")):
        resp.headers["Content-Security-Policy"] = "sandbox; default-src 'none'; frame-ancestors 'none'"
    elif not request.url.path.startswith(("/api/docs", "/api/redoc")):
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "img-src 'self' data: https://*.telesco.pe; "
            "media-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' data: https://fonts.gstatic.com; "
            "connect-src 'self'; "
            "frame-ancestors 'none';"
        )
    return resp


# â”€â”€ API Routers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(media.router, prefix="/api")
app.include_router(feed.router, prefix="/api")
app.include_router(search.router, prefix="/api")
app.include_router(collections.router, prefix="/api")
app.include_router(folders.router, prefix="/api")

# Tags + categories (two sub-routers defined in one file)
from app.routers.tags import tags_router, categories_router
app.include_router(tags_router, prefix="/api")
app.include_router(categories_router, prefix="/api")

app.include_router(admin.router, prefix="/api")

# â”€â”€ Channels (public gallery import) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
from app.routers.channels import router as channels_router
app.include_router(channels_router, prefix="/api")

# â”€â”€ Public v1 API (API Key auth) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
app.include_router(keys.router, prefix="/api")
app.include_router(public_api.router, prefix="/api")


# ── Sync status + SSE for real-time feed updates ──────────────────────────────
from fastapi.responses import StreamingResponse as _SSEResponse
import json as _json, asyncio as _asyncio

@app.get("/api/sync/status", include_in_schema=False)
async def sync_status():
    """Return per-channel image counts and total \u2014 used for polling."""
    from sqlalchemy import select as _sel, func as _func
    from app.database import async_session_factory
    from app.models.channel import TelegramChannel
    from app.models.media import Media
    async with async_session_factory() as db:
        channels = (await db.execute(_sel(TelegramChannel).where(TelegramChannel.is_active == True))).scalars().all()
        total = (await db.execute(_sel(_func.count(Media.id)).where(visible_media()))).scalar() or 0
    return {
        "total_images": total,
        "channels": [
            {"username": c.username, "title": c.title or c.username, "image_count": c.image_count or 0, "synced": c.last_synced_at is not None}
            for c in channels
        ]
    }

@app.get("/api/sync/stream", include_in_schema=False)
async def sync_stream():
    """SSE stream \u2014 pushes sync status every 3s so frontend updates in real-time."""
    from sqlalchemy import select as _sel, func as _func
    from app.database import async_session_factory
    from app.models.channel import TelegramChannel
    from app.models.media import Media

    async def _gen():
        last_total = -1
        for _ in range(200):   # max ~10 min of streaming
            try:
                async with async_session_factory() as db:
                    channels = (await db.execute(_sel(TelegramChannel).where(TelegramChannel.is_active == True))).scalars().all()
                    total = (await db.execute(_sel(_func.count(Media.id)).where(visible_media()))).scalar() or 0
                payload = {
                    "total_images": total,
                    "channels": [{"username": c.username, "title": c.title or c.username, "image_count": c.image_count or 0} for c in channels]
                }
                if total != last_total:
                    yield f"data: {_json.dumps(payload)}\n\n"
                    last_total = total
                else:
                    yield ": ping\n\n"   # keep connection alive
            except Exception:
                yield ": error\n\n"
            await _asyncio.sleep(3)

    return _SSEResponse(_gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})



# â”€â”€ Static files + SPA fallback â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

if STATIC.exists():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str, request: Request):
    """Serve index.html for any non-API path (client-side routing)."""
    index = STATIC / "index.html"
    if index.exists():
        return FileResponse(
            index,
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )
    return JSONResponse({"detail": "Frontend not found."}, status_code=404)


@app.get("/", include_in_schema=False)
async def root():
    index = STATIC / "index.html"
    if index.exists():
        return FileResponse(
            index,
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )
    return JSONResponse({"name": "TeleVault API", "docs": "/api/docs"})


# â”€â”€ Entry point â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=False,          # keep OFF — reload kills sync background tasks
        log_level="info",
    )



