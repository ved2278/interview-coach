"""Entry point: `python -m app`. Reads IC_TOKEN and IC_PORT from the environment."""

from __future__ import annotations

import os
import sys

import uvicorn

from . import __version__
from .config import ConfigError, Settings
from .logs import app_identity, setup_logging
from .main import create_app
from .watchdog import start_parent_watchdog


def main() -> int:
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print(f"interview-coach backend: {exc}", file=sys.stderr)
        return 2
    log_file = setup_logging()
    if log_file is not None:
        import logging

        logging.getLogger("app").info("backend %s starting (pid %d)", __version__, os.getpid())
        if sys.platform == "darwin":
            logging.getLogger("app").info("%s", app_identity())
    parent = os.environ.get("IC_PARENT_PID", "")
    start_parent_watchdog(int(parent) if parent.isdigit() else None)
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_level="warning",
        ws_max_size=64 * 1024,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
