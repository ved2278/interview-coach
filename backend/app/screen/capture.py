"""Region capture with the macOS screencapture tool (the system crosshair, no extra window)."""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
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


log = logging.getLogger(__name__)

SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"
NO_PERMISSION = (
    "macOS is blocking Screen Recording for this copy of Interview Coach. Each new build has a "
    "new signature, so an old tick no longer counts. Fix: quit Interview Coach (⌘Q), run "
    "`tccutil reset ScreenCapture io.github.ved2278.interviewcoach` in Terminal, open "
    "Interview Coach, press Analyze Screen and choose Open System Preferences, tick "
    "Interview Coach, then quit and reopen it. If it still fails, restart the Mac once."
)


class ScreenError(Exception):
    """A capture or OCR problem the user can act on."""


def screen_access() -> bool | None:
    """Does macOS let this app record the screen? None when it can't be checked.

    macOS ties the permission to the app's exact signature. An update (a new ad-hoc
    signed build) can look ticked in System Preferences and still be refused.
    """
    try:
        import Quartz  # type: ignore[import-not-found]
    except ImportError:
        return None
    preflight = getattr(Quartz, "CGPreflightScreenCaptureAccess", None)
    return None if preflight is None else bool(preflight())


_asked = False


def check_screen_access() -> bool | None:
    """Log the access state and, if macOS says no, show its prompt once per run.

    The answer is only advice: it is never used on its own to refuse a capture, because it
    can lag behind what the user just changed. The capture result decides.
    """
    global _asked
    access = screen_access()
    log.info("screen recording access (preflight): %s", access)
    if access is False and not _asked:
        _asked = True
        try:
            import Quartz  # type: ignore[import-not-found]

            request = getattr(Quartz, "CGRequestScreenCaptureAccess", None)
            if request is not None:
                request()  # macOS's own prompt; adds the app to the list when it can
        except ImportError:
            pass
    return access


def open_screen_settings() -> None:
    try:
        subprocess.Popen(["/usr/bin/open", SETTINGS_URL])  # noqa: S603 - fixed system tool
    except OSError:
        pass


def permission_error() -> ScreenError:
    open_screen_settings()
    return ScreenError(NO_PERMISSION)


async def capture_region(timeout_s: float = SELECT_TIMEOUT_S) -> Path | None:
    """Let the user drag over a region; returns the PNG path, or None if they pressed Esc.

    The image goes to a private (0700) temporary folder and the caller deletes it right after
    reading the text.
    """
    if sys.platform != "darwin":
        raise ScreenError("Screen capture works on macOS only.")
    check_screen_access()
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
    access = check_screen_access()
    windows = (list_windows or _list_windows)()
    picked = pick_window(windows, _our_pids())
    log.info("window capture: %d windows listed, picked %s", len(windows), picked)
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
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, err = await asyncio.wait_for(proc.communicate(), timeout_s)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        _remove(path)
        raise ScreenError("Screen capture timed out. Try Analyze Screen again.") from None
    size = path.stat().st_size if path.exists() else 0
    detail = (err or b"").decode(errors="replace").strip()[:200]
    log.info("screencapture %s exit=%s bytes=%d %s", args, proc.returncode, size, detail)
    if size > 0:
        return path, label
    _remove(path)
    # One click never "cancels": an empty result is a failure the user must hear about.
    if access is False:
        raise permission_error()
    reason = detail or f"exit code {proc.returncode}"
    raise ScreenError(f"Couldn't capture the {label} window ({reason}). Try Analyze Screen again.")


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)
    try:
        path.parent.rmdir()
    except OSError:
        pass


def discard(path: Path) -> None:
    """Delete a captured image and its private folder."""
    _remove(path)
