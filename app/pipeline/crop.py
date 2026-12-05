"""Smart 9:16 cropping with face tracking."""
from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from ..config import YUNET, ffmpeg_path
from ..i18n import tr
from .utils import CREATE_NO_WINDOW, JobContext


def _extract_frames(src: Path, start: float, dur: float, out_dir: Path, ctx: JobContext,
                    fps: float = 2.0, width: int = 480) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_path(), "-hide_banner", "-v", "error", "-y",
        "-ss", f"{max(0, start):.3f}", "-t", f"{dur:.3f}", "-i", str(src),
        "-vf", f"fps={fps},scale={width}:-2", "-q:v", "4",
        str(out_dir / "%05d.jpg"),
    ]
    ctx.run(cmd, check=False)
    return sorted(out_dir.glob("*.jpg"))


def _yunet_path() -> Path:
    """OpenCV cannot load models from non-ASCII paths, so keep a copy on the data drive."""
    from ..config import settings

    try:
        target = settings.models_dir / "yunet.onnx"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.stat().st_size < 1000:
            shutil.copy2(YUNET, target)
        return target
    except Exception:
        return YUNET


def _read_image(path: Path):
    import cv2

    try:
        buf = np.fromfile(str(path), dtype=np.uint8)
        return cv2.imdecode(buf, cv2.IMREAD_COLOR)
    except Exception:
        return cv2.imread(str(path))


def _detect_centers(frames: list[Path], ctx: JobContext) -> list[float | None]:
    import cv2

    model = _yunet_path()
    if not frames or not model.exists():
        return [None] * len(frames)
    centers: list[float | None] = []
    det = None
    prev = None
    for f in frames:
        img = _read_image(f)
        if img is None:
            centers.append(None)
            continue
        h, w = img.shape[:2]
        if det is None:
            det = cv2.FaceDetectorYN.create(str(model), "", (w, h), 0.55, 0.3, 5000)
        det.setInputSize((w, h))
        try:
            _, faces = det.detect(img)
        except Exception:
            faces = None
        if faces is None or len(faces) == 0:
            centers.append(None)
            continue
        best = None
        best_score = -1.0
        for face in faces:
            x, y, fw, fh = float(face[0]), float(face[1]), float(face[2]), float(face[3])
            area = fw * fh
            cx = (x + fw / 2) / w
            score = area / (w * h)
            if prev is not None:
                score *= 1.0 - 0.5 * min(1.0, abs(cx - prev))
            if score > best_score:
                best_score = score
                best = cx
        if best is None:
            centers.append(None)
            continue
        prev = best
        centers.append(best)
    return centers


_TRACK_FPS = 4.0        # face samples per second
_SIGMA = 0.55           # low-pass width in seconds
_DEADBAND = 0.025       # lock the frame when the face barely moves
_MAX_SPEED = 0.09       # max camera speed, frame widths per second
_DENSE_RATE = 10.0      # keyframes per second in the ffmpeg expression
_MAX_KEYS = 300         # keep the filter command line within Windows limits


def _median(values: np.ndarray, k: int = 5) -> np.ndarray:
    if values.size < 3:
        return values
    k = k if k % 2 == 1 else k + 1
    pad = k // 2
    padded = np.pad(values, pad, mode="edge")
    out = np.empty_like(values)
    for i in range(values.size):
        out[i] = np.median(padded[i:i + k])
    return out


