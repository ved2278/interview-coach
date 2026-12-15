"""Try engines in priority order; skip ones that are unconfigured or cooling down."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from time import monotonic
from typing import Any

import numpy as np

from .base import AuthFailed, NotConfigured, RateLimited, SttEngine, SttError

TRANSIENT_COOLDOWN = 15.0
AUTH_COOLDOWN = 300.0


class NoEngineAvailable(SttError):
    pass


class SttRouter:
    def __init__(
        self, engines: Sequence[SttEngine], clock: Callable[[], float] = monotonic
    ) -> None:
        self.engines = list(engines)
        self._clock = clock
        self._cooldown: dict[str, float] = {}
        self._last_error: dict[str, str] = {}

    def _cooling(self, name: str) -> bool:
        return self._cooldown.get(name, 0.0) > self._clock()

    def _park(self, name: str, seconds: float, reason: str) -> None:
        self._cooldown[name] = self._clock() + seconds
        self._last_error[name] = reason

    async def transcribe(self, samples: np.ndarray) -> tuple[str, str]:
        reasons: list[str] = []
        for engine in self.engines:
            if not engine.configured():
                continue
            if self._cooling(engine.name):
                reasons.append(f"{engine.name}: {self._last_error.get(engine.name, 'waiting')}")
                continue
            try:
                text = await engine.transcribe(samples)
            except RateLimited as exc:
                self._park(engine.name, exc.retry_after, str(exc))
                reasons.append(f"{engine.name}: {exc}")
                continue
            except AuthFailed as exc:
                self._park(engine.name, AUTH_COOLDOWN, str(exc))
                reasons.append(f"{engine.name}: {exc}")
                continue
            except NotConfigured:
                continue
            except SttError as exc:
                self._park(engine.name, TRANSIENT_COOLDOWN, str(exc))
                reasons.append(f"{engine.name}: {exc}")
                continue
            self._last_error.pop(engine.name, None)
            return text, engine.name
        if not reasons:
            raise NoEngineAvailable(
                "No speech-to-text engine set up. Add a Deepgram or Groq key in Settings."
            )
        raise NoEngineAvailable("Speech-to-text unavailable: " + "; ".join(reasons))

    def clear_cooldown(self, name: str) -> None:
        self._cooldown.pop(name, None)
        self._last_error.pop(name, None)

    def status(self) -> list[dict[str, Any]]:
        now = self._clock()
        return [
            {
                "name": e.name,
                "configured": e.configured(),
                "cooling_down_s": max(0, round(self._cooldown.get(e.name, 0.0) - now)),
                "last_error": self._last_error.get(e.name),
            }
            for e in self.engines
        ]
