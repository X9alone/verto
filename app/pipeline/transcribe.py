"""Speech-to-text with faster-whisper (word-level timestamps)."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from ..config import DEPLOY, ffmpeg_path, settings
from ..i18n import tr
from .utils import JobContext, clean_text, release_memory

_MODEL_CACHE: dict[tuple, object] = {}


def _cpu_threads() -> int:
    """Respect the CPU limit of a container instead of the host core count."""
    override = os.environ.get("VERTO_CPU_THREADS", "").strip()
    if override.isdigit():
        return max(1, min(16, int(override)))
    # cgroup v2 quota, e.g. a 0.5 vCPU container
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max" and int(period) > 0:
            return max(1, min(8, -(-int(quota) // int(period))))
    except Exception:
        pass
    # cgroup v1 quota
    try:
        quota = int(Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us").read_text())
        period = int(Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us").read_text())
        if quota > 0 and period > 0:
            return max(1, min(8, -(-quota // period)))
    except Exception:
        pass
    try:
        count = len(os.sched_getaffinity(0))  # type: ignore[attr-defined]
    except Exception:
        count = os.cpu_count() or 4
    return max(1, min(8, count))


def _chunk_seconds() -> int:
    """Audio is transcribed in slices so long streams fit into small RAM."""
    raw = os.environ.get("VERTO_TRANSCRIBE_CHUNK", "").strip()
    if raw.isdigit() and int(raw) >= 60:
        return int(raw)
    return 600


def get_model(model_name: str, device: str, compute_type: str, ctx: JobContext | None = None):
    key = (model_name, device, compute_type)
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]
    from faster_whisper import WhisperModel

    if ctx:
        ctx.log(tr(f"Загружаем модель {model_name} ({device}/{compute_type})…",
               f"Loading model {model_name} ({device}/{compute_type})…"))
    model = WhisperModel(
        model_name,
        device=device,
        compute_type=compute_type,
        download_root=str(settings.models_dir / "whisper"),
        cpu_threads=_cpu_threads(),
        num_workers=1,
    )
    _MODEL_CACHE[key] = model
    return model


def extract_audio(src: Path, out: Path, ctx: JobContext, progress_cb=None) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_path(),
        "-hide_banner", "-y", "-i", str(src),
        "-vn", "-sn", "-dn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
        str(out),
    ]
    ctx.run(cmd)
    return out


def _iter_wav_chunks(path: Path, seconds: int):
    """Yield (offset_seconds, float32 samples) without loading the whole file."""
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as w:
        rate = w.getframerate()
        channels = w.getnchannels() or 1
        width = w.getsampwidth() or 2
        frames_per_chunk = max(1, int(rate * seconds))
        offset_frames = 0
        while True:
            frames = w.readframes(frames_per_chunk)
            if not frames:
                break
            if width == 2:
                data = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            elif width == 1:
                data = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
            else:
                data = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
            if channels > 1:
                data = data.reshape(-1, channels).mean(axis=1)
            yield offset_frames / rate, data
            offset_frames += len(frames) // (width * channels)


def transcribe(src: Path, work_dir: Path, ctx: JobContext, language: str = "auto",
               model_name: str | None = None, duration: float = 0.0,
               translate_to_english: bool = False) -> dict:
    model_name = model_name or settings.get("whisper_model")
    device = settings.get("device")
    compute_type = settings.get("compute_type")

    audio = work_dir / "audio.wav"
    if not audio.exists():
        ctx.set(0.0, "transcribe", tr("Извлекаем аудиодорожку…", "Extracting audio…"))
        extract_audio(src, audio, ctx)
    size_mb = audio.stat().st_size / 1e6
    ctx.log(tr(f"Аудио: {size_mb:.0f} МБ", f"Audio: {size_mb:.0f} MB"))
    if not duration:
        from .utils import media_info

        duration = media_info(src).get("duration") or 0

    chunk_seconds = _chunk_seconds()
    lang = None if (not language or language == "auto") else language

    def run_all(dev: str, ct: str):
        words: list[dict] = []
        segments: list[dict] = []
        first_info = None
        detected_lang = None
        last_report = 0.0
        t_start = time.time()
        for offset, audio_data in _iter_wav_chunks(audio, chunk_seconds):
            ctx.check_cancel()
            model = get_model(model_name, dev, ct, ctx)
            segs, info = model.transcribe(
                audio_data,
                language=lang or detected_lang,
                task="translate" if translate_to_english else "transcribe",
                beam_size=5,
                word_timestamps=True,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 400, "speech_pad_ms": 150},
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                log_prob_threshold=-1.0,
                temperature=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
            )
            if first_info is None:
                first_info = info
                detected_lang = info.language
                mode = tr("перевод на английский", "translating to English") if translate_to_english else tr("распознавание", "transcription")
                ctx.log(tr(
                    f"Язык: {info.language} (уверенность {info.language_probability:.2f}), "
                    f"длительность {duration/60:.1f} мин · {mode}",
                    f"Language: {info.language} (confidence {info.language_probability:.2f}), "
                    f"duration {duration/60:.1f} min · {mode}",
                ))
            for seg in segs:
                ctx.check_cancel()
                text = clean_text(seg.text)
                if text:
                    segments.append({
                        "start": round(offset + float(seg.start), 3),
                        "end": round(offset + float(seg.end), 3),
                        "text": text,
                    })
                for w in seg.words or []:
                    word = (w.word or "").strip()
                    if not word:
                        continue
                    words.append({
                        "w": word,
                        "s": round(offset + float(w.start), 3),
                        "e": round(offset + float(w.end), 3),
                        "p": round(float(getattr(w, "probability", 0.0)), 3),
                    })
                now = time.time()
                if duration and now - last_report > 1.0:
                    last_report = now
                    pos = min(duration, offset + float(seg.end))
                    frac = min(1.0, pos / duration)
                    speed = (pos / max(0.1, now - t_start))
                    ctx.set(0.05 + 0.93 * frac, "transcribe",
                            tr(f"Распознавание {frac*100:.0f}% · {pos/60:.1f}/{duration/60:.1f} мин · {speed:.1f}x",
                               f"Transcribing {frac*100:.0f}% · {pos/60:.1f}/{duration/60:.1f} min · {speed:.1f}x"))
        if first_info is None:
            raise RuntimeError(tr("Не удалось прочитать аудиодорожку", "Could not read the audio track"))
        return words, segments, first_info

    ctx.set(0.05, "transcribe", tr("Запускаем распознавание речи…", "Starting speech recognition…"))
    t0 = time.time()
    span = tr(
        f"{chunk_seconds // 60} мин" if chunk_seconds >= 60 else f"{chunk_seconds} сек",
        f"{chunk_seconds // 60} min" if chunk_seconds >= 60 else f"{chunk_seconds} sec",
    )
    ctx.log(tr(f"Режим: {span} на фрагмент, потоков CPU: {_cpu_threads()}",
               f"Mode: {span} per chunk, CPU threads: {_cpu_threads()}"))

    def _is_cuda_error(err: Exception) -> bool:
        s = str(err).lower()
        return any(k in s for k in ("cuda", "cudnn", "cublas", "no kernel image", "out of memory", "device"))

    try:
        words, segments, info = run_all(device, compute_type)
    except Exception as e:
        if device == "cuda" and _is_cuda_error(e):
            ctx.log(tr(f"CUDA недоступна ({e}); переключаемся на CPU (int8). Это медленнее.",
                   f"CUDA is unavailable ({e}); switching to CPU (int8). This is slower."))
            settings.update({"device": "cpu", "compute_type": "int8"})
            device, compute_type = "cpu", "int8"
            words, segments, info = run_all(device, compute_type)
        else:
            raise

    result = {
        "language": info.language,
        "output_language": "en" if translate_to_english else info.language,
        "language_probability": float(info.language_probability or 0),
        "duration": float(duration or info.duration or 0.0),
        "words": words,
        "segments": segments,
        "model": model_name,
        "device": device,
        "created_at": time.time(),
    }
    (work_dir / "transcript.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    ctx.log(tr(f"Распознано слов: {len(words)}, сегментов: {len(segments)} за {(time.time()-t0)/60:.1f} мин",
               f"Transcribed {len(words)} words, {len(segments)} segments in {(time.time()-t0)/60:.1f} min"))
    if DEPLOY:
        # Free hosts have 512 MB RAM: release the model and return its heap to
        # the OS before ffmpeg starts, otherwise the render can be OOM-killed.
        _MODEL_CACHE.clear()
        release_memory()
    ctx.set(1.0, "transcribe", tr("Речь распознана", "Speech recognized"))
    return result


def load_transcript(work_dir: Path) -> dict | None:
    p = work_dir / "transcript.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None
