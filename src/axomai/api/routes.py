import os
import glob
import html
import logging
import mimetypes
import shutil
import time
import threading
import uuid
import json
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends, Query, Header, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy import desc, text

from axomai.config import settings
from axomai.db.session import get_db, sync_engine
from axomai.db.models import Document, DocumentChunk, AgentTaskLog, AgentSession
from axomai.agents.z1_alpha.agent import Z1AlphaAgent
from axomai.agents.z2_bravo import z2_bravo_agent
from axomai.agents.z3_echo import z3_echo_agent
from axomai.agents.master_orchestrator import master_orchestrator
from axomai.agents.z_sentinel import z_sentinel_agent
from axomai.agents.z3_echo.tools.db_connector import db_connector
from axomai.core.llm import llm_brain
from axomai.core.translators.xetu import xetu_translator
from axomai.memory import unified_memory_hub
from axomai.learning import continuous_learner
from axomai.supervision import agent_watchdog, circuit_breaker, capability_guard, Capability, sovereign_governor, immunity_guard
from axomai.proactive import heartbeat_daemon, perception_radar
from axomai.metamorphosis import code_profiler, self_patcher
from axomai.swarm_hive import swarm_consensus, micro_swarm_commander
from axomai.agency import action_runner
from axomai.evaluation import benchmark_suite, EvaluationHarness, RegressionDetector
from axomai.cognition import cognitive_core, self_model, world_model, capability_registry, capability_acquisition_engine, belief_manager, war_game_simulator
from axomai.evolution import evolution_manager, active_researcher, failure_detector, hypothesis_engine
from axomai.orchestration import relentless_executor
from axomai.agency.web_operator import browser_navigator, credential_vault, security_gate_protocol, multi_tab_swarm_coordinator

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)
agent = Z1AlphaAgent()

EPHEMERAL_DOC_TTL_SECONDS = int(os.getenv("AXOMAI_DOC_TTL_SECONDS", "1800"))


def _tag_ephemeral_document(
    session: Session,
    doc_record: Document,
    session_id: Optional[str] = None,
    ttl_seconds: int = EPHEMERAL_DOC_TTL_SECONDS,
) -> None:
    """Attach per-session expiry map so duplicate hashes across sessions are never deleted prematurely."""
    meta = dict(doc_record.metadata_ or {})
    sid = (session_id or "ephemeral").strip() or "ephemeral"
    exp = time.time() + max(60, int(ttl_seconds))
    expiries = dict(meta.get("session_expiries") or {})
    expiries[sid] = exp
    meta["session_expiries"] = expiries
    meta["session_id"] = sid
    meta["expires_at"] = max(float(meta.get("expires_at") or 0.0), exp)
    doc_record.metadata_ = meta
    flag_modified(doc_record, "metadata_")
    session.commit()


def cleanup_expired_or_session_documents(session_id: Optional[str] = None) -> int:
    """Deletes expired documents (or removes a session's lease, deleting the doc when no active leases remain)."""
    now = time.time()
    deleted = 0
    updated = False
    upload_root = (settings.STORAGE_DIR / "uploads").resolve()
    try:
        with Session(sync_engine) as session:
            try:
                rows = session.query(Document.id, Document.file_path, Document.metadata_).all()
            except TypeError:
                # Fallback for simplified mock sessions (e.g., single-arg query lambda in unit tests)
                rows = session.query(Document).all()

            for row in rows:
                is_projected = isinstance(row, tuple) or hasattr(row, "_fields")
                if is_projected:
                    doc_id, file_path, raw_meta = row[0], row[1], row[2]
                else:
                    doc_id = getattr(row, "id", None)
                    file_path = getattr(row, "file_path", None)
                    raw_meta = getattr(row, "metadata_", None)

                meta = dict(raw_meta or {}) if isinstance(raw_meta, dict) else {}
                expiries = dict(meta.get("session_expiries") or {})
                if not expiries and meta.get("session_id") and meta.get("expires_at") is not None:
                    try:
                        expiries[str(meta["session_id"])] = float(meta["expires_at"])
                    except (TypeError, ValueError) as exc:
                        logger.warning(
                            "Invalid session expiry metadata for document %s: %s",
                            doc_id if doc_id is not None else "unknown",
                            exc,
                        )

                if not expiries:
                    continue

                if session_id and session_id in expiries:
                    expiries.pop(session_id, None)
                    updated = True

                active_expiries = {
                    k: float(v) for k, v in expiries.items()
                    if isinstance(v, (int, float)) and float(v) > now
                }
                if len(active_expiries) != len(expiries):
                    updated = True

                if active_expiries:
                    meta["session_expiries"] = active_expiries
                    meta["expires_at"] = max(active_expiries.values())
                    if is_projected:
                        session.query(Document).filter(Document.id == doc_id).update(
                            {Document.metadata_: meta},
                            synchronize_session=False,
                        )
                    else:
                        row.metadata_ = meta
                        flag_modified(row, "metadata_")
                    continue

                if file_path:
                    try:
                        fpath = Path(file_path).resolve()
                        if fpath.is_relative_to(upload_root) and fpath.exists():
                            fpath.unlink(missing_ok=True)
                    except Exception as f_err:
                        logger.warning("Failed removing expired upload file %s: %s", file_path, f_err)

                if is_projected:
                    orm_doc = session.query(Document).filter(Document.id == doc_id).first()
                    if orm_doc is not None:
                        session.delete(orm_doc)
                        deleted += 1
                else:
                    session.delete(row)
                    deleted += 1
            if deleted or updated:
                session.commit()
    except Exception as exc:
        logger.warning("Ephemeral document cleanup skipped: %s", exc)
    return deleted


MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def _require_api_key(
    x_api_key: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> None:
    """Enforce API key on sensitive/destructive endpoints (fail-closed in production)."""
    import hmac
    expected = os.getenv("AXOMAI_API_KEY", "").strip()
    env_mode = os.getenv("ENV", settings.ENV).strip().lower()
    if not expected:
        if env_mode == "production":
            raise HTTPException(
                status_code=503,
                detail="Server misconfiguration: AXOMAI_API_KEY is required in production.",
            )
        return
    token = (x_api_key or "").strip()
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


def _require_admin_key(
    x_api_key: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> None:
    """Enforce AXOMAI_ADMIN_KEY (or AXOMAI_API_KEY) on destructive/admin routes even if public chat is open."""
    import hmac
    expected = (os.getenv("AXOMAI_ADMIN_KEY", "").strip() or os.getenv("AXOMAI_API_KEY", "").strip())
    env_mode = os.getenv("ENV", settings.ENV).strip().lower()
    if not expected:
        if env_mode == "production":
            raise HTTPException(
                status_code=503,
                detail="Server misconfiguration: AXOMAI_ADMIN_KEY is required in production.",
            )
        return
    token = (x_api_key or "").strip()
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Admin key required.")


_PUBLIC_RATE_WINDOWS: Dict[str, List[float]] = {}
_PUBLIC_RATE_LOCK = threading.Lock()
_PUBLIC_RATE_LIMIT_MAX = int(os.getenv("AXOMAI_RATE_LIMIT_PER_MIN", "60"))


def _rate_limit_public(request: Request) -> None:
    """Sliding-window per-IP rate limiter (60 req/min default) for public chat/upload endpoints."""
    client_ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "unknown")).split(",")[0].strip()
    now = time.time()
    cutoff = now - 60.0
    with _PUBLIC_RATE_LOCK:
        stale_ips = [ip for ip, timestamps in _PUBLIC_RATE_WINDOWS.items() if not timestamps or timestamps[-1] < cutoff]
        for ip in stale_ips:
            del _PUBLIC_RATE_WINDOWS[ip]
        history = [t for t in _PUBLIC_RATE_WINDOWS.get(client_ip, []) if t >= cutoff]
        if len(history) >= _PUBLIC_RATE_LIMIT_MAX:
            raise HTTPException(status_code=429, detail="Rate limit exceeded. Please wait a minute.")
        history.append(now)
        _PUBLIC_RATE_WINDOWS[client_ip] = history