def _gauss(values: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0 or values.size < 3:
        return values
    radius = max(1, int(math.ceil(sigma * 3)))
    x = np.arange(-radius, radius + 1, dtype=float)
    kernel = np.exp(-0.5 * (x / sigma) ** 2)
    kernel /= kernel.sum()
    padded = np.pad(values, radius, mode="edge")
    return np.convolve(padded, kernel, mode="valid")


def _smooth(values: list[float | None], fps: float = _TRACK_FPS) -> np.ndarray | None:
    """Turn noisy per-frame face centers into a slow, continuous camera track."""
    vals = np.array([np.nan if v is None else float(v) for v in values], dtype=float)
    if vals.size == 0:
        return None
    good = np.flatnonzero(~np.isnan(vals))
    if good.size == 0:
        return None
    if good.size == 1:
        return np.full(vals.size, float(vals[good[0]]))

    # Fill missed detections by interpolation instead of holding the last value.
    vals = np.interp(np.arange(vals.size), good, vals[good])
    vals = np.clip(vals, 0.0, 1.0)

    # Kill detection spikes, then low-pass the track with a zero-phase filter.
    vals = _median(vals, 5)
    vals = _gauss(vals, _SIGMA * fps)

    # If the speaker stays in place, lock the camera completely.
    low, high = np.percentile(vals, [5, 95])
    if high - low < _DEADBAND:
        vals = np.full(vals.size, float(np.median(vals)))

    # Cap the pan speed so a sudden face jump becomes a slow glide.
    limit = _MAX_SPEED / fps
    for i in range(1, vals.size):
        delta = vals[i] - vals[i - 1]
        if delta > limit:
            vals[i] = vals[i - 1] + limit
        elif delta < -limit:
            vals[i] = vals[i - 1] - limit
    return _gauss(vals, 0.22 * fps)


def face_path(src: Path, start: float, dur: float, work_dir: Path, ctx: JobContext,
              crop_frac: float = 0.0) -> list[tuple[float, float]] | None:
    """Return [(t_rel, x_center_fraction)] sampled 4x/sec, or None if no faces."""
    tmp = Path(tempfile.mkdtemp(prefix="faces_", dir=str(work_dir)))
    try:
        frames = _extract_frames(src, start, dur, tmp, ctx, fps=_TRACK_FPS, width=480)
        if not frames:
            return None
        centers = _detect_centers(frames, ctx)
        found = sum(1 for c in centers if c is not None)
        ctx.log(tr(f"Лица найдены на {found}/{len(centers)} кадрах",
                   f"Faces found in {found}/{len(centers)} frames"))
        if found < max(1, len(centers) * 0.15):
            return None
        smooth = _smooth(centers, fps=_TRACK_FPS)
        if smooth is None:
            return None
        if 0.0 < crop_frac < 0.5:
            smooth = np.clip(smooth, crop_frac, 1.0 - crop_frac)
        step = 1.0 / _TRACK_FPS
        return [(min(dur, i * step), float(x)) for i, x in enumerate(smooth)]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _even(v: float) -> int:
    return int(round(float(v) / 2.0) * 2)


def detect_facecam(src: Path, start: float, dur: float, work_dir: Path, ctx: JobContext,
                   src_w: int, src_h: int, corner_only: bool = False) -> dict | None:
    """Find a persistent webcam overlay (a large, stable face) in a landscape video.

    Returns {"rect": (x, y, w, h), "face": (x, y, w, h), "stable": float}
    in source pixels, or None when the frame has no believable webcam panel.
    """
    tmp = Path(tempfile.mkdtemp(prefix="facecam_", dir=str(work_dir)))
    try:
        # 960px keeps small webcam faces detectable (480px loses them to JPEG noise)
        frames = _extract_frames(src, start, dur, tmp, ctx, fps=2.0, width=960)
        if not frames:
            return None
        import cv2

        model = _yunet_path()
        if not model.exists():
            return None
        det = None
        samples: list[tuple[float, float, float, float]] = []
        for f in frames:
            img = _read_image(f)
            if img is None:
                continue
            h, w = img.shape[:2]
            if det is None:
                det = cv2.FaceDetectorYN.create(str(model), "", (w, h), 0.42, 0.3, 5000)
            det.setInputSize((w, h))
            try:
                _, faces = det.detect(img)
            except Exception:
                faces = None
            if faces is None or len(faces) == 0:
                continue
            # Pick the largest *eligible* face. For auto mode only edge faces
            # count, so a big game character in the middle cannot win.
            cand = []
            for fc in faces:
                fx, fy, ffw, ffh = (float(fc[0]), float(fc[1]), float(fc[2]), float(fc[3]))
                if ffw < w * 0.03 or ffw > w * 0.35:
                    continue
                fcx = (fx + ffw / 2) / w
                fcy = (fy + ffh / 2) / h
                if corner_only and not (fcx < 0.38 or fcx > 0.62 or fcy < 0.32 or fcy > 0.68):
                    continue
                cand.append((ffw * ffh, fx, fy, ffw, ffh))
            if not cand:
                continue
            _, x, y, fw, fh = max(cand, key=lambda c: c[0])
            samples.append(((x + fw / 2) / w, (y + fh / 2) / h, fw / w, fh / h))
        if len(samples) < max(3, int(len(frames) * 0.25)):
            return None

        arr = np.array(samples, dtype=float)
        med = np.median(arr, axis=0)
        ok = (
            (np.abs(arr[:, 0] - med[0]) < 0.055)
            & (np.abs(arr[:, 1] - med[1]) < 0.075)
            & (np.abs(arr[:, 2] - med[2]) < med[2] * 0.55)
            & (np.abs(arr[:, 3] - med[3]) < med[3] * 0.55)
        )
        stable = float(ok.mean())
        # explicit pip/split can accept a slightly shakier webcam
        if stable < (0.6 if corner_only else 0.5):
            return None
        cx, cy, fw, fh = np.median(arr[ok], axis=0)

        # "auto" should only fire for a corner webcam, not a centered talking head
        if corner_only and 0.3 < cx < 0.7 and 0.25 < cy < 0.75:
            return None

        face_cx, face_cy = cx * src_w, cy * src_h
        face_w, face_h = fw * src_w, fh * src_h

        # Estimate the webcam crop around the face: head-and-shoulders framing,
        # slightly wider than the face itself.
        panel_w = max(face_w * 2.2, 320.0)
        panel_h = panel_w * 9.0 / 16.0
        if panel_h < face_h * 1.35:
            panel_h = face_h * 1.35
            panel_w = panel_h * 16.0 / 9.0
        panel_w = min(panel_w, src_w * 0.52)
        panel_h = min(panel_h, src_h * 0.66)

        x = face_cx - panel_w / 2.0
        y = face_cy - panel_h * 0.55
        # snap flush only when the webcam itself sits at the frame edge
        if face_cx > src_w * 0.72 and x + panel_w > src_w * 0.975:
            x = src_w - panel_w
        elif face_cx < src_w * 0.28 and x < src_w * 0.025:
            x = 0.0
        if face_cy > src_h * 0.72 and y + panel_h > src_h * 0.975:
            y = src_h - panel_h
        elif face_cy < src_h * 0.28 and y < src_h * 0.025:
            y = 0.0
        x = max(0.0, min(x, src_w - panel_w))
        y = max(0.0, min(y, src_h - panel_h))

        rect = (_even(x), _even(y), _even(panel_w), _even(panel_h))
        face_rect = (_even(face_cx - face_w / 2), _even(face_cy - face_h / 2),
                     _even(face_w), _even(face_h))
        return {"rect": rect, "face": face_rect, "stable": stable}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _pchip(ts: np.ndarray, xs: np.ndarray, t_new: np.ndarray) -> np.ndarray:
    """Monotone cubic interpolation (no overshoot, continuous velocity)."""
    n = ts.size
    if n < 2:
        return np.full_like(t_new, float(xs[0]))
    h = np.diff(ts)
    delta = np.diff(xs) / h
    m = np.zeros(n)
    m[0], m[-1] = delta[0], delta[-1]
    for i in range(1, n - 1):
        if delta[i - 1] * delta[i] <= 0:
            m[i] = 0.0
        else:
            w1 = 2 * h[i] + h[i - 1]
            w2 = h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / delta[i - 1] + w2 / delta[i])
    idx = np.clip(np.searchsorted(ts, t_new, side="right") - 1, 0, n - 2)
    hh = h[idx]
    u = (t_new - ts[idx]) / hh
    return ((2 * u ** 3 - 3 * u ** 2 + 1) * xs[idx]
            + (u ** 3 - 2 * u ** 2 + u) * hh * m[idx]
            + (-2 * u ** 3 + 3 * u ** 2) * xs[idx + 1]
            + (u ** 3 - u ** 2) * hh * m[idx + 1])


