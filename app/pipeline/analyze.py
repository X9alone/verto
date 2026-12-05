"""Audio energy analysis to help pick energetic moments."""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import numpy as np

from ..config import ffmpeg_path
from ..i18n import tr
from .utils import CREATE_NO_WINDOW, JobContext, watch_cancel


def _finish_energy(rms: list[float], duration: float, step: float) -> dict:
    """Normalise raw RMS values the same way for every audio source."""
    if not rms:
        return {"step": step, "rms": [], "duration": round(float(duration), 3)}
    arr = np.asarray(rms, dtype=np.float32)
    # convert to dB and normalise by percentiles for robustness on streams
    db = 20 * np.log10(arr + 1e-9)
    lo, hi = np.percentile(db, 10), np.percentile(db, 95)
    if hi - lo < 1e-3:
        hi = lo + 1.0
    norm = np.clip((db - lo) / (hi - lo), 0, 1)
    # smooth a bit
    smooth = np.convolve(norm, np.ones(5) / 5, mode="same")
    return {
        "step": step,
        "duration": round(float(duration), 3),
        "rms": [round(float(x), 4) for x in smooth],
    }


def _wav_energy(path: Path, step: float, ctx: JobContext) -> tuple[list[float], float]:
    """Compute per-window RMS straight from the WAV already extracted for STT.

    The file is read in blocks, so even a multi-hour stream never has to fit in
    RAM. This avoids decoding the source audio a second time just for loudness.
    """
    rms: list[float] = []
    with wave.open(str(path), "rb") as w:
        rate = w.getframerate() or 16000
        channels = w.getnchannels() or 1
        width = w.getsampwidth() or 2
        win = max(1, int(rate * step))
        frames_per_read = win * 200  # ~40 s at 16 kHz
        total_frames = 0
        while True:
            ctx.check_cancel()
            raw = w.readframes(frames_per_read)
            if not raw:
                break
            if width == 2:
                data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            elif width == 1:
                data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
            else:
                data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
            if channels > 1:
                data = data.reshape(-1, channels).mean(axis=1)
            total_frames += data.size
            n = data.size // win
            if n:
                trimmed = data[: n * win].reshape(n, win)
                rms.extend(np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-9).tolist())
    return rms, total_frames / float(rate)


def _decode_energy(src: Path, step: float, ctx: JobContext) -> tuple[list[float], float]:
    """Fallback: decode audio from the source when no extracted WAV is around."""
    sr = 8000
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
        return [], 0.0
    trimmed = data[: n * win].reshape(n, win)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-9).tolist()
    return rms, len(data) / float(sr)


def audio_energy(src: Path, work_dir: Path, ctx: JobContext, step: float = 0.2,
                 audio_path: Path | None = None) -> dict:
    """Return per-window RMS energy (normalised 0..1) for the whole file."""
    cache = work_dir / "energy.json"
    if cache.exists():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except Exception:
            pass

    ctx.set(0.0, "analyze", tr("Анализ громкости…", "Analyzing loudness…"))
    rms: list[float] = []
    duration = 0.0
    if audio_path and Path(audio_path).exists():
        try:
            rms, duration = _wav_energy(Path(audio_path), step, ctx)
            if rms:
                ctx.log(tr(f"Громкость считаем из уже извлечённого аудио ({Path(audio_path).name})",
                           f"Measuring loudness from the extracted audio ({Path(audio_path).name})"))
        except Exception as e:
            ctx.log(tr(f"Не удалось прочитать извлечённое аудио ({e}); декодируем источник",
                       f"Could not read the extracted audio ({e}); decoding the source"))
            rms = []
    if not rms:
        rms, duration = _decode_energy(src, step, ctx)

    out = _finish_energy(rms, duration, step)
    cache.write_text(json.dumps(out), encoding="utf-8")
    ctx.set(1.0, "analyze", tr("Громкость проанализирована", "Loudness analyzed"))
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
