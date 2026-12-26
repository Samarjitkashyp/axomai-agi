import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from axomai.config import settings
from axomai.api.routes import router as api_router
from axomai.agents.z5_chronos.tools.task_scheduler import task_scheduler
from axomai.db.session import sync_engine

BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage background daemons and DB connection pools across FastAPI startup and shutdown."""
    task_scheduler.start_background_daemon(poll_interval_seconds=60)
    try:
        yield
    finally:
        task_scheduler.stop_background_daemon()
        sync_engine.dispose()


app = FastAPI(
    title="AxomAI AGI - Z1 Alpha Panel",
    description="Custom Visual Intelligence Panel for Z1 Alpha File Agent",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files
static_dir = BASE_DIR / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Templates
templates_dir = BASE_DIR / "templates"
templates = Jinja2Templates(directory=str(templates_dir))

# Include API routes
app.include_router(api_router)

@app.get("/", response_class=HTMLResponse)
async def serve_dashboard(request: Request):
    """Serve the modern Z1 Alpha Custom Panel"""
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"project_name": settings.PROJECT_NAME}
    )

def start_server(host: str = "127.0.0.1", port: int = 8000, reload: bool = True):
    """Launch uvicorn server"""
    import uvicorn
    uvicorn.run("axomai.api.app:app", host=host, port=port, reload=reload)

if __name__ == "__main__":
    start_server()
