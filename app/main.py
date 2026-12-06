"""FastAPI application: web UI + REST API."""
from __future__ import annotations

import base64
import hmac
import json
import mimetypes
import os
import re
import shutil
import subprocess
import time
import uuid
from html import escape as html_escape
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, UploadFile, File
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import db
from . import youtube
from .config import (APP_DIR, DATA_DIR, WEB_DIR, ffmpeg_path, init_env, rclone_path,
                     settings)
from .i18n import is_en, tr
from .jobs import manager
from .pipeline import cloud
from .trends import analyzer as trends
from .pipeline.subtitles import PRESETS
from .pipeline.utils import CREATE_NO_WINDOW, media_info

init_env()
db.init()

BUILD = "2026-12-06-render-13"

app = FastAPI(title="Verto", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

# Optional password for sharing the app through a tunnel. Local requests keep
# working without a prompt; requests that arrive through Cloudflare (or another
# reverse proxy that adds forwarding headers) must send HTTP Basic credentials.
def _share_password() -> str:
    value = os.environ.get("VERTO_SHARE_PASSWORD", "").strip()
    if value:
        return value
    try:
        return (DATA_DIR / "share_password.txt").read_text(encoding="utf-8-sig").strip()
    except Exception:
        return ""


SHARE_PASSWORD = _share_password()
SHARE_GUEST = os.environ.get("VERTO_SHARE_GUEST", "1").strip().lower() not in {
    "0", "false", "no", "off",
}


def _is_guest(request: Request) -> bool:
    return bool(getattr(request.state, "shared_guest", False))


@app.middleware("http")
async def share_auth(request: Request, call_next):
    if not SHARE_PASSWORD:
        return await call_next(request)
    if request.url.path == "/api/health":
        return await call_next(request)

    host = (request.headers.get("host") or "").split(":")[0].strip().lower()
    forwarded = (
        request.headers.get("cf-connecting-ip")
        or request.headers.get("x-forwarded-for")
        or ""
    ).strip()
    if not forwarded and host in {"127.0.0.1", "localhost", "::1"}:
        return await call_next(request)

    header = request.headers.get("authorization", "")
    if header.lower().startswith("basic "):
        try:
            raw = base64.b64decode(header[6:].strip()).decode("utf-8", "replace")
            _, _, password = raw.partition(":")
            if hmac.compare_digest(password, SHARE_PASSWORD):
                if SHARE_GUEST:
                    request.state.shared_guest = True
                    if request.method not in {"GET", "HEAD", "OPTIONS"}:
                        return JSONResponse(
                            {"detail": tr("Гостевой режим: только просмотр",
                                          "Guest mode: view only")},
                            status_code=403,
                        )
                    if request.url.path.startswith("/api/youtube/oauth/callback"):
                        return JSONResponse(
                            {"detail": tr("Гостевой режим: только просмотр",
                                          "Guest mode: view only")},
                            status_code=403,
                        )
                return await call_next(request)
        except Exception:
            pass

    return JSONResponse(
        {"detail": tr("Введите пароль Verto", "Enter the Verto password")},
        status_code=401,
        headers={"WWW-Authenticate": 'Basic realm="Verto", charset="UTF-8"'},
    )


def _reveal_in_file_manager(target: Path, select: bool = False) -> bool:
    """Open a folder on the machine that runs the app (no-op on a server)."""
    target = Path(target)
    try:
        if os.name == "nt":
            cmd = ["explorer", "/select,", str(target)] if select else ["explorer", str(target)]
        elif shutil.which("xdg-open"):
            cmd = ["xdg-open", str(target.parent if select else target)]
        elif shutil.which("open"):
            cmd = ["open", "-R", str(target)] if select else ["open", str(target)]
        else:
            return False
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


# ----------------------------------------------------------------------
_SYS_CACHE: dict = {"at": 0.0, "data": None}


def _system_info(force: bool = False) -> dict:
    if not force and _SYS_CACHE["data"] and time.time() - _SYS_CACHE["at"] < 25:
        return _SYS_CACHE["data"]
    info = {
        "ffmpeg": Path(ffmpeg_path()).name,
        "rclone": bool(rclone_path()),
        "remotes": cloud.list_remotes(),
        "gpu": None,
        "ollama": [],
        "library_dir": settings.get("library_dir"),
        "work_dir": settings.get("work_dir"),
        "models_dir": settings.get("models_dir"),
        "disk_free_gb": None,
        "disk_total_gb": None,
        "python": None,
    }
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             creationflags=CREATE_NO_WINDOW, timeout=8)
        if out.returncode == 0 and out.stdout.strip():
            info["gpu"] = out.stdout.strip().splitlines()[0]
    except Exception:
        pass
    try:
        import httpx

        url = settings.get("ollama_url")
        r = httpx.get(url.rstrip("/") + "/api/tags", timeout=2)
        if r.status_code == 200:
            info["ollama"] = [m.get("name") for m in r.json().get("models", [])]
    except Exception:
        pass
    try:
        import psutil

        du = psutil.disk_usage(str(settings.library_dir))
        info["disk_free_gb"] = round(du.free / 1e9, 1)
        info["disk_total_gb"] = round(du.total / 1e9, 1)
    except Exception:
        pass
    import sys

    info["python"] = sys.version.split()[0]
    _SYS_CACHE["at"] = time.time()
    _SYS_CACHE["data"] = info
    return info


