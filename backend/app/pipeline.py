"""Capture -> voice detection -> speech-to-text -> transcript events.

Runs only while the session is `running`. Audio arrives on PortAudio threads and
is handed to the asyncio loop; nothing is written to disk.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from .audio.capture import AudioSource, DeviceSource
from .audio.devices import MEETING_DEVICE_DEFAULT, AudioUnavailable, list_input_devices, pick_device
from .audio.pcm import rms_dbfs
from .audio.vad import EnergyVad, Segment
from .stt.base import SttError
from .stt.live import LiveTranscriber, OnEvent
from .stt.router import SttRouter

Emit = Callable[[dict[str, Any]], Awaitable[None]]
Tick = Callable[[bool], Awaitable[None]]
SourceFactory = Callable[[str, str | None], AudioSource]
LiveFactory = Callable[[OnEvent], LiveTranscriber]

LABELS = ("you", "meeting")
ERROR_REPEAT_S = 30.0
FLUSH_TIMEOUT_S = 45.0


@dataclass
class SourceConfig:
    enabled: bool
    device: str | None  # None = system default input

    def to_json(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "device": self.device}


def device_source_factory(label: str, device_name: str | None) -> AudioSource:
    devices = list_input_devices()
    device = pick_device(devices, device_name)
    if device is None:
        if label == "meeting":
            raise AudioUnavailable(
                f"'{device_name}' not found. Install BlackHole 2ch and set the meeting app's "
                "speaker to your Multi-Output device."
            )
        raise AudioUnavailable("no microphone found")
    return DeviceSource(label, device)


class Pipeline:
    def __init__(
        self,
        router: SttRouter,
        emit: Emit,
        source_factory: SourceFactory = device_source_factory,
        vad_factory: Callable[[], EnergyVad] = EnergyVad,
        clock: Callable[[], float] = time.time,
        level_interval: float = 0.25,
        max_parallel: int = 2,
        on_tick: Tick | None = None,
        live_factory: LiveFactory | None = None,
    ) -> None:
        self.router = router
        self._emit = emit
        self._factory = source_factory
        self._vad_factory = vad_factory
        self._clock = clock
        self._level_interval = level_interval
        self._sem = asyncio.Semaphore(max_parallel)
        self.config: dict[str, SourceConfig] = {
            "you": SourceConfig(True, None),
            "meeting": SourceConfig(True, MEETING_DEVICE_DEFAULT),
        }
        self._sources: list[AudioSource] = []
        self._vads: dict[str, EnergyVad] = {}
        self._queue: asyncio.Queue[tuple[str | None, np.ndarray | None]] | None = None
        self._consumer: asyncio.Task[None] | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self._last_level: dict[str, float] = {}
        self._last_error: dict[str, float] = {}
        self._t0 = 0.0
        self.dropped_chunks = 0
        self._on_tick = on_tick
        self._in_flight: dict[str, int] = {}
        # Meeting audio streamed live to Deepgram (words while the interviewer talks).
        self._live_factory = live_factory
        self.live_enabled = True
        self._live: dict[str, LiveTranscriber] = {}

    @property
    def running(self) -> bool:
        return bool(self._sources)

    def busy(self, label: str) -> bool:
        """Is this source mid-sentence or still being transcribed?"""
        live = self._live.get(label)
        if live is not None:
            return live.speaking
        vad = self._vads.get(label)
        return bool(vad is not None and vad.in_speech) or self._in_flight.get(label, 0) > 0

    @property
    def live_active(self) -> bool:
        return "meeting" in self._live

    def set_sources(self, cfg: dict[str, Any]) -> None:
        for label in LABELS:
            item = cfg.get(label)
            if not isinstance(item, dict):
                continue
            device = item.get("device")
            self.config[label] = SourceConfig(
                enabled=bool(item.get("enabled", True)),
                device=str(device)[:200] if device else None,
            )

    async def start(self) -> list[str]:
        """Open the enabled sources. Returns warnings; raises if none could start."""
        if self.running:
            return []
        loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue(maxsize=300)
        started: list[AudioSource] = []
        warnings: list[str] = []
        for label, cfg in self.config.items():
            if not cfg.enabled:
                continue
            try:
                src = self._factory(label, cfg.device)
                src.start(lambda chunk, lb=label: loop.call_soon_threadsafe(self._offer, lb, chunk))
                started.append(src)
            except AudioUnavailable as exc:
                warnings.append(f"{'Meeting audio' if label == 'meeting' else 'Microphone'}: {exc}")
        if not started:
            self._queue = None
            raise AudioUnavailable("; ".join(warnings) or "Both audio sources are turned off.")
        self._sources = started
        self._vads = {s.label: self._vad_factory() for s in started}
        self._t0 = self._clock()
        if self._live_factory is not None and self.live_enabled and "meeting" in self._vads:
            live = self._live_factory(lambda ev: self._on_live("meeting", ev))
            try:
                await live.start()
            except SttError as exc:
                if "no Deepgram API key" not in str(exc):
                    warnings.append(
                        f"Live captions unavailable ({exc}); using standard transcription."
                    )
            else:
                self._live["meeting"] = live
        self._tasks = set()
        self._consumer = asyncio.create_task(
            self._consume(self._queue, self._vads, self._tasks, self._live)
        )
        return warnings

    def _offer(self, label: str, chunk: np.ndarray) -> None:
        if self._queue is None:
            return
        try:
            self._queue.put_nowait((label, chunk))
        except asyncio.QueueFull:
            self.dropped_chunks += 1

    async def _consume(
        self,
        queue: asyncio.Queue[tuple[str | None, np.ndarray | None]],
        vads: dict[str, EnergyVad],
        tasks: set[asyncio.Task[None]],
        lives: dict[str, LiveTranscriber],
    ) -> None:
        while True:
            label, chunk = await queue.get()
            if label is None or chunk is None:
                return
            await self._maybe_level(label, chunk)
            live = lives.get(label)
            if live is not None:
                live.send(chunk)
                continue
            vad = vads.get(label)
            if vad is None:
                continue
            for seg in vad.process(chunk):
                self._spawn(label, seg, tasks)
            if self._on_tick is not None:
                await self._on_tick(False)

    async def _on_live(self, label: str, ev: dict[str, Any]) -> None:
        kind = ev.get("kind")
        if kind == "interim":
            await self._emit({"type": "caption", "source": label, "text": ev["text"]})
        elif kind == "final":
            await self._emit(
                {
                    "type": "transcript",
                    "source": label,
                    "text": ev["text"],
                    "engine": "deepgram-live",
                    "at": round(self._t0 + ev["start"], 3),
                    "duration": round(ev["duration"], 2),
                }
            )
            if self._on_tick is not None:
                await self._on_tick(False)  # a question ending in "?" is answered at once
        elif kind == "pause" and self._on_tick is not None:
            await self._on_tick(True)  # 1 s without words: the interviewer has finished
        elif kind == "error":
            # Keep going with the segment-by-segment transcription for the rest of the session.
            self._live.pop(label, None)
            self._vads.setdefault(label, self._vad_factory())
            await self._error(f"{ev['message']}. Switched to standard transcription.")

    async def _maybe_level(self, label: str, chunk: np.ndarray) -> None:
        now = self._clock()
        if now - self._last_level.get(label, 0.0) >= self._level_interval:
            self._last_level[label] = now
            await self._emit({"type": "level", "source": label, "db": round(rms_dbfs(chunk), 1)})

    def _spawn(self, label: str, seg: Segment, tasks: set[asyncio.Task[None]]) -> None:
        self._in_flight[label] = self._in_flight.get(label, 0) + 1
        task = asyncio.create_task(self._transcribe(label, seg))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        task.add_done_callback(lambda _t: self._done(label))

    def _done(self, label: str) -> None:
        self._in_flight[label] = max(0, self._in_flight.get(label, 0) - 1)

    async def _transcribe(self, label: str, seg: Segment) -> None:
        async with self._sem:
            try:
                text, engine = await self.router.transcribe(seg.samples)
            except SttError as exc:
                await self._error(str(exc))
                return
        if text:
            await self._emit(
                {
                    "type": "transcript",
                    "source": label,
                    "text": text,
                    "engine": engine,
                    "at": round(self._t0 + seg.start_s, 3),
                    "duration": round(seg.duration, 2),
                }
            )

    async def _error(self, message: str) -> None:
        now = self._clock()
        if now - self._last_error.get(message, -1e9) < ERROR_REPEAT_S:
            return
        self._last_error[message] = now
        await self._emit({"type": "stt_error", "message": message})

    def halt(self) -> Callable[[], Awaitable[None]] | None:
        """Close the devices now (capture really stops) and return a coroutine factory
        that finishes the speech already captured. None if nothing was running."""
        if not self.running:
            return None
        for src in self._sources:
            try:
                src.stop()
            except Exception:  # noqa: BLE001, S110 - device already gone; nothing to clean up
                pass
        self._sources = []
        queue, consumer, vads, tasks = self._queue, self._consumer, self._vads, self._tasks
        self._queue, self._consumer, self._vads, self._tasks = None, None, {}, set()
        lives, self._live = self._live, {}

        async def drain() -> None:
            if queue is not None:
                await queue.put((None, None))
            if consumer is not None:
                await consumer
            for live in lives.values():
                await live.close()  # the last words of the meeting audio
            for label, vad in vads.items():
                for seg in vad.flush():
                    self._spawn(label, seg, tasks)
            if tasks:
                await asyncio.wait(set(tasks), timeout=FLUSH_TIMEOUT_S)
            for label in LABELS:
                await self._emit({"type": "level", "source": label, "db": -120.0})
            if self._on_tick is not None:
                await self._on_tick(True)  # flush a question the interviewer just finished

        return drain

    async def stop(self) -> None:
        drain = self.halt()
        if drain is not None:
            await drain()
