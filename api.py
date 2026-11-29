"""
OmniDoc-RAG API (FastAPI).

  GET  /api/health       {"status", "ready"}  (public, reveals nothing about the setup)
  GET  /api/subjects     subjects grouped by category, with sample questions
  POST /api/chat         Server-Sent Events: status, sources, token, followups, error, done
  GET  /api/admin/status detailed diagnostics, only when ADMIN_TOKEN is set and sent as x-admin-token
  /                      the React app built by Vite (frontend/dist)

The API key and model names live on the server only. Nothing in a public response mentions them.
"""
import asyncio
import json
import logging
import os
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Literal, Optional

from dotenv import load_dotenv

load_dotenv()

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.api.security import RateLimiter, client_ip
from src.llm.llm_client import list_engines, list_models, verify_key
from src.rag.pipeline import run_chat
from src.retrieval.retriever import dense_available, warm_up, _DENSE_STATE
from src.utils.helpers import (
    SIDEBAR_CATEGORIES,
    SUBJECT_METADATA,
    SUBJECT_SAMPLE_QUESTIONS,
    get_nvidia_api_key,
    load_app_config,
)
from src.vectordb.vector_store import get_subject_counts

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("omnidoc.api")

CONFIG = load_app_config()
VERSION = CONFIG.get("app", {}).get("version", "3.0.0")
ROOT = Path(__file__).resolve().parent
DIST = ROOT / "frontend" / "dist"

limiter = RateLimiter(limit=int((CONFIG.get("limits") or {}).get("requests_per_minute", 30)), window=60.0)


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #
class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    subject: str = Field(default="All Subjects", max_length=120)
    history: List[HistoryItem] = Field(default_factory=list, max_length=24)
    engine: Optional[str] = Field(default=None, max_length=120, description="Optional model profile; the server default is used when omitted")
    strict: Optional[bool] = Field(default=None, description="Optional; defaults to features.notes_only in config.yaml")


# --------------------------------------------------------------------------- #
# App lifecycle
# --------------------------------------------------------------------------- #
@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        import torch
        torch.set_num_threads(1)
        torch.set_grad_enabled(False)
    except Exception:
        pass
    # Warm the vector DB and embedding model without delaying the port binding.
    threading.Thread(target=warm_up, name="warm-up", daemon=True).start()
    if not get_nvidia_api_key():
        log.warning("NVIDIA_API_KEY is not set. Questions cannot be answered until it is added to .env or the host's environment.")
    log.info("OmniDoc-RAG API %s ready", VERSION)
    yield


_docs = os.getenv("ENABLE_DOCS", "").lower() in ("1", "true", "yes")
app = FastAPI(title="OmniDoc-RAG API", description="Study assistant built from course notes", version=VERSION,
              lifespan=lifespan, docs_url="/docs" if _docs else None, redoc_url=None,
              openapi_url="/openapi.json" if _docs else None)

_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Content-Type", "x-admin-token"])


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _category_label(label: str) -> str:
    """'🤖 AI & Data Science' -> 'AI & Data Science'."""
    return re.sub(r"^[^\w]+", "", label).strip()


def _sse(event: Dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


async def _pump(generator, request: Request) -> AsyncGenerator[Optional[Dict[str, Any]], None]:
    """
    Run the (blocking) pipeline generator in a worker thread and forward events as they happen.
    Yields None every ~10 s as a heartbeat so proxies do not close an idle connection.
    """
    loop = asyncio.get_running_loop()
    queue: "asyncio.Queue[Any]" = asyncio.Queue()
    stop = threading.Event()
    end = object()

    def put(item: Any) -> None:
        try:
            loop.call_soon_threadsafe(queue.put_nowait, item)
        except RuntimeError:  # loop already closed
            pass

    def worker() -> None:
        try:
            for event in generator:
                if stop.is_set():
                    break
                put(event)
        except Exception:
            log.exception("Pipeline crashed")
            put({"type": "error", "code": "internal", "message": "Something went wrong while answering. Try again."})
            put({"type": "done", "ms": 0, "answered": False, "reason": "error"})
        finally:
            try:
                generator.close()
            except Exception:
                pass
            put(end)

    threading.Thread(target=worker, name="chat-worker", daemon=True).start()
    try:
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=10)
            except asyncio.TimeoutError:
                if await request.is_disconnected():
                    break
                yield None
                continue
            if item is end:
                break
            yield item
    finally:
        stop.set()