def _clip_public(c: dict) -> dict:
    d = dict(c)
    d["url"] = f"/api/media/{c['id']}"
    d["thumb_url"] = f"/api/thumb/{c['id']}"
    d["download_url"] = f"/api/download/{c['id']}"
    d["exists"] = bool(c.get("path") and Path(c["path"]).exists())
    return d


def _state() -> dict:
    projects = db.list_projects(100)
    for p in projects:
        p["clips_count"] = db.clips_count(p["id"])
        p["meta"] = p.get("meta") or {}
    clips = [_clip_public(c) for c in db.list_clips(limit=800)]
    jobs = db.list_jobs(80)
    for j in jobs:
        j["params"] = j.get("params") or {}
    return {
        "projects": projects,
        "clips": clips,
        "jobs": jobs,
        "settings": settings.all(),
        "presets": list(PRESETS.keys()),
        "system": _system_info(),
        "now": time.time(),
    }


def _redact_state(state: dict) -> dict:
    """Hide paths, cloud remotes and integration state from shared guests."""
    state = dict(state)

    s = dict(state.get("settings") or {})
    for key in ("work_dir", "library_dir", "models_dir", "cloud_remote",
                "cloud_path", "cookies_from_browser", "cookies_file"):
        if key in s:
            s[key] = ""
    s["cloud_enabled"] = False
    s["youtube_description"] = ""
    state["settings"] = s

    system = dict(state.get("system") or {})
    for key in ("library_dir", "work_dir", "models_dir"):
        system[key] = ""
    system["remotes"] = []
    state["system"] = system

    projects = []
    for p in state.get("projects") or []:
        p = dict(p)
        p["source"] = ""
        p["meta"] = {}
        projects.append(p)
    state["projects"] = projects

    jobs = []
    for j in state.get("jobs") or []:
        j = dict(j)
        j["params"] = {}
        j.pop("log_path", None)
        jobs.append(j)
    state["jobs"] = jobs

    clips = []
    for c in state.get("clips") or []:
        c = dict(c)
        for key in ("path", "thumb", "youtube_url", "youtube_id", "youtube_error", "cloud_url"):
            c.pop(key, None)
        c["meta"] = {}
        clips.append(c)
    state["clips"] = clips

    state["guest"] = True
    return state


