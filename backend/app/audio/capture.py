"""Live capture from a PortAudio input device, delivered as 16 kHz mono chunks."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

import numpy as np

from .devices import AudioUnavailable, InputDevice, _sd
from .pcm import TARGET_RATE, resample, to_mono

ChunkCallback = Callable[[np.ndarray], None]


class AudioSource(Protocol):
    label: str

    def start(self, on_chunk: ChunkCallback) -> None: ...

    def stop(self) -> None: ...


class DeviceSource:
    """One input device. The callback runs on PortAudio's thread: keep it short."""

    def __init__(self, label: str, device: InputDevice, sd: Any | None = None) -> None:
        self.label = label
        self.device = device
        self._sd = sd
        self._stream: Any = None

    def start(self, on_chunk: ChunkCallback) -> None:
        sd = self._sd or _sd()
        rate = self.device.samplerate or 48000
        channels = min(2, max(1, self.device.channels))

        def callback(indata, frames, time_info, status) -> None:  # noqa: ARG001
            on_chunk(resample(to_mono(indata), rate, TARGET_RATE))

        try:
            self._stream = sd.InputStream(
                device=self.device.index,
                channels=channels,
                samplerate=rate,
                blocksize=rate // 10,  # 100 ms
                dtype="float32",
                callback=callback,
            )
            self._stream.start()
        except Exception as exc:  # noqa: BLE001
            self._stream = None
            raise AudioUnavailable(
                f"could not open '{self.device.name}': {exc}. "
                "Check System Preferences > Security & Privacy > Microphone."
            ) from exc

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
