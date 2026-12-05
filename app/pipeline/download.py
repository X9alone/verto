"""Download videos from YouTube (or any yt-dlp supported site)."""
from __future__ import annotations

import re
from pathlib import Path

from ..config import ffmpeg_path, settings
from ..i18n import tr
from .utils import Canceled, JobContext, media_info


class _Progress:
    def __init__(self, ctx: JobContext, total_bytes_hint: float = 0):
        self.ctx = ctx
        self.last = 0.0

    def hook(self, d):
        if self.ctx.cancel_event.is_set():
            raise Canceled()
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            got = d.get("downloaded_bytes") or 0
            if total:
                pct = got / total
                # download occupies 0..0.85 of this stage
                self.ctx.set(pct * 0.85, "download", tr(
                    f"Скачивание {pct*100:.0f}% · {got/1e6:.0f}/{total/1e6:.0f} МБ · {d.get('speed') and round((d.get('speed') or 0)/1e6,1)} МБ/с",
                    f"Downloading {pct*100:.0f}% · {got/1e6:.0f}/{total/1e6:.0f} MB · {d.get('speed') and round((d.get('speed') or 0)/1e6,1)} MB/s"))
        elif d.get("status") == "finished":
            self.ctx.set(0.9, "download", tr("Обработка файла…", "Processing file…"))


def download(url: str, dest_dir: Path, ctx: JobContext, max_height: int = 1080,
             cookies_from_browser: str = "", cookies_file: str = "") -> tuple[Path, dict]:
    """Download best video up to max_height. Returns (path, metadata)."""
    import yt_dlp

    dest_dir.mkdir(parents=True, exist_ok=True)
    outtmpl = str(dest_dir / "source.%(ext)s")
    fmt = (
        f"bestvideo[height<={max_height}][vcodec^=avc1]+bestaudio[acodec^=mp4a]/"
        f"bestvideo[height<={max_height}]+bestaudio/"
        f"best[height<={max_height}]/best"
    )
    ydl_opts = {
        "format": fmt,
        "outtmpl": outtmpl,
        "merge_output_format": "mp4",
        "ffmpeg_location": str(Path(ffmpeg_path()).parent),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "concurrent_fragment_downloads": 8,
        "retries": 5,
        "fragment_retries": 10,
        "progress_hooks": [_Progress(ctx).hook],
        "postprocessors": [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}],
        "nocheckcertificate": False,
    }
    if cookies_from_browser:
        ydl_opts["cookiesfrombrowser"] = (cookies_from_browser, None, None, None)
    if cookies_file:
        ydl_opts["cookiefile"] = cookies_file

    ctx.set(0.01, "download", tr("Получаем информацию о видео…", "Fetching video info…"))
    ctx.check_cancel()
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        ctx.check_cancel()
        if info.get("_type") == "playlist":
            entries = [e for e in (info.get("entries") or []) if e]
            if not entries:
                raise RuntimeError(tr("Не удалось найти видео по ссылке",
                                      "Could not find a video at that link"))
            info = entries[0]
        title = info.get("title") or tr("Без названия", "Untitled")
        duration = float(info.get("duration") or 0)
        meta = {
            "title": title,
            "id": info.get("id"),
            "uploader": info.get("uploader") or info.get("channel"),
            "duration": duration,
            "thumbnail": info.get("thumbnail"),
            "webpage_url": info.get("webpage_url") or url,
        }
        ctx.log(tr(f"Видео: {title} ({duration/60:.1f} мин)",
                   f"Video: {title} ({duration/60:.1f} min)"))
        ctx.set(0.03, "download", tr(f"Скачивание: {title}", f"Downloading: {title}"))
        ydl.download([url])
    ctx.check_cancel()

    # find resulting file
    files = sorted(dest_dir.glob("source.*"), key=lambda p: p.stat().st_mtime, reverse=True)
    files = [f for f in files if f.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov")]
    if not files:
        raise RuntimeError(tr("Видео скачано, но файл не найден",
                              "Video downloaded, but the file was not found"))
    path = files[0]
    if path.suffix.lower() != ".mp4":
        mp4 = dest_dir / "source.mp4"
        ctx.run([ffmpeg_path(),
                 "-hide_banner", "-y", "-i", str(path), "-c", "copy", str(mp4)], check=True)
        path.unlink(missing_ok=True)
        path = mp4
    ctx.set(0.92, "download", tr("Проверка файла…", "Checking file…"))
    try:
        mi = media_info(path)
        meta.update({k: mi[k] for k in ("duration", "width", "height", "size") if k in mi})
        if not duration:
            meta["duration"] = mi.get("duration", 0)
    except Exception as e:
        ctx.log(f"ffprobe warning: {e}")
    ctx.set(1.0, "download", tr("Видео скачано", "Video downloaded"))
    return path, meta


def is_url(text: str) -> bool:
    return bool(re.match(r"^https?://", (text or "").strip(), re.I))
