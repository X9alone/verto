"""YouTube publishing bot.

Uses the official YouTube Data API v3 with an OAuth client created in Google
Cloud. Tokens and client keys stay on this machine in ``data/``.

The uploader runs in a background thread and publishes one clip at a time so a
large batch does not hit the API concurrently. Every clip keeps its own status
in SQLite, which lets the UI show progress and retry failed uploads.
"""
from __future__ import annotations

import json
import queue
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import db
from .config import DATA_DIR, settings
from .i18n import tr

CLIENT_FILE = DATA_DIR / "youtube_client.json"
TOKEN_FILE = DATA_DIR / "youtube_token.json"
REDIRECT_URI = "http://127.0.0.1:8765/api/youtube/oauth/callback"

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

_lock = threading.RLock()
_pending_states: dict[str, dict[str, Any]] = {}
_channel_cache: dict[str, Any] = {"at": 0.0, "data": None}
_channel_attempt = 0.0
_last_error: str | None = None


class YouTubeError(RuntimeError):
    pass


# ----------------------------------------------------------------------
# client config and OAuth
def _client_config() -> dict:
    if not CLIENT_FILE.exists():
        raise YouTubeError(tr("Ключи OAuth не заданы. Вставь Client ID и Client Secret в настройках.",
                              "OAuth keys are not set. Enter the Client ID and Client Secret in settings."))
    try:
        data = json.loads(CLIENT_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        raise YouTubeError(tr(f"Не удалось прочитать ключи OAuth: {exc}",
                              f"Could not read the OAuth keys: {exc}")) from exc
    if not isinstance(data, dict) or not ("web" in data or "installed" in data):
        raise YouTubeError(tr("Файл ключей должен быть client_secret.json из Google Cloud.",
                              "The key file must be client_secret.json from Google Cloud."))
    section = data.get("web") or data.get("installed") or {}
    if not section.get("client_id") or not section.get("client_secret"):
        raise YouTubeError(tr("В ключах OAuth нет client_id или client_secret.",
                              "The OAuth keys have no client_id or client_secret."))
    return data


def client_configured() -> bool:
    try:
        _client_config()
        return True
    except Exception:
        return False


def _client_id_masked() -> str:
    try:
        cfg = _client_config()
        cid = (cfg.get("web") or cfg.get("installed") or {}).get("client_id") or ""
    except Exception:
        return ""
    if len(cid) <= 12:
        return cid
    return cid[:8] + "…" + cid[-6:]


def save_client_config(raw: dict) -> dict:
    """Accept a full client_secret.json or plain client_id/client_secret."""
    if not isinstance(raw, dict):
        raise YouTubeError(tr("Некорректные ключи OAuth.", "Invalid OAuth keys."))
    if "web" in raw or "installed" in raw:
        cfg = raw
    else:
        cid = str(raw.get("client_id") or "").strip()
        secret = str(raw.get("client_secret") or "").strip()
        if not cid or not secret:
            raise YouTubeError(tr("Укажи Client ID и Client Secret.", "Enter the Client ID and Client Secret."))
        cfg = {
            "web": {
                "client_id": cid,
                "client_secret": secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
                "redirect_uris": [REDIRECT_URI],
            }
        }
    section_name = "web" if "web" in cfg else "installed"
    section = cfg[section_name]
    section.setdefault("auth_uri", "https://accounts.google.com/o/oauth2/auth")
    section.setdefault("token_uri", "https://oauth2.googleapis.com/token")
    uris = section.setdefault("redirect_uris", [])
    if REDIRECT_URI not in uris:
        uris.append(REDIRECT_URI)
    CLIENT_FILE.parent.mkdir(parents=True, exist_ok=True)
    CLIENT_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    # A token belongs to the client that issued it.
    TOKEN_FILE.unlink(missing_ok=True)
    with _lock:
        _channel_cache.update(at=0.0, data=None)
    return {"configured": True, "client_id": _client_id_masked(), "redirect_uri": REDIRECT_URI}


def authorization_url() -> dict:
    cfg = _client_config()
    from google_auth_oauthlib.flow import Flow

    flow = Flow.from_client_config(cfg, scopes=SCOPES, redirect_uri=REDIRECT_URI)
    url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    now = time.time()
    with _lock:
        for old, entry in list(_pending_states.items()):
            if now - float(entry.get("at") or 0) > 900:
                _pending_states.pop(old, None)
        _pending_states[state] = {"at": now, "verifier": flow.code_verifier or ""}
    return {"url": url, "state": state, "redirect_uri": REDIRECT_URI}


def exchange_code(code: str, state: str) -> dict:
    with _lock:
        entry = _pending_states.pop(state, None)
    if not entry or time.time() - float(entry.get("at") or 0) > 900:
        raise YouTubeError(tr("Ссылка авторизации устарела. Нажми «Подключить канал» ещё раз.",
                              "The authorization link has expired. Click “Connect channel” again."))
    if not code:
        raise YouTubeError(tr("Google не вернул код авторизации.", "Google did not return an authorization code."))
    cfg = _client_config()
    from google_auth_oauthlib.flow import Flow

    flow = Flow.from_client_config(
        cfg,
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI,
        code_verifier=entry.get("verifier") or None,
        autogenerate_code_verifier=False,
    )
    flow.fetch_token(code=code)
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(flow.credentials.to_json(), encoding="utf-8")
    with _lock:
        _channel_cache.update(at=0.0, data=None)
    channel = channel_info(force=True)
    if not channel:
        raise YouTubeError(tr(
            "Доступ получен, но не удалось прочитать канал. Проверь, что включён YouTube Data API v3.",
            "Access granted, but the channel could not be read. Check that the YouTube Data API v3 is enabled.",
        ))
    return {"ok": True, "channel": channel}


def credentials():
    if not TOKEN_FILE.exists():
        return None
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
        if not creds.valid:
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
            else:
                return None
        return creds
    except Exception:
        return None


def authorized() -> bool:
    return credentials() is not None


def _service():
    creds = credentials()
    if not creds:
        raise YouTubeError(tr("Канал YouTube не подключён. Нажми «Подключить канал» в настройках.",
                              "YouTube channel is not connected. Click “Connect channel” in settings."))
    try:
        from googleapiclient.discovery import build

        return build("youtube", "v3", credentials=creds, cache_discovery=False)
    except Exception as exc:
        raise YouTubeError(tr(f"Не удалось подключиться к YouTube API: {exc}",
                              f"Could not connect to the YouTube API: {exc}")) from exc


def channel_info(force: bool = False) -> dict | None:
    global _last_error
    with _lock:
        if not force and _channel_cache["data"] and time.time() - _channel_cache["at"] < 300:
            return dict(_channel_cache["data"])
    try:
        service = _service()
        response = service.channels().list(part="snippet,statistics", mine=True).execute()
        items = response.get("items") or []
        if not items:
            return None
        item = items[0]
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        thumb = ((snippet.get("thumbnails") or {}).get("default") or {}).get("url") or ""
        data = {
            "id": item.get("id"),
            "title": snippet.get("title") or "YouTube",
            "handle": snippet.get("customUrl") or "",
            "thumbnail": thumb,
            "subscribers": stats.get("subscriberCount"),
            "videos": stats.get("videoCount"),
        }
        with _lock:
            _channel_cache.update(at=time.time(), data=data)
            _last_error = None
        return data
    except Exception as exc:
        with _lock:
            _last_error = str(exc)
        return None


def disconnect() -> dict:
    TOKEN_FILE.unlink(missing_ok=True)
    with _lock:
        _channel_cache.update(at=0.0, data=None)
    return {"ok": True, "authorized": False}


# ----------------------------------------------------------------------
# metadata
def _clip_title(clip: dict) -> str:
    meta = clip.get("meta") or {}
    title = re.sub(r"\s+", " ", str(meta.get("yt_title") or clip.get("title") or "Shorts")).strip()
    suffix = str(settings.get("youtube_title_suffix") or "")
    if suffix.strip() and suffix.strip().lower() not in title.lower():
        title = title + suffix if suffix.startswith(" ") else title + " " + suffix
    title = re.sub(r"[<>]", "", title)
    title = re.sub(r"\s+", " ", title).strip()
    return (title or "Shorts")[:100]


def _clip_description(clip: dict) -> str:
    parts: list[str] = []
    meta = clip.get("meta") or {}
    lang = str(meta.get("yt_language") or settings.get("youtube_language") or "ru").lower()
    ai = str(meta.get("yt_description") or "").strip()
    if ai:
        # The AI text already has a call to action and hashtags; adding the
        # generic template on top would repeat "#shorts" and look sloppy.
        parts.append(ai[:2600])
    else:
        text = re.sub(r"\s+", " ", str(clip.get("text") or "")).strip()
        if text and not (lang == "en" and re.search(r"[А-Яа-яЁё]", text)):
            parts.append(text[:2600])
        extra = str(settings.get("youtube_description") or "").strip()
        # The stock Russian template does not belong in an English listing.
        if extra and not (lang == "en" and extra == "Нарезка со стрима.\n\n#shorts"):
            parts.append(extra)
        if lang == "en" and not parts:
            # No AI text and no usable English transcript: still publish a
            # short English description instead of a bare "#shorts".
            parts.append("A highlight from the stream, cut into a short vertical clip.\n\n"
                         "Subscribe for more clips.")
    project = db.get_project(clip.get("project_id") or "")
    if project and project.get("title"):
        source = str(project["title"])[:160]
        low = ai.lower()
        if lang == "en":
            if not re.search(r"[А-Яа-яЁё]", source) and "from the stream" not in low:
                parts.append("Source: " + source)
        elif "из стрима" not in low:
            parts.append("Источник: " + source)
    description = "\n\n".join(parts)
    if "#shorts" not in description.lower():
        description = (description + "\n\n#shorts").strip()
    return description[:4900]


def _clip_tags(clip: dict) -> list[str]:
    meta = clip.get("meta") or {}
    values: list[str] = []
    raw_meta = meta.get("yt_tags")
    if isinstance(raw_meta, list):
        values.extend(str(v) for v in raw_meta)
    elif isinstance(raw_meta, str):
        values.extend(re.split(r"[,;\n]+", raw_meta))
    from .pipeline.metadata import base_tags
    values.extend(base_tags(settings.all()))

    tags: list[str] = []
    seen: set[str] = set()
    for value in values:
        tag = re.sub(r"^#+", "", str(value).strip())
        key = tag.lower()
        if tag and key not in seen:
            seen.add(key)
            tags.append(tag)
    if "shorts" not in {t.lower() for t in tags}:
        tags.insert(0, "shorts")
    trimmed: list[str] = []
    total = 0
    for tag in tags:
        if total + len(tag) + 1 > 470:
            break
        trimmed.append(tag)
        total += len(tag) + 1
    return trimmed


def _video_body(clip: dict) -> dict:
    return {
        "snippet": {
            "title": _clip_title(clip),
            "description": _clip_description(clip),
            "tags": _clip_tags(clip),
            "categoryId": str(settings.get("youtube_category") or "24"),
        },
        "status": {
            "privacyStatus": settings.get("youtube_privacy") or "public",
            "selfDeclaredMadeForKids": bool(settings.get("youtube_made_for_kids")),
            "embeddable": True,
            "license": "youtube",
        },
    }


def _friendly_error(exc: Exception) -> str:
    try:
        from googleapiclient.errors import HttpError

        if isinstance(exc, HttpError):
            status = getattr(getattr(exc, "resp", None), "status", None)
            raw = ""
            try:
                raw = exc.content.decode("utf-8", "replace")
                data = json.loads(raw)
                message = ((data.get("error") or {}).get("message") or "").strip()
                reasons = [
                    e.get("reason")
                    for e in ((data.get("error") or {}).get("errors") or [])
                    if e.get("reason")
                ]
            except Exception:
                message = raw[:300]
                reasons = []
            if "quotaExceeded" in (reasons or []) or "quota" in raw.lower():
                return tr(
                    "Квота YouTube API исчерпана. Обычно она сбрасывается в полночь "
                    "по тихоокеанскому времени; за один день можно загрузить около 6 роликов.",
                    "The YouTube API quota is exhausted. It usually resets at midnight "
                    "Pacific Time; about 6 videos can be uploaded per day.",
                )
            if "youtubeSignupRequired" in (reasons or []):
                return tr("У Google-аккаунта нет канала YouTube. Создай канал и подключи его заново.",
                          "The Google account has no YouTube channel. Create a channel and connect it again.")
            if message:
                return f"YouTube API {status or ''}: {message}"[:2000]
            return f"YouTube API {status or ''}: {raw[:500]}"
    except Exception:
        pass
    return str(exc)[:2000]


# ----------------------------------------------------------------------
# upload
def upload_clip(clip_id: str, progress_cb: Callable[[float], None] | None = None) -> str:
    clip = db.get_clip(clip_id)
    if not clip:
        raise YouTubeError(tr("Клип не найден.", "Clip not found."))
    path = Path(clip.get("path") or "")
    if not path.exists():
        raise YouTubeError(tr("Файл клипа не найден на диске.", "The clip file was not found on disk."))
    service = _service()
    try:
        from googleapiclient.http import MediaFileUpload

        media = MediaFileUpload(str(path), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
        request = service.videos().insert(
            part="snippet,status",
            body=_video_body(clip),
            media_body=media,
            notifySubscribers=bool(settings.get("youtube_notify_subscribers", True)),
        )
        response = None
        while response is None:
            status, response = request.next_chunk()
            if status and progress_cb:
                progress_cb(max(0.0, min(1.0, float(status.progress()))))
    except YouTubeError:
        raise
    except Exception as exc:
        raise YouTubeError(_friendly_error(exc)) from exc

    video_id = (response or {}).get("id")
    if not video_id:
        raise YouTubeError(tr("YouTube не вернул id загруженного видео.",
                              "YouTube did not return the id of the uploaded video."))
    if progress_cb:
        progress_cb(1.0)

    thumb = Path(clip.get("thumb") or "")
    if thumb.exists():
        try:
            from googleapiclient.http import MediaFileUpload

            service.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg"),
            ).execute()
        except Exception:
            # Custom thumbnails need a verified channel; the upload itself succeeded.
            pass
    return video_id


# ----------------------------------------------------------------------
# background queue
class YouTubeUploader:
    def __init__(self) -> None:
        self.q: queue.Queue[str] = queue.Queue()
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._queued: set[str] = set()
        self.current: str | None = None
        self.current_progress = 0.0

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._loop, name="youtube-uploader", daemon=True)
            self._thread.start()
        self.recover()

    def recover(self) -> None:
        """Uploads interrupted by an app restart are marked as failed.

        Nothing is retried automatically: the user starts every upload with
        the YouTube button on a clip (or the "upload all" button).
        """
        for clip in db.list_clips(limit=5000):
            if clip.get("youtube_status") in ("queued", "uploading"):
                db.update_clip(
                    clip["id"],
                    youtube_status="error",
                    youtube_error=tr("Загрузка прервана перезапуском приложения. Нажми кнопку YouTube, чтобы повторить.",
                                     "Upload interrupted by an app restart. Click the YouTube button to retry."),
                    youtube_progress=0,
                )

    def enqueue(self, clip_id: str, force: bool = False) -> dict:
        clip = db.get_clip(clip_id)
        if not clip:
            raise YouTubeError(tr("Клип не найден.", "Clip not found."))
        status = clip.get("youtube_status") or "none"
        if not force and status in ("uploaded", "uploading", "queued"):
            return self.snapshot()
        path = Path(clip.get("path") or "")
        if not path.exists():
            db.update_clip(clip_id, youtube_status="error",
                           youtube_error=tr("Файл клипа не найден.", "The clip file was not found."))
            raise YouTubeError(tr("Файл клипа не найден.", "The clip file was not found."))
        if not authorized():
            raise YouTubeError(tr("Канал YouTube не подключён. Нажми «Подключить канал» в настройках.",
                                  "YouTube channel is not connected. Click “Connect channel” in settings."))
        with self._lock:
            if clip_id in self._queued or self.current == clip_id:
                return self.snapshot()
            self._queued.add(clip_id)
        db.update_clip(clip_id, youtube_status="queued", youtube_error=None, youtube_progress=0)
        self.q.put(clip_id)
        self.start()
        return self.snapshot()

    def enqueue_all(self) -> int:
        if not authorized():
            raise YouTubeError(tr("Канал YouTube не подключён. Нажми «Подключить канал» в настройках.",
                                  "YouTube channel is not connected. Click “Connect channel” in settings."))
        count = 0
        for clip in db.list_clips(limit=5000):
            status = clip.get("youtube_status") or "none"
            path = Path(clip.get("path") or "")
            if status in ("uploaded", "uploading", "queued"):
                continue
            if not path.exists():
                continue
            try:
                self.enqueue(clip["id"])
                count += 1
            except Exception:
                continue
        return count

    def _loop(self) -> None:
        while True:
            clip_id = self.q.get()
            try:
                self._process(clip_id)
            except Exception:
                pass
            finally:
                self.q.task_done()

    def _process(self, clip_id: str) -> None:
        with self._lock:
            self.current = clip_id
            self.current_progress = 0.0
        clip = db.get_clip(clip_id)
        if not clip:
            with self._lock:
                self.current = None
            return
        db.update_clip(clip_id, youtube_status="uploading", youtube_error=None, youtube_progress=0)

        def progress(value: float) -> None:
            pct = round(max(0.0, min(1.0, value)) * 100, 1)
            with self._lock:
                self.current_progress = pct
            db.update_clip(clip_id, youtube_progress=pct)

        try:
            video_id = upload_clip(clip_id, progress)
            db.update_clip(
                clip_id,
                youtube_status="uploaded",
                youtube_id=video_id,
                youtube_url=f"https://youtu.be/{video_id}",
                youtube_error=None,
                youtube_progress=100,
                youtube_at=time.time(),
            )
        except Exception as exc:
            db.update_clip(
                clip_id,
                youtube_status="error",
                youtube_error=_friendly_error(exc),
                youtube_progress=0,
            )
        finally:
            with self._lock:
                self.current = None
                self.current_progress = 0.0
                self._queued.discard(clip_id)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "queued": self.q.qsize(),
                "current": self.current,
                "progress": self.current_progress,
                "running": bool(self._thread and self._thread.is_alive()),
            }


def status() -> dict:
    global _channel_attempt
    auth = authorized()
    with _lock:
        channel = dict(_channel_cache["data"]) if _channel_cache["data"] else None
        error = _last_error
        should_try = auth and not channel and time.time() - _channel_attempt > 60
        if should_try:
            _channel_attempt = time.time()
    if should_try:
        channel = channel_info()
        with _lock:
            error = _last_error
    return {
        "configured": client_configured(),
        "authorized": auth,
        "channel": channel,
        "client_id": _client_id_masked(),
        "redirect_uri": REDIRECT_URI,
        "last_error": error,
        "privacy": settings.get("youtube_privacy") or "public",
        "uploader": uploader.snapshot(),
    }


uploader = YouTubeUploader()
