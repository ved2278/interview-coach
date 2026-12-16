"""Region capture with the macOS screencapture tool (the system crosshair, no extra window)."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import uuid
from pathlib import Path

SCREENCAPTURE = "/usr/sbin/screencapture"
SELECT_TIMEOUT_S = 120.0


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


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)
    try:
        path.parent.rmdir()
    except OSError:
        pass


def discard(path: Path) -> None:
    """Delete a captured image and its private folder."""
    _remove(path)
