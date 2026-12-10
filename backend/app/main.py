import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import sqlite3

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import get_db, open_database, set_db
from .errors import ApiError
from .routes import ai_usage, audit, auth, claude, dashboard, dispatch, invoices, po_stores, pos, templates, users
from .schema import initialize_schema
from .seed import seed_database
from .services.auth_service import get_email_delivery_status
from .services.zoho_sync_service import run_zoho_sync


def create_app(db: sqlite3.Connection | None = None, *, seed: bool = True, enable_scheduler: bool = False) -> FastAPI:
    if db is not None:
        set_db(db)
    else:
        db = open_database(settings.db_path)
        set_db(None, db_path=settings.db_path)

    initialize_schema(db)
    if seed:
        seed_database(db)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = None
        if enable_scheduler:
            async def zoho_loop():
                while True:
                    await asyncio.sleep(settings.zoho_sync_interval_seconds)
                    try:
                        run_zoho_sync(get_db())
                    except Exception as exc:
                        print(f"[Zoho Sync Error] {exc}")

            task = asyncio.create_task(zoho_loop())
        try:
            yield
        finally:
            if task is not None:
                task.cancel()

    app = FastAPI(title="BPF PO-to-Invoice Lifecycle Tracker", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(ApiError)
    def handle_api_error(_request: Request, exc: ApiError):
        body = {"error": exc.message}
        if exc.details:
            body.update(exc.details)
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.get("/api/health")
    def route_health():
        return {
            "status": "ok",
            "service": "bpf-po-invoice-tracker",
            "backend": "python-fastapi",
            "emailDelivery": get_email_delivery_status(),
        }

    app.include_router(auth.router)
    app.include_router(dispatch.router)
    app.include_router(pos.router)
    app.include_router(po_stores.router)
    app.include_router(invoices.router)
    app.include_router(templates.router)
    app.include_router(dashboard.router)
    app.include_router(claude.router)
    app.include_router(users.router)
    app.include_router(audit.router)
    app.include_router(ai_usage.router)

    dist_dir = Path(settings.client_dist_dir)
    if dist_dir.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"error": "API endpoint not found."})
            dist_root = dist_dir.resolve()
            if full_path:
                candidate = (dist_root / full_path).resolve()
                if candidate.is_relative_to(dist_root) and candidate.is_file():
                    return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app(enable_scheduler=(os.getenv("VERCEL") != "1"))
