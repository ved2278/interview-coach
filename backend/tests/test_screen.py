import asyncio
import json
import os
import stat
from pathlib import Path

import pytest

from app.coach.bank import QuestionBank
from app.live.assistant import NO_PROBLEM, SCREEN_SYSTEM, LiveAssistant
from app.llm.router import LlmRouter
from app.screen import capture as capture_mod
from app.screen.capture import ScreenError, capture_region
from app.screen.ocr import Fragment, assemble
from app.screen.solver import NO_TEXT, ScreenSolver
from tests.fakes import FakeLlm


@pytest.fixture(autouse=True)
def _no_real_macos_permission(monkeypatch):
    """Tests never ask the real macOS: no permission check, prompt or Settings window.

    Without this, on a Mac the answer depends on whether Terminal may record the screen.
    Tests that need a specific answer install their own fake Quartz.
    """
    import sys as _sys

    monkeypatch.setitem(_sys.modules, "Quartz", object())  # no preflight call -> unknown
    monkeypatch.setattr(capture_mod, "_asked", True)
    monkeypatch.setattr(capture_mod, "open_screen_settings", lambda: None)


BANK = QuestionBank.load()


# ---- OCR line assembly ---------------------------------------------------------
def frag(text, x, top, h=0.04):
    """Fragment placed by its top edge (Vision's origin is bottom-left)."""
    return Fragment(text, x, 1 - top - h, len(text) * 0.01, h)


def test_assemble_orders_lines_and_restores_indentation():
    frags = [
        frag("return a + b", 0.14, 0.20),  # indented 4 chars
        frag("def add(a, b):", 0.10, 0.10),
        frag("# two parts", 0.40, 0.30),
        frag("print(add(1, 2))", 0.10, 0.30),  # same line as the comment
    ]
    assert assemble(frags) == ("def add(a, b):\n    return a + b\nprint(add(1, 2)) # two parts")


def test_assemble_empty():
    assert assemble([]) == ""
    assert assemble([frag("   ", 0.1, 0.1)]) == ""


# ---- capture -------------------------------------------------------------------
def test_capture_is_macos_only(monkeypatch):
    monkeypatch.setattr(capture_mod.sys, "platform", "linux")
    with pytest.raises(ScreenError, match="macOS only"):
        asyncio.run(capture_region())


def fake_screencapture(tmp_path, writes: bool) -> str:
    script = tmp_path / "screencapture"
    body = 'printf "png" > "${@: -1}"' if writes else "exit 1"
    script.write_text(f"#!/bin/bash\n{body}\n")
    script.chmod(0o755)
    return str(script)


def test_capture_returns_private_image(monkeypatch, tmp_path):
    monkeypatch.setattr(capture_mod.sys, "platform", "darwin")
    monkeypatch.setattr(capture_mod, "SCREENCAPTURE", fake_screencapture(tmp_path, True))
    path = asyncio.run(capture_region())
    assert path is not None and path.read_text() == "png"
    assert stat.S_IMODE(os.stat(path.parent).st_mode) == 0o700
    capture_mod.discard(path)
    assert not path.parent.exists()


def test_capture_cancelled_returns_none_and_cleans_up(monkeypatch, tmp_path):
    monkeypatch.setattr(capture_mod.sys, "platform", "darwin")
    monkeypatch.setattr(capture_mod, "SCREENCAPTURE", fake_screencapture(tmp_path, False))
    made = []
    real = capture_mod.tempfile.mkdtemp
    monkeypatch.setattr(
        capture_mod.tempfile, "mkdtemp", lambda **kw: made.append(real(**kw)) or made[-1]
    )
    assert asyncio.run(capture_region()) is None
    assert not Path(made[0]).exists()


# ---- window picking -------------------------------------------------------------
def win(num, owner, pid=100, layer=0, w=1200, h=800, alpha=1.0):
    return {
        "kCGWindowNumber": num,
        "kCGWindowOwnerName": owner,
        "kCGWindowOwnerPID": pid,
        "kCGWindowLayer": layer,
        "kCGWindowAlpha": alpha,
        "kCGWindowBounds": {"X": 0, "Y": 0, "Width": w, "Height": h},
    }