def _read_upload_bounded(file: UploadFile, max_bytes: int = MAX_UPLOAD_BYTES) -> bytes:
    """Stream-read an UploadFile in 1 MB chunks, rejecting payloads larger than max_bytes."""
    chunks: List[bytes] = []
    total = 0
    while True:
        chunk = file.file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _sanitize_filename(filename: str) -> str:
    """Normalize and validate a user-supplied filename to prevent path traversal and header injection."""
    unquoted = urllib.parse.unquote(filename).replace("\\", "/")
    safe_name = Path(unquoted).name.replace('"', "").replace("\r", "").replace("\n", "")
    if not safe_name or safe_name in (".", ".."):
        raise HTTPException(status_code=400, detail="Invalid filename")
    return safe_name


def _find_safe_file_in_dir(base_dir: Path, safe_filename: str) -> Optional[Path]:
    """Locate a file inside base_dir by exact name or escaped suffix glob, enforcing containment."""
    resolved_base = base_dir.resolve()
    candidate = (base_dir / safe_filename).resolve()
    if candidate.is_relative_to(resolved_base) and candidate.is_file():
        return candidate
    matches = sorted(base_dir.glob(f"*{glob.escape(safe_filename)}"))
    for match in matches:
        resolved_match = match.resolve()
        if resolved_match.is_relative_to(resolved_base) and resolved_match.is_file():
            return resolved_match
    return None

UPLOAD_DIR = settings.STORAGE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

GENERATED_DIR = settings.STORAGE_DIR / "generated"
GENERATED_DIR.mkdir(parents=True, exist_ok=True)

def _new_session_id() -> str:
    return f"sess_{uuid.uuid4().hex[:12]}"


class QueryRequest(BaseModel):
    document_id: str
    query: str
    session_id: Optional[str] = Field(default_factory=_new_session_id)

class MultiQueryRequest(BaseModel):
    document_ids: List[str]
    query: str
    session_id: Optional[str] = Field(default_factory=_new_session_id)

class ResearchRequest(BaseModel):
    query: str
    session_id: Optional[str] = Field(default_factory=_new_session_id)
    document_id: Optional[str] = None

class AnalyticsRequest(BaseModel):
    query: str
    session_id: Optional[str] = Field(default_factory=_new_session_id)
    document_id: Optional[str] = None

class MasterRequest(BaseModel):
    query: str
    document_id: Optional[str] = None
    document_ids: Optional[List[str]] = None
    session_id: Optional[str] = Field(default_factory=_new_session_id)
    manual_agent: Optional[str] = None

class MissionPlanRequest(BaseModel):
    goal: str
    document_id: Optional[str] = None

class ActionExecutionRequest(BaseModel):
    action_id: str
    approved: bool = False
    expected_sql_hash: Optional[str] = None
    approved_by: Optional[str] = None

@router.get("/status", dependencies=[Depends(_require_api_key)])
def get_system_status(db: Session = Depends(get_db)):
    """Return health & database connectivity status"""
    try:
        doc_count = db.query(Document).count()
        chunk_count = db.query(DocumentChunk).count()
        log_count = db.query(AgentTaskLog).count()
        
        tools_list = [
            {"name": "Vision Intelligence Engine", "extensions": [".png", ".jpg", ".jpeg", ".webp"], "features": ["Chart Analysis", "Scene Understanding", "OCR"]},
            {"name": "PDF Reader Toolkit", "extensions": [".pdf"], "features": ["Text", "Tables", "Images", "Vision Render"]},
            {"name": "XLSX Data Analyzer", "extensions": [".xlsx", ".xls"], "features": ["Pandas Code Sandbox", "Formulas", "Stats"]},
            {"name": "DOCX Word Reader", "extensions": [".docx", ".doc"], "features": ["Headings", "Paragraphs", "Tables"]},
            {"name": "PPTX Presentation Reader", "extensions": [".pptx", ".ppt"], "features": ["Slides", "Bullets", "Notes"]},
            {"name": "CSV / TSV Analyzer", "extensions": [".csv", ".tsv"], "features": ["Columns", "Stats", "Python Sandbox"]},
            {"name": "Plain Text / MD Reader", "extensions": [".txt", ".md", ".json", ".yaml"], "features": ["Fast Text", "Sections"]}
        ]
        
        return {
            "status": "healthy",
            "agent_name": agent.name,
            "agent_role": agent.role,
            "database": {
                "name": settings.DB_NAME,
                "host": settings.DB_HOST,
                "port": settings.DB_PORT,
                "connected": True,
                "total_documents": doc_count,
                "total_chunks": chunk_count,
                "total_queries": log_count
            },
            "active_tools": tools_list
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")

@router.get("/documents", dependencies=[Depends(_require_api_key)])
def list_documents(db: Session = Depends(get_db)):
    """List all documents cached in PostgreSQL"""
    docs = db.query(Document).order_by(desc(Document.created_at)).all()
    results = []
    for d in docs:
        udm = d.udm_data or {}
        tables_count = len(udm.get("tables", []))
        images_count = len(udm.get("images", []))
        results.append({
            "id": str(d.id),
            "filename": d.filename,
            "title": d.filename,
            "file_type": d.file_type,
            "mime_type": d.mime_type,
            "file_size_bytes": d.file_size_bytes,
            "page_count": d.page_count,
            "file_hash": d.file_hash,
            "tables_count": tables_count,
            "images_count": images_count,
            "created_at": d.created_at.isoformat() if d.created_at else None
        })
    return results

@router.get("/documents/{document_id}", dependencies=[Depends(_require_api_key)])
def get_document_details(document_id: str, db: Session = Depends(get_db)):
    """Fetch complete UDM details for a specific document"""
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Document UUID")

    doc = db.query(Document).filter(Document.id == doc_uuid).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    return {
        "id": str(doc.id),
        "filename": doc.filename,
        "file_type": doc.file_type,
        "mime_type": doc.mime_type,
        "file_size_bytes": doc.file_size_bytes,
        "page_count": doc.page_count,
        "file_hash": doc.file_hash,
        "metadata": doc.metadata_,
        "udm": doc.udm_data,
        "created_at": doc.created_at.isoformat() if doc.created_at else None
    }

@router.get("/documents/{document_id}/raw", dependencies=[Depends(_require_api_key)])
def get_raw_file(document_id: str, db: Session = Depends(get_db)):
    """Serve the raw file (useful for rendering uploaded images)"""
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Document UUID")

    doc = db.query(Document).filter(Document.id == doc_uuid).first()
    if not doc or not Path(doc.file_path).exists():
        raise HTTPException(status_code=404, detail="File not found")

    raw_ext = Path(doc.file_path).suffix.lower()
    name_ext = Path(doc.filename or "").suffix.lower()
    headers: Optional[Dict[str, str]] = None
    if raw_ext in {".html", ".htm", ".svg"} or name_ext in {".html", ".htm", ".svg"}:
        safe_name = _sanitize_filename(doc.filename or Path(doc.file_path).name)
        headers = {
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        }

    return FileResponse(doc.file_path, media_type=doc.mime_type, headers=headers)

@router.get("/documents/{document_id}/pages/{page_number}/image", dependencies=[Depends(_require_api_key)])
def get_document_page_image(document_id: str, page_number: int, db: Session = Depends(get_db)):
    """Render and serve a specific page of a document as a high-res image (PDF or Image)"""
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Document UUID")

    doc = db.query(Document).filter(Document.id == doc_uuid).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = Path(doc.file_path)
    if not file_path.exists():
        safe_doc_name = _sanitize_filename(doc.filename)
        matched = _find_safe_file_in_dir(UPLOAD_DIR, safe_doc_name)
        if matched:
            file_path = matched
        else:
            raise HTTPException(status_code=404, detail=f"File not found on server disk: {doc.filename}")

    file_type = (doc.file_type or "").upper()
    ext = file_path.suffix.lower()

    # Image files (PNG, JPG, JPEG, WEBP, etc.)
    if file_type == "IMAGE" or ext in [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".gif"]:
        mime = doc.mime_type
        if not mime or "/" not in mime:
            mime_map = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".webp": "image/webp",
                ".gif": "image/gif",
                ".bmp": "image/bmp"
            }
            mime = mime_map.get(ext, "image/png")
        return FileResponse(str(file_path), media_type=mime)

    # PDF files
    if file_type == "PDF" or ext == ".pdf":
        try:
            import pymupdf as fitz
            pdf_doc = fitz.open(str(file_path))
            total_pages = len(pdf_doc)
            idx = max(0, min(page_number - 1, total_pages - 1))
            page = pdf_doc[idx]
            pix = page.get_pixmap(dpi=150)
            img_bytes = pix.tobytes("png")
            pdf_doc.close()
            return Response(content=img_bytes, media_type="image/png")
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to render page: {e}")

    raise HTTPException(status_code=404, detail="Page image rendering not supported for this file type")

