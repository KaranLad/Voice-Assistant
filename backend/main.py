"""
FastAPI application exposing the existing Python voice-assistant logic to the React frontend.

Endpoints:
- GET  /api/health
- GET   /api/tasks
- PATCH /api/tasks/{task_id}/status
- DELETE /api/tasks/{task_id}
- POST  /api/transcribe              (browser WAV -> existing Gemini STT)
- POST /api/tasks/extract-and-create (reviewed text -> existing task extraction + store)

Existing Python modules (speech_to_text.py, task_extractor.py, voice_recorder.py)
are called as-is and are not rewritten.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# Load local .env for development (Render provides real env vars in production).
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:
    pass

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend import task_store  # noqa: E402
from backend.schemas import (  # noqa: E402
    CreateTasksOut,
    CreateTasksRequest,
    TaskListOut,
    TaskOut,
    TaskStatusUpdate,
    TranscribeOut,
)
from speech_to_text import DEFAULT_GEMINI_MODEL, transcribe_and_save  # noqa: E402
from task_extractor import extract_tasks, is_llm_on, save_task_result  # noqa: E402
from voice_recorder import RECORDINGS_DIR  # noqa: E402

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # 25 MB

app = FastAPI(title="Voice Assistant API", version="0.2.0")

# CORS is only needed for the separate local Vite dev server.
# In production, FastAPI serves the frontend and API from the same origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/tasks", response_model=TaskListOut)
def list_tasks(
    date: str | None = Query(default=None, description="Filter by YYYY-MM-DD"),
    status: str | None = Query(default=None, description="Filter by Completed or Upcoming"),
) -> dict[str, object]:
    tasks = task_store.load_tasks()
    if date:
        tasks = [t for t in tasks if t.get("date") == date]
    if status:
        tasks = [t for t in tasks if t.get("status") == status]
    return {"tasks": tasks, "count": len(tasks)}


@app.patch("/api/tasks/{task_id}/status", response_model=TaskOut)
def set_task_status(task_id: str, payload: TaskStatusUpdate) -> dict[str, object]:
    updated = task_store.update_task_status(task_id, payload.status)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Task not found: {task_id}")
    return updated


@app.delete("/api/tasks/{task_id}")
def remove_task(task_id: str) -> dict[str, object]:
    deleted = task_store.delete_task(task_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail=f"Task not found: {task_id}")
    return {"deleted": True, "id": task_id}


@app.post("/api/transcribe", response_model=TranscribeOut)
async def transcribe_upload(
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
    model: str | None = Form(default=None),
) -> TranscribeOut:
    """
    Save uploaded browser WAV into recordings/ and run existing Gemini STT
    (noise + hallucination handling). Returns recognized text and reliability;
    does NOT create a task automatically.
    """
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded audio is empty.")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio file is too large (max 25 MB).")
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise HTTPException(
            status_code=400,
            detail="Only WAV audio is supported. The browser recorder should send 16 kHz mono PCM_16 WAV.",
        )

    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    saved_path = RECORDINGS_DIR / f"web_recording_{stamp}.wav"
    saved_path.write_bytes(data)

    chosen_model = (model or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    chosen_language = (language or "").strip() or None

    try:
        transcript = transcribe_and_save(
            str(saved_path),
            model=chosen_model,
            language=chosen_language,
            quiet=True,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Transcription failed: {exc}") from exc

    conf = transcript.get("confidence") or {}
    reliable = bool(conf.get("reliable", False))
    reason = conf.get("reason") or transcript.get("hallucination", {}).get("reason")

    return TranscribeOut(
        text=transcript.get("text") or "",
        reliable=reliable,
        reason=reason,
        language_hint=transcript.get("language_hint"),
        model=chosen_model,
        audio_file=str(saved_path),
        transcript_json=transcript.get("json_file"),
        hallucination=transcript.get("hallucination"),
        noise_handling=transcript.get("noise_handling"),
    )


@app.post("/api/tasks/extract-and-create", response_model=CreateTasksOut)
def extract_and_create(payload: CreateTasksRequest) -> CreateTasksOut:
    """
    Use existing task_extractor on user-reviewed text and add resulting tasks
    to the shared task store so Dashboard and Calendar update immediately.
    """
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Recognized text is empty.")

    # Check LLM status; off/false is converted to true by is_llm_on().
    llm_enabled = is_llm_on(True)
    result = extract_tasks(text, use_llm=llm_enabled)

    source_file: str | None = None
    if result.get("tasks"):
        task_json_path = save_task_result(result, source="voice_api")
        source_file = str(task_json_path.relative_to(ROOT_DIR)).replace("\\", "/")
        created = task_store.add_tasks(result["tasks"], source_file=source_file)
    else:
        created = []

    return CreateTasksOut(
        tasks=created,
        count=len(created),
        error=result.get("error"),
        task_json=source_file,
    )

# Serve the production Vite build from this same origin.
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
ASSETS_DIR = FRONTEND_DIST / "assets"

# Mount Vite's generated assets before the SPA fallback route.
if ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend(full_path: str):
    # Unknown API endpoints must remain API 404s, never return index.html.
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")

    frontend_root = FRONTEND_DIST.resolve()
    requested_path = (frontend_root / full_path).resolve()
    if not requested_path.is_relative_to(frontend_root):
        raise HTTPException(status_code=404, detail="Not found")

    if requested_path.is_file():
        return FileResponse(requested_path)

    index_file = frontend_root / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)

    raise HTTPException(status_code=404, detail="Frontend build not found")

