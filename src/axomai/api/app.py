import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from axomai.config import settings
from axomai.api.routes import router as api_router, cleanup_expired_or_session_documents
from axomai.agents.z5_chronos.tools.task_scheduler import task_scheduler
from axomai.db.session import sync_engine, async_engine

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent


def _chronos_orchestrator_executor(job: dict) -> str:
    """Executes scheduled Z5 Chronos jobs through MasterOrchestrator."""
    from axomai.agents.master_orchestrator import master_orchestrator

    target = str(job.get("target_agent", "")).lower()
    agent_map = {
        "tri-agent swarm": "swarm",
        "z1 alpha": "z1",
        "z2 bravo": "z2",
        "z3 echo": "z3",
        "z4 nexus": "z4",
        "z10 matrix": "z10",
        "z13 quantum": "z13",
        "z14 horizon": "z14",
        "z16 omni": "z16",
    }
    manual_agent = agent_map.get(target, "auto")
    answer = ""
    for event in master_orchestrator.orchestrate_stream(
        query=str(job.get("action") or job.get("title") or "Scheduled intelligence check"),
        manual_agent=manual_agent,
    ):
        if isinstance(event, dict) and event.get("type") in ("done", "final"):
            answer = str(event.get("answer") or event.get("content") or "")
    return answer


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage background daemons and DB connection pools across FastAPI startup and shutdown."""
    task_scheduler.set_executor(_chronos_orchestrator_executor)
    task_scheduler.start_background_daemon(poll_interval_seconds=60)
    sweeper_stop = threading.Event()

    def _ephemeral_doc_sweeper() -> None:
        sweep_count = 0
        while not sweeper_stop.wait(timeout=120):
            cleanup_expired_or_session_documents()
            sweep_count += 1
            if sweep_count % 15 == 0:
                try:
                    from axomai.memory.subconscious_consolidation import subconscious_consolidation
                    subconscious_consolidation.run_consolidation_cycle(idle_mode=True)
                except Exception as exc:
                    logger.warning("Subconscious consolidation in ephemeral doc sweeper failed: %s", exc)
                try:
                    from axomai.memory.memory_consolidator import memory_consolidator
                    memory_consolidator.consolidate()
                except Exception as exc:
                    logger.warning("Memory consolidator in ephemeral doc sweeper failed: %s", exc)

    sweeper_thread = threading.Thread(target=_ephemeral_doc_sweeper, name="ephemeral-doc-sweeper", daemon=True)
    sweeper_thread.start()
    try:
        yield
    finally:
        sweeper_stop.set()
        sweeper_thread.join(timeout=2.0)
        task_scheduler.stop_background_daemon()
        task_scheduler.set_executor(None)
        sync_engine.dispose()
        await async_engine.dispose()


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
        "http://localhost:8080",
        "http://127.0.0.1:8080",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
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
