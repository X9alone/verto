"""Render vertical clips with subtitles using ffmpeg."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from ..config import DEPLOY, FONTS_DIR, ffmpeg_path
from ..i18n import tr
from .crop import compose_filter, crop_filter, detect_facecam, face_path, fit_rect
from .subtitles import build_ass
from .utils import CREATE_NO_WINDOW, Canceled, JobContext, media_info, watch_cancel

_NVENC: bool | None = None


def nvenc_available() -> bool:
    global _NVENC
    if _NVENC is None:
        try:
            out = subprocess.run([ffmpeg_path(), "-hide_banner", "-encoders"], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
            _NVENC = "h264_nvenc" in (out.stdout or "")
        except Exception:
            _NVENC = False
    return bool(_NVENC)


def _escape_filter_path(p: Path) -> str:
    s = str(p).replace("\\", "/")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def _run_ffmpeg_progress(ctx: JobContext, cmd: list[str], duration: float, on_progress) -> None:
    ctx.check_cancel()
    ctx.log("$ " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
    p = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW,
    )
    ctx.proc = p
    watcher = watch_cancel(ctx.cancel_event, p)
    tail: list[str] = []
    try:
        for line in p.stdout or []:
            line = line.strip()
            if not line:
                continue
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                try:
                    us = int(line.split("=", 1)[1])
                    frac = min(1.0, us / 1e6 / max(0.1, duration))
                    on_progress(frac)
                except Exception:
                    pass
            elif line.startswith("progress="):
                if line.endswith("end"):
                    on_progress(1.0)
            else:
                tail.append(line)
                if len(tail) > 40:
                    tail.pop(0)
    finally:
        p.wait()
        ctx.proc = None
        watcher.join(timeout=1.0)
    if ctx.cancel_event.is_set():
        raise Canceled()
    if p.returncode != 0:
        raise RuntimeError(tr("ffmpeg завершился с ошибкой:\n", "ffmpeg exited with an error:\n") + "\n".join(tail[-12:]))


def render_clip(src: Path, clip: dict, work_dir: Path, out_path: Path, cfg: dict,
                transcript: dict, ctx: JobContext, progress_cb=None, src_info: dict | None = None) -> Path:
    start = float(clip["start"])
    end = float(clip["end"])
    dur = max(0.5, end - start)
    info = src_info or media_info(src)
    src_w, src_h = int(info.get("width") or 1920), int(info.get("height") or 1080)
    out_h = int(cfg.get("video_height", 1920))
    out_w = 1080 if out_h == 1920 else 720
    fps = int(cfg.get("fps", 30))
    mode = cfg.get("crop_mode", "smart")

    def report(frac: float):
        if progress_cb:
            progress_cb(max(0.0, min(1.0, frac)))

    # 1) facecam / gameplay composition
    src_ratio = src_w / max(1, src_h)
    target_ratio = out_w / out_h
    fc_mode = str(cfg.get("facecam_mode", "auto") or "auto").lower()
    if fc_mode not in ("auto", "pip", "split", "off"):
        fc_mode = "auto"

    cam = None
    layout = None
    cam_corner = str(cfg.get("facecam_corner", "br"))
    if src_ratio > target_ratio + 0.01 and fc_mode != "off" and mode not in ("blur", "fit"):
        want = fc_mode
        # "auto" only kicks in for smart cropping; center/blur stay as chosen
        if want == "auto" and mode != "smart":
            want = None
        if want:
            try:
                cam = detect_facecam(src, start, dur, work_dir, ctx, src_w, src_h,
                                     corner_only=(want == "auto"))
            except Exception as e:
                ctx.log(tr(f"Поиск вебки не удался: {e}", f"Webcam detection failed: {e}"))
                cam = None
            if cam:
                layout = "split" if want == "split" else "pip"
                if want == "auto":
                    # keep the streamer on the same side they were streamed on
                    fx, fy, fw, fh = cam["face"]
                    cx = (fx + fw / 2) / max(1, src_w)
                    cy = (fy + fh / 2) / max(1, src_h)
                    cam_corner = ("t" if cy < 0.5 else "b") + ("l" if cx < 0.5 else "r")
                where = tr("сплит: лицо сверху, игра снизу", "split: face on top, gameplay below") if layout == "split" else \
                    tr(f"угол {cam_corner}", f"corner {cam_corner}")
                ctx.log(tr(f"Вебка стримера найдена (стабильность {cam['stable']*100:.0f}%) → {where}",
                           f"Streamer webcam found (stability {cam['stable']*100:.0f}%) → {where}"))
            else:
                ctx.log(tr("Вебка стримера не найдена — обычное кадрирование",
                           "Streamer webcam not found — using standard cropping"))
    report(0.05)

    # 2) crop / compose
    points = None
    if layout:
        vf = compose_filter(
            src_w, src_h, out_w, out_h, layout, cam["rect"],
            corner=cam_corner,
            size_pct=int(cfg.get("facecam_size", 32)),
            radius=int(cfg.get("facecam_radius", 22)),
            border=4 if cfg.get("facecam_border", True) else 0,
            split_pct=int(cfg.get("facecam_split", 55)),
        )
    else:
        if mode == "smart" and src_ratio > target_ratio + 0.01:
            crop_frac = min(0.5, (src_h * out_w / out_h) / (2.0 * src_w))
            try:
                points = face_path(src, start, dur, work_dir, ctx, crop_frac=crop_frac)
            except Exception as e:
                ctx.log(tr(f"Отслеживание лиц не удалось: {e}", f"Face tracking failed: {e}"))
                points = None
        vf = crop_filter(src_w, src_h, out_w, out_h, points, dur, mode=mode)

    # Drop extra frames before the expensive per-pixel filters (unsharp, eq,
    # subtitle rasterisation). The kept frames are identical, so the output is
    # the same and 50/60 fps sources save a lot of CPU work.
    vf += f",fps={fps}"
    if cfg.get("sharpen", True):
        vf += ",unsharp=5:5:0.55:5:5:0.0"
    if cfg.get("color_boost", True):
        vf += ",eq=contrast=1.03:saturation=1.07"

    # 3) subtitles
    ass_path = out_path.with_suffix(".ass")
    video_top, video_h = 0.0, None
    if mode == "fit":
        _, fh, _, fy = fit_rect(src_w, src_h, out_w, out_h)
        video_top, video_h = float(fy), float(fh)
    build_ass(transcript.get("words") or [], start, end, clip.get("title") or "", cfg, ass_path,
              speech_end=clip.get("speech_end"),
              video_top=video_top, video_height=video_h)
    fonts = _escape_filter_path(FONTS_DIR)
    ass = _escape_filter_path(ass_path)
    vf += f",subtitles=filename='{ass}':fontsdir='{fonts}'"
    vf += ",format=yuv420p"

    # 3) encode
    encoder = cfg.get("encoder", "auto")
    if encoder == "auto":
        encoder = "nvenc" if nvenc_available() else "x264"
    if encoder == "nvenc":
        vcodec = ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr",
                  "-cq", "21", "-b:v", "0", "-maxrate", "18M", "-bufsize", "36M"]
    else:
        vcodec = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                  "-profile:v", "high", "-level", "4.1"]

    # A 0.1 vCPU free container gains nothing from many threads, but each one
    # costs memory. Pin decode/filter/encode to one thread while deployed.
    one_thread = ["-threads", "1"] if DEPLOY else []
    cmd = [ffmpeg_path(), "-hide_banner", "-y", "-nostdin", *one_thread,
           "-ss", f"{max(0.0, start):.3f}", "-t", f"{dur:.3f}", "-i", str(src),
           "-map", "0:v:0", *(["-filter_threads", "1"] if DEPLOY else []),
           "-vf", vf, *vcodec,
           "-g", str(fps * 2), "-pix_fmt", "yuv420p", *one_thread]

    if info.get("has_audio", True):
        af = "aresample=48000"
        if cfg.get("loudnorm", True):
            af = "loudnorm=I=-14:TP=-1.5:LRA=11," + af
        cmd += ["-map", "0:a:0?", "-af", af, "-c:a", "aac", "-b:a", "192k", "-ac", "2"]

    cmd += ["-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(out_path)]

    _run_ffmpeg_progress(ctx, cmd, dur, report)
    try:
        ass_path.unlink(missing_ok=True)
    except Exception:
        pass
    report(1.0)
    return out_path


def make_thumb(clip_path: Path, thumb_path: Path, ctx: JobContext, at: float = 1.0) -> bool:
    cmd = [ffmpeg_path(), "-hide_banner", "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(clip_path),
           "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "4", str(thumb_path)]
    try:
        ctx.run(cmd, check=False)
        return thumb_path.exists()
    except Exception:
        return False
