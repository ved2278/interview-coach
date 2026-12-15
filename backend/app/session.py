"""Session lifecycle: idle -> running <-> paused -> stopped (-> running again)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from time import monotonic


class State(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"


class Action(StrEnum):
    START = "start"
    PAUSE = "pause"
    RESUME = "resume"
    STOP = "stop"


class Mode(StrEnum):
    SHORT = "short"
    DETAILED = "detailed"
    CODING = "coding"


_TRANSITIONS: dict[tuple[State, Action], State] = {
    (State.IDLE, Action.START): State.RUNNING,
    (State.STOPPED, Action.START): State.RUNNING,
    (State.RUNNING, Action.PAUSE): State.PAUSED,
    (State.PAUSED, Action.RESUME): State.RUNNING,
    (State.RUNNING, Action.STOP): State.STOPPED,
    (State.PAUSED, Action.STOP): State.STOPPED,
}


class InvalidTransition(Exception):
    def __init__(self, state: State, action: Action) -> None:
        super().__init__(f"cannot {action.value} while {state.value}")
        self.state = state
        self.action = action


@dataclass
class Session:
    state: State = State.IDLE
    mode: Mode = Mode.SHORT
    _clock: Callable[[], float] = field(default=monotonic, repr=False)
    _active_seconds: float = 0.0
    _running_since: float | None = None

    @property
    def capturing(self) -> bool:
        """True only while audio/screen capture is allowed to run."""
        return self.state is State.RUNNING

    def can(self, action: Action) -> bool:
        return (self.state, action) in _TRANSITIONS

    def apply(self, action: Action) -> State:
        nxt = _TRANSITIONS.get((self.state, action))
        if nxt is None:
            raise InvalidTransition(self.state, action)
        now = self._clock()
        if self.state is State.RUNNING and self._running_since is not None:
            self._active_seconds += now - self._running_since
            self._running_since = None
        if action is Action.START and self.state is State.STOPPED:
            self._active_seconds = 0.0
        if nxt is State.RUNNING:
            self._running_since = now
        self.state = nxt
        return nxt

    def set_mode(self, mode: Mode) -> None:
        self.mode = mode

    def active_seconds(self) -> float:
        extra = 0.0
        if self._running_since is not None:
            extra = self._clock() - self._running_since
        return round(self._active_seconds + extra, 3)

    def snapshot(self) -> dict[str, object]:
        return {
            "type": "state",
            "state": self.state.value,
            "mode": self.mode.value,
            "capturing": self.capturing,
            "active_seconds": self.active_seconds(),
        }
