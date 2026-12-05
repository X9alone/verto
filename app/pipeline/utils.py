"""Shared helpers for the processing pipeline."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Iterable

from ..config import ffmpeg_path, ffprobe_path
from ..i18n import tr

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class Canceled(Exception):
    pass


def kill_tree(p: subprocess.Popen | None) -> None:
    """Kill a process and its children (yt-dlp/rclone may spawn ffmpeg)."""
    if p is None or p.poll() is not None:
        return
    if os.name == "nt":
        try:
            r = subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(p.pid)],
                capture_output=True,
                creationflags=CREATE_NO_WINDOW,
            )
            if r.returncode == 0 or p.poll() is not None:
                return
        except Exception:
            pass
    try:
        p.kill()
    except Exception:
        pass


def watch_cancel(cancel_event: threading.Event, p: subprocess.Popen,
                 interval: float = 0.15) -> threading.Thread:
    """Kill p the moment the cancel event fires; exits by itself when p ends."""

    def _watch() -> None:
        while p.poll() is None:
            if cancel_event.wait(interval):
                kill_tree(p)
                return

    t = threading.Thread(target=_watch, name="cancel-watch", daemon=True)
    t.start()
    return t


class JobContext:
    """Carries progress/log/cancel plumbing through a pipeline run."""

    def __init__(self, job_id: str, log_path: Path, cancel_event: threading.Event, update_cb=None):
        self.job_id = job_id
        self.log_path = log_path
        self.cancel_event = cancel_event
        self.update_cb = update_cb
        self.proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._last = (0.0, "", "")

    # -- progress ------------------------------------------------------
    def set(self, progress: float, stage: str | None = None, message: str | None = None) -> None:
        progress = max(0.0, min(1.0, float(progress)))
        with self._lock:
            self._last = (progress, stage or self._last[1], message if message is not None else self._last[2])
            data = self._last
        if self.update_cb:
            try:
                self.update_cb(*data)
            except Exception:
                pass

    def log(self, message: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {message}"
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
        try:
            print(line, flush=True)
        except Exception:
            pass

    # -- cancel --------------------------------------------------------
    def check_cancel(self) -> None:
        if self.cancel_event.is_set():
            self.kill_proc()
            raise Canceled()

    def kill_proc(self) -> None:
        p = self.proc
        if p and p.poll() is None:
            kill_tree(p)

    # -- subprocess ----------------------------------------------------
    def run(self, cmd: list[str], timeout: float | None = None, check: bool = True) -> subprocess.CompletedProcess:
        self.check_cancel()
        self.log("$ " + " ".join(_quote(c) for c in cmd))
        creationflags = CREATE_NO_WINDOW
        p = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        self.proc = p
        watcher = watch_cancel(self.cancel_event, p)
        try:
            out, _ = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(p)
            out, _ = p.communicate()
            raise RuntimeError(tr(f"Команда превысила лимит времени: {cmd[0]}",
                              f"Command exceeded the time limit: {cmd[0]}"))
        finally:
            self.proc = None
            watcher.join(timeout=1.0)
        if out:
            for line in out.splitlines()[-80:]:
                self.log("  " + line)
        # the watcher kills the process on cancel; report it as a cancellation
        # instead of a generic non-zero exit
        self.check_cancel()
        if check and p.returncode != 0:
            tail = "\n".join(out.splitlines()[-12:]) if out else ""
            raise RuntimeError(tr(f"Ошибка команды ({p.returncode}): {Path(cmd[0]).name}\n{tail}",
                              f"Command failed ({p.returncode}): {Path(cmd[0]).name}\n{tail}"))
        return subprocess.CompletedProcess(cmd, p.returncode, out, None)


def _quote(s: str) -> str:
    s = str(s)
    return f'"{s}"' if (" " in s or "\\" in s) else s


def ffmpeg(*args: str) -> list[str]:
    return [ffmpeg_path(), "-hide_banner", "-y", *args]


def ffprobe_json(path: str | Path) -> dict:
    cmd = [
        ffprobe_path(),
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                         creationflags=CREATE_NO_WINDOW)
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {out.stderr[-500:]}")
    return json.loads(out.stdout or "{}")


def media_info(path: str | Path) -> dict:
    info = ffprobe_json(path)
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = 0.0
    try:
        duration = float(info.get("format", {}).get("duration") or (v or {}).get("duration") or 0)
    except Exception:
        pass
    width = int(v.get("width") or 0) if v else 0
    height = int(v.get("height") or 0) if v else 0
    fps = 30.0
    if v and v.get("avg_frame_rate") and "/" in v["avg_frame_rate"]:
        try:
            n, d = v["avg_frame_rate"].split("/")
            fps = float(n) / float(d or 1)
        except Exception:
            pass
    return {
        "duration": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "has_video": v is not None,
        "has_audio": a is not None,
        "video_codec": (v or {}).get("codec_name"),
        "audio_codec": (a or {}).get("codec_name"),
        "size": int(info.get("format", {}).get("size") or 0),
    }


def has_encoder(name: str) -> bool:
    try:
        out = subprocess.run([ffmpeg_path(), "-hide_banner", "-encoders"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
        return name in (out.stdout or "")
    except Exception:
        return False


def human_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def clean_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    text = re.sub(r"\s+([,.!?;:…])", r"\1", text)
    return text


def release_memory() -> None:
    """Give freed heap back to the OS before spawning a memory-hungry ffmpeg.

    Python releases the WhisperModel object, but glibc often keeps the freed
    pages in its arena. On a 512 MB free host that is enough to make the render
    step run out of memory, so ask the allocator to trim explicitly.
    """
    import gc

    gc.collect()
    try:
        import ctypes

        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:
            ctypes.CDLL(None).malloc_trim(0)
    except Exception:
        pass


def safe_filename(name: str, limit: int = 60) -> str:
    name = re.sub(r'[\\/:*?"<>|\n\r\t]+', " ", name or "").strip()
    name = re.sub(r"\s+", " ", name)
    name = name.strip(" .")
    return name[:limit] or "clip"