@router.get("/documents/{document_id}/pages/{page_number}/text", dependencies=[Depends(_require_api_key)])
def get_document_page_text(document_id: str, page_number: int, db: Session = Depends(get_db)):
    """Fetch structured text and tables for a specific page/sheet"""
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Document UUID")

    doc = db.query(Document).filter(Document.id == doc_uuid).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    udm = doc.udm_data or {}
    pages = udm.get("pages", [])
    target_page = next((p for p in pages if p.get("page_number") == page_number), None)
    
    if not target_page and pages:
        idx = max(0, min(page_number - 1, len(pages) - 1))
        target_page = pages[idx]

    return {
        "document_id": document_id,
        "page_number": page_number,
        "total_pages": doc.page_count,
        "text": target_page.get("text", "") if target_page else "",
        "tables": target_page.get("tables", []) if target_page else []
    }

class SessionCleanupRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=128)


@router.post("/documents/cleanup-session", dependencies=[Depends(_require_api_key)])
def cleanup_session_documents(req: SessionCleanupRequest, _: None = Depends(_require_api_key)):
    """Deletes all uploaded documents belonging to an ended/expired browser session."""
    removed = cleanup_expired_or_session_documents(session_id=req.session_id)
    return {"success": True, "session_id": req.session_id, "deleted_count": removed}


