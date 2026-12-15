import asyncio
import json

import pytest

from app.coach.bank import QuestionBank
from app.live.assistant import LiveAssistant
from app.live.detector import Assembler, is_question, similar
from app.llm.router import LlmRouter
from tests.fakes import FakeLlm

BANK = QuestionBank.load()
ANSWER = json.dumps(
    {
        "is_question": True,
        "question": "How would you roll back a failed AKS node pool upgrade?",
        "answer": "I'd keep the old pool until the new one is verified, then cordon and drain.",
        "key_points": ["blue-green node pools", "PodDisruptionBudgets", "cordon and drain"],
        "example": "```bash\nkubectl cordon aks-new-1\n```",
    }
)


@pytest.mark.parametrize(
    "text",
    [
        "How would you roll back a failed AKS node pool upgrade?",
        "what is the difference between a deployment and a stateful set",
        "Tell me about a production incident you handled.",
        "Okay, great. Walk me through your CI/CD pipeline for the payments service.",
        "So let's say your pod keeps restarting. What do you check first",
        "Can you explain how Terraform state locking works",
    ],
)
def test_detects_questions(text):
    assert is_question(text)


@pytest.mark.parametrize(
    "text",
    [
        "Okay great.",
        "Thank you",
        "That makes sense.",
        "We use Azure for most of our workloads and some AWS.",
        "Sounds good, I can hear you clearly now.",
        "Why?",  # too short to answer meaningfully
    ],
)
def test_ignores_non_questions(text):
    assert not is_question(text)


def test_similar_catches_repeats_only():
    assert similar("How do you secure an AKS cluster?", "how do you secure an AKS cluster")
    assert not similar("How do you secure an AKS cluster?", "How do you upgrade an AKS cluster?")


def test_assembler_waits_for_speaker_then_joins_parts():
    a = Assembler(gap_s=1.0)
    a.add("So tell me,", 10.0)
    assert not a.ready(10.5, busy=False)  # no '?' and gap not reached
    assert not a.ready(12.0, busy=True)  # interviewer still talking
    a.add("how do you handle secrets in pipelines?", 12.5)
    assert a.ready(12.6, busy=False)  # ends with '?'
    assert a.take() == "So tell me, how do you handle secrets in pipelines?"
    assert not a.ready(99.0, busy=False)
    a.add("and monitoring", 20.0)
    assert a.ready(20.1, busy=True, force=True)


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


def make(reply=ANSWER, busy=False):
    events = []

    async def emit(msg):
        events.append(msg)

    llm = FakeLlm("mistral", reply=reply)
    clock = Clock()
    state = {"busy": busy}
    live = LiveAssistant(
        LlmRouter([llm]),
        BANK,
        emit,
        is_busy=lambda: state["busy"],
        get_mode=lambda: "short",
        clock=clock,
    )
    return live, events, llm, clock, state


def meeting(text):
    return {"type": "transcript", "source": "meeting", "text": text}


def test_question_from_meeting_is_answered_automatically():
    live, events, llm, _, _ = make()

    async def go():
        await live.on_transcript(
            {"type": "transcript", "source": "you", "text": "Hi, nice to meet you"}
        )
        await live.on_transcript(meeting("How would you roll back a failed AKS node pool upgrade?"))
        await live.drain()

    asyncio.run(go())
    kinds = [e["type"] for e in events]
    assert kinds == ["live_question", "live_answer"]
    q, a = events
    assert q["text"].startswith("How would you roll back") and q["manual"] is False
    assert a["id"] == q["id"] and a["key_points"][0] == "blue-green node pools"
    assert a["example"].startswith("```bash") and a["engine"] == "mistral"
    prompt = llm.requests[0].user
    assert "Reference notes" in prompt and "PodDisruptionBudgets" in prompt  # knowledge base hit
    assert "Candidate: Hi, nice to meet you" in prompt  # conversation context
    assert "40-70 words" in prompt


def test_waits_while_interviewer_is_still_talking_then_flushes():
    live, events, _, clock, state = make(busy=True)

    async def go():
        await live.on_transcript(meeting("Let's say production is down at 2 AM"))
        await live.tick()
        assert events == []  # still talking
        await live.on_transcript(meeting("walk me through what you do first"))
        state["busy"] = False
        clock.t += 0.5
        await live.tick()
        assert events == []  # no '?' and gap not reached yet
        clock.t += 1.0
        await live.tick()
        await live.drain()

    asyncio.run(go())
    assert (
        events[0]["text"]
        == "Let's say production is down at 2 AM walk me through what you do first"
    )
    assert events[1]["type"] == "live_answer"


def test_small_talk_duplicates_and_disabled_are_ignored():
    live, events, _, clock, _ = make()

    async def go():
        await live.on_transcript(meeting("Okay, great, thanks."))
        clock.t += 5
        await live.tick()
        await live.on_transcript(meeting("How do you secure an AKS cluster?"))
        await live.on_transcript(meeting("How do you secure an AKS cluster?"))  # repeated
        live.enabled = False
        await live.on_transcript(meeting("What is a service mesh?"))
        clock.t += 5
        await live.tick()
        await live.drain()

    asyncio.run(go())
    assert [e["type"] for e in events] == ["live_question", "live_answer"]


def test_model_can_dismiss_and_errors_are_reported():
    live, events, _, _, _ = make(reply='{"is_question": false}')

    async def go():
        await live.on_transcript(meeting("Can you hear me okay on your side?"))
        await live.drain()

    asyncio.run(go())
    assert events[-1]["type"] == "live_dismissed"

    live2, events2, _, _, _ = make(reply="not json at all")

    async def go2():
        ack = await live2.ask("Explain blue-green deployment")
        await live2.drain()
        return ack

    ack = asyncio.run(go2())
    assert ack == {"type": "live_ack", "id": 1}
    assert events2[0]["manual"] is True and events2[-1]["type"] == "live_error"
    with pytest.raises(ValueError):
        asyncio.run(live2.ask("hi"))


def test_follow_up_sees_previous_question_and_reset_clears_context():
    live, _, llm, clock, _ = make()

    async def go():
        await live.on_transcript(meeting("How would you roll back a failed AKS node pool upgrade?"))
        await live.drain()
        clock.t += 10
        await live.on_transcript(meeting("And how would you monitor that rollout?"))
        await live.drain()

    asyncio.run(go())
    assert "Earlier questions in this interview" in llm.requests[1].user
    assert "roll back a failed AKS node pool" in llm.requests[1].user
    live.reset()
    assert "Earlier questions" not in live.build_request("What is DNS?", "short").user


def test_unexpected_engine_failure_is_reported_not_left_spinning():
    live, events, _, _, _ = make(reply="{}")

    async def boom(req):
        raise RuntimeError("engine bug")

    live.llm.complete = boom

    async def go():
        await live.ask("Explain blue-green deployment")
        await live.drain()

    asyncio.run(go())
    assert events[-1] == {"type": "live_error", "id": 1, "message": "Could not generate an answer."}