def test_pick_window_skips_ours_overlays_and_tiny_windows():
    windows = [
        win(1, "Interview Coach", pid=7, layer=3),  # our always-on-top window
        win(2, "interview-coach", pid=7),  # dev binary, same pid
        win(3, "Control Center", layer=0),
        win(4, "Google Chrome", pid=200, w=120, h=40),  # tiny popup
        win(5, "Google Chrome", pid=200, alpha=0.0),
        win(6, "Google Chrome", pid=200),  # the problem page
        win(7, "Visual Studio Code", pid=300),
    ]
    assert capture_mod.pick_window(windows, {7}) == (6, "Google Chrome")
    assert capture_mod.pick_window(windows[:5], {7}) is None


def test_capture_front_window_uses_window_id(monkeypatch, tmp_path):
    log = tmp_path / "args"
    script = tmp_path / "screencapture"
    script.write_text(f'#!/bin/bash\necho "$@" > {log}\nprintf png > "${{@: -1}}"\n')
    script.chmod(0o755)
    monkeypatch.setattr(capture_mod.sys, "platform", "darwin")
    monkeypatch.setattr(capture_mod, "SCREENCAPTURE", str(script))
    got = asyncio.run(capture_mod.capture_front_window(lambda: [win(42, "Safari")]))
    assert got is not None and got[1] == "Safari"
    assert "-l 42" in log.read_text()
    capture_mod.discard(got[0])
    got = asyncio.run(capture_mod.capture_front_window(lambda: []))  # nothing suitable
    assert got[1] == "main display" and "-m" in log.read_text()
    capture_mod.discard(got[0])


def test_png_size_and_prepare_without_sips(tmp_path, monkeypatch):
    from app.screen import image

    png = tmp_path / "a.png"
    png.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\rIHDR"
        + (2880).to_bytes(4, "big")
        + (1800).to_bytes(4, "big")
        + b"\x08\x02"
    )
    assert image.png_size(png) == (2880, 1800)
    monkeypatch.setattr(image, "SIPS", str(tmp_path / "missing-sips"))
    assert image.prepare_for_model(png) is None  # the AI still gets the OCR text


# ---- solver --------------------------------------------------------------------
def run_solver(capture_result=None, ocr_text="", ocr_error=None, kind="region", image=None):
    events, solved, discarded = [], [], []

    async def emit(msg):
        events.append(msg)

    async def analyze(text, img, mime):
        solved.append((text, img, mime))
        return {}

    async def capture():
        if isinstance(capture_result, Exception):
            raise capture_result
        return (capture_result, "Google Chrome") if capture_result else None

    def ocr(path):
        if ocr_error:
            raise ocr_error
        return ocr_text

    async def go():
        solver = ScreenSolver(
            analyze,
            emit,
            capture=capture,
            ocr=ocr,
            discard_image=discarded.append,
            capture_window=capture,
            prepare=lambda path: image,
        )
        assert solver.start(kind) == {"type": "screen_started", "kind": kind}
        assert solver.start(kind)["type"] == "warning"  # one capture at a time
        await solver.drain()
        assert solver.start("nope")["type"] == "error"

    asyncio.run(go())
    done = [e for e in events if e["type"] == "screen_done"]
    assert len(done) == 1  # the UI always learns the capture finished
    return [e for e in events if e["type"] != "screen_done"], solved, discarded


def test_solver_sends_text_and_image_then_deletes_screenshot():
    img = Path("fake.png")
    for kind in ("region", "window"):
        events, solved, discarded = run_solver(
            img, "  Reverse a linked list in place.  ", kind=kind, image=(b"jpg", "image/jpeg")
        )
        assert solved == [("Reverse a linked list in place.", b"jpg", "image/jpeg")]
        assert discarded == [img] and events == []


def test_solver_without_image_still_uses_text():
    _, solved, _ = run_solver(Path("fake.png"), "Write a SQL query for the top 3 salaries.")
    assert solved == [("Write a SQL query for the top 3 salaries.", None, "image/jpeg")]


def test_solver_cancel_and_errors():
    assert run_solver(None)[0] == [{"type": "screen_cancelled"}]
    events, solved, discarded = run_solver(Path("fake.png"), "ab")
    assert events == [{"type": "error", "message": NO_TEXT}] and not solved
    assert discarded  # deleted even when nothing was read
    events, _, discarded = run_solver(Path("fake.png"), ocr_error=ScreenError("Vision missing"))
    assert events == [{"type": "error", "message": "Vision missing"}] and discarded
    events, *_ = run_solver(ScreenError("Screen capture works on macOS only."))
    assert events[0]["message"].endswith("macOS only.")
    events, *_ = run_solver(RuntimeError("boom"))
    assert events == [{"type": "error", "message": "Screen capture failed."}]