# --------------------------------------------------------------------------- #
# API routes
# --------------------------------------------------------------------------- #
@app.get("/api/health", tags=["System"])
async def health() -> Dict[str, Any]:
    """Public and deliberately boring: the interface only needs to know if answers can be produced."""
    return {"status": "ok", "ready": bool(get_nvidia_api_key())}


@app.get("/api/admin/status", tags=["Admin"], include_in_schema=False)
async def admin_status(request: Request) -> JSONResponse:
    """Owner diagnostics (chunk count, models, search mode). Disabled unless ADMIN_TOKEN is set."""
    expected = os.getenv("ADMIN_TOKEN", "").strip()
    if not expected or request.headers.get("x-admin-token", "") != expected:
        raise HTTPException(status_code=404, detail="Not found")
    try:
        total = sum(get_subject_counts().values())
    except Exception:
        total = 0
    key_check = await asyncio.get_running_loop().run_in_executor(None, verify_key, None)
    return JSONResponse({
        "version": VERSION,
        "total_chunks": total,
        "subjects": len(SUBJECT_METADATA),
        "nvidia_configured": bool(get_nvidia_api_key()),
        "nvidia_check": key_check,
        "dense_search": dense_available(),
        "dense_error": _DENSE_STATE.get("error"),
        "default_engine": (CONFIG.get("llm") or {}).get("default_engine", "auto"),
        "engines": list_engines(),
        "models": list_models(),
    })


@app.get("/api/subjects", tags=["Subjects"])
async def subjects() -> Dict[str, Any]:
    categories = []
    for label, keys in SIDEBAR_CATEGORIES.items():
        items = []
        for key in keys:
            meta = SUBJECT_METADATA.get(key, {})
            items.append({
                "key": key,
                "title": meta.get("title", key),
                "type": meta.get("type", "Notes"),
                "sample_questions": SUBJECT_SAMPLE_QUESTIONS.get(key, []),
            })
        categories.append({"id": _category_label(label).lower().replace(" & ", "-").replace(" ", "-"),
                           "label": _category_label(label), "subjects": items})
    return {"categories": categories, "all_subjects_samples": SUBJECT_SAMPLE_QUESTIONS.get("All Subjects", [])}


@app.post("/api/chat", tags=["Chat"])
async def chat(req: ChatRequest, request: Request):
    ip = client_ip(request.headers.get("x-forwarded-for"), request.client.host if request.client else None)
    if not limiter.allow(ip):
        return JSONResponse({"detail": "Too many questions in a short time. Wait a moment and try again."},
                            status_code=429, headers={"Retry-After": str(limiter.retry_after(ip))})

    generator = run_chat(
        question=req.question.strip(),
        subject=req.subject,
        history=[h.model_dump() for h in req.history],
        engine=req.engine,
        strict=req.strict,
    )

    async def event_stream() -> AsyncGenerator[str, None]:
        yield ": connected\n\n"
        async for event in _pump(generator, request):
            if event is None:
                yield ": ping\n\n"
            else:
                yield _sse(event)

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


# --------------------------------------------------------------------------- #
# Frontend (Vite build output)
# --------------------------------------------------------------------------- #
SETUP_PAGE = """<!doctype html><meta charset="utf-8"><title>OmniDoc-RAG</title>
<style>body{font:16px/1.6 system-ui;max-width:640px;margin:12vh auto;padding:0 20px;color:#1b2540}
code,pre{background:#eef2fb;border-radius:6px;padding:2px 6px}pre{padding:14px;overflow:auto}</style>
<h1>The API is running</h1><p>The React interface has not been built yet. Run:</p>
<pre>cd frontend
npm install
npm run build</pre>
<p>Then reload this page. For live development run <code>npm run dev</code> in <code>frontend/</code>
and open <code>http://localhost:5173</code>.</p>"""

if (DIST / "index.html").exists():
    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path:
            candidate = (DIST / full_path).resolve()
            if candidate.is_file() and DIST.resolve() in candidate.parents:
                return FileResponse(candidate)
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
else:
    @app.get("/", include_in_schema=False)
    async def setup() -> HTMLResponse:
        return HTMLResponse(SETUP_PAGE)


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 10000))
    log.info("Starting OmniDoc-RAG on port %s", port)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
