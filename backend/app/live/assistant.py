"""Turns detected interviewer questions into spoken-style answers, with context."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

from ..coach.bank import QuestionBank
from ..coach.scoring import _extract_json
from ..llm.base import ChatRequest, LlmError
from ..llm.router import LlmRouter
from .detector import Assembler, is_question, similar

Emit = Callable[[dict[str, Any]], Awaitable[None]]

SYSTEM = """You help a DevOps / SRE engineer answer interview questions in real time.
Write what the candidate can say out loud: first person, natural, confident, \
conversational, technically accurate and production-focused. Start directly with the \
answer: no preamble, no restating the question, no "great question".
Never invent personal facts (company names, numbers, projects). For questions about \
the candidate's own experience, give a short STAR-shaped answer with [placeholders] \
for details only they know.
The question comes from live speech-to-text and may contain transcription errors or \
trailing small talk: answer what the interviewer most likely asked, using the recent \
conversation for follow-ups ("and how would you monitor that?").
Return JSON only:
{"is_question": <false if the text is not actually a question or request to the candidate>,
 "question": "<the question, cleaned up>",
 "answer": "<the spoken answer>",
 "key_points": [<3-5 short phrases to remember>],
 "example": "<a practical example, command or code in a fenced block, or empty string>"}"""

MODE_GUIDE = {
    "short": "answer: 40-70 words. example: one line or empty unless essential.",
    "detailed": (
        "answer: 120-180 words with the reasoning. example: one concrete production example."
    ),
    "coding": (
        "answer: 2-3 sentences on the approach. example: the exact commands, code or config "
        "in a fenced code block."
    ),
}
SCREEN_SYSTEM = """You help a DevOps / SRE engineer with a question or problem they selected \
on their screen (a coding exercise, an error message, a config, a written interview question).
The text was read by OCR and may contain recognition errors (O/0, l/1, lost symbols): \
answer what it most likely says.
For a coding problem: explain the approach briefly, state time and space complexity, and \
give a complete, correct, runnable solution in the "example" field as one fenced code block \
(use the language the problem asks for, otherwise Python). Cover edge cases in key_points.
For an error or config: say what is wrong and give the fix as commands or config.
For a written question: answer it the way the candidate would say it, first person, no preamble.
Never invent personal facts. Return JSON only:
{"is_question": <false if there is no question, task or problem in the text>,
 "question": "<one-line summary of the question or problem>",
 "answer": "<the explanation or spoken answer>",
 "key_points": [<3-5 short phrases>],
 "example": "<code, commands or config in a fenced block, or empty string>"}"""

SCREEN_GUIDE = {
    "short": "answer: 40-80 words.",
    "detailed": "answer: 120-200 words with the reasoning and trade-offs.",
    "coding": "answer: 2-4 sentences on the approach and complexity.",
}
NO_PROBLEM = "I couldn't find a question or problem in that area."
DEDUP_WINDOW_S = 90.0
MAX_CARDS_IN_CONTEXT = 4

log = logging.getLogger(__name__)


class LiveAssistant:
    def __init__(
        self,
        llm: LlmRouter,
        bank: QuestionBank,
        emit: Emit,
        is_busy: Callable[[], bool],
        get_mode: Callable[[], str],
        clock: Callable[[], float] = time.time,
        gap_s: float = 1.2,
    ) -> None:
        self.llm = llm
        self.bank = bank
        self._emit = emit
        self._is_busy = is_busy
        self._get_mode = get_mode
        self._clock = clock
        self.enabled = True
        self.assembler = Assembler(gap_s=gap_s)
        self._recent_lines: deque[tuple[str, str]] = deque(maxlen=12)
        self._answered: deque[tuple[float, str, str]] = deque(maxlen=MAX_CARDS_IN_CONTEXT)
        self._asked: deque[tuple[float, str]] = deque(maxlen=20)
        self._next_id = 1
        self._tasks: set[asyncio.Task[None]] = set()

    # ---- inputs -------------------------------------------------------------
    async def on_transcript(self, msg: dict[str, Any]) -> None:
        source, text = msg.get("source"), str(msg.get("text", "")).strip()
        if not text:
            return
        self._recent_lines.append(("Interviewer" if source == "meeting" else "Candidate", text))
        if source == "meeting" and self.enabled:
            self.assembler.add(text, self._clock())
            await self.tick()

    async def tick(self, force: bool = False) -> None:
        """Called ~10x/s while capturing and once at stop (force) to flush."""
        now = self._clock()
        if not self.assembler.ready(now, self._is_busy(), force):
            return
        utterance = self.assembler.take()
        if not is_question(utterance) or self._duplicate(utterance, now):
            return
        await self._start(utterance, manual=False)

    async def ask(self, text: str) -> dict[str, Any]:
        """Manual trigger (user clicked 'Answer' on a transcript line)."""
        text = text.strip()
        if len(text) < 5:
            raise ValueError("That question is too short to answer.")
        card = await self._start(text[:1000], manual=True)
        # The card itself reaches every window through the broadcast; just acknowledge.
        return {"type": "live_ack", "id": card["id"]}

    async def solve_screen(self, text: str) -> dict[str, Any]:
        """Answer a question or problem read from the screen (OCR text)."""
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), text.strip())
        preview = first if len(first) <= 160 else first[:157] + "…"
        return await self._start(preview, manual=True, source="screen", body=text)

    # ---- answering ----------------------------------------------------------
    def _duplicate(self, text: str, now: float) -> bool:
        return any(now - at < DEDUP_WINDOW_S and similar(text, q) for at, q in self._asked)

    async def _start(
        self, text: str, manual: bool, source: str = "meeting", body: str | None = None
    ) -> dict[str, Any]:
        qid = self._next_id
        self._next_id += 1
        now = self._clock()
        if source != "screen":
            self._asked.append((now, text))
        card = {
            "type": "live_question",
            "id": qid,
            "text": text,
            "at": now,
            "manual": manual,
            "source": source,
        }
        await self._emit(card)
        mode = self._get_mode()
        if source == "screen":
            req = self.build_screen_request(body or text, mode)
        else:
            req = self.build_request(text, mode)
        task = asyncio.create_task(self._answer(qid, text, manual, mode, req, source))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return card

    def build_request(self, text: str, mode: str) -> ChatRequest:
        parts = []
        if self._answered:
            parts.append(
                "Earlier questions in this interview:\n"
                + "\n".join(f"- {q}" for _, q, _ in self._answered)
            )
        convo = [f"{who}: {line}" for who, line in self._recent_lines]
        if convo:
            parts.append("Recent conversation (speech-to-text):\n" + "\n".join(convo[-8:]))
        refs = self.bank.search(text, limit=3)
        if refs:
            parts.append(
                "Reference notes from the knowledge base (use if relevant):\n"
                + "\n".join(f"- {p}" for q in refs for p in q.points[:5])
            )
        parts.append(f"Interviewer's question:\n{text}")
        parts.append(MODE_GUIDE.get(mode, MODE_GUIDE["short"]))
        max_tokens = {"short": 600, "detailed": 1100, "coding": 1400}.get(mode, 600)
        return ChatRequest(
            SYSTEM, "\n\n".join(parts), max_tokens=max_tokens, coding=mode == "coding"
        )

    def build_screen_request(self, text: str, mode: str) -> ChatRequest:
        guide = SCREEN_GUIDE.get(mode, SCREEN_GUIDE["short"])
        prompt = f"Text read from the screen (OCR):\n```\n{text}\n```\n\n{guide}"
        return ChatRequest(SCREEN_SYSTEM, prompt, max_tokens=1800, coding=True)

    async def _answer(
        self,
        qid: int,
        text: str,
        manual: bool,
        mode: str,
        req: ChatRequest | None = None,
        source: str = "meeting",
    ) -> None:
        try:
            raw, engine = await self.llm.complete(req or self.build_request(text, mode))
            data = _extract_json(raw)
        except LlmError as exc:
            await self._emit({"type": "live_error", "id": qid, "message": str(exc)})
            return
        except Exception:  # noqa: BLE001 - never leave the card stuck on "Generating answer…"
            log.exception("live answer failed")
            await self._emit(
                {"type": "live_error", "id": qid, "message": "Could not generate an answer."}
            )
            return
        if data.get("is_question") is False and source == "screen":
            await self._emit({"type": "live_error", "id": qid, "message": NO_PROBLEM})
            return
        if data.get("is_question") is False and not manual:
            await self._emit({"type": "live_dismissed", "id": qid})
            return
        answer = str(data.get("answer", "")).strip()
        if not answer:
            await self._emit(
                {"type": "live_error", "id": qid, "message": "the AI model returned no answer"}
            )
            return
        question = str(data.get("question") or text).strip()[:500]
        points = data.get("key_points")
        key_points = (
            [str(p).strip()[:160] for p in points if str(p).strip()][:6]
            if isinstance(points, list)
            else []
        )
        if source != "screen":
            self._answered.append((self._clock(), question, answer))
        await self._emit(
            {
                "type": "live_answer",
                "id": qid,
                "question": question,
                "answer": answer[:4000],
                "key_points": key_points,
                "example": str(data.get("example") or "").strip()[:4000],
                "engine": engine,
                "mode": mode,
                "source": source,
            }
        )

    def reset(self) -> None:
        """New interview: forget context."""
        self.assembler.take()
        self._recent_lines.clear()
        self._answered.clear()
        self._asked.clear()

    async def drain(self, wait_s: float = 5.0) -> None:
        if self._tasks:
            await asyncio.wait(set(self._tasks), timeout=wait_s)
