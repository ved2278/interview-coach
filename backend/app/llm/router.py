"""Try chat engines in order (Mistral -> Groq -> Claude), skipping exhausted ones."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from time import monotonic
from typing import Any

from ..stt.base import AuthFailed, NotConfigured, RateLimited
from .base import ChatRequest, LlmEngine, LlmError

TRANSIENT_COOLDOWN = 15.0
AUTH_COOLDOWN = 300.0


class NoModelAvailable(LlmError):
    pass


class LlmRouter:
    def __init__(
        self, engines: Sequence[LlmEngine], clock: Callable[[], float] = monotonic
    ) -> None:
        self.engines = list(engines)
        self._clock = clock
        self._cooldown: dict[str, float] = {}
        self._last_error: dict[str, str] = {}

    async def complete(self, req: ChatRequest) -> tuple[str, str]:
        reasons: list[str] = []
        for engine in self.engines:
            if not engine.configured():
                continue
            if self._cooldown.get(engine.name, 0.0) > self._clock():
                reasons.append(f"{engine.name}: {self._last_error.get(engine.name, 'waiting')}")
                continue
            try:
                text = await engine.complete(req)
            except NotConfigured:
                continue
            except RateLimited as exc:
                self._park(engine.name, exc.retry_after, str(exc))
                reasons.append(f"{engine.name}: {exc}")
                continue
            except AuthFailed as exc:
                self._park(engine.name, AUTH_COOLDOWN, str(exc))
                reasons.append(f"{engine.name}: {exc}")
                continue
            except LlmError as exc:
                self._park(engine.name, TRANSIENT_COOLDOWN, str(exc))
                reasons.append(f"{engine.name}: {exc}")
                continue
            self._last_error.pop(engine.name, None)
            return text, engine.name
        if not reasons:
            raise NoModelAvailable(
                "No AI model set up. Add a free Mistral or Groq key in Settings."
            )
        raise NoModelAvailable("AI scoring unavailable: " + "; ".join(reasons))

    async def stream(self, req: ChatRequest) -> AsyncIterator[tuple[str, str]]:
        """Yield (engine name, text chunk) as the answer is written.

        Falls through to the next engine only while nothing has been shown yet; once words
        are on screen a failure is raised to the caller (which keeps the partial answer).
        """
        reasons: list[str] = []
        for engine in self.engines:
            if not engine.configured():
                continue
            if self._cooldown.get(engine.name, 0.0) > self._clock():
                reasons.append(f"{engine.name}: {self._last_error.get(engine.name, 'waiting')}")
                continue
            started = False
            try:
                async for chunk in _chunks(engine, req):
                    started = True
                    yield engine.name, chunk
            except NotConfigured:
                if started:
                    raise
                continue
            except RateLimited as exc:
                self._park(engine.name, exc.retry_after, str(exc))
                if started:
                    raise
                reasons.append(f"{engine.name}: {exc}")
                continue
            except AuthFailed as exc:
                self._park(engine.name, AUTH_COOLDOWN, str(exc))
                if started:
                    raise
                reasons.append(f"{engine.name}: {exc}")
                continue
            except LlmError as exc:
                self._park(engine.name, TRANSIENT_COOLDOWN, str(exc))
                if started:
                    raise
                reasons.append(f"{engine.name}: {exc}")
                continue
            self._last_error.pop(engine.name, None)
            return
        if not reasons:
            raise NoModelAvailable(
                "No AI model set up. Add a free Mistral or Groq key in Settings."
            )
        raise NoModelAvailable("AI answers unavailable: " + "; ".join(reasons))

    def _park(self, name: str, seconds: float, reason: str) -> None:
        self._cooldown[name] = self._clock() + seconds
        self._last_error[name] = reason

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


async def _chunks(engine: LlmEngine, req: ChatRequest) -> AsyncIterator[str]:
    """Engines without streaming (or test fakes) deliver the whole answer as one chunk."""
    stream = getattr(engine, "stream", None)
    if stream is None:
        yield await engine.complete(req)
        return
    async for chunk in stream(req):
        if chunk:
            yield chunk