# ---- answering -----------------------------------------------------------------
SOLUTION = json.dumps(
    {
        "is_question": True,
        "question": "Two Sum",
        "problem": "Return indices of the two numbers that add up to target.",
        "language": "Python",
        "extracted_code": "class Solution:\n    def twoSum(self, nums, target):\n        pass",
        "solution_code": "```python\nclass Solution:\n    def twoSum(self, nums, target):\n"
        "        seen = {}\n        for i, n in enumerate(nums):\n"
        "            if target - n in seen:\n                return [seen[target - n], i]\n"
        "            seen[n] = i\n        return []\n```",
        "steps": ["Walk the array once", "Store value -> index", "Look up the complement"],
        "time_complexity": "O(n)",
        "space_complexity": "O(n)",
        "examples": [{"input": "nums=[2,7,11,15], target=9", "output": "[0,1]"}, "junk"],
        "edge_cases": ["duplicates like [3,3]", "negative numbers", ""],
        "answer": "One pass with a hash map from value to index.",
    }
)


def make(reply):
    events = []

    async def emit(msg):
        events.append(msg)

    llm = FakeLlm("mistral", reply=reply)
    live = LiveAssistant(
        LlmRouter([llm]), BANK, emit, is_busy=lambda: False, get_mode=lambda: "short"
    )
    return live, events, llm


def test_screen_analysis_returns_structured_solution():
    live, events, llm = make(SOLUTION)
    text = "1. Two Sum\nGiven an array nums and an integer target, return the indices."

    async def go():
        await live.solve_screen(text, b"jpegbytes", "image/jpeg")
        await live.drain()

    asyncio.run(go())
    q, a = events
    assert q["type"] == "live_question" and q["source"] == "screen" and q["text"] == "1. Two Sum"
    assert a["type"] == "live_answer" and a["source"] == "screen"
    sol = a["solution"]
    assert sol["language"] == "Python" and sol["time_complexity"] == "O(n)"
    assert sol["code"].startswith("class Solution:") and "```" not in sol["code"]
    assert sol["examples"] == [
        {"input": "nums=[2,7,11,15], target=9", "output": "[0,1]", "explanation": ""}
    ]
    assert sol["edge_cases"] == ["duplicates like [3,3]", "negative numbers"]
    req = llm.requests[0]
    assert req.system == SCREEN_SYSTEM and text in req.user and req.coding
    assert req.image == b"jpegbytes" and "screenshot is attached" in req.user
    # screen problems don't become interview context or block a later spoken question
    assert not live._answered and not live._asked


def test_code_only_reply_still_shows():
    data = json.loads(SOLUTION)
    data["answer"] = ""
    live, events, _ = make(json.dumps(data))

    async def go():
        await live.solve_screen("Two Sum problem text here")
        await live.drain()

    asyncio.run(go())
    assert events[-1]["type"] == "live_answer"
    assert events[-1]["answer"].startswith("Return indices")


def test_screen_without_a_problem_says_so():
    live, events, _ = make(json.dumps({"is_question": False, "answer": ""}))

    async def go():
        await live.solve_screen("Home  Products  Pricing  Sign in")
        await live.drain()

    asyncio.run(go())
    assert events[-1] == {"type": "live_error", "id": 1, "message": NO_PROBLEM}


# ---- permission and failures are reported, never silent -------------------------
class FakeQuartz:
    def __init__(self, allowed):
        self.allowed = allowed
        self.requests = 0

    def CGPreflightScreenCaptureAccess(self):  # noqa: N802 - Apple's name
        return self.allowed

    def CGRequestScreenCaptureAccess(self):  # noqa: N802
        self.requests += 1
        return False


def _fake_capture_tool(tmp_path, body):
    script = tmp_path / "screencapture"
    script.write_text("#!/bin/bash\n" + body + "\n")
    script.chmod(0o755)
    return str(script)


