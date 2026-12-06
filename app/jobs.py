"""Background job worker that runs the full pipeline."""
from __future__ import annotations

import json
import queue
import re
import shutil
import threading
import time
import traceback
from pathlib import Path

from . import db
from .config import settings
from .i18n import tr
from .pipeline import cloud
from .pipeline.download import download, is_url
from .pipeline.analyze import audio_energy
from .pipeline.metadata import generate_for_clip
from .pipeline.render import make_thumb, render_clip
from .pipeline.segment import plan_clips
from .pipeline.transcribe import load_transcript, transcribe
from .pipeline.utils import Canceled, JobContext, media_info, release_memory, safe_filename


class _CloudUploader:
    """Serial background uploads so a slow cloud never blocks rendering."""

    def __init__(self) -> None:
        self._q: queue.Queue[tuple] = queue.Queue()
        self._pending: set[str] = set()
        self._lock = threading.Lock()
        threading.Thread(target=self._loop, name="cloud-upload", daemon=True).start()

    def submit(self, clip_id: str, path: Path, remote: str, remote_dir: str,
               delete_after: bool, log_path: Path | None) -> None:
        with self._lock:
            if clip_id in self._pending:
                return
            self._pending.add(clip_id)
        try:
            db.update_clip(clip_id, cloud_status="queued")
        except Exception:
            pass
        self._q.put((clip_id, Path(path), remote, remote_dir, bool(delete_after), log_path))

    def _log(self, log_path: Path | None, message: str) -> None:
        if not log_path:
            return
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%H:%M:%S')}] {message}\n")
        except Exception:
            pass

    def _loop(self) -> None:
        while True:
            clip_id, path, remote, remote_dir, delete_after, log_path = self._q.get()
            try:
                self._log(log_path, tr(
                    f"Загрузка в облако: {remote}:{remote_dir}",
                    f"Uploading to the cloud: {remote}:{remote_dir}"))
                ok, msg = cloud.upload(path, remote, remote_dir, ctx=None,
                                       delete_after=delete_after, timeout=1800)
                if ok:
                    url = cloud.public_link(remote, remote_dir, path.name)
                    db.update_clip(clip_id, cloud_status="uploaded", cloud_url=url)
                    self._log(log_path, tr("Клип загружен в облако",
                                           "Clip uploaded to the cloud"))
                else:
                    db.update_clip(clip_id, cloud_status="error")
                    self._log(log_path, tr(
                        f"Облако: клип остался локально — {msg}",
                        f"Cloud: clip kept locally — {msg}"))
            except Exception as e:
                try:
                    db.update_clip(clip_id, cloud_status="error")
                except Exception:
                    pass
                self._log(log_path, tr(
                    f"Облако: клип остался локально — {e}",
                    f"Cloud: clip kept locally — {e}"))
            finally:
                with self._lock:
                    self._pending.discard(clip_id)
                self._q.task_done()


cloud_uploader = _CloudUploader()


