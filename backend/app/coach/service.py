"""Practice flow: pick a question, score an answer in the background, keep history."""

from __future__ import annotations

import asyncio
import random
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

from ..llm.base import LlmError
from ..llm.router import LlmRouter
from .bank import LEVELS, BankError, QuestionBank
from .history import History
from .scoring import MAX_ANSWER_CHARS, build_request, parse_result

Emit = Callable[[dict[str, Any]], Awaitable[None]]


class CoachError(ValueError):
    pass


class Coach:
    def __init__(
        self,
        bank: QuestionBank,
        llm: LlmRouter,
        history: History,
        emit: Emit,
        rng: random.Random | None = None,
    ) -> None:
        self.bank = bank
        self.llm = llm
        self.history = history
        self._emit = emit
        self._rng = rng or random.Random()  # noqa: S311 - question order, not security
        self._recent: deque[str] = deque(maxlen=40)
        self._tasks: set[asyncio.Task[None]] = set()

    def topics_message(self) -> dict[str, Any]:
        return {"type": "topics", "topics": self.bank.topic_counts(), "levels": list(LEVELS)}

    def next_question(self, topic: Any, level: Any) -> dict[str, Any]:
        topic = topic or None
        level = level or None
        if topic is not None and topic not in self.bank.topics:
            raise CoachError("unknown topic")
        if level is not None and level not in LEVELS:
            raise CoachError("unknown level")
        try:
            q = self.bank.pick(topic, level, exclude=set(self._recent), rng=self._rng)
        except BankError as exc:
            raise CoachError(str(exc)) from exc
        self._recent.append(q.id)
        return {"type": "question", **q.to_json()}

    def start_scoring(
        self, request_id: Any, question_id: Any, question_text: Any, answer: Any, mode: str
    ) -> dict[str, Any]:
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 64:
            raise CoachError("score_answer needs a request_id")
        reference, text, topic = self.resolve(question_id, question_text, answer)
        task = asyncio.create_task(
            self._score(request_id, reference.id if reference else None, topic, text, answer, mode)
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return {"type": "scoring", "request_id": request_id}

    def resolve(self, question_id: Any, question_text: Any, answer: Any) -> tuple[Any, str, str]:
        """Validate an answer and find its question: (bank question or None, text, topic)."""
        if not isinstance(answer, str) or len(answer.strip()) < 3:
            raise CoachError("Say or type your answer first.")
        if len(answer) > MAX_ANSWER_CHARS:
            raise CoachError("That answer is too long to score (6,000 characters max).")
        reference = self.bank.get(question_id) if isinstance(question_id, str) else None
        if reference is None:
            if not isinstance(question_text, str) or len(question_text.strip()) < 5:
                raise CoachError("score_answer needs a known question_id or the question text")
            return None, question_text.strip()[:1000], "custom"
        return reference, reference.text, reference.topic

    async def score(
        self, question_id: str | None, topic: str, question: str, answer: str, mode: str
    ) -> dict[str, Any]:
        """Score one answer and save the attempt. Raises LlmError when no model answers."""
        reference = self.bank.get(question_id) if question_id else None
        req = build_request(question, answer, mode, reference, self.bank.search(question, limit=3))
        raw, engine = await self.llm.complete(req)
        result = parse_result(raw)
        attempt_id = self.history.add(
            question_id=question_id,
            topic=topic,
            question=question,
            answer=answer,
            mode=mode,
            result=result.to_json(),
            engine=engine,
        )
        return {"attempt_id": attempt_id, "engine": engine, **result.to_json()}

    async def _score(
        self,
        request_id: str,
        question_id: str | None,
        topic: str,
        question: str,
        answer: str,
        mode: str,
    ) -> None:
        try:
            scored = await self.score(question_id, topic, question, answer, mode)
        except LlmError as exc:
            await self._emit({"type": "score_error", "request_id": request_id, "message": str(exc)})
            return
        await self._emit(
            {
                "type": "score",
                "request_id": request_id,
                "question_id": question_id,
                "question": question,
                "mode": mode,
                **scored,
            }
        )

    def history_message(self, limit: Any = 50) -> dict[str, Any]:
        n = limit if isinstance(limit, int) else 50
        return {
            "type": "history",
            "attempts": self.history.recent(n),
            "stats": self.history.stats(),
        }

    async def drain(self, wait_s: float = 5.0) -> None:
        if self._tasks:
            await asyncio.wait(set(self._tasks), timeout=wait_s)