def _range_response(path: Path, request: Request, media_type: str | None = None,
                    filename: str | None = None) -> StreamingResponse | FileResponse:
    media_type = media_type or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    file_size = path.stat().st_size
    range_header = request.headers.get("range") or request.headers.get("Range")
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-cache"}
    if filename:
        from urllib.parse import quote

        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
    if range_header:
        m = re.match(r"bytes=(\d*)-(\d*)", range_header)
        if m:
            start = int(m.group(1) or 0)
            end = int(m.group(2)) if m.group(2) else file_size - 1
            end = min(end, file_size - 1)
            if start > end or start >= file_size:
                return JSONResponse({"detail": "range not satisfiable"}, status_code=416,
                                    headers={"Content-Range": f"bytes */{file_size}"})
            length = end - start + 1

            def iter_file():
                with open(path, "rb") as f:
                    f.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = f.read(min(1 << 20, remaining))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        yield chunk

            headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"
            headers["Content-Length"] = str(length)
            return StreamingResponse(iter_file(), status_code=206, headers=headers, media_type=media_type)
    return FileResponse(path, media_type=media_type, headers=headers)


# ----------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def index():
    return (WEB_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/api/state")
def api_state(request: Request):
    data = _state()
    return _redact_state(data) if _is_guest(request) else data


@app.get("/api/settings")
def api_settings(request: Request):
    if _is_guest(request):
        raise HTTPException(403, tr("Гостевой режим: только просмотр", "Guest mode: view only"))
    return {"settings": settings.all(), "presets": list(PRESETS.keys())}


@app.post("/api/settings")
async def api_settings_update(request: Request):
    patch = await request.json()
    if not isinstance(patch, dict):
        raise HTTPException(400, "bad payload")
    updated = settings.update(patch)
    settings.ensure_dirs()
    return {"settings": updated}


@app.get("/api/system")
def api_system(request: Request):
    if _is_guest(request):
        raise HTTPException(403, tr("Гостевой режим: только просмотр", "Guest mode: view only"))
    return _system_info(force=True)


# ----------------------------------------------------------------------
@app.post("/api/projects")
async def api_create_project(request: Request):
    body = await request.json()
    url = (body.get("url") or "").strip()
    path = (body.get("path") or "").strip()
    options = body.get("options") or {}
    if not url and not path:
        raise HTTPException(400, tr("Укажите ссылку на видео или путь к файлу",
                                    "Provide a video link or a file path"))
    if url and not re.match(r"^https?://", url, re.I):
        raise HTTPException(400, tr("Ссылка должна начинаться с http:// или https://",
                                    "The link must start with http:// or https://"))

    kind = "url" if url else "file"
    source = url or path
    title = body.get("title") or ""
    if kind == "file":
        p = Path(source)
        if not p.exists():
            raise HTTPException(400, tr(f"Файл не найден: {source}", f"File not found: {source}"))
        title = title or p.stem
    project = db.create_project(kind, source, title, options)
    job = db.create_job(project["id"], options)
    manager.enqueue(job["id"])
    return {"project": project, "job": job}


@app.post("/api/upload")
async def api_upload(file: UploadFile = File(...)):
    name = Path(file.filename or "video.mp4").name
    dest_dir = settings.work_dir / "uploads"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{uuid.uuid4().hex[:8]}_{name}"
    size = 0
    with open(dest, "wb") as f:
        while True:
            chunk = await file.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            size += len(chunk)
    return {"path": str(dest), "size": size, "name": name}


@app.delete("/api/projects/{pid}")
def api_delete_project(pid: str):
    project = db.get_project(pid)
    if not project:
        raise HTTPException(404, "not found")
    for c in db.list_clips(pid):
        try:
            Path(c["path"]).unlink(missing_ok=True)
            if c.get("thumb"):
                Path(c["thumb"]).unlink(missing_ok=True)
        except Exception:
            pass
    lib = (project.get("meta") or {}).get("library_dir")
    if lib:
        shutil.rmtree(lib, ignore_errors=True)
    work = settings.work_dir / pid
    shutil.rmtree(work, ignore_errors=True)
    db.delete_project(pid)
    return {"ok": True}


@app.get("/api/projects/{pid}/log")
def api_project_log(pid: str, request: Request):
    if _is_guest(request):
        raise HTTPException(403, tr("Гостевой режим: только просмотр", "Guest mode: view only"))
    work = settings.work_dir / pid
    p = work / "job.log"
    if not p.exists():
        return {"log": ""}
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        text = ""
    return {"log": text[-40000:]}


# ----------------------------------------------------------------------
@app.get("/api/jobs/{jid}/log")
def api_job_log(jid: str, request: Request):
    if _is_guest(request):
        raise HTTPException(403, tr("Гостевой режим: только просмотр", "Guest mode: view only"))
    job = db.get_job(jid)
    if not job:
        raise HTTPException(404, "not found")
    p = Path(job.get("log_path") or "")
    if not p.exists():
        return {"log": ""}
    try:
        return {"log": p.read_text(encoding="utf-8", errors="replace")[-60000:]}
    except Exception:
        return {"log": ""}


@app.post("/api/jobs/{jid}/cancel")
def api_job_cancel(jid: str):
    manager.cancel(jid)
    return {"ok": True}


@app.post("/api/jobs/{jid}/retry")
def api_job_retry(jid: str):
    job = db.get_job(jid)
    if not job:
        raise HTTPException(404, "not found")
    params = dict(job.get("params") or {})
    params["reuse"] = True
    params.pop("resume", None)
    new = db.create_job(job["project_id"], params)
    manager.enqueue(new["id"])
    return {"job": new}


@app.post("/api/jobs/{jid}/resume")
def api_job_resume(jid: str):
    job = db.get_job(jid)
    if not job:
        raise HTTPException(404, "not found")
    if job["status"] in ("queued", "running"):
        return {"job": job}
    params = dict(job.get("params") or {})
    params["reuse"] = True
    params["resume"] = True
    manager.resume(jid, params)
    return {"job": db.get_job(jid)}


@app.delete("/api/jobs/{jid}")
def api_job_delete(jid: str):
    manager.discard(jid)
    return {"ok": True}


# ----------------------------------------------------------------------
@app.get("/api/clips")
def api_clips(request: Request, project_id: str | None = None):
    clips = [_clip_public(c) for c in db.list_clips(project_id)]
    if _is_guest(request):
        for clip in clips:
            for key in ("path", "youtube_url", "youtube_id", "youtube_error", "cloud_url"):
                clip.pop(key, None)
            clip["meta"] = {}
    return {"clips": clips}


@app.get("/api/media/{cid}")
def api_media(cid: str, request: Request):
    clip = db.get_clip(cid)
    if not clip or not clip.get("path"):
        raise HTTPException(404, "not found")
    p = Path(clip["path"])
    if not p.exists():
        raise HTTPException(404, "file missing")
    return _range_response(p, request, "video/mp4")


@app.get("/api/thumb/{cid}")
def api_thumb(cid: str):
    clip = db.get_clip(cid)
    if not clip:
        raise HTTPException(404, "not found")
    p = Path(clip.get("thumb") or "")
    if not p.exists():
        raise HTTPException(404, "thumb missing")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/download/{cid}")
def api_download(cid: str, request: Request):
    clip = db.get_clip(cid)
    if not clip or not clip.get("path"):
        raise HTTPException(404, "not found")
    p = Path(clip["path"])
    if not p.exists():
        raise HTTPException(404, "file missing")
    name = p.name
    return _range_response(p, request, "video/mp4", filename=name)


def _clean_tags(raw) -> list[str]:
    if isinstance(raw, str):
        values = re.split(r"[,;\n]+", raw)
    elif isinstance(raw, list):
        values = raw
    else:
        values = []
    tags: list[str] = []
    seen: set[str] = set()
    for value in values:
        tag = re.sub(r"^#+", "", str(value or "").strip())
        tag = re.sub(r"\s+", " ", tag)[:50]
        key = tag.lower()
        if tag and key not in seen:
            seen.add(key)
            tags.append(tag)
    return tags[:30]


@app.patch("/api/clips/{cid}")
async def api_clip_update(cid: str, request: Request):
    body = await request.json()
    clip = db.get_clip(cid)
    if not clip:
        raise HTTPException(404, "not found")
    fields = {}
    meta = dict(clip.get("meta") or {})
    meta_changed = False
    if "title" in body:
        fields["title"] = str(body["title"])[:120]
        # A hand-edited title invalidates the auto-translated YouTube title.
        if meta.pop("yt_title", None) is not None:
            meta_changed = True
    if "description" in body:
        meta["yt_description"] = str(body["description"] or "")[:4900]
        meta_changed = True
    if "tags" in body:
        meta["yt_tags"] = _clean_tags(body["tags"])
        meta_changed = True
    if meta_changed:
        fields["meta"] = meta
    if fields:
        db.update_clip(cid, **fields)
    return {"clip": _clip_public(db.get_clip(cid))}


@app.post("/api/clips/{cid}/metadata")
async def api_clip_metadata(cid: str, request: Request):
    """Regenerate the YouTube description and tags for one clip."""
    clip = db.get_clip(cid)
    if not clip:
        raise HTTPException(404, "not found")
    project = db.get_project(clip.get("project_id") or "") or {}
    from .pipeline.metadata import generate_for_clip

    cfg = settings.all()
    try:
        body = await request.json()
    except Exception:
        body = {}
    lang = str((body or {}).get("language") or "").strip().lower()
    if lang in ("ru", "en"):
        cfg["youtube_language"] = lang

    generated = generate_for_clip(
        clip.get("text") or "",
        clip.get("title") or "",
        cfg,
        project.get("title") or "",
    )
    meta = dict(clip.get("meta") or {})
    meta["yt_description"] = generated["description"]
    meta["yt_tags"] = generated["tags"]
    meta["yt_language"] = generated.get("language") or cfg.get("youtube_language") or "ru"
    if generated.get("title"):
        meta["yt_title"] = generated["title"]
    else:
        meta.pop("yt_title", None)
    db.update_clip(cid, meta=meta)
    return {"clip": _clip_public(db.get_clip(cid))}


@app.delete("/api/clips/{cid}")
def api_clip_delete(cid: str):
    clip = db.get_clip(cid)
    if not clip:
        raise HTTPException(404, "not found")
    try:
        Path(clip["path"]).unlink(missing_ok=True)
        if clip.get("thumb"):
            Path(clip["thumb"]).unlink(missing_ok=True)
    except Exception:
        pass
    if clip.get("cloud_status") == "uploaded" and settings.get("cloud_enabled"):
        cloud.delete_remote(Path(clip["path"]).name, settings.get("cloud_remote"),
                            settings.get("cloud_path") or "ShortsForge")
    db.delete_clip(cid)
    return {"ok": True}


@app.post("/api/clips/{cid}/upload")
def api_clip_upload(cid: str):
    clip = db.get_clip(cid)
    if not clip:
        raise HTTPException(404, "not found")
    remote = settings.get("cloud_remote")
    if not remote:
        raise HTTPException(400, tr("Облако не настроено", "Cloud is not configured"))
    ok, msg = cloud.upload(Path(clip["path"]), remote, settings.get("cloud_path") or "ShortsForge")
    if ok:
        url = cloud.public_link(remote, settings.get("cloud_path") or "ShortsForge", Path(clip["path"]).name)
        db.update_clip(cid, cloud_status="uploaded", cloud_url=url)
        return {"ok": True, "url": url}
    db.update_clip(cid, cloud_status="error")
    raise HTTPException(500, msg)


@app.post("/api/clips/{cid}/open")
def api_clip_open(cid: str):
    clip = db.get_clip(cid)
    if not clip:
        raise HTTPException(404, "not found")
    if not _reveal_in_file_manager(Path(clip["path"]), select=True):
        return {"ok": False, "detail": tr("Открытие папки доступно только в локальном приложении",
                                          "Opening the folder is only available in the local app")}
    return {"ok": True}


@app.post("/api/clips/{cid}/youtube")
def api_clip_youtube(cid: str):
    clip = db.get_clip(cid)
    if not clip:
        raise HTTPException(404, "not found")
    try:
        youtube.uploader.enqueue(cid)
    except youtube.YouTubeError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "uploader": youtube.uploader.snapshot()}


