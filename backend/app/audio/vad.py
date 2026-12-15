"""Energy-based voice-activity detection with an adaptive noise floor.

Cheap on a 2017 CPU: one RMS per 30 ms frame. Cuts the stream into speech
segments so only speech is sent to speech-to-text.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from .pcm import TARGET_RATE, rms_dbfs


@dataclass
class Segment:
    samples: np.ndarray  # float32 mono @ 16 kHz
    start_s: float  # seconds since the detector started
    end_s: float

    @property
    def duration(self) -> float:
        return self.end_s - self.start_s


class EnergyVad:
    def __init__(
        self,
        rate: int = TARGET_RATE,
        frame_ms: int = 30,
        margin_db: float = 12.0,
        floor_db: float = -50.0,
        start_frames: int = 3,
        hang_ms: int = 700,
        preroll_ms: int = 300,
        min_ms: int = 400,
        min_voiced_ms: int = 250,
        max_s: float = 15.0,
        floor_window_s: float = 3.0,
    ) -> None:
        self.rate = rate
        self.frame = rate * frame_ms // 1000
        self.margin_db = margin_db
        self.floor_db = floor_db
        self.start_frames = start_frames
        self.hang_frames = max(1, hang_ms // frame_ms)
        self.min_samples = rate * min_ms // 1000
        self.min_voiced_frames = max(1, min_voiced_ms // frame_ms)
        self.max_samples = int(rate * max_s)
        self.noise_db = -60.0
        # Minimum-statistics noise floor: the quietest frame of the last few seconds.
        # Speech always has short dips, so this tracks the room, and steady hum or a
        # fan rises into the floor instead of counting as endless speech.
        self._recent_db: deque[float] = deque(maxlen=max(1, int(floor_window_s * 1000 / frame_ms)))
        self._voiced = 0
        self._pending = np.zeros(0, dtype=np.float32)
        self._preroll: deque[np.ndarray] = deque(maxlen=max(1, preroll_ms // frame_ms))
        self._speech: list[np.ndarray] = []
        self._in_speech = False
        self._loud_run = 0
        self._quiet_run = 0
        self._pos = 0  # samples consumed
        self._seg_start = 0

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    def _is_loud(self, db: float) -> bool:
        return db > max(self.noise_db + self.margin_db, self.floor_db)

    def process(self, chunk: np.ndarray) -> list[Segment]:
        out: list[Segment] = []
        self._pending = np.concatenate([self._pending, np.asarray(chunk, dtype=np.float32)])
        while self._pending.size >= self.frame:
            frame, self._pending = self._pending[: self.frame], self._pending[self.frame :]
            seg = self._frame(frame)
            if seg is not None:
                out.append(seg)
        return out

    def _frame(self, frame: np.ndarray) -> Segment | None:
        db = rms_dbfs(frame)
        self._recent_db.append(max(db, -90.0))
        if len(self._recent_db) >= 10:
            self.noise_db = min(self._recent_db)
        loud = self._is_loud(db)
        frame_start = self._pos
        self._pos += frame.size
        if not self._in_speech:
            if not loud:
                self._loud_run = 0
                self._preroll.append(frame)
                return None
            self._loud_run += 1
            self._preroll.append(frame)
            if self._loud_run >= self.start_frames:
                self._in_speech = True
                self._quiet_run = 0
                self._voiced = self._loud_run
                self._speech = list(self._preroll)
                self._seg_start = frame_start + frame.size - sum(f.size for f in self._speech)
                self._preroll.clear()
            return None

        self._speech.append(frame)
        self._quiet_run = 0 if loud else self._quiet_run + 1
        if loud:
            self._voiced += 1
        length = sum(f.size for f in self._speech)
        if self._quiet_run >= self.hang_frames:
            return self._close(keep_speaking=False)
        if length >= self.max_samples:
            return self._close(keep_speaking=True)
        return None

    def _close(self, keep_speaking: bool) -> Segment | None:
        samples = np.concatenate(self._speech) if self._speech else np.zeros(0, np.float32)
        if not keep_speaking and self._quiet_run:
            # Drop most of the trailing silence, keep a short tail.
            trim = max(0, (self._quiet_run - 3) * self.frame)
            if trim:
                samples = samples[:-trim]
        start = self._seg_start
        voiced = self._voiced
        self._voiced = 0
        self._speech = []
        self._quiet_run = 0
        self._loud_run = 0
        if keep_speaking:
            self._seg_start = start + samples.size
        else:
            self._in_speech = False
        if samples.size < self.min_samples or voiced < self.min_voiced_frames:
            return None
        return Segment(samples, start / self.rate, (start + samples.size) / self.rate)

    def flush(self) -> list[Segment]:
        """End of stream (pause/stop): emit any speech in progress."""
        if not self._in_speech:
            return []
        seg = self._close(keep_speaking=False)
        return [seg] if seg else []