def _dense_path(ts: np.ndarray, xs: np.ndarray, dur: float) -> tuple[np.ndarray, np.ndarray]:
    count = int(math.ceil(dur * _DENSE_RATE)) + 1
    count = max(2, min(_MAX_KEYS, count))
    t_new = np.linspace(0.0, dur, count)
    return t_new, _pchip(ts, xs, t_new)


def _linear_tree(ts: np.ndarray, xs: np.ndarray, lo: int, hi: int) -> str:
    """Balanced if-tree over linear segments (keeps parser nesting shallow)."""
    if hi - lo == 1:
        t0, t1 = float(ts[lo]), float(ts[hi])
        x0, x1 = float(xs[lo]), float(xs[hi])
        dt = max(1e-3, t1 - t0)
        slope = (x1 - x0) / dt
        return f"({x0:.2f}+({slope:.4f})*(t-{t0:.3f}))"
    mid = (lo + hi) // 2
    left = _linear_tree(ts, xs, lo, mid)
    right = _linear_tree(ts, xs, mid, hi)
    return f"if(lt(t,{float(ts[mid]):.3f}),{left},{right})"


def build_crop_expr(points: list[tuple[float, float]], src_w: int, src_h: int,
                    crop_w: int, dur: float) -> str:
    """Smooth x expression for ffmpeg crop, sampled densely enough to look fluid."""
    max_x = max(0.0, float(src_w - crop_w))
    if not points:
        return f"{max_x / 2:.2f}"
    ts = np.array([p[0] for p in points], dtype=float)
    xs = np.array([p[1] for p in points], dtype=float)
    if ts[0] > 0:
        ts = np.concatenate(([0.0], ts))
        xs = np.concatenate(([xs[0]], xs))
    if ts[-1] < dur:
        ts = np.concatenate((ts, [float(dur)]))
        xs = np.concatenate((xs, [xs[-1]]))
    keep = np.concatenate(([True], np.diff(ts) > 1e-6))
    ts, xs = ts[keep], xs[keep]

    t_new, x_new = _dense_path(ts, xs, float(dur))
    px = np.clip(x_new * src_w - crop_w / 2.0, 0.0, max_x)
    expr = _linear_tree(t_new, px, 0, px.size - 1)
    return f"min(max({expr},0),{max_x:.2f})"


