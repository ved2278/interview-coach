"""Exit the backend if the desktop app that started it goes away (e.g. after a crash)."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable


def parent_alive(expected_ppid: int, getppid: Callable[[], int] = os.getppid) -> bool:
    # When the parent dies, the OS re-parents us (to launchd/init), so getppid() changes.
    return getppid() == expected_ppid


def start_parent_watchdog(
    expected_ppid: int | None,
    interval: float = 2.0,
    on_orphaned: Callable[[], None] = lambda: os._exit(0),
    getppid: Callable[[], int] = os.getppid,
) -> threading.Thread | None:
    if not expected_ppid:
        return None

    stop = threading.Event()

    def loop() -> None:
        while not stop.wait(interval):
            if not parent_alive(expected_ppid, getppid):
                on_orphaned()
                return

    thread = threading.Thread(target=loop, name="parent-watchdog", daemon=True)
    thread.stop = stop  # type: ignore[attr-defined]
    thread.start()
    return thread
