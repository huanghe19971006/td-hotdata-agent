from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi import FastAPI, HTTPException

from api.routers import agent, health
from config.settings import BASE_DIR, FrontendConfig
from core.db.demo_seed import ensure_demo_data
from core.db.schema import ensure_database_schema
from core.services.hotdata_scheduler import start_hotdata_scheduler, stop_hotdata_scheduler


FRONTEND_DIST_DIR = (BASE_DIR / "frontend" / "dist").resolve()
FRONTEND_INDEX_FILE = FRONTEND_DIST_DIR / "index.html"
RESERVED_PREFIXES = (
    "health",
    "hotdata",
    "app",
    "agent",
    "asset-records",
    "docs",
    "redoc",
    "openapi.json",
)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Hotdata Creative API",
        description="Analyze hot data and generate ad creative prompts/assets.",
        version="0.1.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(FrontendConfig.CORS_ALLOW_ORIGINS),
        allow_origin_regex=FrontendConfig.CORS_ALLOW_ORIGIN_REGEX,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(agent.router)
    if (FRONTEND_DIST_DIR / "assets").exists():
        app.mount(
            "/assets",
            StaticFiles(directory=FRONTEND_DIST_DIR / "assets"),
            name="frontend-assets",
        )

    @app.on_event("startup")
    def initialize_database_schema() -> None:
        ensure_database_schema()
        ensure_demo_data()
        start_hotdata_scheduler()

    @app.on_event("shutdown")
    def shutdown_scheduler() -> None:
        stop_hotdata_scheduler()

    def _serve_frontend_path(request_path: str) -> FileResponse:
        if not FRONTEND_INDEX_FILE.exists():
            raise HTTPException(status_code=404, detail="Frontend build not found")

        normalized = request_path.strip("/") or "index.html"
        if normalized.split("/", maxsplit=1)[0] in RESERVED_PREFIXES:
            raise HTTPException(status_code=404, detail="Not Found")

        candidate = (FRONTEND_DIST_DIR / normalized).resolve()
        if candidate.exists() and candidate.is_file() and FRONTEND_DIST_DIR in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(FRONTEND_INDEX_FILE)

    @app.get("/", include_in_schema=False)
    def frontend_index() -> FileResponse:
        return _serve_frontend_path("/")

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend_catchall(full_path: str) -> FileResponse:
        return _serve_frontend_path(full_path)

    return app


app = create_app()
