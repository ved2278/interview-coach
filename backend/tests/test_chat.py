import asyncio
import json

from app.chat.engine import SYSTEM, ChatEngine
from app.coach.bank import QuestionBank
from app.live.assistant import NO_PROBLEM, SCREEN_SYSTEM, LiveAssistant
from app.llm.router import LlmRouter
from app.stt.base import SttError
from tests.fakes import FakeLlm

BANK = QuestionBank.load()


class Streamer:
    """Streams chunks with a small delay; can fail after N chunks."""

    name = "mistral"

    def __init__(self, chunks, delay=0.0, fail_after=None):
        self.chunks, self.delay, self.fail_after = chunks, delay, fail_after
        self.requests = []

    def configured(self):
        return True

    async def complete(self, req):
        self.requests.append(req)
        return "".join(self.chunks)

    async def stream(self, req):
        self.requests.append(req)
        for i, c in enumerate(self.chunks):
            if self.fail_after is not None and i == self.fail_after:
                raise SttError("connection dropped")
            await asyncio.sleep(self.delay)
            yield c


def make(engine, mode="short"):
    events = []

    async def emit(msg):
        events.append(msg)

    chat = ChatEngine(LlmRouter([engine]), BANK, emit, get_mode=lambda: mode)
    return chat, events


def kinds(events):
    return [e["type"] for e in events]


def test_typed_question_streams_an_answer():
    eng = Streamer(["Docker builds ", "containers; ", "Kubernetes runs them."])
    chat, events = make(eng)

    async def go():
        assert (await chat.send("  Docker vs Kubernetes?  "))["type"] == "chat_ack"
        await chat.drain()

    asyncio.run(go())
    assert kinds(events) == [
        "chat_message",
        "chat_message",
        "chat_delta",
        "chat_delta",
        "chat_delta",
        "chat_done",
    ]
    q, a = events[0], events[1]
    assert q["role"] == "user" and q["text"] == "Docker vs Kubernetes?"
    assert a["role"] == "assistant" and a["reply_to"] == q["id"] and a["status"] == "streaming"
    done = events[-1]
    assert done["text"] == "Docker builds containers; Kubernetes runs them."
    assert done["status"] == "done" and done["engine"] == "mistral"
    req = eng.requests[0]
    assert req.system == SYSTEM and not req.want_json and "Length: 40-80 words" in req.user


def test_follow_up_sees_history_and_profile():
    eng = Streamer(["ok"])
    chat, _ = make(eng, mode="detailed")
    chat._profile = lambda: "Ved: 7 years DevOps, CKA, AKS in production"

    async def go():
        await chat.on_detected("How do you secure an AKS cluster?")
        await chat.drain()
        await chat.send("Give a shorter version")
        await chat.drain()

    asyncio.run(go())
    follow = eng.requests[-1].user
    assert "Candidate profile:\nVed: 7 years DevOps" in follow
    assert "Interviewer: How do you secure an AKS cluster?" in follow
    assert "Answer: ok" in follow
    assert follow.rstrip().endswith("reasoning and one production example.")
    assert "You (typed): Give a shorter version" in follow


def test_stop_keeps_partial_answer():
    eng = Streamer(["one ", "two ", "three ", "four "], delay=0.05)
    chat, events = make(eng)

    async def go():
        await chat.send("Explain DNS")
        await asyncio.sleep(0.12)
        answer_id = events[1]["id"]
        assert chat.stop(answer_id) is True
        await chat.drain()
        assert chat.stop(answer_id) is False

    asyncio.run(go())
    done = events[-1]
    assert done["type"] == "chat_done" and done["status"] == "stopped"
    assert done["text"].startswith("one ") and "four" not in done["text"]


def test_failure_after_words_keeps_them_and_reports():
    chat, events = make(Streamer(["partial ", "answer "], fail_after=1))

    async def go():
        await chat.send("Explain DNS")
        await chat.drain()

    asyncio.run(go())
    err = events[-1]
    assert err["type"] == "chat_error" and err["text"] == "partial "
    assert "connection dropped" in err["message"]


