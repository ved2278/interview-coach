"""Region capture with the macOS screencapture tool (the system crosshair, no extra window)."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import uuid
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

SCREENCAPTURE = "/usr/sbin/screencapture"
SELECT_TIMEOUT_S = 120.0


# System overlays that are never the window you're working in.
IGNORED_OWNERS = {
    "Window Server",
    "Dock",
    "Control Center",
    "Notification Center",
    "SystemUIServer",
    "Spotlight",
    "screencaptureui",
    "Screenshot",
}
MIN_WIDTH, MIN_HEIGHT = 300, 200


class ScreenError(Exception):
    """A capture or OCR problem the user can act on."""


async def capture_region(timeout_s: float = SELECT_TIMEOUT_S) -> Path | None:
    """Let the user drag over a region; returns the PNG path, or None if they pressed Esc.

    The image goes to a private (0700) temporary folder and the caller deletes it right after
    reading the text.
    """
    if sys.platform != "darwin":
        raise ScreenError("Screen capture works on macOS only.")
    folder = Path(tempfile.mkdtemp(prefix="ic-screen-"))  # mode 0700
    path = folder / f"region-{uuid.uuid4().hex}.png"
    # -i interactive selection, -x no shutter sound, -o no window shadow, -r no DPI metadata
    proc = await asyncio.create_subprocess_exec(
        SCREENCAPTURE,
        "-i",
        "-x",
        "-o",
        "-r",
        str(path),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(proc.wait(), timeout_s)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        _remove(path)
        return None
    if path.exists() and path.stat().st_size > 0:
        return path
    _remove(path)
    return None


def pick_window(
    windows: Iterable[Mapping[str, Any]], exclude_pids: set[int]
) -> tuple[int, str] | None:
    """The front-most normal app window that isn't ours (list is ordered front to back)."""
    for w in windows:
        if int(w.get("kCGWindowLayer", 0)) != 0:  # menus, overlays, always-on-top panels
            continue
        if int(w.get("kCGWindowOwnerPID", -1)) in exclude_pids:
            continue
        owner = str(w.get("kCGWindowOwnerName", ""))
        if owner in IGNORED_OWNERS or "interview coach" in owner.lower():
            continue
        if float(w.get("kCGWindowAlpha", 1)) == 0:
            continue
        bounds = w.get("kCGWindowBounds") or {}
        if bounds.get("Width", 0) < MIN_WIDTH or bounds.get("Height", 0) < MIN_HEIGHT:
            continue
        return int(w["kCGWindowNumber"]), owner
    return None


def _our_pids() -> set[int]:
    pids = {os.getpid(), os.getppid()}
    parent = os.environ.get("IC_PARENT_PID", "")
    if parent.isdigit():
        pids.add(int(parent))
    return pids


def _list_windows() -> list[Mapping[str, Any]]:
    try:
        import Quartz  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ScreenError(
            "Window capture needs the macOS Quartz bindings: run scripts/setup-dev.sh."
        ) from exc
    opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    return list(Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or [])


async def capture_front_window(
    list_windows: Any = None, timeout_s: float = 20.0
) -> tuple[Path, str] | None:
    """One click: capture the window you were working in (not Interview Coach itself).

    Falls back to the main display if no suitable window is found.
    Returns (png path, what was captured) or None if nothing was captured.
    """
    if sys.platform != "darwin":
        raise ScreenError("Screen capture works on macOS only.")
    windows = (list_windows or _list_windows)()
    picked = pick_window(windows, _our_pids())
    folder = Path(tempfile.mkdtemp(prefix="ic-screen-"))  # mode 0700
    path = folder / f"window-{uuid.uuid4().hex}.png"
    if picked:
        args, label = ["-l", str(picked[0])], picked[1]
    else:
        args, label = ["-m"], "main display"
    proc = await asyncio.create_subprocess_exec(
        SCREENCAPTURE,
        "-x",
        "-o",
        "-r",
        *args,
        str(path),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(proc.wait(), timeout_s)
    except TimeoutError:
        proc.kill()
        await proc.wait()
    if path.exists() and path.stat().st_size > 0:
        return path, label
    _remove(path)
    return None


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)
    try:
        path.parent.rmdir()
    except OSError:
        pass


def discard(path: Path) -> None:
    """Delete a captured image and its private folder."""
    _remove(path)