@router.post("/upload", dependencies=[Depends(_require_api_key), Depends(_rate_limit_public)])
def upload_file(
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(default=None),
    _: None = Depends(_require_api_key),
):
    """Upload a single file, audit with Z Sentinel, parse into UDM with Z1 Alpha, and cache in PostgreSQL with session TTL."""
    try:
        # 1. Stream-read bounded bytes and inspect header for Z Sentinel Malware Inspection
        filename = file.filename or "unnamed_document"
        content = _read_upload_bounded(file)
        header_bytes = content[:1024]
        file_size = len(content)

        # 2. Z Sentinel File Security Audit
        audit = z_sentinel_agent.audit_uploaded_file(filename, header_bytes, file_size)
        if not audit["is_safe"]:
            print(f"[Z Sentinel Upload Blocked] {filename}: {audit['reason']} (Threat: {audit['threat_type']})")
            raise HTTPException(
                status_code=400,
                detail=f"🛡️ Security Alert: {audit['reason']} (Threat: {audit['threat_type']})"
            )

        sanitized_filename = audit["sanitized_name"]
        saved_name = f"{uuid.uuid4().hex[:8]}_{sanitized_filename}"
        dest_path = UPLOAD_DIR / saved_name

        with open(dest_path, "wb") as buffer:
            buffer.write(content)

        udm = agent.process_file(dest_path)

        with Session(sync_engine) as session:
            doc_record = session.query(Document).filter(Document.file_hash == udm.file.file_hash).first()
            if doc_record:
                _tag_ephemeral_document(session, doc_record, session_id=session_id)
            doc_id = str(doc_record.id) if doc_record else None

        # Generate Instant Executive Summary & Tailored Follow-up Prompts
        summary_res = agent.generate_auto_summary(dest_path, udm)

        return {
            "success": True,
            "id": doc_id,
            "document_id": doc_id,
            "filename": udm.file.filename,
            "file_type": udm.file.file_type,
            "file_size": file_size,
            "page_count": udm.page_count,
            "stats": udm.stats,
            "tables_extracted": len(udm.tables),
            "images_extracted": len(udm.images),
            "file_hash": udm.file.file_hash,
            "auto_summary": summary_res.get("summary", ""),
            "smart_prompts": summary_res.get("prompts", []),
            "security_verified": True
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Processing failed: {str(e)}")

@router.post("/upload-batch", dependencies=[Depends(_require_api_key)])
def upload_batch(
    files: List[UploadFile] = File(...),
    session_id: Optional[str] = Form(default=None),
    _: None = Depends(_require_api_key),
):
    """Upload up to 10 files simultaneously with Z Sentinel security inspection & Z1 Alpha indexing"""
    if len(files) > 10:
        raise HTTPException(
            status_code=400,
            detail="🛡️ Z Sentinel Policy: Maximum 10 files can be uploaded and processed in a single batch."
        )

    uploaded_results = []
    errors = []

    for file in files:
        filename = file.filename or "unnamed_document"
        try:
            content = _read_upload_bounded(file)
            header_bytes = content[:1024]
            file_size = len(content)

            # Z Sentinel audit
            audit = z_sentinel_agent.audit_uploaded_file(filename, header_bytes, file_size)
            if not audit["is_safe"]:
                errors.append(f"{filename}: {audit['reason']}")
                continue

            sanitized_filename = audit["sanitized_name"]
            saved_name = f"{uuid.uuid4().hex[:8]}_{sanitized_filename}"
            dest_path = UPLOAD_DIR / saved_name

            with open(dest_path, "wb") as buffer:
                buffer.write(content)

            udm = agent.process_file(dest_path)

            with Session(sync_engine) as session:
                doc_record = session.query(Document).filter(Document.file_hash == udm.file.file_hash).first()
                if doc_record:
                    _tag_ephemeral_document(session, doc_record, session_id=session_id)
                doc_id = str(doc_record.id) if doc_record else None

            uploaded_results.append({
                "document_id": doc_id,
                "filename": udm.file.filename,
                "file_type": udm.file.file_type,
                "page_count": udm.page_count,
                "file_size_bytes": file_size,
                "security_verified": True
            })
        except Exception as e:
            errors.append(f"{filename}: {str(e)}")

    if not uploaded_results and errors:
        raise HTTPException(status_code=400, detail=f"All files failed security inspection: {'; '.join(errors)}")

    return {
        "success": True,
        "count": len(uploaded_results),
        "documents": uploaded_results,
        "errors": errors
    }

@router.post("/query", dependencies=[Depends(_require_api_key)])
def query_document(req: QueryRequest, db: Session = Depends(get_db), _: None = Depends(_require_api_key)):
    """Execute an evidence-grounded task query on a document"""
    try:
        doc_uuid = uuid.UUID(req.document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Document UUID")

    doc = db.query(Document).filter(Document.id == doc_uuid).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    result = agent.query(
        question=req.query,
        file_path=doc.file_path,
        session_id=req.session_id
    )

    return result

def _iter_sse_events(event_iter: Any):
    """Yield SSE-formatted event lines with resilient error recovery."""
    try:
        for event in event_iter:
            yield f"data: {json.dumps(event)}\n\n"
    except Exception as e:
        logger.error(f"SSE stream unhandled exception: {e}", exc_info=True)
        yield f"data: {json.dumps({'type': 'error', 'event': 'error', 'error': f'Stream resilient recovery: {str(e)}'})}\n\n"
        yield f"data: {json.dumps({'type': 'done', 'event': 'done', 'answer': f'Stream processed with recovery: {str(e)}'})}\n\n"


@router.post("/query-stream", dependencies=[Depends(_require_api_key)])
def query_document_stream(req: QueryRequest, db: Session = Depends(get_db), _: None = Depends(_require_api_key)):
    """Stream an evidence-grounded task query with real-time SSE typewriter tokens"""
    try:
        doc_uuid = uuid.UUID(req.document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Document UUID")

    doc = db.query(Document).filter(Document.id == doc_uuid).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = doc.file_path

    def event_generator():
        yield from _iter_sse_events(
            agent.query_stream(
                question=req.query,
                file_path=file_path,
                session_id=req.session_id
            )
        )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@router.post("/research", dependencies=[Depends(_require_api_key)])
def execute_research(req: ResearchRequest, _: None = Depends(_require_api_key)):
    """Execute deep web & market research synchronously with Z2 Bravo"""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    return z2_bravo_agent.research(
        topic=req.query,
        session_id=req.session_id,
        doc_id=req.document_id
    )

@router.post("/research-stream", dependencies=[Depends(_require_api_key)])
def stream_research(req: ResearchRequest, _: None = Depends(_require_api_key)):
    """Real-time SSE token & source streaming for Z2 Bravo deep web research"""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    def event_generator():
        yield from _iter_sse_events(
            z2_bravo_agent.research_stream(
                topic=req.query,
                session_id=req.session_id,
                doc_id=req.document_id
            )
        )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@router.post("/analytics", dependencies=[Depends(_require_api_key)])
def execute_analytics(req: AnalyticsRequest, _: None = Depends(_require_api_key)):
    """Execute enterprise database querying, forecasting or what-if simulation with Z3 Echo"""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    return z3_echo_agent.analytics(
        query=req.query,
        session_id=req.session_id,
        doc_id=req.document_id
    )

@router.post("/analytics-stream", dependencies=[Depends(_require_api_key)])
def stream_analytics(req: AnalyticsRequest, _: None = Depends(_require_api_key)):
    """Real-time SSE token & analytics streaming for Z3 Echo"""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    def event_generator():
        yield from _iter_sse_events(
            z3_echo_agent.analytics_stream(
                query=req.query,
                session_id=req.session_id,
                doc_id=req.document_id
            )
        )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@router.post("/master-stream", dependencies=[Depends(_require_api_key), Depends(_rate_limit_public)])
@router.post("/master/stream", dependencies=[Depends(_require_api_key), Depends(_rate_limit_public)])
def stream_master_orchestrator(req: MasterRequest, _: None = Depends(_require_api_key)):
    """
    Unified Autonomous Master Orchestrator SSE Streaming Endpoint.
    Automatically classifies and routes prompts to Z1 Alpha, Z2 Bravo, Z3 Echo,
    or executes a Tri-Agent Swarm Symphony without requiring manual model switching.
    """
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    def event_generator():
        try:
            for event in master_orchestrator.orchestrate_stream(
                query=req.query,
                document_id=req.document_id,
                document_ids=req.document_ids,
                session_id=req.session_id,
                manual_agent=req.manual_agent
            ):
                if isinstance(event, dict):
                    if "event" not in event and "type" in event:
                        event["event"] = event["type"]
                    elif "type" not in event and "event" in event:
                        event["type"] = event["event"]
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as e:
            logger.error(f"SSE stream unhandled exception: {e}", exc_info=True)
            yield f"data: {json.dumps({'type': 'error', 'event': 'error', 'error': f'Stream resilient recovery: {str(e)}'})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'event': 'done', 'answer': f'Stream processed with recovery: {str(e)}'})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@router.post("/execute-action", dependencies=[Depends(_require_api_key)])
def execute_natural_language_action(
    req: ActionExecutionRequest,
    x_api_key: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    _: None = Depends(_require_api_key),
):
    """
    Safe Natural Language Action Approval Gate.
    Executes or cancels an update proposal that was held pending user consent.
    Derives approved_by server-side from the authenticated credential rather than trusting client input.
    """
    import hashlib
    raw_cred = x_api_key or authorization or ""
    principal = (
        f"api_principal_{hashlib.sha256(raw_cred.encode('utf-8')).hexdigest()[:12]}"
        if raw_cred
        else "local_dev_operator"
    )
    res = db_connector.execute_approved_action(
        req.action_id,
        approved=req.approved,
        expected_sql_hash=req.expected_sql_hash,
        approved_by=principal,
    )
    return res

@router.post("/mission/plan", dependencies=[Depends(_require_api_key)])
def plan_mission_endpoint(req: MissionPlanRequest):
    """Decompose an ambitious enterprise objective into an autonomous multi-agent roadmap"""
    if not req.goal.strip():
        raise HTTPException(status_code=400, detail="Goal cannot be empty")
    from axomai.agents.mission_control import mission_planner
    plan = mission_planner.plan_mission(req.goal, doc_id=req.document_id)
    return plan.model_dump()

@router.get("/system-health")
def get_system_health(db: Session = Depends(get_db)):
    """
    Autonomous Watchdog & System Health Monitor.
    Returns live PostgreSQL connectivity, SQLite enterprise warehouse stats,
    LLM provider readiness, real per-agent readiness/quarantine status,
    disk storage metrics, and data integrity health score.
    """
    pg_connected = False
    pg_error: Optional[str] = None
    try:
        db.execute(text("SELECT 1"))
        doc_count = db.query(Document).count()
        chunk_count = db.query(DocumentChunk).count()
        log_count = db.query(AgentTaskLog).count()
        pg_connected = True
    except Exception as exc:
        logger.warning("System health PostgreSQL check failed: %s", exc)
        pg_error = str(exc)
        doc_count, chunk_count, log_count = 0, 0, 0

    try:
        db_health = db_connector.get_database_health()
    except Exception as exc:
        logger.warning("System health SQLite warehouse check failed: %s", exc)
        db_health = {"status": "ERROR", "error": str(exc)}

    upload_files = list(UPLOAD_DIR.glob("*"))
    upload_size_mb = round(sum(f.stat().st_size for f in upload_files if f.is_file()) / (1024 * 1024), 2)
    gen_files = list(GENERATED_DIR.glob("*"))
    gen_size_mb = round(sum(f.stat().st_size for f in gen_files if f.is_file()) / (1024 * 1024), 2)

    watchdog_tel = agent_watchdog.get_telemetry()
    cb_status = watchdog_tel.get("circuit_breaker_status", {}) if isinstance(watchdog_tel, dict) else {}
    quarantined_agents = set(
        (cb_status.get("active_quarantines") if isinstance(cb_status, dict) else None)
        or (watchdog_tel.get("quarantined_agents") if isinstance(watchdog_tel, dict) else None)
        or []
    )
    quarantined = len(quarantined_agents)

    llm_available = bool(llm_brain.is_available)
    openai_ready = llm_brain.openai_client is not None
    gemini_ready = llm_brain.gemini_client is not None

    agent_specs = [
        ("auto", "Master Orchestrator", "Autonomous Multi-Agent Routing", master_orchestrator is not None),
        ("z1", "Z1 Alpha", "Files & Vision Intelligence", getattr(master_orchestrator, "z1", None) is not None),
        ("z2", "Z2 Bravo", "Autonomous Deep Web & Market Research", getattr(master_orchestrator, "z2", None) is not None),
        ("z3", "Z3 Echo", "Enterprise SQL & Predictive Analytics", getattr(master_orchestrator, "z3", None) is not None),
        ("z4", "Z4 Nexus", "Autonomous Software Engineering", getattr(master_orchestrator, "z4", None) is not None),
        ("z5", "Z5 Chronos", "Cron Scheduler & Morning Briefings", getattr(master_orchestrator, "z5", None) is not None),
        ("z6", "Z6 Hermes", "Meeting Intelligence & Voice", getattr(master_orchestrator, "z6", None) is not None),
        ("z7", "Z7 Visionary", "Pan-India Pitch Decks & DPR Studio", getattr(master_orchestrator, "z7", None) is not None),
        ("z8", "Z8 Apex", "Contract & Legal Compliance", getattr(master_orchestrator, "z8", None) is not None),
        ("z9", "Z9 Cortex", "Episodic Memory & Contradiction Graph", getattr(master_orchestrator, "z9", None) is not None),
        ("z10", "Z10 Matrix", "Multimodal Logistics & Supply Chain", getattr(master_orchestrator, "z10", None) is not None),
        ("z11", "Z11 Pragati", "Public Policy & Statutory Incentives", getattr(master_orchestrator, "z11", None) is not None),
        ("z12", "Z12 Athena", "HR Workforce & Payroll", getattr(master_orchestrator, "z12", None) is not None),
        ("z13", "Z13 Quantum", "Commodity Pricing & Mandi", getattr(master_orchestrator, "z13", None) is not None),
        ("z14", "Z14 Horizon", "Cross-Border FX, Customs & CBAM", getattr(master_orchestrator, "z14", None) is not None),
        ("z15", "Z15 Sovereign", "Cyber Defense & CTI", getattr(master_orchestrator, "z15", None) is not None),
        ("z16", "Z16 Omni", "Geospatial & Satellite Vision", getattr(master_orchestrator, "z16", None) is not None),
        ("z17", "Z17 Apex-Global", "PE/M&A Valuation & SEC Filings", getattr(master_orchestrator, "z17", None) is not None),
        ("z18", "Z18 Vanguard", "SEO, AEO & GEO Auditor", getattr(master_orchestrator, "z18", None) is not None),
        ("y1", "Y1 Annapurna", "Agri-Science & Soil Chemistry", getattr(master_orchestrator, "y1", None) is not None),
        ("y2", "Y2 Urja", "Green Energy & Carbon PPA", getattr(master_orchestrator, "y2", None) is not None),
        ("y3", "Y3 Sanjeevani", "Epidemiology & Pharma Cold-Chain", getattr(master_orchestrator, "y3", None) is not None),
        ("y4", "Y4 Vishwakarma", "EPC EVM & Zone-V Infra", getattr(master_orchestrator, "y4", None) is not None),
        ("y5", "Y5 Chanakya", "Geopolitics & Sanctions OSINT", getattr(master_orchestrator, "y5", None) is not None),
        ("sentinel", "Z Sentinel", "Security, PII & Fact Grounding", z_sentinel_agent is not None),
        ("mission", "Mission Control", "Multi-Milestone Autonomous Execution", hasattr(master_orchestrator, "stream_execution")),
        ("cross_swarm", "Cross-Swarm Loop", "Cascading Multi-Agent Event Loop", hasattr(master_orchestrator, "stream_execution")),
        ("swarm", "Tri-Agent Swarm Symphony", "Cross-Domain Collaborative Synthesis", hasattr(master_orchestrator, "stream_execution")),
    ]

    active_agents: List[Dict[str, Any]] = []
    for agent_id, agent_name, agent_type, is_initialized in agent_specs:
        if agent_id in quarantined_agents or agent_name in quarantined_agents:
            agent_status = "QUARANTINED"
        elif not is_initialized:
            agent_status = "OFFLINE"
        elif not llm_available:
            agent_status = "DEGRADED"
        else:
            agent_status = "ONLINE"
        active_agents.append({
            "id": agent_id,
            "name": agent_name,
            "status": agent_status,
            "type": agent_type,
        })

    health_penalty = quarantined * 15.0 + (0.0 if pg_connected else 30.0) + (0.0 if llm_available else 10.0)
    computed_health = round(max(0.0, 100.0 - health_penalty), 1)
    overall_operational = pg_connected and quarantined == 0 and llm_available

    pg_payload: Dict[str, Any] = {
        "status": "CONNECTED" if pg_connected else "DISCONNECTED",
        "documents": doc_count,
        "chunks": chunk_count,
        "logs": log_count,
    }
    if pg_error:
        pg_payload["error"] = pg_error

    return {
        "status": "OPERATIONAL" if overall_operational else "DEGRADED",
        "watchdog_health_score": computed_health,
        "active_model": llm_brain.model_name,
        "llm_readiness": {
            "available": llm_available,
            "active_model": llm_brain.model_name,
            "providers": {
                "openai": openai_ready,
                "gemini": gemini_ready,
            },
        },
        "active_agents": active_agents,
        "database": {
            "postgresql": pg_payload,
            "sqlite_warehouse": db_health,
        },
        "storage": {
            "uploads_count": len(upload_files),
            "uploads_size_mb": upload_size_mb,
            "generated_reports_count": len(gen_files),
            "generated_size_mb": gen_size_mb,
        },
    }

@router.post("/audit/{document_id}", dependencies=[Depends(_require_api_key)])
def audit_document(document_id: str, db: Session = Depends(get_db)):
    """Run Smart Spreadsheet Audit on tabular files (XLSX, CSV)"""
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Document UUID")

    doc = db.query(Document).filter(Document.id == doc_uuid).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = Path(doc.file_path)
    from axomai.agents.z1_alpha.tools.code_interpreter import data_engine
    return data_engine.audit_spreadsheet(file_path)

@router.get("/download/generated/{filename}", dependencies=[Depends(_require_api_key)])
def download_generated_file(filename: str):
    """Serve a newly generated file as an attachment download"""
    safe_filename = _sanitize_filename(filename)
    file_path = _find_safe_file_in_dir(GENERATED_DIR, safe_filename)
    if not file_path:
        raise HTTPException(status_code=404, detail="Generated file not found")
    safe_filename = file_path.name
    guessed_type, _ = mimetypes.guess_type(str(file_path))
    media_type = guessed_type or "application/octet-stream"
    return FileResponse(
        file_path,
        media_type=media_type,
        filename=safe_filename,
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'}
    )

@router.get("/download/vault/{filename}", dependencies=[Depends(_require_api_key)])
def download_vault_file(filename: str, db: Session = Depends(get_db)):
    """Serve an uploaded or autonomously saved vault file as an attachment download"""
    safe_filename = _sanitize_filename(filename)
    file_path = _find_safe_file_in_dir(UPLOAD_DIR, safe_filename)

    if not file_path:
        # Check database by filename
        doc = db.query(Document).filter(Document.filename == safe_filename).first()
        if doc and Path(doc.file_path).exists():
            file_path = Path(doc.file_path)
            safe_filename = file_path.name
        else:
            raise HTTPException(status_code=404, detail=f"Vault document '{safe_filename}' not found")
    else:
        safe_filename = file_path.name

    ext = file_path.suffix.lower()
    mime_map = {
        ".pdf": "application/pdf",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xls": "application/vnd.ms-excel",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".doc": "application/msword",
        ".csv": "text/csv",
        ".txt": "text/plain",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg"
    }
    media_type = mime_map.get(ext, "application/octet-stream")
    return FileResponse(
        file_path,
        media_type=media_type,
        filename=safe_filename,
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'}
    )

@router.post("/query-multi", dependencies=[Depends(_require_api_key)])
def query_multiple_documents(req: MultiQueryRequest, db: Session = Depends(get_db)):
    """Execute cross-document comparison and synthesis across multiple files"""
    if not req.document_ids:
        raise HTTPException(status_code=400, detail="No document IDs provided for comparison")

    file_paths = []
    for doc_id_str in req.document_ids:
        try:
            doc_uuid = uuid.UUID(doc_id_str)
            doc = db.query(Document).filter(Document.id == doc_uuid).first()
            if doc and Path(doc.file_path).exists():
                file_paths.append(doc.file_path)
        except ValueError:
            continue

    if not file_paths:
        raise HTTPException(status_code=404, detail="No matching document files found")

    result = agent.query_multi(
        question=req.query,
        file_paths=file_paths,
        session_id=req.session_id
    )

    return result

@router.get("/logs", dependencies=[Depends(_require_api_key)])
def get_task_logs(limit: int = 20, db: Session = Depends(get_db)):
    """Retrieve recent agent task logs and citations from PostgreSQL"""
    logs = db.query(AgentTaskLog).order_by(desc(AgentTaskLog.created_at)).limit(limit).all()
    results = []
    for l in logs:
        results.append({
            "id": l.id,
            "session_id": l.session_id,
            "document_id": str(l.document_id) if l.document_id else None,
            "task_type": l.task_type,
            "user_query": l.user_query,
            "tools_used": l.tools_used or [],
            "evidence": l.evidence or [],
            "response": l.response,
            "created_at": l.created_at.isoformat() if l.created_at else None
        })
    return results

@router.post("/cleanup-all", dependencies=[Depends(_require_admin_key)])
def cleanup_all_session_data(
    confirm_token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: None = Depends(_require_admin_key),
):
    """
    Purges all documents, chunks, task logs, and temporary uploaded files
    so database is 100% clean and zero storage is wasted on refresh.
    """
    if confirm_token != "CONFIRM_CLEANUP_ALL":
        raise HTTPException(
            status_code=400,
            detail="Explicit confirmation required: pass confirm_token=CONFIRM_CLEANUP_ALL",
        )
    try:
        db.query(DocumentChunk).delete()
        db.query(AgentTaskLog).delete()
        db.query(AgentSession).delete()
        docs = db.query(Document).all()
        for d in docs:
            try:
                fp = Path(d.file_path)
                if fp.exists() and UPLOAD_DIR in fp.parents:
                    fp.unlink()
            except Exception as exc:
                logger.warning("Failed deleting upload file %s during cleanup_all: %s", d.file_path, exc)
        db.query(Document).delete()
        db.commit()

        # Also purge any orphaned files in upload and generated directories
        for f in UPLOAD_DIR.glob("*"):
            if f.is_file():
                try:
                    f.unlink()
                except Exception as exc:
                    logger.warning("Failed deleting orphaned upload file %s: %s", f, exc)

        for f in GENERATED_DIR.glob("*"):
            if f.is_file():
                try:
                    f.unlink()
                except Exception as exc:
                    logger.warning("Failed deleting orphaned generated file %s: %s", f, exc)

        return {"success": True, "message": "All session documents and temporary files purged successfully."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Cleanup failed: {str(e)}")

@router.delete("/documents/{document_id}", dependencies=[Depends(_require_api_key)])
def delete_document(
    document_id: str,
    db: Session = Depends(get_db),
    _: None = Depends(_require_api_key),
):
    """Delete a document and its chunks from PostgreSQL"""
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Document UUID")

    doc = db.query(Document).filter(Document.id == doc_uuid).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = Path(doc.file_path)
    db.delete(doc)
    db.commit()

    if file_path.exists() and UPLOAD_DIR in file_path.parents:
        try:
            file_path.unlink()
        except Exception as exc:
            logger.warning("Failed deleting file %s during delete_document: %s", file_path, exc)

    return {"success": True, "deleted_id": document_id}

# --- PHASE 2: MODEL SWITCHING (GPT-4o vs GEMINI 2.0 FLASH) ---
class ModelSwitchRequest(BaseModel):
    model_name: str

@router.get("/settings/model", dependencies=[Depends(_require_api_key)])
def get_active_model():
    """Retrieve current active reasoning model and list available options"""
    return {
        "active_model": llm_brain.model_name,
        "available_models": [
            {"id": "gpt-4o-mini", "name": "OpenAI GPT-4o-mini", "tag": "Fast & Economical"},
            {"id": "gpt-4o", "name": "OpenAI GPT-4o", "tag": "High Precision & Multimodal Vision"},
            {"id": "gemini-2.0-flash", "name": "Google Gemini 2.0 Flash", "tag": "Ultra-Fast & Low Latency"},
            {"id": "gemini-1.5-flash", "name": "Google Gemini 1.5 Flash", "tag": "Long Context Window"}
        ]
    }

@router.post("/settings/model", dependencies=[Depends(_require_api_key)])
def switch_active_model(
    req: ModelSwitchRequest,
    _: None = Depends(_require_api_key),
):
    """Switch active LLM brain model"""
    llm_brain.set_model(req.model_name)
    return {
        "success": True,
        "active_model": llm_brain.model_name
    }

# --- PHASE 3: NATIVE ASSAMESE (অসমীয়া) TRANSLATION ENGINE ---
class TranslateRequest(BaseModel):
    text: str

@router.post("/translate/assamese", dependencies=[Depends(_require_api_key)])
def translate_to_assamese(req: TranslateRequest):
    """Translates any response or analysis into sovereign Assamese using Xetu engine"""
    if not req.text.strip():
        return {"success": True, "translated_text": ""}
    return xetu_translator.translate_english_to_assamese(req.text)

# --- PHASE 4: REPORT EXPORT (MARKDOWN / HTML) ---
class ExportReportRequest(BaseModel):
    document_title: str
    messages: List[Dict[str, Any]]
    format: str = "markdown"

@router.post("/export/report", dependencies=[Depends(_require_api_key)])
def export_intelligence_report(req: ExportReportRequest):
    """Generates a downloadable structured intelligence report"""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    
    if req.format == "html":
        safe_title = html.escape(req.document_title)
        html_rows = ""
        for m in req.messages:
            role = m.get("role", "assistant")
            content = html.escape(str(m.get("content", ""))).replace("\n", "<br>")
            if role == "user":
                html_rows += f"""
                <div style="background:#f0fdf4; border-left:4px solid #10b981; padding:12px 16px; margin:16px 0; border-radius:6px;">
                    <strong style="color:#047857; font-size:12px; text-transform:uppercase;">User Query</strong>
                    <div style="margin-top:6px; font-size:14px; color:#1f2937;">{content}</div>
                </div>
                """
            else:
                html_rows += f"""
                <div style="background:#f8fafc; border-left:4px solid #0891b2; padding:16px; margin:16px 0; border-radius:6px;">
                    <strong style="color:#0891b2; font-size:12px; text-transform:uppercase;">Z1 Alpha Grounded Intelligence</strong>
                    <div style="margin-top:6px; font-size:14px; color:#334155; line-height:1.6;">{content}</div>
                </div>
                """
        
        full_html = f"""<!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <title>Z1 Alpha Intelligence Report — {safe_title}</title>
            <style>
                body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; max-width:850px; margin:30px auto; padding:20px; color:#1e293b; }}
                h1 {{ color:#0e7490; margin-bottom:4px; font-size:24px; }}
                .meta {{ color:#64748b; font-size:13px; margin-bottom:24px; }}
                hr {{ border:0; border-top:1px solid #e2e8f0; margin:20px 0; }}
            </style>
        </head>
        <body>
            <h1>AxomAI AGI — Z1 Alpha Intelligence Report</h1>
            <div class="meta">Target Document: <strong>{safe_title}</strong> | Generated At: {timestamp}</div>
            <hr>
            {html_rows}
            <hr>
            <div style="font-size:11px; color:#94a3b8; text-align:center;">Generated by AxomAI AGI • Z1 Alpha Autonomous Intelligence Engine</div>
        </body>
        </html>"""
        return Response(
            content=full_html,
            media_type="text/html",
            headers={"Content-Disposition": f"attachment; filename=Z1_Alpha_Report_{uuid.uuid4().hex[:6]}.html"}
        )
    elif req.format == "pdf":
        import io
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

        buf = io.BytesIO()
        doc_pdf = SimpleDocTemplate(buf, pagesize=A4, title=req.document_title)
        styles = getSampleStyleSheet()
        story = [
            Paragraph(f"<b>AxomAI — Intelligence Report</b>", styles["Title"]),
            Paragraph(f"Target: {html.escape(req.document_title)} | {timestamp}", styles["Normal"]),
            Spacer(1, 12),
        ]
        for m in req.messages:
            role_lbl = "User Query" if m.get("role") == "user" else "AxomAI Grounded Intelligence"
            body_html = html.escape(str(m.get("content", ""))).replace("\n", "<br/>")
            story.append(Paragraph(f"<b>{role_lbl}</b>", styles["Heading3"]))
            story.append(Paragraph(body_html, styles["Normal"]))
            story.append(Spacer(1, 10))
        doc_pdf.build(story)
        return Response(
            content=buf.getvalue(),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=AxomAI_Report_{uuid.uuid4().hex[:6]}.pdf"},
        )
    else:
        # Markdown
        md_text = f"# AxomAI AGI — Z1 Alpha Intelligence Report\n\n"
        md_text += f"- **Target:** {req.document_title}\n"
        md_text += f"- **Generated At:** {timestamp}\n"
        md_text += f"- **Platform:** AxomAI AGI (Z1 Alpha)\n\n---\n\n"
        for m in req.messages:
            role_title = "User Query" if m.get("role") == "user" else "Z1 Alpha Grounded Intelligence"
            md_text += f"### 📌 {role_title}\n\n{m.get('content', '')}\n\n---\n\n"
        md_text += "\n*Generated automatically by AxomAI AGI Autonomous Intelligence Vault.*\n"
        return Response(
            content=md_text,
            media_type="text/markdown",
            headers={"Content-Disposition": f"attachment; filename=Z1_Alpha_Report_{uuid.uuid4().hex[:6]}.md"}
        )

@router.get("/memory/telemetry", dependencies=[Depends(_require_api_key)])
def get_memory_telemetry():
    """Returns 4-tier cognitive memory architecture telemetry."""
    return unified_memory_hub.get_memory_telemetry()

@router.get("/memory/search", dependencies=[Depends(_require_api_key)])
def search_memory(query: str = Query(..., min_length=2)):
    """Searches across episodic experiences and semantic knowledge graph."""
    brief = unified_memory_hub.synthesize_cognitive_brief(query)
    return brief

@router.post("/evolution/trigger-learn", dependencies=[Depends(_require_api_key)])
def trigger_autonomous_learning(topic: Optional[str] = None):
    """Triggers an autonomous internet self-learning and memory consolidation cycle."""
    cycle_res = continuous_learner.run_learning_cycle(custom_topic=topic)
    return cycle_res

@router.get("/supervision/watchdog", dependencies=[Depends(_require_api_key)])
def get_watchdog_telemetry():
    """Returns real-time agent watchdog and circuit breaker status."""
    return agent_watchdog.get_telemetry()

@router.get("/proactive/pulse", dependencies=[Depends(_require_api_key)])
def get_proactive_pulse():
    """Returns heartbeat pulse telemetry and active inner monologue stream."""
    return heartbeat_daemon.get_heartbeat_telemetry()

@router.post("/proactive/pulse", dependencies=[Depends(_require_api_key)])
def trigger_proactive_pulse():
    """Manually triggers a cognitive pulse to evaluate environmental signals."""
    return heartbeat_daemon.trigger_pulse()

@router.get("/metamorphosis/telemetry", dependencies=[Depends(_require_api_key)])
def get_metamorphosis_telemetry():
    """Returns code profiler and hot patcher telemetry."""
    return {
        "profiler": code_profiler.get_profiler_telemetry(),
        "patcher": self_patcher.get_patch_telemetry()
    }

@router.post("/swarm/consensus", dependencies=[Depends(_require_api_key)])
def execute_swarm_consensus(domains: Optional[List[str]] = None, query: str = "Multi-domain sovereign audit"):
    """Spawns an ephemeral swarm cluster, computes consensus, and purges clones."""
    doms = domains or ["energy", "logistics", "fx_hedging"]
    return swarm_consensus.execute_swarm_mission(doms, query)

@router.get("/agency/vitals", dependencies=[Depends(_require_api_key)])
async def get_agency_vitals():
    """Returns host system hardware vitals and cache status."""
    vitals = action_runner.get_system_vitals(token_id=capability_guard.master_token)
    return vitals

# =========================================================================
# AGI Evaluation Engine & Regression Detection Endpoints
# =========================================================================

@router.post("/evaluation/run", dependencies=[Depends(_require_api_key)])
def run_evaluation_benchmark(version: str = "v3.1.0-candidate"):
    """
    Executes standardized AGI benchmark suite across 6 core pillars,
    evaluates against historical baseline, and returns promotion/rollback verdict.
    """
    harness = EvaluationHarness()
    scorecard = harness.run_benchmark(orchestrator=master_orchestrator, version_tag=version)
    detector = RegressionDetector()
    verdict = detector.compare_and_decide(scorecard)
    return {
        "scorecard": scorecard,
        "verdict": verdict
    }

@router.get("/evaluation/history", dependencies=[Depends(_require_api_key)])
async def get_evaluation_history():
    """Returns historical benchmark run records and trajectories."""
    detector = RegressionDetector()
    return {
        "history": detector.load_history(),
        "latest_baseline": detector.get_latest_baseline()
    }

# =========================================================================
# Autonomous Background Heartbeat Daemon Controls
# =========================================================================

@router.post("/proactive/heartbeat/daemon/start", dependencies=[Depends(_require_api_key)])
async def start_heartbeat_daemon(interval_seconds: float = 60.0):
    """Starts the autonomous cognitive pulse background thread."""
    started = heartbeat_daemon.start_daemon(tick_interval_seconds=interval_seconds)
    return {
        "status": "DAEMON_RUNNING" if started else "START_FAILED",
        "tick_interval_seconds": interval_seconds,
        "thread_alive": heartbeat_daemon.is_running()
    }

@router.post("/proactive/heartbeat/daemon/stop", dependencies=[Depends(_require_api_key)])
async def stop_heartbeat_daemon():
    """Stops the autonomous cognitive pulse background thread."""
    stopped = heartbeat_daemon.stop_daemon()
    return {
        "status": "DAEMON_STOPPED" if stopped else "STOP_FAILED",
        "thread_alive": heartbeat_daemon.is_running()
    }

@router.get("/proactive/radar", dependencies=[Depends(_require_api_key)])
async def get_perception_radar_scan():
    """Scans the real local environment and returns high-fidelity signals."""
    signals = perception_radar.scan_environment()
    return {
        "signals_count": len(signals),
        "signals": signals,
        "last_observation": perception_radar.last_observation
    }

# =========================================================================
# Capability Token & RBAC Supervision Endpoints
# =========================================================================

@router.get("/supervision/capabilities", dependencies=[Depends(_require_api_key)])
async def get_capability_supervision_telemetry():
    """Returns RBAC audit logs and active token status."""
    return {
        "audit_log": capability_guard.get_security_audit_log(),
        "master_token_active": bool(capability_guard.master_token),
        "janitor_token_active": bool(capability_guard.janitor_token)
    }

# =========================================================================
# Cognitive Core & Introspective Self-Model Endpoints
# =========================================================================

@router.get("/cognition/state", dependencies=[Depends(_require_api_key)])
async def get_cognitive_state():
    """Returns complete state across Self-Model, World-Model, Beliefs, and Capabilities."""
    return cognitive_core.get_cognitive_status()


@router.get("/cognition/agi-telemetry", dependencies=[Depends(_require_api_key)])
async def get_agi_telemetry():
    """Returns live calibration, SFT/DPO trajectory flywheel, and mission budget governance telemetry."""
    from axomai.learning.prediction_engine import prediction_engine
    from axomai.learning.trajectory_collector import trajectory_collector

    return {
        "calibration": prediction_engine.get_calibration_report(),
        "trajectory_flywheel": trajectory_collector.get_stats(),
        "budget_governance": sovereign_governor.check_mission_budget(),
    }


@router.get("/learning/dpo-readiness", dependencies=[Depends(_require_api_key)])
async def get_dpo_readiness() -> Dict[str, Any]:
    """Returns DPO/SFT trajectory mining readiness and dataset statistics."""
    try:
        from axomai.learning.dpo_trainer_prep import dpo_trainer_prep
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"DPO trainer prep module unavailable: {exc}",
        ) from exc
    return dpo_trainer_prep.get_training_readiness()

@router.post("/cognition/deliberate", dependencies=[Depends(_require_api_key)])
async def trigger_cognitive_deliberation():
    """Executes a full cognitive deliberation cycle: observe -> model -> deliberate goals."""
    return cognitive_core.deliberate_and_act()

@router.post("/cognition/acquire-capability", dependencies=[Depends(_require_api_key)])
def acquire_new_capability(
    name: str,
    category: str,
    description: str,
    code: str,
    test_input: Dict[str, Any],
    expected_output: Any,
    _: None = Depends(_require_api_key),
):
    """Dynamically compiles, sandboxes, verifies and registers a newly acquired capability."""
    if os.getenv("AXOMAI_ALLOW_UNSAFE_CODE_EXEC") != "true":
        raise HTTPException(
            status_code=403,
            detail="Dynamic capability code execution is disabled. Set AXOMAI_ALLOW_UNSAFE_CODE_EXEC=true to enable."
        )
    res = capability_acquisition_engine.acquire_capability(
        capability_name=name,
        category=category,
        description=description,
        python_code=code,
        test_inputs=[test_input],
        expected_outputs=[expected_output]
    )
    return res

# =========================================================================
# Autonomous Evolution & Active Research Endpoints
# =========================================================================

@router.post("/evolution/run-cycle", dependencies=[Depends(_require_api_key)])
def trigger_self_evolution_cycle():
    """Triggers an autonomous self-evolution cycle with benchmark validation and rollback guard."""
    return evolution_manager.run_self_evolution_cycle()

@router.post("/evolution/active-research", dependencies=[Depends(_require_api_key)])
def execute_active_research(topic: str = Query(..., min_length=2)):
    """Conducts autonomous multi-question research on an unknown topic and updates knowledge base."""
    return active_researcher.conduct_active_research(topic)

# =========================================================================
# Sovereign Apex Command, Relentless Execution & War-Gaming Endpoints
# =========================================================================

@router.post("/sovereignty/relentless-execute", dependencies=[Depends(_require_api_key)])
def execute_relentless_mission(goal: str, payload: Optional[Dict[str, Any]] = None):
    """
    Executes a mission using the 'Never-Give-Up' protocol: multi-path adaptation,
    dynamic capability synthesis, and self-healing until 100% accomplished.
    """
    res = relentless_executor.execute_relentlessly(mission_goal=goal, context_payload=payload)
    return res

@router.post("/sovereignty/war-game", dependencies=[Depends(_require_api_key)])
def simulate_war_game(strategic_goal: str, num_scenarios: int = 5, horizon_days: int = 30):
    """
    Runs Monte Carlo counterfactual simulations across the World Model to select
    the optimal, battle-tested strategic trajectory.
    """
    res = war_game_simulator.simulate_strategic_futures(
        strategic_goal=strategic_goal,
        num_scenarios=num_scenarios,
        target_horizon_days=horizon_days
    )
    return res

@router.post("/sovereignty/micro-swarm", dependencies=[Depends(_require_api_key)])
def dispatch_micro_swarm(
    mission_title: str,
    target_count: int = 6,
    slices: Optional[List[Dict[str, Any]]] = None,
):
    """
    Deploys an ephemeral army of micro-workers, aggregates consensus, logs to memory,
    and purges all workers from RAM.
    """
    if slices:
        target_slices = slices
    else:
        title_l = mission_title.lower()
        domains = []
        if any(k in title_l for k in ("energy", "grid", "solar", "power")):
            domains.append("energy")
        if any(k in title_l for k in ("logistics", "transport", "cargo", "supply", "tea")):
            domains.append("logistics")
        if any(k in title_l for k in ("fx", "currency", "hedge", "forex", "export")):
            domains.append("fx_hedging")
        if not domains:
            domains = ["energy", "logistics", "fx_hedging"]

        target_slices = []
        for i in range(max(1, target_count)):
            d = domains[i % len(domains)]
            if d == "energy":
                target_slices.append({"domain": "energy", "capacity_kw": 250.0 + i * 50.0, "mission": mission_title})
            elif d == "logistics":
                target_slices.append({"domain": "logistics", "distance_km": 600.0 + i * 150.0, "mission": mission_title})
            else:
                target_slices.append({"domain": "fx_hedging", "spot_fx": 85.0 + i * 0.5, "mission": mission_title})

    res = micro_swarm_commander.dispatch_micro_swarm_army(
        mission_title=mission_title,
        target_slices=target_slices,
    )
    return res

@router.get("/sovereignty/telemetry", dependencies=[Depends(_require_api_key)])
async def get_sovereign_telemetry():
    """Returns deep telemetry across Sovereign Governor, Immunity Shield, Relentless Executor, and Micro-Swarm."""
    return {
        "sovereign_governor": sovereign_governor.get_sovereignty_status(),
        "immunity_shield": immunity_guard.get_immunity_telemetry(),
        "relentless_executor": {
            "missions_executed_count": len(relentless_executor.execution_audit_log),
            "recent_missions": relentless_executor.execution_audit_log[-3:]
        },
        "war_game_simulator": {
            "simulations_count": len(war_game_simulator.simulation_archive),
            "recent_wargames": war_game_simulator.get_wargame_history()[-3:]
        },
        "micro_swarm_commander": {
            "campaigns_count": len(micro_swarm_commander.swarm_campaigns),
            "recent_campaigns": micro_swarm_commander.get_campaign_history()[-3:]
        }
    }

# =========================================================================
# Autonomous Web Operator & Digital RPA Endpoints
# =========================================================================

@router.post("/web-operator/navigate", dependencies=[Depends(_require_api_key)])
def web_navigate_and_inspect(url: str = Query(..., min_length=4)):
    """Navigates to URL, parses DOM elements and forms, and checks for 2FA gates."""
    return browser_navigator.navigate_and_inspect(url)

@router.post("/web-operator/fill-form", dependencies=[Depends(_require_api_key)])
def web_fill_and_submit_form(
    target_url: str,
    action_url: str,
    form_fields: Dict[str, Any],
    method: str = "POST",
    approved: bool = False,
    _: None = Depends(_require_api_key),
):
    """Autonomously fills and submits form fields to a verified action endpoint."""
    return browser_navigator.fill_and_submit_form(
        target_url=target_url,
        action_url=action_url,
        form_fields=form_fields,
        method=method,
        approved=approved,
    )

@router.post("/web-operator/download-document", dependencies=[Depends(_require_api_key)])
def web_download_document(download_url: str, filename: Optional[str] = None):
    """Autonomously downloads a document or data file into storage/downloads/."""
    return browser_navigator.download_document_artifact(download_url=download_url, filename_hint=filename)

@router.get("/web-operator/vault", dependencies=[Depends(_require_api_key)])
async def web_vault_list_credentials():
    """Lists authorized web credentials with secrets strictly masked."""
    return {
        "registered_services": credential_vault.list_services_masked(),
        "audit_trail": credential_vault.get_audit_trail()
    }

@router.post("/web-operator/vault/store", dependencies=[Depends(_require_api_key)])
def web_vault_store_credential(
    service_id: str,
    service_name: str,
    username: str,
    secret: str,
    metadata: Optional[Dict[str, Any]] = None,
    _: None = Depends(_require_api_key),
):
    """Encrypts and stores authorized service credentials in local sovereign vault."""
    return credential_vault.store_credential(
        service_id=service_id,
        service_name=service_name,
        username=username,
        secret=secret,
        metadata=metadata
    )

@router.get("/web-operator/gate/pending", dependencies=[Depends(_require_api_key)])
async def web_gate_get_pending():
    """Returns pending human-in-the-loop security/2FA gates requiring user approval."""
    return {
        "pending_gates": security_gate_protocol.get_pending_gates()
    }

@router.post("/web-operator/gate/approve", dependencies=[Depends(_require_api_key)])
async def web_gate_approve_and_resume(
    gate_id: str,
    otp_token: Optional[str] = None,
    _: None = Depends(_require_api_key),
):
    """Approves a human-in-the-loop gate and resumes autonomous AGI execution."""
    return security_gate_protocol.approve_and_resume_gate(gate_id=gate_id, auth_token_or_confirmation=otp_token)

@router.post("/web-operator/multi-tab-scrape", dependencies=[Depends(_require_api_key)])
def web_multi_tab_scrape(
    mission_title: str = "Cross-Portal Data Extraction",
    portals: Optional[List[Dict[str, str]]] = None
):
    """Coordinates parallel multi-tab scraping and document aggregation across portals."""
    default_portals = portals or [
        {"name": "APDCL Power Utility Portal", "url": "https://www.apdcl.org/"},
        {"name": "Assam State Government Portal", "url": "https://assam.gov.in/"},
        {"name": "Assam Water Resources Department", "url": "https://waterresources.assam.gov.in/"}
    ]
    return multi_tab_swarm_coordinator.execute_multi_portal_scrape(
        mission_title=mission_title,
        target_portals=default_portals
    )


@router.get("/voice/audio/{filename}")
def get_hermes_voice_audio(filename: str):
    """Serves synthesized Z6 Hermes MP3 audio files with path-traversal protection."""
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name.endswith(".mp3"):
        raise HTTPException(status_code=400, detail="Invalid audio filename")
    audio_path = (settings.STORAGE_DIR / "audio" / safe_name).resolve()
    audio_root = (settings.STORAGE_DIR / "audio").resolve()
    if not audio_path.is_relative_to(audio_root) or not audio_path.exists():
        raise HTTPException(status_code=404, detail="Audio file not found")
    return FileResponse(path=str(audio_path), media_type="audio/mpeg", filename=safe_name)


@router.post("/voice/synthesize", dependencies=[Depends(_require_api_key)])
def synthesize_hermes_voice(text: str = Query(..., min_length=1), language: str = Query("en")):
    """Synthesizes a Z6 Hermes voice script and MP3 audio file."""
    from axomai.agents.z6_hermes.tools.voice_processor import voice_processor
    return voice_processor.prepare_speech_script(text=text, language=language, synthesize_audio=True)


@router.get("/chronos/jobs", dependencies=[Depends(_require_api_key)])
def list_chronos_jobs():
    """Lists all Z5 Chronos scheduled background jobs."""
    from axomai.agents.z5_chronos.tools.task_scheduler import task_scheduler
    return {"jobs": task_scheduler.list_jobs()}


@router.post("/chronos/jobs/{job_id}/trigger", dependencies=[Depends(_require_api_key)])
def trigger_chronos_job(job_id: str):
    """Triggers a Z5 Chronos job immediately via the orchestrator executor."""
    from axomai.agents.z5_chronos.tools.task_scheduler import task_scheduler
    job = task_scheduler.trigger_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Chronos job '{job_id}' not found")
    return {"status": "TRIGGERED", "job": job}