def fit_rect(src_w: int, src_h: int, out_w: int, out_h: int) -> tuple[int, int, int, int]:
    """Largest centred rectangle that keeps the whole source frame (letterbox)."""
    ratio = min(out_w / max(1, src_w), out_h / max(1, src_h))
    w = max(2, int(round(src_w * ratio)))
    h = max(2, int(round(src_h * ratio)))
    w -= w % 2
    h -= h % 2
    return w, h, (out_w - w) // 2, (out_h - h) // 2


def crop_filter(src_w: int, src_h: int, out_w: int, out_h: int, points, dur: float,
                mode: str = "smart") -> str:
    """Return an ffmpeg video filter chain that produces out_w x out_h."""
    target_ratio = out_w / out_h
    src_ratio = src_w / max(1, src_h)

    if mode == "fit":
        # Show the entire source frame without cropping, but fill the empty
        # space with a blurred, slightly darkened copy of the same video instead
        # of black bars. Subtitles still sit in the lower blurred strip.
        w, h, x, y = fit_rect(src_w, src_h, out_w, out_h)
        return (
            f"split=2[bg][fg];"
            f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},gblur=sigma=28,"
            f"eq=brightness=-0.04:saturation=0.9[bg2];"
            f"[fg]scale={w}:{h}:flags=lanczos[fg2];"
            f"[bg2][fg2]overlay={x}:{y},setsar=1"
        )

    if mode == "blur" or src_ratio < target_ratio - 0.01:
        # blurred background + full frame on top
        return (
            f"split=2[bg][fg];"
            f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},gblur=sigma=28,"
            f"eq=brightness=-0.04:saturation=0.9[bg2];"
            f"[fg]scale={out_w}:-2:flags=lanczos[fg2];"
            f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2,setsar=1"
        )

    if src_ratio > target_ratio + 0.01:
        crop_h = src_h
        crop_w = int(round(crop_h * target_ratio))
        crop_w -= crop_w % 2
        crop_h -= crop_h % 2
        if mode == "smart" and points:
            xexpr = build_crop_expr(points, src_w, src_h, crop_w, dur)
            return (
                f"crop={crop_w}:{crop_h}:x='{xexpr}':y=0,"
                f"scale={out_w}:{out_h}:flags=lanczos"
            )
        return f"crop={crop_w}:{crop_h}:(in_w-{crop_w})/2:0,scale={out_w}:{out_h}:flags=lanczos"

    return f"scale={out_w}:{out_h}:flags=lanczos"


def _rounded_alpha(radius: int) -> str:
    """rgba conversion with a rounded-rectangle alpha mask."""
    r = max(1, int(radius))
    # clamp the centre distance to the rounded-corner region, then measure it
    return (
        "format=rgba,"
        "geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
        f"a='if(gt(abs(X-(W-1)/2),W/2-{r})*gt(abs(Y-(H-1)/2),H/2-{r}),"
        f"if(gt(hypot(max(0,abs(X-(W-1)/2)-(W/2-{r})),"
        f"max(0,abs(Y-(H-1)/2)-(H/2-{r}))),{r}),0,255),255)'"
    )


