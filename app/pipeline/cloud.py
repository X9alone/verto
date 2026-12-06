"""Cloud storage via rclone (Google Drive, Dropbox, OneDrive, MEGA, S3, WebDAV...)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from ..config import rclone_path
from ..i18n import tr
from .utils import CREATE_NO_WINDOW


def available() -> bool:
    return rclone_path() is not None


def list_remotes() -> list[str]:
    rp = rclone_path()
    if not rp:
        return []
    try:
        out = subprocess.run([rp, "listremotes"], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", creationflags=CREATE_NO_WINDOW, timeout=20)
        return [line.strip().rstrip(":") for line in (out.stdout or "").splitlines() if line.strip()]
    except Exception:
        return []


def check_remote(remote: str) -> tuple[bool, str]:
    rp = rclone_path()
    if not rp:
        return False, tr("rclone не найден", "rclone not found")
    if not remote:
        return False, tr("Облако не настроено", "Cloud is not configured")
    try:
        out = subprocess.run([rp, "lsd", f"{remote}:", "--max-depth", "1"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW, timeout=45)
        if out.returncode == 0:
            return True, tr("Подключение работает", "Connection works")
        return False, (out.stderr or out.stdout or tr("Ошибка подключения", "Connection error"))[-400:]
    except Exception as e:
        return False, str(e)


def upload(path: Path, remote: str, remote_dir: str, ctx=None, delete_after: bool = False,
           timeout: float = 300) -> tuple[bool, str]:
    rp = rclone_path()
    if not rp:
        return False, tr("rclone не найден", "rclone not found")
    target = f"{remote}:{remote_dir.strip('/')}"
    # A clip is tens of megabytes, so a healthy upload finishes in seconds or
    # minutes. The idle timeouts stop a stalled connection from hanging, and the
    # caller decides how long a background upload may take.
    cmd = [
        rp, "copy", str(path), target,
        "--stats", "0",
        "--retries", "2",
        "--low-level-retries", "4",
        "--timeout", "120s",
        "--contimeout", "30s",
    ]
    if ctx:
        ctx.log(tr(f"Загрузка в облако: {target}", f"Uploading to the cloud: {target}"))
        # route through JobContext so a cancel aborts the rclone process
        try:
            res = ctx.run(cmd, timeout=timeout, check=False)
        except Exception as e:
            return False, str(e)
        if res.returncode != 0:
            return False, (res.stdout or tr("Ошибка загрузки", "Upload error"))[-500:]
    else:
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 creationflags=CREATE_NO_WINDOW, timeout=timeout)
        except Exception as e:
            return False, str(e)
        if out.returncode != 0:
            return False, (out.stderr or out.stdout or tr("Ошибка загрузки", "Upload error"))[-500:]
    if delete_after:
        try:
            path.unlink(missing_ok=True)
        except Exception:
            pass
    return True, target


def delete_remote(name: str, remote: str, remote_dir: str) -> bool:
    rp = rclone_path()
    if not rp or not remote:
        return False
    try:
        out = subprocess.run([rp, "deletefile", f"{remote}:{remote_dir.strip('/')}/{name}"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             creationflags=CREATE_NO_WINDOW, timeout=120)
        return out.returncode == 0
    except Exception:
        return False


def public_link(remote: str, remote_dir: str, name: str) -> str | None:
    rp = rclone_path()
    if not rp or not remote:
        return None
    try:
        out = subprocess.run([rp, "link", f"{remote}:{remote_dir.strip('/')}/{name}"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             creationflags=CREATE_NO_WINDOW, timeout=60)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip().splitlines()[-1]
    except Exception:
        pass
    return None
