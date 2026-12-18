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


def app_identity() -> str:
    """Where the running app lives and its code-signing requirement, for the log.

    macOS matches Screen Recording and Microphone permission against this requirement. For an
    ad-hoc signed app it names one exact build (a cdhash), so a permission given to an older
    build doesn't count for this one.
    """
    import subprocess

    exe = Path(sys.executable).resolve()
    bundle = next((p for p in exe.parents if p.suffix == ".app"), None)
    if bundle is None:
        return f"not running from an app bundle ({exe})"
    try:
        out = subprocess.run(  # noqa: S603 - fixed system tool
            ["/usr/bin/codesign", "-dr", "-", str(bundle)],
            capture_output=True,
            text=True,
            timeout=10,
        )
        req = " ".join((out.stdout + out.stderr).split())[-300:]
    except (OSError, subprocess.SubprocessError) as exc:
        req = f"codesign unavailable ({exc})"
    return f"app {bundle} | {req}"