def test_no_model_and_empty_answer_are_errors():
    chat, events = make(FakeLlm("mistral", configured=False))

    async def go():
        await chat.send("hi there, what is a pod")
        await chat.drain()

    asyncio.run(go())
    assert events[-1]["type"] == "chat_error" and "No AI model" in events[-1]["message"]

    chat, events = make(Streamer(["   "]))
    asyncio.run(_send(chat, "what is a pod"))
    assert events[-1] == {
        "type": "chat_error",
        "id": 2,
        "message": "The AI model returned no answer.",
        "text": "   ",
    }


async def _send(chat, text):
    await chat.send(text)
    await chat.drain()


SOLUTION = json.dumps(
    {
        "is_question": True,
        "question": "Two Sum",
        "problem": "Return indices of two numbers adding to target.",
        "language": "Python",
        "solution_code": "def two_sum(nums, target):\n    seen = {}",
        "steps": ["hash map"],
        "time_complexity": "O(n)",
        "space_complexity": "O(n)",
        "answer": "One pass with a hash map.",
    }
)


def test_screen_problem_becomes_a_solution_card_with_follow_up_context():
    llm = FakeLlm("mistral", reply=SOLUTION)
    chat, events = make(llm)

    async def go():
        await chat.screen("1. Two Sum\nGiven an array nums...", b"jpg", "image/jpeg")
        await chat.drain()

    asyncio.run(go())
    card, answer, done = events
    assert card["role"] == "screen" and card["text"] == "1. Two Sum"
    assert answer["reply_to"] == card["id"]
    assert done["solution"]["language"] == "Python" and done["title"] == "Two Sum"
    assert done["text"] == "One pass with a hash map."
    assert llm.requests[0].system == SCREEN_SYSTEM and llm.requests[0].image == b"jpg"

    llm.reply = "Here it is in Java."
    asyncio.run(_send(chat, "Now in Java"))
    follow = llm.requests[-1].user
    assert "Screen: 1. Two Sum" in follow and "def two_sum(nums, target)" in follow
    # private context never goes to the UI
    hist = chat.history()["messages"]
    assert all("ocr" not in m and "context" not in m for m in hist)


def test_screen_without_a_problem():
    chat, events = make(FakeLlm("mistral", reply=json.dumps({"is_question": False})))
    asyncio.run(_screen(chat))
    assert events[-1]["type"] == "chat_error" and events[-1]["message"] == NO_PROBLEM


async def _screen(chat):
    await chat.screen("Home Products Pricing")
    await chat.drain()


def test_clear_cancels_and_forgets():
    chat, events = make(Streamer(["a ", "b ", "c "], delay=0.05))

    async def go():
        await chat.send("Explain DNS")
        await asyncio.sleep(0.02)
        await chat.clear()
        await chat.drain()

    asyncio.run(go())
    assert {"type": "chat_cleared"} in events
    assert chat.history()["messages"] == []


def test_detected_questions_are_handed_to_the_chat():
    handed = []

    async def handoff(text):
        handed.append(text)

    async def emit(msg):
        raise AssertionError("no live cards when chat is wired")

    t = [100.0]
    live = LiveAssistant(
        LlmRouter([FakeLlm("mistral")]),
        BANK,
        emit,
        is_busy=lambda: False,
        get_mode=lambda: "short",
        clock=lambda: t[0],
        handoff=handoff,
    )

    async def go():
        await live.on_transcript({"source": "meeting", "text": "How do you scale a deployment?"})
        await live.on_transcript({"source": "meeting", "text": "Okay great."})
        t[0] += 2
        await live.tick()
        await live.on_transcript({"source": "meeting", "text": "How do you scale a deployment?"})
        await live.tick()  # repeat within 90 s: ignored

    asyncio.run(go())
    # "?" posts at once; small talk is dropped; the repeat within 90 s is ignored
    assert handed == ["How do you scale a deployment?"]
