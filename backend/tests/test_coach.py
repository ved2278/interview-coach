import asyncio
import os
import random
import stat

import pytest

from app.coach.bank import QuestionBank
from app.coach.history import History
from app.coach.scoring import build_request, parse_result
from app.coach.service import Coach, CoachError
from app.llm.base import LlmError
from app.llm.router import LlmRouter
from tests.fakes import GOOD_SCORE, FakeLlm

BANK = QuestionBank.load()


def test_bank_has_every_topic_and_unique_questions():
    topics = BANK.topic_counts()
    assert len(topics) == 12 and all(t["count"] == 8 for t in topics)
    assert len(BANK.questions) == 96
    assert {q.level for q in BANK.questions} == {"mid", "senior"}
    names = {t["id"]: t["name"] for t in topics}
    assert names["kubernetes"] == "Kubernetes & AKS"


def test_pick_respects_filters_and_avoids_repeats():
    rng = random.Random(1)  # noqa: S311
    q = BANK.pick("terraform", "senior", rng=rng)
    assert q.topic == "terraform" and q.level == "senior"
    seen = set()
    for _ in range(8):
        q = BANK.pick("docker", exclude=seen, rng=rng)
        assert q.id not in seen
        seen.add(q.id)
    assert BANK.pick("docker", exclude=seen, rng=rng).topic == "docker"  # pool exhausted: reuse


def test_search_finds_related_questions():
    hits = BANK.search("my pod keeps restarting with CrashLoopBackOff", limit=3)
    assert hits and hits[0].id == "k8s-01"
    assert BANK.search("the and of") == []
    assert BANK.search("terraform state locking remote backend")[0].id == "tf-01"
    assert BANK.search("how to give a pod access to S3 without keys")[0].id == "aws-02"


def test_prompt_contains_reference_points_and_mode():
    q = BANK.get("k8s-01")
    req = build_request(q.text, "I check the logs", "coding", q, BANK.search(q.text))
    assert "kubectl logs --previous" in req.user
    assert "fenced code block" in req.user and req.coding and req.want_json
    assert "I check the logs" in req.user
    short = build_request("What is DNS?", "names to IPs", "short", None, [])
    assert "60-90 words" in short.user and not short.coding


def test_parse_result_is_strict_but_tolerant_of_wrapping():
    r = parse_result("```json\n" + GOOD_SCORE + "\n```")
    assert r.score == 7 and r.missed == ["OOMKilled"]
    assert parse_result('{"score": 14.6, "model_answer": "x"}').score == 10
    assert parse_result('Sure! {"score": "3", "covered": "no", "model_answer": "y"}').covered == []
    for bad in ["no json here", '{"score": "high", "model_answer": "x"}', '{"score": 5}', "[1]"]:
        with pytest.raises(LlmError):
            parse_result(bad)


def test_history_roundtrip_stats_delete_and_permissions(tmp_path):
    path = tmp_path / "data" / "coach.db"
    h = History(path)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(path.parent).st_mode) == 0o700
    a = h.add(
        question_id="k8s-01",
        topic="kubernetes",
        question="Q1",
        answer="A1",
        mode="short",
        result={"score": 6, "model_answer": "m"},
        engine="mistral",
        at=1.0,
    )
    h.add(
        question_id=None,
        topic="kubernetes",
        question="Q2",
        answer="A2",
        mode="detailed",
        result={"score": 9, "model_answer": "m"},
        engine="groq",
        at=2.0,
    )
    assert [r["question"] for r in h.recent()] == ["Q2", "Q1"]
    assert h.stats() == [{"topic": "kubernetes", "count": 2, "average": 7.5}]
    assert h.get(a)["result"]["score"] == 6 and h.get(a)["answer"] == "A1"
    h.delete(a)
    assert len(h.recent()) == 1 and h.get(a) is None
    h.delete()
    assert h.recent() == [] and h.stats() == []


def make_coach(llm):
    events = []

    async def emit(msg):
        events.append(msg)

    return Coach(BANK, LlmRouter([llm]), History(":memory:"), emit, rng=random.Random(0)), events  # noqa: S311


def test_scoring_flow_saves_and_emits():
    llm = FakeLlm("mistral")
    coach, events = make_coach(llm)

    async def go():
        q = coach.next_question("kubernetes", None)
        reply = coach.start_scoring("r1", q["id"], None, "I'd run kubectl describe pod", "detailed")
        await coach.drain()
        return q, reply

    q, reply = asyncio.run(go())
    assert reply == {"type": "scoring", "request_id": "r1"}
    score = events[-1]
    assert score["type"] == "score" and score["score"] == 7 and score["engine"] == "mistral"
    assert score["question_id"] == q["id"] and score["mode"] == "detailed"
    assert "Key points" in llm.requests[0].user
    assert coach.history_message()["attempts"][0]["score"] == 7


def test_scoring_errors_and_validation():
    coach, events = make_coach(FakeLlm("mistral", reply="not json"))

    async def go():
        coach.start_scoring("r2", None, "How do you size Kafka partitions?", "it depends", "short")
        await coach.drain()

    asyncio.run(go())
    assert events[-1]["type"] == "score_error" and events[-1]["request_id"] == "r2"
    assert coach.history.recent() == []
    with pytest.raises(CoachError, match="answer first"):
        coach.start_scoring("r3", "k8s-01", None, "  ", "short")
    with pytest.raises(CoachError, match="question"):
        coach.start_scoring("r4", "nope", "", "an answer", "short")
    with pytest.raises(CoachError):
        coach.next_question("cobol", None)