# ----------------------------------------------------------------------
# YouTube publishing
@app.get("/api/youtube/status")
def api_youtube_status(request: Request):
    if _is_guest(request):
        return {
            "configured": False,
            "authorized": False,
            "channel": None,
            "client_id": "",
            "redirect_uri": "",
            "last_error": None,
            "privacy": "public",
            "uploader": {"queued": 0, "current": None, "progress": 0.0, "running": True},
            "guest": True,
        }
    return youtube.status()


@app.post("/api/youtube/client")
async def api_youtube_client(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, tr("Некорректные данные", "Invalid data"))
    try:
        return youtube.save_client_config(body if isinstance(body, dict) else {})
    except youtube.YouTubeError as e:
        raise HTTPException(400, str(e))


@app.post("/api/youtube/client-file")
async def api_youtube_client_file(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) > 512 * 1024:
        raise HTTPException(400, tr("Файл ключей слишком большой", "The key file is too large"))
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except Exception:
        raise HTTPException(400, tr("Не удалось прочитать JSON из файла",
                                    "Could not read JSON from the file"))
    try:
        return youtube.save_client_config(data)
    except youtube.YouTubeError as e:
        raise HTTPException(400, str(e))


@app.post("/api/youtube/connect")
def api_youtube_connect():
    try:
        return youtube.authorization_url()
    except youtube.YouTubeError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, tr(f"Не удалось создать ссылку авторизации: {e}",
                                    f"Could not create the authorization link: {e}"))


