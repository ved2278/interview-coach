"""One interview conversation: detected questions, typed messages and screen problems.

Every input becomes a chat message; answers stream back as Markdown, a few words at a time,
and every answer sees the same recent history, so "make it shorter" or a spoken follow-up
connects to what came before.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from ..coach.bank import QuestionBank
from ..coach.scoring import _extract_json
from ..live.assistant import NO_PROBLEM, _solution, screen_request
from ..llm.base import ChatRequest, LlmError
from ..llm.router import LlmRouter

Emit = Callable[[dict[str, Any]], Awaitable[None]]
log = logging.getLogger(__name__)

SYSTEM = """You are a live interview copilot for a DevOps / SRE / cloud engineer. Write \
what the candidate can say out loud: first person, natural, confident, conversational, \
technically accurate and production-focused. Start with the answer itself: no preamble, no \
restating the question, no "great question".
Never invent personal facts (employers, numbers, projects). For questions about the \
candidate's own experience, use the candidate profile if one is given; otherwise give a \
short STAR-shaped answer with [placeholders] for details only they know.
Interviewer questions come from live speech-to-text and may contain transcription errors: \
answer what was most likely asked. Messages marked "You (typed)" come from the candidate: \
a question, or an instruction about the previous answer ("shorter", "add an example", \
"now in Java"), which you apply to that answer.
Format as Markdown: short paragraphs; for code, commands or config a fenced code block with \
its language; end with a line "**Key points**" followed by 2-4 short bullets (skip them for \
pure code requests). No headings and no tables."""

MODE_GUIDE = {
    "short": "Length: 40-80 words before the key points.",
    "detailed": "Length: 120-200 words with the reasoning and one production example.",
    "coding": "Lead with 1-2 sentences on the approach, then the exact code, commands or config.",
}
MAX_TOKENS = {"short": 500, "detailed": 1000, "coding": 1400}
HISTORY_TURNS = 8
WHO = {
    "interviewer": "Interviewer",
    "user": "You (typed)",
    "assistant": "Answer",
    "screen": "Screen",
}


class ChatEngine:
    def __init__(
        self,
        llm: LlmRouter,
        bank: QuestionBank,
        emit: Emit,
        get_mode: Callable[[], str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.llm = llm
        self.bank = bank
        self._emit = emit
        self._get_mode = get_mode
        self._clock = clock
        self.messages: list[dict[str, Any]] = []
        self.profile = ""  # resume / job summary (milestone 2)
        self._next_id = 1
        self._tasks: dict[int, asyncio.Task[None]] = {}

    # ---- inputs -------------------------------------------------------------
    async def on_detected(self, text: str) -> None:
        """A question detected in the meeting audio."""
        msg = await self._post("interviewer", text)
        self._spawn(msg)

    async def send(self, text: str) -> dict[str, Any]:
        """A message typed by the candidate."""
        text = text.strip()
        if not text:
            raise ValueError("Type a question first.")
        msg = await self._post("user", text[:4000])
        self._spawn(msg)
        return {"type": "chat_ack", "id": msg["id"]}

    async def screen(
        self, text: str, image: bytes | None = None, image_mime: str = "image/jpeg"
    ) -> dict[str, Any]:
        """A coding problem or question read from the screen (structured solution card)."""
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), text.strip())
        preview = first if len(first) <= 160 else first[:157] + "…"
        msg = await self._post("screen", preview, ocr=text)
        req = screen_request(text, self._get_mode(), image, image_mime)
        self._spawn(msg, req=req, structured=True)
        return {"type": "chat_ack", "id": msg["id"]}

    def stop(self, answer_id: int) -> bool:
        task = self._tasks.get(answer_id)
        if task is None or task.done():
            return False
        task.cancel()
        return True

    async def clear(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        self.messages.clear()
        await self._emit({"type": "chat_cleared"})

    def history(self) -> dict[str, Any]:
        private = {"ocr", "context"}
        return {
            "type": "chat_history",
            "messages": [{k: v for k, v in m.items() if k not in private} for m in self.messages],
        }

    # ---- internals ----------------------------------------------------------
    def _new_id(self) -> int:
        nid = self._next_id
        self._next_id += 1
        return nid

    async def _post(self, role: str, text: str, **extra: Any) -> dict[str, Any]:
        msg = {"id": self._new_id(), "role": role, "text": text, "at": self._clock()}
        self.messages.append({**msg, **extra})
        await self._emit({"type": "chat_message", **msg})
        return self.messages[-1]

    def _spawn(
        self, question: dict[str, Any], req: ChatRequest | None = None, structured: bool = False
    ) -> None:
        answer_id = self._new_id()
        coro = (
            self._structured(question, answer_id, req)
            if structured and req is not None
            else self._stream(question, answer_id, req or self.build_request(question))
        )
        task = asyncio.create_task(coro)
        self._tasks[answer_id] = task
        task.add_done_callback(lambda _t, i=answer_id: self._tasks.pop(i, None))

    def build_request(self, question: dict[str, Any]) -> ChatRequest:
        mode = self._get_mode()
        parts: list[str] = []
        if self.profile:
            parts.append(f"Candidate profile:\n{self.profile}")
        earlier = [m for m in self.messages if m["id"] < question["id"] and m.get("text")]
        if earlier:
            lines = []
            for m in earlier[-HISTORY_TURNS:]:
                text = m["text"]
                if m["role"] == "assistant":
                    text = (text[:700] + "\n" + m.get("context", "")).strip()
                lines.append(f"{WHO.get(m['role'], m['role'])}: {text}")
            parts.append("Conversation so far:\n" + "\n".join(lines))
        refs = self.bank.search(question["text"], limit=3)
        if refs:
            parts.append(
                "Reference notes (use if relevant):\n"
                + "\n".join(f"- {p}" for q in refs for p in q.points[:5])
            )
        parts.append(f"Respond to this message:\n{WHO[question['role']]}: {question['text']}")
        parts.append(MODE_GUIDE.get(mode, MODE_GUIDE["short"]))
        return ChatRequest(
            SYSTEM,
            "\n\n".join(parts),
            max_tokens=MAX_TOKENS.get(mode, 500),
            want_json=False,
            coding=mode == "coding",
        )

    async def _open_answer(self, question: dict[str, Any], answer_id: int) -> dict[str, Any]:
        answer = {
            "id": answer_id,
            "role": "assistant",
            "reply_to": question["id"],
            "text": "",
            "at": self._clock(),
            "status": "streaming",
        }
        self.messages.append(answer)
        await self._emit({"type": "chat_message", **answer})
        return answer

    async def _stream(self, question: dict[str, Any], answer_id: int, req: ChatRequest) -> None:
        answer = await self._open_answer(question, answer_id)
        started = time.monotonic()
        parts: list[str] = []
        engine = ""
        try:
            async for name, chunk in self.llm.stream(req):
                engine = name
                parts.append(chunk)
                answer["text"] = "".join(parts)
                await self._emit({"type": "chat_delta", "id": answer_id, "text": chunk})
        except asyncio.CancelledError:
            await self._finish(answer, "stopped", engine, started)
            return
        except LlmError as exc:
            await self._fail(answer, str(exc))
            return
        except Exception:  # noqa: BLE001 - never leave a bubble spinning
            log.exception("chat answer failed")
            await self._fail(answer, "Could not generate an answer.")
            return
        if not answer["text"].strip():
            await self._fail(answer, "The AI model returned no answer.")
            return
        await self._finish(answer, "done", engine, started)

    async def _structured(self, question: dict[str, Any], answer_id: int, req: ChatRequest) -> None:
        answer = await self._open_answer(question, answer_id)
        started = time.monotonic()
        try:
            raw, engine = await self.llm.complete(req)
            data = _extract_json(raw)
        except asyncio.CancelledError:
            await self._finish(answer, "stopped", "", started)
            return
        except LlmError as exc:
            await self._fail(answer, str(exc))
            return
        except Exception:  # noqa: BLE001
            log.exception("screen analysis failed")
            await self._fail(answer, "Could not analyze the screen.")
            return
        if data.get("is_question") is False:
            await self._fail(answer, NO_PROBLEM)
            return
        solution = _solution(data)
        text = str(data.get("answer") or data.get("problem") or "").strip()
        if not text and not solution:
            await self._fail(answer, "The AI model returned no answer.")
            return
        if data.get("question"):
            question["title"] = str(data["question"]).strip()[:200]
        answer["text"] = text[:4000]
        if solution:
            answer["solution"] = solution
            # Follow-ups ("now in Java", "why O(n)?") need the problem and the code.
            answer["context"] = f"{solution['problem']}\n{solution['code'][:1500]}"
        await self._finish(answer, "done", engine, started, title=question.get("title"))

    async def _finish(
        self,
        answer: dict[str, Any],
        status: str,
        engine: str,
        started: float,
        title: str | None = None,
    ) -> None:
        answer["status"] = status
        answer["engine"] = engine
        msg: dict[str, Any] = {
            "type": "chat_done",
            "id": answer["id"],
            "text": answer["text"],
            "status": status,
            "engine": engine,
            "ms": round((time.monotonic() - started) * 1000),
        }
        if answer.get("solution"):
            msg["solution"] = answer["solution"]
        if title:
            msg["title"] = title
        await self._emit(msg)

    async def _fail(self, answer: dict[str, Any], message: str) -> None:
        answer["status"] = "error"
        answer["error"] = message
        await self._emit(
            {"type": "chat_error", "id": answer["id"], "message": message, "text": answer["text"]}
        )

    async def drain(self, wait_s: float = 5.0) -> None:
        if self._tasks:
            await asyncio.wait(set(self._tasks.values()), timeout=wait_s)
