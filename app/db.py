"""SQLite storage for projects, jobs and clips."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .config import DATA_DIR
from .i18n import tr

DB_PATH = DATA_DIR / "app.db"

_local = threading.local()


def _conn() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(str(DB_PATH), timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        _local.conn = conn
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    title TEXT,
    source_kind TEXT,
    source TEXT,
    status TEXT DEFAULT 'new',
    language TEXT,
    duration REAL DEFAULT 0,
    meta TEXT DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    kind TEXT DEFAULT 'process',
    status TEXT DEFAULT 'queued',
    stage TEXT,
    progress REAL DEFAULT 0,
    message TEXT,
    error TEXT,
    created_at REAL,
    started_at REAL,
    finished_at REAL,
    log_path TEXT,
    params TEXT DEFAULT '{}',
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS clips (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    idx INTEGER,
    start REAL,
    "end" REAL,
    duration REAL,
    title TEXT,
    text TEXT,
    score REAL,
    path TEXT,
    thumb TEXT,
    size INTEGER,
    cloud_status TEXT DEFAULT 'local',
    cloud_url TEXT,
    youtube_status TEXT DEFAULT 'none',
    youtube_url TEXT,
    youtube_id TEXT,
    youtube_error TEXT,
    youtube_progress REAL DEFAULT 0,
    youtube_at REAL,
    created_at REAL,
    meta TEXT DEFAULT '{}',
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_clips_project ON clips(project_id);
CREATE INDEX IF NOT EXISTS idx_jobs_project ON jobs(project_id);
"""


CLIP_MIGRATIONS = {
    "youtube_status": "TEXT DEFAULT 'none'",
    "youtube_url": "TEXT",
    "youtube_id": "TEXT",
    "youtube_error": "TEXT",
    "youtube_progress": "REAL DEFAULT 0",
    "youtube_at": "REAL",
}


def init() -> None:
    c = _conn()
    c.executescript(SCHEMA)
    # Databases created before YouTube support get the new columns in place.
    existing = {row["name"] for row in c.execute("PRAGMA table_info(clips)").fetchall()}
    for name, decl in CLIP_MIGRATIONS.items():
        if name not in existing:
            c.execute(f'ALTER TABLE clips ADD COLUMN "{name}" {decl}')
    c.commit()


def new_id(prefix: str = "") -> str:
    return prefix + uuid.uuid4().hex[:12]


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k in ("meta", "params"):
        if k in d and isinstance(d[k], str):
            try:
                d[k] = json.loads(d[k]) if d[k] else {}
            except Exception:
                d[k] = {}
    return d


def _rows(rs) -> list[dict]:
    return [_row(r) for r in rs]


# ----------------------------------------------------------------------
# projects
def create_project(kind: str, source: str, title: str = "", params: dict | None = None) -> dict:
    pid = new_id("p_")
    c = _conn()
    c.execute(
        "INSERT INTO projects(id, created_at, title, source_kind, source, status, meta) VALUES(?,?,?,?,?,?,?)",
        (pid, time.time(), title or "", kind, source, "new", json.dumps(params or {}, ensure_ascii=False)),
    )
    c.commit()
    return get_project(pid)  # type: ignore


def get_project(pid: str) -> dict | None:
    c = _conn()
    return _row(c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())


