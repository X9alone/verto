"""Audio energy analysis to help pick energetic moments."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from ..config import ffmpeg_path
from .utils import CREATE_NO_WINDOW, JobContext, watch_cancel


def audio_energy(src: Path, work_dir: Path, ctx: JobContext, step: float = 0.2) -> dict:
    """Return per-window RMS energy (normalised 0..1) for the whole file."""
    cache = work_dir / "energy.json"
    if cache.exists():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except Exception:
            pass

    sr = 8000
    ctx.set(0.0, "analyze", "Анализ громкости…")
    cmd = [
        ffmpeg_path(), "-hide_banner", "-v", "error", "-i", str(src),
        "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "pipe:1",
    ]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
    ctx.proc = p
    watcher = watch_cancel(ctx.cancel_event, p)
    try:
        # read() blocks until ffmpeg finishes, so the watcher is what makes a
        # cancel interrupt the decode instead of waiting for the whole file
        raw = p.stdout.read() if p.stdout else b""
        p.wait()
    finally:
        ctx.proc = None
        watcher.join(timeout=1.0)
    ctx.check_cancel()

    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    win = max(1, int(sr * step))
    n = len(data) // win
    if n == 0:
        return {"step": step, "rms": [], "duration": 0.0}
    trimmed = data[: n * win].reshape(n, win)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-9)
    # convert to dB and normalise by percentiles for robustness on streams
    db = 20 * np.log10(rms + 1e-9)
    lo, hi = np.percentile(db, 10), np.percentile(db, 95)
    if hi - lo < 1e-3:
        hi = lo + 1.0
    norm = np.clip((db - lo) / (hi - lo), 0, 1)
    # smooth a bit
    k = 5
    kernel = np.ones(k) / k
    smooth = np.convolve(norm, kernel, mode="same")

    out = {
        "step": step,
        "duration": len(data) / sr,
        "rms": [round(float(x), 4) for x in smooth],
    }
    cache.write_text(json.dumps(out), encoding="utf-8")
    ctx.set(1.0, "analyze", "Громкость проанализирована")
    return out


def window_stats(energy: dict, start: float, end: float) -> tuple[float, float]:
    """Mean energy and variability inside [start, end]."""
    step = energy.get("step", 0.2) or 0.2
    rms = energy.get("rms") or []
    if not rms:
        return 0.0, 0.0
    a = max(0, int(start / step))
    b = min(len(rms), int(end / step) + 1)
    if b <= a:
        return 0.0, 0.0
    arr = np.asarray(rms[a:b], dtype=np.float32)
    return float(arr.mean()), float(arr.std())
