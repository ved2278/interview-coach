import threading

from app.watchdog import parent_alive, start_parent_watchdog


def test_parent_alive():
    assert parent_alive(42, getppid=lambda: 42)
    assert not parent_alive(42, getppid=lambda: 1)


def test_disabled_without_parent_pid():
    assert start_parent_watchdog(None) is None
    assert start_parent_watchdog(0) is None


def test_fires_when_reparented():
    fired = threading.Event()
    ppid = {"value": 42}
    thread = start_parent_watchdog(
        42, interval=0.01, on_orphaned=fired.set, getppid=lambda: ppid["value"]
    )
    assert thread is not None
    assert not fired.wait(0.05)  # parent still there
    ppid["value"] = 1  # parent died, re-parented to launchd
    assert fired.wait(1.0)
