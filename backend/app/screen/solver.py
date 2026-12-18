"""Screen analysis: capture -> on-device OCR (+ image for vision models) -> solution card.

Two triggers share this pipeline:
- the "Analyze Screen" button captures the window you were working in (one click);
- Cmd+Shift+2 lets you drag over a region first.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from .capture import (
    ScreenError,
    capture_front_window,
    capture_region,
    discard,
    permission_error,
    screen_access,
)
from .image import prepare_for_model
from .ocr import recognize_text

log = logging.getLogger(__name__)

MIN_TEXT_CHARS = 12
MAX_TEXT_CHARS = 6000
NO_TEXT = (
    "No text found on screen. On first use, allow Screen Recording for the app "
    "(or for Terminal while developing) in System Preferences → Security & Privacy → "
    "Privacy → Screen Recording, then restart it."
)

Analyze = Callable[[str, bytes | None, str], Awaitable[dict[str, Any]]]


async def _region() -> tuple[Path, str] | None:
    path = await capture_region()
    return (path, "selected area") if path else None


class ScreenSolver:
    def __init__(
        self,
        analyze: Analyze,
        emit: Callable[[dict[str, Any]], Awaitable[None]],
        capture: Callable[[], Awaitable[tuple[Path, str] | None]] = _region,
        ocr: Callable[[Path], str] = recognize_text,
        discard_image: Callable[[Path], None] = discard,
        capture_window: Callable[[], Awaitable[tuple[Path, str] | None]] = capture_front_window,
        prepare: Callable[[Path], tuple[bytes, str] | None] = prepare_for_model,
        access: Callable[[], bool | None] = screen_access,
    ) -> None:
        self._access = access
        self._analyze = analyze
        self._emit = emit
        self._capture = {"region": capture, "window": capture_window}
        self._ocr = ocr
        self._discard = discard_image
        self._prepare = prepare
        self._task: asyncio.Task[None] | None = None

    @property
    def busy(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self, kind: str = "region") -> dict[str, Any]:
        """Begin in the background so the connection stays responsive."""
        if kind not in self._capture:
            return {"type": "error", "message": f"unknown capture kind: {kind!r}"}
        if self.busy:
            return {"type": "warning", "message": "Already analyzing the screen."}
        self._task = asyncio.create_task(self._run(kind))
        return {"type": "screen_started", "kind": kind}

    async def _run(self, kind: str) -> None:
        try:
            got = await self._capture[kind]()
            if got is None:  # Esc pressed, or nothing captured
                await self._emit({"type": "screen_cancelled"})
                return
            path, label = got
            try:
                text = await asyncio.to_thread(self._ocr, path)
                image = await asyncio.to_thread(self._prepare, path)
            finally:
                self._discard(path)  # the screenshot never outlives this step
            text = text.strip()
            # Sizes only: never the screen's text.
            log.info(
                "screen %s: captured %s, ocr %d chars, image %s bytes",
                kind,
                label,
                len(text),
                len(image[0]) if image else 0,
            )
            if len(text) < MIN_TEXT_CHARS:
                # Without permission macOS returns only the wallpaper, so no text is the
                # usual sign. Say so instead of the generic message.
                if self._access() is False:
                    raise permission_error()
                await self._emit({"type": "error", "message": NO_TEXT})
                return
            data, mime = image if image else (None, "image/jpeg")
            await self._analyze(text[:MAX_TEXT_CHARS], data, mime)
        except ScreenError as exc:
            log.warning("screen %s: %s", kind, exc)
            await self._emit({"type": "error", "message": str(exc)})
        except Exception:  # noqa: BLE001
            log.exception("screen analysis failed")
            await self._emit({"type": "error", "message": "Screen capture failed."})
        finally:
            await self._emit({"type": "screen_done"})

    async def drain(self, wait_s: float = 5.0) -> None:
        if self.busy and self._task is not None:
            await asyncio.wait({self._task}, timeout=wait_s)