def compose_filter(src_w: int, src_h: int, out_w: int, out_h: int, layout: str,
                   cam_rect: tuple[int, int, int, int], corner: str = "br",
                   size_pct: int = 32, radius: int = 22, border: int = 4,
                   split_pct: int = 55) -> str:
    """Compose gameplay + webcam: 'pip' (corner) or 'split' (face on top)."""
    cx, cy, cw, ch = (int(v) for v in cam_rect)
    cx = max(0, min(cx, src_w - 2))
    cy = max(0, min(cy, src_h - 2))
    cw = max(2, min(cw, src_w - cx))
    cw -= cw % 2
    ch = max(2, min(ch, src_h - cy))
    ch -= ch % 2

    scale = out_w / 1080.0
    radius = max(0, int(round(radius * scale)))
    border = max(0, int(round(border * scale)))
    pad = max(0, int(round(28 * scale)))

    def game_crop(target_w: int, target_h: int) -> tuple[int, int, int, int]:
        ratio = target_w / max(1, target_h)
        cam_cx = cx + cw / 2.0
        # full-height window, then trim the side that holds the webcam
        gw = min(src_w, int(round(src_h * ratio)))
        gw -= gw % 2
        if cam_cx > src_w * 0.58:
            gw = min(gw, max(2, cx - 6))
        elif cam_cx < src_w * 0.42:
            gw = min(gw, max(2, src_w - (cx + cw) - 6))
        gw -= gw % 2
        gh = int(round(gw / ratio))
        gh -= gh % 2
        gh = min(gh, src_h - (src_h % 2))
        gw = int(round(gh * ratio))
        gw -= gw % 2
        if cam_cx > src_w * 0.58:
            gx = 0
        elif cam_cx < src_w * 0.42:
            gx = src_w - gw
        else:
            gx = (src_w - gw) // 2
        gy = (src_h - gh) // 2
        return gw, gh, gx, gy

    if layout == "split":
        top_h = int(round(out_h * max(0.3, min(0.75, split_pct / 100.0))))
        top_h -= top_h % 2
        bot_h = out_h - top_h
        gw, gh, gx, gy = game_crop(out_w, bot_h)

        # Floating face card: webcam keeps its 16:9 framing, a blurred copy of
        # the same crop fills the remaining height behind it.
        card_w = out_w - 2 * pad
        card_w -= card_w % 2
        card = f"[camA]scale={card_w}:-2:flags=lanczos,setsar=1"
        card += "," + (_rounded_alpha(radius) if radius > 0 else "format=rgba")
        if border > 0:
            card += (f",pad=iw+{2 * border}:ih+{2 * border}:{border}:{border}"
                     f":color=0xc9f45a@0.92")
        card += "[camCard]"

        return (
            f"split=2[cam][game];"
            f"[cam]crop={cw}:{ch}:{cx}:{cy},split=2[camA][camB];"
            f"[camB]scale={out_w}:{top_h}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={out_w}:{top_h},gblur=sigma=34,eq=brightness=-0.12:saturation=0.92[camBg];"
            f"{card};"
            f"[camBg][camCard]overlay=(W-w)/2:(H-h)/2,setsar=1[cam2];"
            f"[game]crop={gw}:{gh}:{gx}:{gy},scale={out_w}:{bot_h}:flags=lanczos,setsar=1[game2];"
            f"[cam2][game2]vstack=inputs=2,setsar=1"
        )

    pw = int(round(out_w * max(0.16, min(0.55, size_pct / 100.0))))
    pw -= pw % 2
    ph = int(round(pw * 9.0 / 16.0))
    ph -= ph % 2
    gw, gh, gx, gy = game_crop(out_w, out_h)

    pip = (
        f"[cam]crop={cw}:{ch}:{cx}:{cy},"
        f"scale={pw}:{ph}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={pw}:{ph},setsar=1"
    )
    if radius > 0:
        pip += "," + _rounded_alpha(radius)
    else:
        pip += ",format=rgba"
    if border > 0:
        pip += (f",pad=iw+{2 * border}:ih+{2 * border}:{border}:{border}"
                f":color=0xc9f45a@0.92")
    pip += "[pip]"

    if corner == "tl":
        pos = f"{pad}:{pad}"
    elif corner == "tr":
        pos = f"W-w-{pad}:{pad}"
    elif corner == "bl":
        pos = f"{pad}:H-h-{pad}"
    else:
        pos = f"W-w-{pad}:H-h-{pad}"

    return (
        f"split=2[base][cam];"
        f"[base]crop={gw}:{gh}:{gx}:{gy},scale={out_w}:{out_h}:flags=lanczos,setsar=1[game];"
        f"{pip};"
        f"[game][pip]overlay={pos}:format=auto,setsar=1"
    )