def _youtube_result_page(ok: bool, title: str, message: str) -> HTMLResponse:
    accent = "#5be3a7" if ok else "#ff7a7a"
    icon = "✓" if ok else "!"
    title = html_escape(title)
    message = html_escape(message)
    return HTMLResponse(f"""<!doctype html>
<html lang="{'en' if is_en() else 'ru'}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — Verto</title>
<style>
  body {{ margin:0; min-height:100vh; display:grid; place-items:center;
    background:#0b0d10; color:#e8edf2; font:15px/1.55 "Segoe UI",system-ui,sans-serif; }}
  .box {{ width:min(480px,92vw); padding:34px 30px; border:1px solid #232a33;
    border-radius:18px; background:#11151a; text-align:center; }}
  .ico {{ width:54px; height:54px; margin:0 auto 18px; display:grid; place-items:center;
    border-radius:50%; background:color-mix(in srgb,{accent} 16%,transparent);
    color:{accent}; font-size:26px; font-weight:700; }}
  h1 {{ margin:0 0 10px; font-size:20px; }}
  p {{ margin:0 0 22px; color:#98a4b3; }}
  a {{ display:inline-block; padding:11px 22px; border-radius:10px; background:{accent};
    color:#08110c; text-decoration:none; font-weight:600; }}
</style></head><body><div class="box">
  <div class="ico">{icon}</div>
  <h1>{title}</h1>
  <p>{message}</p>
  <a href="/">{tr("Вернуться в Verto", "Back to Verto")}</a>
</div></body></html>""")


