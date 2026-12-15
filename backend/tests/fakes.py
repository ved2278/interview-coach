"""Test doubles: in-memory keychain, scripted audio sources, scripted STT engines."""

from __future__ import annotations

import threading
import time

import numpy as np

from app.audio.devices import AudioUnavailable, InputDevice
from app.audio.pcm import TARGET_RATE
from app.stt.base import SttError

KEY_A = "dg_" + "a" * 30
KEY_B = "gsk_" + "b" * 30


class MemoryKeyring:
    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.data.get((service, username))

    def set_password(self, service, username, password):
        self.data[(service, username)] = password

    def delete_password(self, service, username):
        self.data.pop((service, username), None)


def tone(seconds: float, freq: float = 220.0, amp: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * TARGET_RATE)) / TARGET_RATE
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def speechlike(seconds: float, amp: float = 0.3, syllable_hz: float = 4.0) -> np.ndarray:
    """Tone with syllable-rate dips, like the loudness pattern of real speech."""
    t = np.arange(int(seconds * TARGET_RATE)) / TARGET_RATE
    envelope = 0.05 + 0.95 * np.sin(np.pi * syllable_hz * t) ** 2
    return (amp * envelope * np.sin(2 * np.pi * 180 * t)).astype(np.float32)


def silence(seconds: float, amp: float = 0.0005) -> np.ndarray:
    rng = np.random.default_rng(0)
    return (amp * rng.standard_normal(int(seconds * TARGET_RATE))).astype(np.float32)


def speech_clip() -> np.ndarray:
    """1 s quiet, 1.2 s 'speech', 1.5 s quiet: exactly one segment."""
    return np.concatenate([silence(1.0), tone(1.2), silence(1.5)])


class ScriptedSource:
    """Plays a clip from a background thread in 100 ms chunks, like PortAudio does."""

    def __init__(self, label: str, clip: np.ndarray, realtime: bool = False) -> None:
        self.label = label
        self.clip = clip
        self.realtime = realtime
        self.started = False
        self.stopped = False
        self._thread: threading.Thread | None = None

    def start(self, on_chunk) -> None:
        self.started = True
        step = TARGET_RATE // 10

        def run() -> None:
            for i in range(0, self.clip.size, step):
                if self.stopped:
                    return
                on_chunk(self.clip[i : i + step])
                if self.realtime:
                    time.sleep(0.1)

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.stopped = True
        if self._thread:
            self._thread.join(timeout=2)


class SourceFactory:
    """Records what was opened; `missing` labels raise like a missing device."""

    def __init__(
        self,
        clips: dict[str, np.ndarray] | None = None,
        missing: set[str] | None = None,
        realtime: bool = False,
    ):
        self.clips = clips or {}
        self.missing = missing or set()
        self.realtime = realtime
        self.opened: list[ScriptedSource] = []

    def __call__(self, label: str, device: str | None):
        if label in self.missing:
            raise AudioUnavailable(f"'{device}' not found")
        src = ScriptedSource(label, self.clips.get(label, silence(0.5)), realtime=self.realtime)
        self.opened.append(src)
        return src


class FakeEngine:
    def __init__(
        self,
        name: str,
        text: str = "hello",
        error: Exception | None = None,
        configured: bool = True,
    ) -> None:
        self.name = name
        self.text = text
        self.error = error
        self._configured = configured
        self.calls = 0

    def configured(self) -> bool:
        return self._configured

    async def transcribe(self, samples):
        self.calls += 1
        if self.error is not None:
            raise self.error
        if samples.size == 0:
            raise SttError("empty")
        return self.text


def devices():
    return [
        InputDevice(0, "Built-in Microphone", 2, 44100, True),
        InputDevice(1, "BlackHole 2ch", 2, 48000, False),
    ]


GOOD_SCORE = (
    '{"score": 7, "covered": ["describe pod", "logs --previous"], '
    '"missed": ["OOMKilled"], "feedback": "Good start.", '
    '"model_answer": "I start with kubectl describe pod..."}'
)


class FakeLlm:
    """Scripted chat engine; records requests."""

    def __init__(
        self,
        name: str,
        reply: str = GOOD_SCORE,
        error: Exception | None = None,
        configured: bool = True,
    ) -> None:
        self.name = name
        self.reply = reply
        self.error = error
        self._configured = configured
        self.requests: list = []

    def configured(self) -> bool:
        return self._configured

    async def complete(self, req):
        self.requests.append(req)
        if self.error is not None:
            raise self.error
        return self.reply
