"""Backend log file, so problems in the installed app can be diagnosed.

macOS: ~/Library/Logs/InterviewCoach/backend.log (Console.app shows it too).
IC_LOG_DIR overrides the folder. Logs hold steps and sizes only, never transcripts,
screen text or keys. The file rotates at 1 MB and keeps 2 old copies.
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from pathlib import Path


def log_dir() -> Path:
    override = os.environ.get("IC_LOG_DIR")
    if override:
        return Path(override)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "InterviewCoach"
    return Path.home() / ".local" / "state" / "interview-coach"


def setup_logging() -> Path | None:
    folder = log_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = folder / "backend.log"
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=1_000_000, backupCount=2, encoding="utf-8"
        )
    except OSError:
        return None  # logging must never stop the app
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    app_log = logging.getLogger("app")
    app_log.setLevel(logging.INFO)
    app_log.addHandler(handler)
    os.chmod(path, 0o600)
    return path
