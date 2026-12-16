import asyncio
import json
import os
import sqlite3
import stat

import pytest

from app.chat.engine import ChatEngine
from app.chat.store import SessionStore
from app.coach.bank import QuestionBank
from app.coach.history import History
from app.coach.service import Coach
from app.llm.router import LlmRouter
from app.profile import PROMPT_RESUME_CHARS, ProfileStore
from tests.fakes import GOOD_SCORE, FakeLlm

BANK = QuestionBank.load()


# ---- session store ---------------------------------------------------------------
def test_store_keeps_messages_titles_and_transcript():
    t = [1000.0]
    store = SessionStore(sqlite3.connect(":memory:"), clock=lambda: t[0])
    sid = store.start()
    store.save_message(sid, {"id": 1, "role": "interviewer", "text": "What is a pod?", "at": 1.0})
    store.save_message(
        sid,
        {"id": 2, "role": "assistant", "text": "", "at": 2.0, "status": "streaming", "reply_to": 1},
    )
    t[0] = 1005.0
    store.save_message(  # upsert when the answer finishes
        sid,
        {
            "id": 2,
            "role": "assistant",
            "text": "A pod is…",
            "at": 2.0,
            "status": "done",
            "engine": "mistral",
            "reply_to": 1,
            "ocr": "private",
        },
    )
    store.save_message(sid, {"id": 3, "role": "user", "text": "Shorter", "at": 3.0})
    store.add_transcript(sid, "meeting", "What is a pod?", 0.5)
    t[0] = 1010.0
    other = store.start()
    assert [s["id"] for s in store.list()] == [other, sid]  # newest activity first
    listed = next(s for s in store.list() if s["id"] == sid)
    assert listed["title"] == "What is a pod?" and listed["questions"] == 2
    got = store.get(sid)
    assert [m["id"] for m in got["messages"]] == [1, 2, 3]
    assert got["messages"][1] == {
        "id": 2,
        "role": "assistant",
        "text": "A pod is…",
        "at": 2.0,
        "status": "done",
        "engine": "mistral",
        "reply_to": 1,
    }
    assert got["transcript"] == [{"at": 0.5, "source": "meeting", "text": "What is a pod?"}]
    assert store.get(999) is None
    store.delete(sid)
    assert store.get(sid) is None and store.get(other) is not None
    store.delete()
    assert store.list() == []


# ---- profile ---------------------------------------------------------------------
def test_profile_is_private_and_trimmed_for_prompts(tmp_path):
    path = tmp_path / "data" / "profile.json"
    prof = ProfileStore(path)
    assert prof.prompt_text() == ""
    prof.set("  Ved Prakash, DevOps, CKA  " + "x" * 9000, "Senior Azure DevOps role")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    again = ProfileStore(path)
    assert again.resume.startswith("Ved Prakash") and again.job == "Senior Azure DevOps role"
    text = again.prompt_text()
    assert text.startswith("Resume:\nVed Prakash") and "Job description:\nSenior Azure" in text
    assert len(text) < PROMPT_RESUME_CHARS + 200
    with pytest.raises(ValueError, match="20,000"):
        prof.set("x" * 20_001, "")
    prof.set("", "")
    assert not path.exists()
    path.write_text("{broken")
    assert ProfileStore(path).resume == ""


# ---- chat engine with store, practice --------------------------------------------
def make(reply="An answer.", store=True):
    events = []

    async def emit(msg):
        events.append(msg)

    history = History(":memory:")
    llm = LlmRouter([FakeLlm("mistral", reply=reply)])
    coach = Coach(BANK, llm, history, emit)
    sessions = SessionStore(history.connection) if store else None
    chat = ChatEngine(llm, BANK, emit, get_mode=lambda: "short", store=sessions, coach=coach)
    return chat, events, sessions, history


def run(coro):
    return asyncio.run(coro)


def test_conversation_is_saved_and_new_interview_starts_a_new_session():
    chat, _, sessions, _ = make()

    async def go():
        await chat.on_transcript({"source": "meeting", "text": "So, tell me about pods", "at": 5.0})
        await chat.send("What is a pod?")
        await chat.drain()
        first = chat.session_id
        await chat.clear()
        assert chat.session_id is None
        await chat.send("What is a service?")
        await chat.drain()
        return first

    first = run(go())
    saved = sessions.get(first)
    assert [m["role"] for m in saved["messages"]] == ["user", "assistant"]
    assert saved["messages"][1]["text"] == "An answer." and saved["messages"][1]["status"] == "done"
    assert saved["transcript"][0]["text"] == "So, tell me about pods"
    assert len(sessions.list()) == 2


def test_practice_question_and_score_in_chat():
    chat, events, sessions, history = make(reply=GOOD_SCORE)

    async def go():
        ack = await chat.practice_next("kubernetes", "mid")
        q = next(e for e in events if e["type"] == "chat_message" and e["role"] == "practice")
        assert ack["id"] == q["id"] and q["practice"]["topic"] == "kubernetes"
        assert q["practice"]["level"] == "mid" and q["text"]
        await chat.practice_score(q["id"], "I would check kubectl describe and the logs.")
        await chat.drain()
        return q

    q = run(go())
    user = [e for e in events if e["type"] == "chat_message" and e["role"] == "user"][0]
    assert user["practice"] == {"answer_to": q["id"]}
    done = events[-1]
    assert done["type"] == "chat_done" and done["score"]["score"] == json.loads(GOOD_SCORE)["score"]
    assert done["text"] == json.loads(GOOD_SCORE)["feedback"]
    assert history.recent(5)[0]["topic"] == "kubernetes"  # practice history keeps working
    saved = sessions.get(chat.session_id)["messages"]
    assert saved[-1]["score"]["score"] == done["score"]["score"]
    assert saved[0]["practice"]["id"] == q["practice"]["id"]


def test_practice_errors():
    chat, *_ = make()

    async def go():
        with pytest.raises(ValueError, match="practice question first"):
            await chat.practice_score(42, "an answer here")
        await chat.practice_next(None, None)
        qid = chat.messages[-1]["id"]
        with pytest.raises(ValueError, match="Say or type your answer"):
            await chat.practice_score(qid, " ")
        with pytest.raises(ValueError, match="unknown topic"):
            await chat.practice_next("cooking", None)

    run(go())


def test_works_without_store_or_coach():
    events = []

    async def emit(msg):
        events.append(msg)

    chat = ChatEngine(
        LlmRouter([FakeLlm("mistral", reply="ok")]), BANK, emit, get_mode=lambda: "short"
    )

    async def go():
        await chat.on_transcript({"source": "meeting", "text": "hello"})
        await chat.send("What is DNS?")
        await chat.drain()
        with pytest.raises(ValueError, match="isn't available"):
            await chat.practice_next(None, None)

    run(go())
    assert events[-1]["type"] == "chat_done" and chat.session_id is None
