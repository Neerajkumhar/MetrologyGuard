from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session

from app.config import get_settings
from app.db import get_engine, init_db
from app.routers import admin, auth, dashboard, inspections
from app.seed import seed_initial_data
from app.storage import get_storage


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with Session(get_engine()) as session:
        seed_initial_data(session)
    yield


def create_app() -> FastAPI:
    """Create and configure the CompliLens FastAPI application."""
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/")
    def root():
        return {"status": "ok", "service": settings.app_name, "docs": "/docs", "health": "/api/health"}

    @app.get("/api/health")
    def health():
        return {"status": "ok", "service": settings.app_name}

    @app.get("/api/media/{file_path:path}")
    def serve_media(file_path: str):
        storage = get_storage()
        try:
            data = storage.read_bytes(file_path)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Media file not found")
        media_type = "image/png" if file_path.lower().endswith(".png") else "image/jpeg"
        return Response(content=data, media_type=media_type)

    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(inspections.router)
    app.include_router(dashboard.router)
    return app


app = create_app()
