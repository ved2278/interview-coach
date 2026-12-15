"""Offline whisper.cpp via the optional `pywhispercpp` package (pip install '.[offline]')."""

from __future__ import annotations

import asyncio
import importlib.util
from typing import Any

import numpy as np

from .base import NotConfigured, SttError


class LocalWhisperStt:
    name = "local"

    def __init__(self, model: str = "base.en", threads: int = 2) -> None:
        self.model_name = model
        self.threads = threads
        self._model: Any = None
        self._lock = asyncio.Lock()  # one transcription at a time on a dual-core CPU

    def configured(self) -> bool:
        return importlib.util.find_spec("pywhispercpp") is not None

    def _load(self) -> Any:
        if self._model is None:
            from pywhispercpp.model import Model  # downloads the model on first use

            self._model = Model(
                self.model_name, n_threads=self.threads, print_realtime=False, print_progress=False
            )
        return self._model

    async def transcribe(self, samples: np.ndarray) -> str:
        if not self.configured():
            raise NotConfigured("offline Whisper not installed")
        async with self._lock:
            try:
                return await asyncio.to_thread(self._run, samples)
            except Exception as exc:  # noqa: BLE001
                raise SttError(f"offline Whisper failed: {exc}") from exc

    def _run(self, samples: np.ndarray) -> str:
        segments = self._load().transcribe(np.asarray(samples, dtype=np.float32))
        return " ".join(s.text.strip() for s in segments).strip()
