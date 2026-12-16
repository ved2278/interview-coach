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


# ---- solver --------------------------------------------------------------------
def run_solver(capture_result=None, ocr_text="", ocr_error=None):
    events, solved, discarded = [], [], []

    async def emit(msg):
        events.append(msg)

    async def solve_text(text):
        solved.append(text)
        return {}

    async def capture():
        if isinstance(capture_result, Exception):
            raise capture_result
        return capture_result

    def ocr(path):
        if ocr_error:
            raise ocr_error
        return ocr_text

    async def go():
        solver = ScreenSolver(solve_text, emit, capture, ocr, discarded.append)
        assert solver.start() == {"type": "screen_started"}
        assert solver.start()["type"] == "warning"  # one selection at a time
        await solver.drain()

    asyncio.run(go())
    return events, solved, discarded


def test_solver_sends_text_and_deletes_image():
    img = Path("fake.png")
    events, solved, discarded = run_solver(img, "  Reverse a linked list in place.  ")
    assert solved == ["Reverse a linked list in place."]
    assert discarded == [img] and events == []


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
        "question": "Two Sum: indices of two numbers adding to target",
        "answer": "Use a hash map from value to index; one pass. O(n) time, O(n) space.",
        "key_points": ["empty array", "duplicates", "no solution"],
        "example": "```python\ndef two_sum(nums, target):\n    seen = {}\n```",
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


def test_screen_text_is_solved_as_a_card():
    live, events, llm = make(SOLUTION)
    text = "Two Sum\nGiven an array nums and an integer target, return the indices."

    async def go():
        await live.solve_screen(text)
        await live.drain()

    asyncio.run(go())
    q, a = events
    assert q["type"] == "live_question" and q["source"] == "screen" and q["text"] == "Two Sum"
    assert a["type"] == "live_answer" and a["source"] == "screen" and "two_sum" in a["example"]
    req = llm.requests[0]
    assert req.system == SCREEN_SYSTEM and text in req.user and req.coding
    # screen problems don't become interview context or block a later spoken question
    assert not live._answered and not live._asked


def test_screen_without_a_problem_says_so():
    live, events, _ = make(json.dumps({"is_question": False, "answer": ""}))

    async def go():
        await live.solve_screen("Home  Products  Pricing  Sign in")
        await live.drain()

    asyncio.run(go())
    assert events[-1] == {"type": "live_error", "id": 1, "message": NO_PROBLEM}
