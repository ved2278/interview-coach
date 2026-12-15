import pytest

from app.session import Action, InvalidTransition, Mode, Session, State


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def test_full_lifecycle_and_capture_flag():
    s = Session()
    assert s.state is State.IDLE and not s.capturing
    assert s.apply(Action.START) is State.RUNNING and s.capturing
    assert s.apply(Action.PAUSE) is State.PAUSED and not s.capturing
    assert s.apply(Action.RESUME) is State.RUNNING and s.capturing
    assert s.apply(Action.STOP) is State.STOPPED and not s.capturing
    assert s.apply(Action.START) is State.RUNNING


@pytest.mark.parametrize(
    ("state", "action"),
    [
        (State.IDLE, Action.PAUSE),
        (State.IDLE, Action.RESUME),
        (State.IDLE, Action.STOP),
        (State.RUNNING, Action.START),
        (State.RUNNING, Action.RESUME),
        (State.PAUSED, Action.PAUSE),
        (State.PAUSED, Action.START),
        (State.STOPPED, Action.PAUSE),
        (State.STOPPED, Action.STOP),
    ],
)
def test_invalid_transitions_raise_and_keep_state(state, action):
    s = Session(state=state)
    with pytest.raises(InvalidTransition):
        s.apply(action)
    assert s.state is state


def test_active_time_counts_only_running_periods():
    clock = FakeClock()
    s = Session(_clock=clock)
    s.apply(Action.START)
    clock.t = 10
    s.apply(Action.PAUSE)
    clock.t = 100  # paused time must not count
    s.apply(Action.RESUME)
    clock.t = 105
    assert s.active_seconds() == 15
    s.apply(Action.STOP)
    clock.t = 500
    assert s.active_seconds() == 15
    s.apply(Action.START)  # a new session resets the timer
    clock.t = 502
    assert s.active_seconds() == 2


def test_mode_and_snapshot():
    s = Session()
    s.set_mode(Mode.CODING)
    snap = s.snapshot()
    assert snap == {
        "type": "state",
        "state": "idle",
        "mode": "coding",
        "capturing": False,
        "active_seconds": 0.0,
    }
