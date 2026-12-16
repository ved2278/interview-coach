"""Shrink a screenshot for vision models (on the Mac, with the built-in sips tool)."""

from __future__ import annotations

import struct
import subprocess
from pathlib import Path

# Mistral's vision models downscale anything above 1540 px; Claude and Groq accept this size.
MAX_SIDE = 1540
SIPS = "/usr/bin/sips"


def png_size(path: Path) -> tuple[int, int] | None:
    with path.open("rb") as f:
        head = f.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    width, height = struct.unpack(">II", head[16:24])
    return width, height


def prepare_for_model(path: Path) -> tuple[bytes, str] | None:
    """JPEG (quality 80, longest side <= 1540 px) for the AI; None if sips is unavailable."""
    out = path.with_suffix(".jpg")
    args = [SIPS, "-s", "format", "jpeg", "-s", "formatOptions", "80"]
    size = png_size(path)
    if size and max(size) > MAX_SIDE:
        args += ["-Z", str(MAX_SIDE)]
    try:
        subprocess.run(  # noqa: S603 - fixed system tool, our own temp file paths
            [*args, str(path), "--out", str(out)],
            check=True,
            capture_output=True,
            timeout=20,
        )
        return out.read_bytes(), "image/jpeg"
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        out.unlink(missing_ok=True)