@app.get("/api/youtube/oauth/callback")
def api_youtube_callback(code: str = "", state: str = "", error: str = ""):
    if error:
        return _youtube_result_page(False, tr("Доступ не выдан", "Access denied"),
                                    tr("Google вернул ошибку: ", "Google returned an error: ") + error)
    try:
        result = youtube.exchange_code(code, state)
        channel = result.get("channel") or {}
        name = channel.get("title") or "YouTube"
        return _youtube_result_page(True, tr("Канал подключён", "Channel connected"),
                                    tr(f"Публикация включена для «{name}». Окно можно закрыть.",
                                       f"Publishing is enabled for “{name}”. You can close this window."))
    except Exception as e:
        return _youtube_result_page(False, tr("Не удалось подключить канал", "Could not connect the channel"), str(e))


@app.post("/api/youtube/disconnect")
def api_youtube_disconnect():
    return youtube.disconnect()


@app.post("/api/youtube/sync")
def api_youtube_sync():
    try:
        count = youtube.uploader.enqueue_all()
    except youtube.YouTubeError as e:
        raise HTTPException(400, str(e))
    return {"queued": count, "uploader": youtube.uploader.snapshot()}


# ----------------------------------------------------------------------
@app.post("/api/cloud/check")
async def api_cloud_check(request: Request):
    body = await request.json()
    remote = (body.get("remote") or settings.get("cloud_remote") or "").strip()
    ok, msg = cloud.check_remote(remote)
    return {"ok": ok, "message": msg, "remotes": cloud.list_remotes()}


