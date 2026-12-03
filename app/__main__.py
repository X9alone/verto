from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from .config import DATA_DIR
from .main import app  # noqa: F401


def _setup_logging() -> None:
    root = logging.getLogger()
    if root.handlers:
        return
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    log_dir = DATA_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        log_dir / "server.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    if sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(fmt)
        root.addHandler(stream)


def run():
    import os

    import uvicorn

    _setup_logging()
    port = 8765
    for arg in sys.argv[1:]:
        if arg.isdigit():
            port = int(arg)
    for env_name in ("VERTO_PORT", "PORT"):
        value = os.environ.get(env_name, "").strip()
        if value.isdigit():
            port = int(value)
            break
    host = os.environ.get("VERTO_HOST", "").strip() or "127.0.0.1"
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info",
        access_log=False,
        log_config=None,
    )


if __name__ == "__main__":
    run()