class JobManager:
    def __init__(self):
        self.q: queue.Queue[str] = queue.Queue()
        self.cancel_events: dict[str, threading.Event] = {}
        self.current: str | None = None
        self.thread = threading.Thread(target=self._loop, name="pipeline-worker", daemon=True)

    def start(self):
        db.recover_jobs()
        for job in db.list_jobs(200):
            if job["status"] == "queued":
                self.q.put(job["id"])
        self.thread.start()

    def enqueue(self, job_id: str):
        self.cancel_events[job_id] = threading.Event()
        self.q.put(job_id)

    def cancel(self, job_id: str):
        ev = self.cancel_events.get(job_id)
        if ev:
            ev.set()
        job = db.get_job(job_id)
        if not job:
            return
        if job["status"] == "queued":
            db.update_job(job_id, status="canceled", finished_at=time.time(),
                          message=tr("Отменено", "Canceled"))
        elif job["status"] == "running":
            # instant feedback: the worker finalizes the status once the
            # running subprocess is actually killed
            db.update_job(job_id, stage="cancel", message=tr("Отмена…", "Canceling…"))

    def resume(self, job_id: str, params: dict):
        """Re-run an existing job in place, reusing its downloaded source,
        transcript and audio analysis instead of starting a new request."""
        if self.current == job_id:
            return
        self.cancel_events[job_id] = threading.Event()
        db.update_job(job_id, status="queued", progress=0.0, stage="queued",
                      message=tr("В очереди", "Queued"), error=None, started_at=None,
                      finished_at=None, params=params)
        self.q.put(job_id)

    def discard(self, job_id: str):
        """Remove a job from the queue and the database; abort it if running."""
        ev = self.cancel_events.pop(job_id, None)
        if ev:
            ev.set()
        db.delete_job(job_id)

    # ------------------------------------------------------------------
    def _loop(self):
        while True:
            job_id = self.q.get()
            try:
                self._process(job_id)
            except Exception as e:
                print("worker error:", e, flush=True)
                traceback.print_exc()
            finally:
                self.q.task_done()

    # ------------------------------------------------------------------
    def _process(self, job_id: str):
        job = db.get_job(job_id)
        if not job:
            self.cancel_events.pop(job_id, None)
            return
        if job["status"] != "queued":
            return
        project = db.get_project(job["project_id"])
        if not project:
            db.update_job(job_id, status="failed", error=tr("Проект не найден", "Project not found"),
                          finished_at=time.time())
            return

        params = job.get("params") or {}
        cfg = settings.all()
        cfg.update({k: v for k, v in params.items() if v is not None})

        work_dir = settings.work_dir / project["id"]
        work_dir.mkdir(parents=True, exist_ok=True)
        log_path = work_dir / "job.log"
        cancel = self.cancel_events.setdefault(job_id, threading.Event())
        self.current = job_id

        db.update_job(job_id, status="running", started_at=time.time(), progress=0.0,
                      stage="start", message=tr("Запуск", "Starting"), log_path=str(log_path))

        last_write = [0.0]

        def updater(progress: float, stage: str, message: str):
            now = time.time()
            if now - last_write[0] >= 0.6 or progress >= 1.0:
                last_write[0] = now
                db.update_job(job_id, progress=round(progress, 4), stage=stage, message=message)

        ctx = JobContext(job_id, log_path, cancel, updater)
        try:
            self._run(ctx, job, project, cfg, work_dir)
            db.update_job(job_id, status="done", progress=1.0, stage="done",
                          message=tr("Готово", "Done"), finished_at=time.time())
            db.update_project(project["id"], status="done")
        except Canceled:
            ctx.log(tr("Задача отменена пользователем", "Job canceled by user"))
            db.update_job(job_id, status="canceled", finished_at=time.time(),
                          message=tr("Отменено", "Canceled"))
            db.update_project(project["id"], status="canceled")
        except Exception as e:
            msg = str(e)
            ctx.log(tr("ОШИБКА: ", "ERROR: ") + msg)
            ctx.log(traceback.format_exc())
            db.update_job(job_id, status="failed", error=msg[-2000:], finished_at=time.time(),
                          message=tr("Ошибка: ", "Error: ") + msg.splitlines()[0][:200])
            db.update_project(project["id"], status="failed")
        finally:
            self.current = None
            # only drop our own event: a resume may have installed a fresh one
            if self.cancel_events.get(job_id) is cancel:
                self.cancel_events.pop(job_id, None)

    # ------------------------------------------------------------------
    def _run(self, ctx: JobContext, job: dict, project: dict, cfg: dict, work_dir: Path):
        pid = project["id"]
        kind = project["source_kind"]
        source = project["source"]
        params = job.get("params") or {}
        reuse = bool(params.get("reuse"))
        resume = bool(params.get("resume"))

        # ---- 1. source -------------------------------------------------
        ctx.set(0.0, "download", tr("Подготовка источника…", "Preparing source…"))
        src_path: Path | None = None
        meta: dict = {}
        existing = sorted(work_dir.glob("source.*"), key=lambda p: p.stat().st_size, reverse=True)
        existing = [p for p in existing if p.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov")]
        if reuse and existing:
            src_path = existing[0]
            ctx.log(tr(f"Используем уже скачанный файл: {src_path.name}",
                       f"Using the already downloaded file: {src_path.name}"))
            ctx.set(1.0, "download", tr("Источник готов", "Source ready"))
        elif kind == "url":
            db.update_project(pid, status="downloading")
            src_path, meta = download(
                source, work_dir, ctx,
                max_height=int(cfg.get("max_source_height", 1080)),
                cookies_from_browser=cfg.get("cookies_from_browser") or "",
                cookies_file=cfg.get("cookies_file") or "",
            )
            db.update_project(pid, title=meta.get("title") or project.get("title") or "",
                              duration=float(meta.get("duration") or 0), meta=meta)
        else:
            src_path = Path(source)
            if not src_path.exists():
                raise RuntimeError(tr(f"Файл не найден: {source}", f"File not found: {source}"))
            try:
                meta = media_info(src_path)
            except Exception:
                meta = {}
            ctx.set(1.0, "download", tr("Файл готов", "File ready"))

        info = media_info(src_path)
        duration = float(info.get("duration") or meta.get("duration") or 0)
        ctx.log(tr(f"Источник: {src_path.name} · {info.get('width')}x{info.get('height')} · {duration/60:.1f} мин",
                   f"Source: {src_path.name} · {info.get('width')}x{info.get('height')} · {duration/60:.1f} min"))
        if duration <= 1:
            raise RuntimeError(tr("Не удалось определить длительность видео",
                                  "Could not determine the video duration"))

        # ---- 2. transcription -----------------------------------------
        translate = str(cfg.get("app_language") or "ru").lower() == "en"
        ctx.set(0.0, "transcribe", tr("Распознавание речи…", "Speech recognition…"))
        transcript = load_transcript(work_dir) if reuse else None
        # Switching the app language must not reuse a transcript in the old
        # language: re-run Whisper so subtitles match the selected version.
        if transcript is not None and translate and transcript.get("output_language") != "en":
            transcript = None
        if transcript is None:
            db.update_project(pid, status="transcribing")
            transcript = transcribe(src_path, work_dir, ctx, language=cfg.get("language", "auto"),
                                    model_name=cfg.get("whisper_model"), duration=duration,
                                    translate_to_english=translate)
            db.update_project(pid, language=transcript.get("language"), duration=transcript.get("duration") or duration)
        else:
            ctx.log(tr("Используем сохранённую расшифровку", "Using the saved transcript"))
            ctx.set(1.0, "transcribe", tr("Расшифровка загружена", "Transcript loaded"))
        audio_file = work_dir / "audio.wav"

        # ---- 3. audio energy ------------------------------------------
        ctx.set(0.0, "analyze", tr("Анализ звука…", "Audio analysis…"))
        # Reuse the WAV that speech recognition just wrote: no second decode
        # of the whole source just to measure loudness.
        energy = audio_energy(src_path, work_dir, ctx,
                              audio_path=audio_file if audio_file.exists() else None)
        if audio_file.exists():
            try:
                audio_file.unlink()
            except Exception:
                pass

        # ---- 4. clip planning -----------------------------------------
        db.update_project(pid, status="analyzing")
        ctx.set(0.0, "segment", tr("Подбор фрагментов…", "Selecting fragments…"))
        plan_path = work_dir / "plan.json"
        plan = None
        # a resumed job must pick up the exact same plan, not re-rank with the LLM
        if resume and plan_path.exists():
            try:
                plan = json.loads(plan_path.read_text(encoding="utf-8"))
                ctx.log(tr("Используем сохранённый план фрагментов", "Using the saved clip plan"))
            except Exception:
                plan = None
        if not plan:
            plan = plan_clips(transcript, energy, ctx, cfg)
            try:
                plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        if not plan:
            raise RuntimeError(tr("Не удалось подобрать фрагменты (слишком мало речи)",
                                  "Could not select fragments (not enough speech)"))
        ctx.set(1.0, "segment", tr(f"Подобрано {len(plan)} фрагментов", f"Selected {len(plan)} fragments"))

        # Whisper is unloaded at the end of transcription, but Python/glibc may
        # still hold its pages. Return them before ffmpeg allocates frame buffers.
        release_memory()

        # ---- 5. render -------------------------------------------------
        db.update_project(pid, status="rendering")
        title_slug = safe_filename(project.get("title") or meta.get("title") or "stream", 40)
        project_dir = settings.library_dir / f"{title_slug}_{pid[-4:]}"
        project_dir.mkdir(parents=True, exist_ok=True)
        db.update_project(pid, meta={**(project.get("meta") or {}), **meta, "library_dir": str(project_dir)})

        previous = db.list_clips(pid)
        if not resume:
            # a fresh run / rebuild starts from a clean library folder
            for old in previous:
                try:
                    Path(old["path"]).unlink(missing_ok=True)
                    if old.get("thumb"):
                        Path(old["thumb"]).unlink(missing_ok=True)
                except Exception:
                    pass
                db.delete_clip(old["id"])
            previous = []

        # resume keeps clips that were already rendered for the same window
        by_window = {
            (round(float(c["start"]), 1), round(float(c["end"]), 1)): c
            for c in previous
        }
        kept: set[str] = set()

        def upload_cloud(rec: dict, path: Path) -> None:
            if not (cfg.get("cloud_enabled") and cfg.get("cloud_remote")):
                return
            cloud_uploader.submit(
                rec["id"],
                path,
                cfg["cloud_remote"],
                cfg.get("cloud_path") or "ShortsForge",
                bool(cfg.get("cloud_delete_local")),
                ctx.log_path,
            )

        n = len(plan)
        for i, clip in enumerate(plan):
            ctx.check_cancel()
            key = (round(float(clip["start"]), 1), round(float(clip["end"]), 1))
            prev = by_window.get(key) if resume else None
            if prev and prev.get("path") and Path(prev["path"]).exists():
                kept.add(prev["id"])
                db.update_clip(prev["id"], idx=i, title=clip.get("title") or prev.get("title"),
                               text=clip.get("text") or "", score=clip.get("score") or 0.0,
                               meta={"reasons": clip.get("reasons") or [],
                                     "source": str(src_path)})
                ctx.log(tr(f"Клип {i+1}/{n} уже готов — пропускаем рендер",
                           f"Clip {i+1}/{n} is ready — skipping render"))
                ctx.set(i / n, "render", tr(f"Клип {i+1}/{n} уже готов", f"Clip {i+1}/{n} is ready"))
                prev_meta = dict(prev.get("meta") or {})
                if cfg.get("auto_metadata", True) and not prev_meta.get("yt_description"):
                    try:
                        gen = generate_for_clip(clip.get("text") or "", clip.get("title") or "",
                                                cfg, project.get("title") or "", ctx)
                        prev_meta["yt_description"] = gen["description"]
                        prev_meta["yt_tags"] = gen["tags"]
                        prev_meta["yt_language"] = gen.get("language")
                        if gen.get("title"):
                            prev_meta["yt_title"] = gen["title"]
                        db.update_clip(prev["id"], meta=prev_meta)
                        prev["meta"] = prev_meta
                    except Exception as e:
                        ctx.log(tr(f"Авто-описание не создано: {e}",
                                   f"Auto description failed: {e}"))
                if prev.get("cloud_status") != "uploaded":
                    upload_cloud(prev, Path(prev["path"]))
                continue

            ctx.set(i / n, "render", tr(f"Рендер {i+1}/{n}: {clip.get('title','')[:50]}",
                                        f"Render {i+1}/{n}: {clip.get('title','')[:50]}"))
            name = f"{i+1:02d}_{safe_filename(clip.get('title') or 'clip', 40)}"
            out_path = project_dir / (name + ".mp4")
            suffix = 1
            while out_path.exists():
                out_path = project_dir / f"{name}_{suffix}.mp4"
                suffix += 1

            def clip_progress(frac: float, i=i, n=n):
                ctx.set((i + frac) / n, "render",
                        tr(f"Рендер {i+1}/{n} · {frac*100:.0f}%", f"Render {i+1}/{n} · {frac*100:.0f}%"))

            render_clip(src_path, clip, work_dir, out_path, cfg, transcript, ctx,
                        progress_cb=clip_progress, src_info=info)
            thumb = out_path.with_suffix(".jpg")
            make_thumb(out_path, thumb, ctx)

            clip_meta = {"reasons": clip.get("reasons") or [], "source": str(src_path)}
            if cfg.get("auto_metadata", True):
                try:
                    gen = generate_for_clip(clip.get("text") or "", clip.get("title") or "",
                                            cfg, project.get("title") or "", ctx)
                    clip_meta["yt_description"] = gen["description"]
                    clip_meta["yt_tags"] = gen["tags"]
                    clip_meta["yt_language"] = gen.get("language")
                    if gen.get("title"):
                        clip_meta["yt_title"] = gen["title"]
                except Exception as e:
                    ctx.log(tr(f"Авто-описание не создано: {e}",
                               f"Auto description failed: {e}"))

            rec = db.create_clip(
                project_id=pid, idx=i, start=clip["start"], end=clip["end"],
                duration=clip.get("duration") or (clip["end"] - clip["start"]),
                title=clip.get("title") or tr(f"Фрагмент {i+1}", f"Clip {i+1}"), text=clip.get("text") or "",
                score=clip.get("score") or 0.0, path=str(out_path),
                thumb=str(thumb) if thumb.exists() else None,
                size=out_path.stat().st_size if out_path.exists() else 0,
                meta=clip_meta,
            )
            kept.add(rec["id"])
            upload_cloud(rec, out_path)

        # drop leftover clips from a previous attempt that are not in this plan
        for old in previous:
            if old["id"] in kept:
                continue
            try:
                Path(old["path"]).unlink(missing_ok=True)
                if old.get("thumb"):
                    Path(old["thumb"]).unlink(missing_ok=True)
            except Exception:
                pass
            db.delete_clip(old["id"])

        # ---- 6. cleanup ------------------------------------------------
        ctx.set(0.0, "finalize", tr("Завершение…", "Finishing…"))
        if cfg.get("delete_source", True) and kind == "url" and src_path:
            try:
                src_path.unlink(missing_ok=True)
                ctx.log(tr("Исходное видео удалено с диска (оно осталось в облаке/на YouTube)",
                           "Source video removed from disk (it remains in the cloud/on YouTube)"))
            except Exception as e:
                ctx.log(tr(f"Не удалось удалить исходник: {e}",
                           f"Could not delete the source: {e}"))
        ctx.set(1.0, "finalize", tr("Готово", "Done"))


manager = JobManager()
