from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.auth.router import router as auth_router
from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.devices.router import router as devices_router
from app.permissions.router import router as permissions_router
from app.roles.router import router as roles_router
from app.users.router import router as users_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="Backend Template (FastAPI)",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)

    api = APIRouter(prefix="/api")

    @api.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    for router in (
        auth_router,
        users_router,
        roles_router,
        permissions_router,
        devices_router,
    ):
        api.include_router(router)
    app.include_router(api)

    # Local avatar storage is served from /uploads, outside the /api prefix.
    uploads = Path(settings.uploads_root)
    uploads.mkdir(parents=True, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=uploads), name="uploads")

    return app


app = create_app()