@app.post("/api/cloud/config")
def api_cloud_config():
    rp = rclone_path()
    if not rp:
        raise HTTPException(400, tr("rclone не найден", "rclone not found"))
    try:
        subprocess.Popen(f'start "rclone config" cmd /k ""{rp}" config"', shell=True)
    except Exception as e:
        raise HTTPException(500, str(e))
    return {"ok": True, "message": tr("Открыто окно настройки rclone. Добавьте облако и обновите страницу.",
                                      "The rclone setup window is open. Add a cloud and refresh the page.")}


@app.post("/api/cloud/sync")
def api_cloud_sync():
    remote = settings.get("cloud_remote")
    if not remote:
        raise HTTPException(400, tr("Облако не настроено", "Cloud is not configured"))
    uploaded, failed = 0, 0
    target = settings.get("cloud_path") or "ShortsForge"
    for c in db.list_clips(limit=800):
        path = Path(c.get("path") or "")
        if c.get("cloud_status") == "uploaded":
            # старые синхронизации проставляли статус без ссылки: добираем её
            if not c.get("cloud_url") and path.exists():
                url = cloud.public_link(remote, target, path.name)
                if url:
                    db.update_clip(c["id"], cloud_url=url)
            continue
        if not path.exists():
            continue
        ok, _ = cloud.upload(path, remote, target)
        if ok:
            uploaded += 1
            url = cloud.public_link(remote, target, path.name)
            db.update_clip(c["id"], cloud_status="uploaded", cloud_url=url)
        else:
            failed += 1
    return {"uploaded": uploaded, "failed": failed}


@app.post("/api/open-folder")
async def api_open_folder(request: Request):
    body = await request.json()
    target = body.get("path") or settings.get("library_dir")
    if not _reveal_in_file_manager(Path(target)):
        return {"ok": False, "detail": tr("Открытие папки доступно только в локальном приложении",
                                          "Opening the folder is only available in the local app")}
    return {"ok": True}


# ----------------------------------------------------------------------
@app.get("/api/trends")
def api_trends():
    return trends.snapshot()


@app.post("/api/trends/run")
async def api_trends_run(request: Request):
    body: dict = {}
    try:
        body = await request.json()
    except Exception:
        pass
    queries = body.get("queries") if isinstance(body, dict) else None
    if isinstance(queries, str):
        queries = [q.strip() for q in queries.split(",") if q.strip()]
    if not isinstance(queries, list):
        queries = None
    period_days = body.get("period_days") if isinstance(body, dict) else None
    return trends.start(queries, period_days=period_days)


@app.post("/api/trends/cancel")
def api_trends_cancel():
    return trends.cancel()


@app.get("/api/health")
def api_health():
    return {"ok": True, "time": time.time(), "build": BUILD}


@app.on_event("startup")
def _startup():
    settings.ensure_dirs()
    manager.start()
    youtube.uploader.start()