def test_preflight_no_does_not_block_a_capture_that_works(monkeypatch, tmp_path):
    """The macOS answer can lag; the real capture decides (the 0.3.4 bug)."""
    import sys as _sys

    quartz = FakeQuartz(allowed=False)
    monkeypatch.setitem(_sys.modules, "Quartz", quartz)
    monkeypatch.setattr(capture_mod, "_asked", False)
    monkeypatch.setattr(capture_mod.sys, "platform", "darwin")
    # write a non-empty file to the last argument, like a successful capture
    tool = _fake_capture_tool(tmp_path, 'echo png > "${@: -1}"')
    monkeypatch.setattr(capture_mod, "SCREENCAPTURE", tool)
    got = asyncio.run(capture_mod.capture_front_window(lambda: [win(7, "Safari")]))
    assert got is not None and got[0].read_text().strip() == "png"
    assert quartz.requests == 1  # macOS's prompt is still offered once
    capture_mod.discard(got[0])


def test_failed_capture_without_permission_explains_the_fix(monkeypatch, tmp_path):
    import sys as _sys

    monkeypatch.setitem(_sys.modules, "Quartz", FakeQuartz(allowed=False))
    monkeypatch.setattr(capture_mod, "_asked", True)
    monkeypatch.setattr(capture_mod.sys, "platform", "darwin")
    opened = []
    monkeypatch.setattr(capture_mod, "open_screen_settings", lambda: opened.append(1))
    monkeypatch.setattr(capture_mod, "SCREENCAPTURE", _fake_capture_tool(tmp_path, "exit 1"))
    with pytest.raises(ScreenError, match="tccutil reset ScreenCapture"):
        asyncio.run(capture_mod.capture_front_window(lambda: [win(7, "Safari")]))
    assert opened == [1]  # the Screen Recording settings page is opened


def test_no_text_without_permission_explains_the_fix(monkeypatch):
    monkeypatch.setattr(capture_mod, "open_screen_settings", lambda: None)
    events = []

    async def emit(e):
        events.append(e)

    async def cap():
        return Path("/nonexistent/x.png"), "Safari"

    async def analyze(*a):
        raise AssertionError("must not analyze")

    async def main():
        solver = ScreenSolver(
            analyze,
            emit,
            capture_window=cap,
            ocr=lambda p: "",
            discard_image=lambda p: None,
            prepare=lambda p: None,
            access=lambda: False,
        )
        solver.start("window")
        await solver._task

    asyncio.run(main())
    errors = [e["message"] for e in events if e["type"] == "error"]
    assert len(errors) == 1 and "tccutil reset ScreenCapture" in errors[0]


def test_access_granted_or_unknown(monkeypatch):
    import sys as _sys

    monkeypatch.setitem(_sys.modules, "Quartz", FakeQuartz(allowed=True))
    assert capture_mod.check_screen_access() is True
    monkeypatch.setitem(_sys.modules, "Quartz", object())  # no preflight call available
    assert capture_mod.screen_access() is None


def test_failed_window_capture_is_an_error_not_a_cancel(monkeypatch, tmp_path):
    script = tmp_path / "screencapture"
    script.write_text('#!/bin/bash\necho "could not create image from window" >&2\nexit 1\n')
    script.chmod(0o755)
    monkeypatch.setattr(capture_mod.sys, "platform", "darwin")
    monkeypatch.setattr(capture_mod, "SCREENCAPTURE", str(script))
    with pytest.raises(ScreenError, match="could not create image from window"):
        asyncio.run(capture_mod.capture_front_window(lambda: [win(7, "Safari")]))


def test_solver_shows_capture_errors_in_the_app():
    events, solved, _ = run_solver(ScreenError("Couldn't capture the Safari window (x)."))
    assert events == [{"type": "error", "message": "Couldn't capture the Safari window (x)."}]
    assert not solved


def test_backend_log_file(monkeypatch, tmp_path):
    import logging

    from app.logs import setup_logging

    monkeypatch.setenv("IC_LOG_DIR", str(tmp_path / "logs"))
    path = setup_logging()
    logging.getLogger("app.screen.capture").info("screen recording access: %s", True)
    for h in logging.getLogger("app").handlers:
        h.flush()
    assert path is not None and "screen recording access: True" in path.read_text()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    for h in list(logging.getLogger("app").handlers):
        logging.getLogger("app").removeHandler(h)