def list_projects(limit: int = 200) -> list[dict]:
    c = _conn()
    return _rows(c.execute("SELECT * FROM projects ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall())


def update_project(pid: str, **fields: Any) -> None:
    if not fields:
        return
    keys = []
    vals = []
    for k, v in fields.items():
        if k == "meta" and isinstance(v, (dict, list)):
            v = json.dumps(v, ensure_ascii=False)
        keys.append(f'"{k}"=?')
        vals.append(v)
    vals.append(pid)
    c = _conn()
    c.execute(f"UPDATE projects SET {', '.join(keys)} WHERE id=?", vals)
    c.commit()


def delete_project(pid: str) -> None:
    c = _conn()
    c.execute("DELETE FROM projects WHERE id=?", (pid,))
    c.commit()


# ----------------------------------------------------------------------
# jobs
def create_job(project_id: str, params: dict | None = None, kind: str = "process") -> dict:
    jid = new_id("j_")
    c = _conn()
    c.execute(
        "INSERT INTO jobs(id, project_id, kind, status, created_at, params) VALUES(?,?,?,?,?,?)",
        (jid, project_id, kind, "queued", time.time(), json.dumps(params or {}, ensure_ascii=False)),
    )
    c.commit()
    return get_job(jid)  # type: ignore


def get_job(jid: str) -> dict | None:
    c = _conn()
    return _row(c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())


def list_jobs(limit: int = 100) -> list[dict]:
    c = _conn()
    return _rows(c.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall())


def update_job(jid: str, **fields: Any) -> None:
    if not fields:
        return
    keys = []
    vals = []
    for k, v in fields.items():
        if k in ("meta", "params") and isinstance(v, (dict, list)):
            v = json.dumps(v, ensure_ascii=False)
        keys.append(f'"{k}"=?')
        vals.append(v)
    vals.append(jid)
    c = _conn()
    c.execute(f"UPDATE jobs SET {', '.join(keys)} WHERE id=?", vals)
    c.commit()


def delete_job(jid: str) -> None:
    c = _conn()
    c.execute("DELETE FROM jobs WHERE id=?", (jid,))
    c.commit()


def next_queued_job() -> dict | None:
    c = _conn()
    r = c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
    return _row(r)


def recover_jobs() -> None:
    """Mark jobs that were running when the app died; keep queued ones for restart."""
    c = _conn()
    c.execute(
        "UPDATE jobs SET status='failed', error=?, finished_at=? WHERE status='running'",
        (tr("Прервано: приложение было закрыто", "Interrupted: the app was closed"), time.time()),
    )
    c.commit()


# ----------------------------------------------------------------------
# clips
def create_clip(**fields: Any) -> dict:
    cid = fields.pop("id", None) or new_id("c_")
    fields["id"] = cid
    fields.setdefault("created_at", time.time())
    for k in ("meta",):
        if isinstance(fields.get(k), (dict, list)):
            fields[k] = json.dumps(fields[k], ensure_ascii=False)
    cols = []
    vals = []
    for k, v in fields.items():
        cols.append(f'"{k}"')
        vals.append(v)
    c = _conn()
    c.execute(f"INSERT INTO clips({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)})", vals)
    c.commit()
    return get_clip(cid)  # type: ignore


def get_clip(cid: str) -> dict | None:
    c = _conn()
    return _row(c.execute("SELECT * FROM clips WHERE id=?", (cid,)).fetchone())


def list_clips(project_id: str | None = None, limit: int = 500) -> list[dict]:
    c = _conn()
    if project_id:
        return _rows(
            c.execute("SELECT * FROM clips WHERE project_id=? ORDER BY idx LIMIT ?", (project_id, limit)).fetchall()
        )
    return _rows(c.execute("SELECT * FROM clips ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall())


def update_clip(cid: str, **fields: Any) -> None:
    if not fields:
        return
    keys = []
    vals = []
    for k, v in fields.items():
        if k == "meta" and isinstance(v, (dict, list)):
            v = json.dumps(v, ensure_ascii=False)
        keys.append(f'"{k}"=?')
        vals.append(v)
    vals.append(cid)
    c = _conn()
    c.execute(f"UPDATE clips SET {', '.join(keys)} WHERE id=?", vals)
    c.commit()


def delete_clip(cid: str) -> None:
    c = _conn()
    c.execute("DELETE FROM clips WHERE id=?", (cid,))
    c.commit()


def clips_count(project_id: str) -> int:
    c = _conn()
    r = c.execute("SELECT COUNT(*) FROM clips WHERE project_id=?", (project_id,)).fetchone()
    return int(r[0]) if r else 0
