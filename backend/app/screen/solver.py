"""Shortcut -> region capture -> on-device OCR -> answer card in the existing pane."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from .capture import ScreenError, capture_region, discard
from .ocr import recognize_text

log = logging.getLogger(__name__)

MIN_TEXT_CHARS = 12
MAX_TEXT_CHARS = 6000
NO_TEXT = (
    "No text found in the selected area. On first use, allow Screen Recording for the app "
    "(or for Terminal while developing) in System Preferences → Security & Privacy → "
    "Privacy → Screen Recording, then restart it."
)


class ScreenSolver:
    def __init__(
        self,
        solve_text: Callable[[str], Awaitable[dict[str, Any]]],
        emit: Callable[[dict[str, Any]], Awaitable[None]],
        capture: Callable[[], Awaitable[Path | None]] = capture_region,
        ocr: Callable[[Path], str] = recognize_text,
        discard_image: Callable[[Path], None] = discard,
    ) -> None:
        self._solve_text = solve_text
        self._emit = emit
        self._capture = capture
        self._ocr = ocr
        self._discard = discard_image
        self._task: asyncio.Task[None] | None = None

    @property
    def busy(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> dict[str, Any]:
        """Begin a capture in the background so the connection stays responsive."""
        if self.busy:
            return {"type": "warning", "message": "Already selecting a screen area."}
        self._task = asyncio.create_task(self._run())
        return {"type": "screen_started"}

    async def _run(self) -> None:
        try:
            path = await self._capture()
            if path is None:  # Esc pressed: nothing to do
                await self._emit({"type": "screen_cancelled"})
                return
            try:
                text = await asyncio.to_thread(self._ocr, path)
            finally:
                self._discard(path)
            text = text.strip()
            if len(text) < MIN_TEXT_CHARS:
                await self._emit({"type": "error", "message": NO_TEXT})
                return
            await self._solve_text(text[:MAX_TEXT_CHARS])
        except ScreenError as exc:
            await self._emit({"type": "error", "message": str(exc)})
        except Exception:  # noqa: BLE001
            log.exception("screen solve failed")
            await self._emit({"type": "error", "message": "Screen capture failed."})

    async def drain(self, wait_s: float = 5.0) -> None:
        if self.busy and self._task is not None:
            await asyncio.wait({self._task}, timeout=wait_s)
