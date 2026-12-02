from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import platform
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import BASE_DIR, COOKIES_FILE, FRONTEND_DIST_DIR
from .database import Database
from .engine import (
    PRESETS,
    DownloadManager,
    get_engine_versions,
    inspect_url_sync,
    list_supported_sites,
)
from .scanner import scan_page_media
from .security import SecurityError, safe_resolve_under

db = Database()
manager = DownloadManager(db)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await manager.start()
    try:
        yield
    finally:
        await manager.stop()


app = FastAPI(title="DownVid Universal Video Downloader", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Schemas ----------


class InspectRequest(BaseModel):
    url: str
    engine: str = "auto"
    allow_playlist: bool = True
    referer: str = ""
    user_agent: str = ""
    cookies_browser: str | None = None


class DownloadItemRequest(BaseModel):
    url: str
    engine: str = "auto"
    preset: str = "best_mkv"
    format_id: str = ""
    title: str = ""
    thumbnail: str = ""
    extractor: str = ""
    duration: float | None = None
    allow_playlist: bool = False
    playlist_items: str = ""
    clip_start: str = ""
    clip_end: str = ""
    embed_subtitles: bool | None = None
    subtitle_langs: str | None = None
    embed_thumbnail: bool | None = None
    embed_metadata: bool | None = None
    sponsorblock: bool | None = None
    cookies_browser: str | None = None
    referer: str = ""
    origin: str = ""
    user_agent: str = ""


class BatchDownloadRequest(BaseModel):
    urls: list[str] = Field(default_factory=list)
    engine: str = "auto"
    preset: str = "best_mkv"
    allow_playlist: bool = False
    embed_subtitles: bool | None = None
    subtitle_langs: str | None = None
    embed_thumbnail: bool | None = None
    embed_metadata: bool | None = None
    sponsorblock: bool | None = None
    cookies_browser: str | None = None
    referer: str = ""
    origin: str = ""
    user_agent: str = ""


class SettingsUpdateRequest(BaseModel):
    download_dir: str | None = None
    max_concurrent: int | None = None
    default_preset: str | None = None
    embed_metadata: bool | None = None
    embed_thumbnail: bool | None = None
    embed_subtitles: bool | None = None
    subtitle_langs: str | None = None
    sponsorblock: bool | None = None
    cookies_browser: str | None = None
    filename_template: str | None = None
    subfolder_by_site: bool | None = None


# ---------- Helpers ----------


def _media_kind(ext: str) -> str:
    ext = ext.lower()
    if ext in {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi", ".flv", ".ts"}:
        return "video"
    if ext in {".mp3", ".m4a", ".flac", ".wav", ".opus", ".ogg", ".aac"}:
        return "audio"
    if ext in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        return "image"
    return "other"


def _get_download_root() -> Path:
    settings = db.get_settings()
    root = Path(settings.get("download_dir") or (BASE_DIR / "downloads")).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


# ---------- Health & Metadata ----------


@app.get("/api/health")
async def health():
    settings = db.get_settings()
    versions = await asyncio.to_thread(get_engine_versions)
    jobs = db.list_jobs(limit=500)
    active = sum(1 for j in jobs if j["status"] in ("queued", "inspecting", "downloading", "merging"))
    return {
        "status": "ok",
        "cloud_mode": os.environ.get("DOWNVID_CLOUD_MODE", "").lower() in ("1", "true", "yes"),
        "versions": versions,
        "download_dir": settings["download_dir"],
        "home_downloads_dir": str((Path.home() / "Downloads" / "DownVid").resolve()),
        "project_downloads_dir": str((BASE_DIR / "downloads").resolve()),
        "active_jobs": active,
        "has_cookies_file": COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0,
        "presets": {k: {"label": v["label"], "audio_only": v["audio_only"]} for k, v in PRESETS.items()},
    }


@app.get("/api/sites")
async def get_sites(q: str = "", limit: int = Query(default=200, ge=1, le=500)):
    return await asyncio.to_thread(list_supported_sites, q, limit)


# ---------- Inspect & Deep Page Scan ----------


@app.post("/api/inspect")
async def inspect_url(req: InspectRequest):
    settings = db.get_settings()
    try:
        result = await asyncio.to_thread(inspect_url_sync, req.url, settings, req.model_dump())
        return result
    except SecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/scan")
async def scan_page(req: InspectRequest):
    headers = {}
    if req.referer:
        headers["Referer"] = req.referer
    if req.user_agent:
        headers["User-Agent"] = req.user_agent
    try:
        return await asyncio.to_thread(scan_page_media, req.url, headers)
    except SecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not scan page: {exc}")


# ---------- Download Queue & SSE ----------


@app.get("/api/downloads")
async def list_downloads():
    return {"jobs": db.list_jobs()}


@app.post("/api/downloads")
async def create_download(req: DownloadItemRequest):
    payload = {k: v for k, v in req.model_dump().items() if v is not None}
    try:
        job = manager.enqueue(payload)
        return {"job": job}
    except SecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/downloads/batch")
async def create_batch_downloads(req: BatchDownloadRequest):
    cleaned_urls = [u.strip() for u in req.urls if u and u.strip() and not u.strip().startswith("#")]
    if not cleaned_urls:
        raise HTTPException(status_code=400, detail="Provide at least one valid URL.")
    created = []
    errors = []
    base_payload = {k: v for k, v in req.model_dump().items() if k != "urls" and v is not None}
    for url in cleaned_urls[:100]:
        try:
            job = manager.enqueue({**base_payload, "url": url})
            created.append(job)
        except Exception as exc:
            errors.append({"url": url, "error": str(exc)})
    return {"jobs": created, "errors": errors}


@app.post("/api/downloads/{job_id}/cancel")
async def cancel_download(job_id: str):
    job = manager.cancel(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {"job": job}


@app.post("/api/downloads/{job_id}/retry")
async def retry_download(job_id: str):
    job = manager.retry(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {"job": job}


@app.delete("/api/downloads/{job_id}")
async def delete_download(job_id: str, delete_file: bool = False):
    ok = manager.delete(job_id, delete_file=delete_file)
    if not ok:
        raise HTTPException(status_code=404, detail="Job not found")
    return {"deleted": True}


@app.post("/api/downloads/clear")
async def clear_finished():
    count = manager.clear_finished()
    return {"cleared": count}


@app.get("/api/events")
async def sse_events(request: Request):
    async def event_stream():
        async for payload in manager.subscribe():
            if await request.is_disconnected():
                break
            yield f"data: {json.dumps(payload)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------- Local Library & File Serving ----------


@app.get("/api/library")
async def list_library():
    root = _get_download_root()
    items: list[dict[str, Any]] = []
    ignored_exts = {".part", ".ytdl", ".temp", ".tmp"}

    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.name.startswith(".") or path.suffix.lower() in ignored_exts:
            continue
        try:
            st = path.stat()
            rel = path.relative_to(root).as_posix()
            items.append(
                {
                    "name": path.name,
                    "relative_path": rel,
                    "full_path": str(path),
                    "size": st.st_size,
                    "modified_at": st.st_mtime,
                    "ext": path.suffix.lower().lstrip("."),
                    "kind": _media_kind(path.suffix),
                }
            )
        except OSError:
            continue

    items.sort(key=lambda x: x["modified_at"], reverse=True)
    return {"download_dir": str(root), "files": items}


@app.get("/api/files/{file_path:path}")
async def serve_file(file_path: str, download: bool = False):
    root = _get_download_root()
    try:
        resolved = safe_resolve_under(root, file_path)
    except SecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if not resolved.exists() or not resolved.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    mime, _ = mimetypes.guess_type(str(resolved))
    if download:
        return FileResponse(
            path=str(resolved),
            media_type=mime or "application/octet-stream",
            filename=resolved.name,
        )
    return FileResponse(path=str(resolved), media_type=mime or "application/octet-stream")


@app.delete("/api/files/{file_path:path}")
async def delete_library_file(file_path: str):
    root = _get_download_root()
    try:
        resolved = safe_resolve_under(root, file_path)
    except SecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if not resolved.exists() or not resolved.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    resolved.unlink()
    return {"deleted": True}


@app.post("/api/open-folder")
async def open_folder(subpath: str = ""):
    root = _get_download_root()
    if os.environ.get("DOWNVID_CLOUD_MODE", "").lower() in ("1", "true", "yes"):
        return JSONResponse(status_code=200, content={"opened": False, "path": str(root), "message": "Running in cloud mode — use Save Copy to download to your device."})
    target = root
    if subpath:
        try:
            cand = safe_resolve_under(root, subpath)
            target = cand.parent if cand.is_file() else cand
        except SecurityError:
            target = root

    system = platform.system()
    try:
        if system == "Linux":
            subprocess.Popen(["xdg-open", str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif system == "Darwin":
            subprocess.Popen(["open", str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif system == "Windows":
            os.startfile(str(target))  # type: ignore[attr-defined]
        return {"opened": True, "path": str(target)}
    except Exception as exc:
        return JSONResponse(status_code=200, content={"opened": False, "path": str(target), "message": str(exc)})


# ---------- Settings, Cookies & Engine Update ----------


@app.get("/api/settings")
async def get_settings():
    return {
        "settings": db.get_settings(),
        "has_cookies_file": COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0,
    }


@app.put("/api/settings")
async def update_settings(req: SettingsUpdateRequest):
    patch = {k: v for k, v in req.model_dump().items() if v is not None}
    if "download_dir" in patch:
        raw_dir = Path(patch["download_dir"]).expanduser().resolve()
        try:
            raw_dir.mkdir(parents=True, exist_ok=True)
            if not os.access(raw_dir, os.W_OK):
                raise HTTPException(status_code=400, detail=f"Directory is not writable: {raw_dir}")
            patch["download_dir"] = str(raw_dir)
        except OSError as exc:
            raise HTTPException(status_code=400, detail=f"Cannot use download directory: {exc}")

    if "max_concurrent" in patch:
        patch["max_concurrent"] = max(1, min(6, int(patch["max_concurrent"])))

    updated = db.update_settings(patch)
    return {"settings": updated}


@app.post("/api/cookies")
async def upload_cookies(file: UploadFile = File(...)):
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Cookies file is too large (max 5 MB).")
    COOKIES_FILE.parent.mkdir(parents=True, exist_ok=True)
    COOKIES_FILE.write_bytes(content)
    return {"uploaded": True, "size": len(content)}


@app.delete("/api/cookies")
async def delete_cookies():
    if COOKIES_FILE.exists():
        COOKIES_FILE.unlink()
    return {"deleted": True}


@app.post("/api/update-engine")
async def update_engine():
    pip_bin = BASE_DIR / ".venv" / "bin" / "pip"
    cmd = [str(pip_bin), "install", "--upgrade", "--ignore-installed", "yt-dlp[default]", "gallery-dl"] if pip_bin.exists() else [sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]", "gallery-dl"]
    try:
        proc = await asyncio.to_thread(
            subprocess.run, cmd, capture_output=True, text=True, timeout=120
        )
        return {
            "ok": proc.returncode == 0,
            "output": (proc.stdout or "")[-1500:],
            "error": (proc.stderr or "")[-1000:],
            "note": "Restart DownVid to load the newly updated engine version." if proc.returncode == 0 else "",
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ---------- Serve Built Frontend SPA ----------


if FRONTEND_DIST_DIR.exists():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        if full_path:
            try:
                target = safe_resolve_under(FRONTEND_DIST_DIR, full_path)
                if target.exists() and target.is_file():
                    return FileResponse(str(target))
            except SecurityError:
                raise HTTPException(status_code=400, detail="Invalid path")
        index = FRONTEND_DIST_DIR / "index.html"
        if index.exists():
            return FileResponse(str(index))
        raise HTTPException(status_code=404, detail="Frontend not built yet")
