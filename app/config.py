"""Application configuration and paths."""
from __future__ import annotations

import json
import os
import shutil
import threading
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
TOOLS_DIR = APP_DIR / "tools"
DATA_DIR = Path(os.environ.get("VERTO_DATA_DIR") or (APP_DIR / "data")).resolve()
WEB_DIR = APP_DIR / "app" / "web"
FONTS_DIR = TOOLS_DIR / "fonts"

_EXE = ".exe" if os.name == "nt" else ""
FFMPEG = Path(os.environ.get("VERTO_FFMPEG") or (TOOLS_DIR / f"ffmpeg{_EXE}"))
FFPROBE = Path(os.environ.get("VERTO_FFPROBE") or (TOOLS_DIR / f"ffprobe{_EXE}"))
RCLONE = Path(os.environ.get("VERTO_RCLONE") or (TOOLS_DIR / f"rclone{_EXE}"))
YUNET = TOOLS_DIR / "yunet.onnx"

# Server / container deployments run on CPU-only hosts. Opt in with VERTO_DEPLOY=1.
DEPLOY = os.environ.get("VERTO_DEPLOY", "").strip().lower() in {"1", "true", "yes", "on"}

DATA_DIR.mkdir(parents=True, exist_ok=True)


def _default_root() -> Path:
    """Prefer a roomy secondary drive for media storage (Windows only)."""
    if os.name == "nt":
        for drive in ("D:", "E:"):
            try:
                if Path(drive + "\\").exists():
                    return Path(drive + "\\ShortsForge")
            except OSError:
                continue
    return APP_DIR / "data" / "storage"


DEFAULT_ROOT = _default_root()


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name) or default)
    except (TypeError, ValueError):
        return default


DEFAULTS: dict = {
    # app language: ru | en — interface, subtitles, trends and YouTube metadata
    "app_language": "ru",
    # storage
    "work_dir": str(DEFAULT_ROOT / "work"),
    "library_dir": str(DEFAULT_ROOT / "library"),
    "models_dir": str(DEFAULT_ROOT / "models"),
    "delete_source": True,
    # whisper
    "whisper_model": "large-v3-turbo",
    "device": "cuda",
    "compute_type": "float16",
    "language": "auto",
    # clips
    "clip_min": 18,
    "clip_max": 32,
    "clip_target": 24,
    "clips_count": 0,          # 0 = auto by video length
    "max_clips": 60,
    "crop_mode": "smart",       # smart | center | blur | fit (whole frame, blurred edges)
    "video_height": 1920,
    "fps": 30,
    "encoder": "auto",          # auto | x264 | nvenc
    "loudnorm": True,
    "sharpen": True,
    # facecam / gameplay composition
    "facecam_mode": "auto",     # auto | pip | split | off
    "facecam_corner": "br",     # tl | tr | bl | br
    "facecam_size": 32,         # percent of output width
    "facecam_split": 55,        # percent of output height for the face in split mode
    "facecam_radius": 22,       # rounded corners, px at 1080 width
    "facecam_border": True,
    # subtitles
    "subtitle_style": "bold_white",   # bold_white | neon | minimal | box
    "subtitle_font_size": 78,
    "subtitle_uppercase": False,
    "hook_title": True,
    "subtitle_max_words": 5,
    # deep subtitle styling
    "subtitle_font": "montserrat",       # montserrat | impact | arial_black | segoe | bahnschrift | trebuchet | verdana | georgia | comic
    "subtitle_weight": "extrabold",      # black | extrabold | semibold | bold | regular
    "subtitle_letter_spacing": 0.4,
    "subtitle_outline_width": 5.5,
    "subtitle_shadow": 2.0,
    "subtitle_glow": 0.0,
    "subtitle_text_color": "#ffffff",
    "subtitle_active_color": "#ffd400",
    "subtitle_outline_color": "#000000",
    "subtitle_box": False,
    "subtitle_box_color": "#000000",
    "subtitle_box_opacity": 55,
    "subtitle_box_padding": 14,
    "subtitle_margin_v": 16,             # percent from the bottom of the frame
    "subtitle_anim": "pop",              # pop | bounce | fade | slide | karaoke | none
    # AI
    "use_llm": True,
    "auto_metadata": True,       # AI writes YouTube description + tags per clip
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "qwen3.5:2b",
    # download
    "max_source_height": 1080,
    "cookies_from_browser": "",
    "cookies_file": "",
    # cloud
    "cloud_enabled": False,
    "cloud_remote": "",         # rclone remote name, e.g. "gdrive"
    "cloud_path": "ShortsForge",
    "cloud_delete_local": False,
    # YouTube upload
    "youtube_privacy": "public",       # public | unlisted | private
    "youtube_category": "24",           # YouTube category id
    "youtube_language": "ru",           # ru | en — language of auto-written title/description/tags
    "youtube_tags": "shorts, нарезка, стрим",
    "youtube_title_suffix": " #shorts",
    "youtube_description": "Нарезка со стрима.\n\n#shorts",
    "youtube_made_for_kids": False,
    "youtube_notify_subscribers": True,
}

# Free hosting is CPU-only and often limited to 512 MB RAM: pick defaults that
# actually run there. Override any of them with VERTO_* environment variables.
if DEPLOY:
    DEFAULTS.update({
        "device": (os.environ.get("VERTO_DEVICE") or "cpu").strip() or "cpu",
        "compute_type": (os.environ.get("VERTO_COMPUTE_TYPE") or "int8").strip() or "int8",
        "whisper_model": (os.environ.get("VERTO_WHISPER_MODEL") or "base").strip() or "base",
        "encoder": "x264",
        "video_height": _env_int("VERTO_VIDEO_HEIGHT", 1280),  # 720×1280, fits 512 MB
        "use_llm": False,           # no local Ollama on a free host
        "cloud_enabled": False,
        "max_source_height": _env_int("VERTO_MAX_SOURCE_HEIGHT", 720),
        # keep every writable path inside the mounted data directory
        "work_dir": str(DATA_DIR / "storage" / "work"),
        "library_dir": str(DATA_DIR / "storage" / "library"),
        "models_dir": str(DATA_DIR / "storage" / "models"),
    })


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or (DATA_DIR / "settings.json")
        self._lock = threading.RLock()
        self._data = dict(DEFAULTS)
        self.load()

    # ------------------------------------------------------------------
    def load(self) -> dict:
        with self._lock:
            if self.path.exists():
                try:
                    loaded = json.loads(self.path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        for k, v in loaded.items():
                            if k in DEFAULTS:
                                self._data[k] = v
                except Exception:
                    pass
            self._data = self._normalize(self._data)
            return dict(self._data)

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(self.path)

    def _normalize(self, d: dict) -> dict:
        out = dict(d)
        # sanity checks
        if out.get("app_language") not in ("ru", "en"):
            out["app_language"] = "ru"
        out["clip_min"] = max(5, min(120, int(out.get("clip_min", 18))))
        out["clip_max"] = max(out["clip_min"] + 3, min(180, int(out.get("clip_max", 32))))
        out["clip_target"] = max(out["clip_min"], min(out["clip_max"], int(out.get("clip_target", 24))))
        out["video_height"] = 1920 if int(out.get("video_height", 1920)) >= 1600 else 1280
        if out.get("crop_mode") not in ("smart", "center", "blur", "fit"):
            out["crop_mode"] = "smart"
        out["fps"] = 30 if int(out.get("fps", 30)) >= 30 else 25
        out["clips_count"] = max(0, min(500, int(out.get("clips_count", 0))))
        out["max_clips"] = max(1, min(500, int(out.get("max_clips", 60))))
        out["max_source_height"] = max(360, min(2160, int(out.get("max_source_height", 1080))))
        if out.get("whisper_model") not in (
            "tiny", "base", "small", "medium", "large-v3", "large-v3-turbo",
        ):
            out["whisper_model"] = DEFAULTS["whisper_model"]

        # facecam composition
        if out.get("facecam_mode") not in ("auto", "pip", "split", "off"):
            out["facecam_mode"] = "auto"
        if out.get("facecam_corner") not in ("tl", "tr", "bl", "br"):
            out["facecam_corner"] = "br"
        try:
            out["facecam_size"] = max(16, min(55, int(out.get("facecam_size", 32))))
        except Exception:
            out["facecam_size"] = 32
        try:
            out["facecam_split"] = max(30, min(75, int(out.get("facecam_split", 55))))
        except Exception:
            out["facecam_split"] = 55
        try:
            out["facecam_radius"] = max(0, min(80, int(out.get("facecam_radius", 22))))
        except Exception:
            out["facecam_radius"] = 22

        # deep subtitle styling
        if out.get("subtitle_font") not in ("montserrat", "impact", "arial_black", "segoe",
                                            "bahnschrift", "trebuchet", "verdana", "georgia", "comic"):
            out["subtitle_font"] = "montserrat"
        if out.get("subtitle_weight") not in ("black", "extrabold", "semibold", "bold", "regular"):
            out["subtitle_weight"] = "extrabold"
        if out.get("subtitle_anim") not in ("pop", "bounce", "fade", "slide", "karaoke", "none"):
            out["subtitle_anim"] = "pop"
        for key, lo, hi, default in (
            ("subtitle_font_size", 32, 160, 78),
            ("subtitle_max_words", 1, 12, 5),
            ("subtitle_margin_v", 3, 50, 16),
            ("subtitle_box_opacity", 0, 100, 55),
            ("subtitle_box_padding", 0, 60, 14),
        ):
            try:
                out[key] = max(lo, min(hi, int(out.get(key, default))))
            except Exception:
                out[key] = default
        for key, lo, hi, default in (
            ("subtitle_letter_spacing", -4.0, 16.0, 0.4),
            ("subtitle_outline_width", 0.0, 16.0, 5.5),
            ("subtitle_shadow", 0.0, 12.0, 2.0),
            ("subtitle_glow", 0.0, 12.0, 0.0),
        ):
            try:
                out[key] = max(lo, min(hi, float(out.get(key, default))))
            except Exception:
                out[key] = default

        # YouTube upload
        if out.get("youtube_privacy") not in ("public", "unlisted", "private"):
            out["youtube_privacy"] = "public"
        if str(out.get("youtube_category", "24")) not in {
            "1", "2", "10", "15", "17", "19", "20", "22", "23", "24", "25", "26", "27", "28", "29",
        }:
            out["youtube_category"] = "24"
        if out.get("youtube_language") not in ("ru", "en"):
            out["youtube_language"] = "ru"
        out["youtube_made_for_kids"] = bool(out.get("youtube_made_for_kids"))
        out["youtube_notify_subscribers"] = bool(out.get("youtube_notify_subscribers", True))
        for key, limit in (
            ("youtube_tags", 800),
            ("youtube_title_suffix", 40),
            ("youtube_description", 4500),
        ):
            out[key] = str(out.get(key) or "")[:limit]
        return out

    # ------------------------------------------------------------------
    def get(self, key: str, default=None):
        with self._lock:
            return self._data.get(key, default)

    def all(self) -> dict:
        with self._lock:
            return dict(self._data)

    def update(self, patch: dict) -> dict:
        with self._lock:
            for k, v in patch.items():
                if k in DEFAULTS:
                    self._data[k] = v
            # The app language is the master switch: it also drives the language
            # of auto-written YouTube metadata unless the caller sets it too.
            if "app_language" in patch and "youtube_language" not in patch:
                self._data["youtube_language"] = self._data["app_language"]
            self._data = self._normalize(self._data)
            self.save()
            return dict(self._data)

    # ------------------------------------------------------------------
    def ensure_dirs(self) -> None:
        for key in ("work_dir", "library_dir", "models_dir"):
            Path(self.get(key)).mkdir(parents=True, exist_ok=True)

    @property
    def work_dir(self) -> Path:
        return Path(self.get("work_dir"))

    @property
    def library_dir(self) -> Path:
        return Path(self.get("library_dir"))

    @property
    def models_dir(self) -> Path:
        return Path(self.get("models_dir"))


settings = Settings()


def app_lang() -> str:
    """Current application language: ``ru`` (default) or ``en``."""
    return "en" if str(settings.get("app_language") or "ru").lower() == "en" else "ru"


def init_env() -> None:
    """Prepare environment variables (must run before heavy imports)."""
    settings.ensure_dirs()
    os.environ.setdefault("HF_HOME", str(settings.models_dir / "hf"))
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(settings.models_dir / "hf" / "hub"))
    os.environ.setdefault("XDG_CACHE_HOME", str(settings.models_dir / "cache"))
    os.environ.setdefault("OMP_NUM_THREADS", "8")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    # CUDA runtime DLLs shipped by the nvidia-* wheels (needed by ctranslate2)
    try:
        import sys

        sp = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
        if sp.exists():
            bins = [str(p) for p in sp.rglob("bin") if p.is_dir()]
            if bins:
                os.environ["PATH"] = ";".join(bins) + ";" + os.environ.get("PATH", "")
                if hasattr(os, "add_dll_directory"):
                    for b in bins:
                        try:
                            os.add_dll_directory(b)
                        except OSError:
                            pass
    except Exception:
        pass


def ffmpeg_path() -> str:
    return str(FFMPEG if FFMPEG.exists() else (shutil.which("ffmpeg") or "ffmpeg"))


def ffprobe_path() -> str:
    return str(FFPROBE if FFPROBE.exists() else (shutil.which("ffprobe") or "ffprobe"))


def rclone_path() -> str | None:
    if RCLONE.exists():
        return str(RCLONE)
    found = shutil.which("rclone")
    return found
