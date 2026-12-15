"""Prompt for scoring a spoken answer, and strict parsing of the model's JSON reply."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from ..llm.base import ChatRequest, LlmError
from .bank import Question

MAX_ANSWER_CHARS = 6000

SYSTEM = """You are a senior DevOps / SRE interviewer at a product company, coaching a \
candidate who is practising for interviews.
The candidate's answer is a speech-to-text transcript: ignore filler words, repetition \
and small transcription errors, and judge the substance.
Score from 0 to 10, strictly but fairly:
- 9-10: complete, accurate, production-level, with concrete practices or examples
- 7-8: solid and correct, missing one or two important points
- 4-6: partly correct, shallow or missing several key points
- 1-3: mostly wrong, vague or off-topic
- 0: no real answer
Prefer practical production experience over textbook definitions. Never invent facts \
about the candidate.
Return JSON only, with exactly these keys:
{"score": <integer 0-10>,
 "covered": [<short phrases the answer got right>],
 "missed": [<short phrases for important points that were missing or wrong>],
 "feedback": "<2-3 sentences of direct, specific coaching>",
 "model_answer": "<an excellent answer the candidate could say, written in first person>"}"""

MODE_GUIDE = {
    "short": "model_answer: 60-90 words, natural spoken style, the key points only.",
    "detailed": (
        "model_answer: 180-260 words, spoken style, including one concrete production "
        "example and the reasoning behind each choice."
    ),
    "coding": (
        "model_answer: explain the approach in a few sentences, then include the exact "
        "commands, code or config in a fenced code block, then one line on how to verify it."
    ),
}


@dataclass(frozen=True)
class ScoreResult:
    score: int
    covered: list[str]
    missed: list[str]
    feedback: str
    model_answer: str

    def to_json(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "covered": self.covered,
            "missed": self.missed,
            "feedback": self.feedback,
            "model_answer": self.model_answer,
        }


def build_request(
    question_text: str,
    answer: str,
    mode: str,
    reference: Question | None,
    related: list[Question],
) -> ChatRequest:
    parts = [f"Interview question:\n{question_text.strip()}"]
    if reference is not None:
        parts.append(
            "Key points a strong answer covers (reference, not exhaustive):\n"
            + "\n".join(f"- {p}" for p in reference.points)
        )
    notes = [q for q in related if reference is None or q.id != reference.id]
    if notes:
        parts.append(
            "Related reference notes:\n" + "\n".join(f"- {p}" for q in notes for p in q.points[:4])
        )
    parts.append(
        f'Candidate\'s answer (transcript):\n"""\n{answer.strip()[:MAX_ANSWER_CHARS]}\n"""'
    )
    parts.append(MODE_GUIDE.get(mode, MODE_GUIDE["short"]))
    max_tokens = {"short": 900, "detailed": 1500, "coding": 1800}.get(mode, 900)
    return ChatRequest(SYSTEM, "\n\n".join(parts), max_tokens=max_tokens, coding=mode == "coding")


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{") :] if "{" in text else text
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise LlmError("the AI model returned an unreadable result")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LlmError("the AI model returned an unreadable result") from exc
    if not isinstance(data, dict):
        raise LlmError("the AI model returned an unreadable result")
    return data


def _strings(value: Any, limit: int = 8) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(v).strip()[:200] for v in value if str(v).strip()][:limit]


def parse_result(text: str) -> ScoreResult:
    data = _extract_json(text)
    try:
        score = int(round(float(data.get("score"))))
    except (TypeError, ValueError) as exc:
        raise LlmError("the AI model returned no score") from exc
    model_answer = str(data.get("model_answer", "")).strip()
    if not model_answer:
        raise LlmError("the AI model returned no model answer")
    return ScoreResult(
        score=max(0, min(10, score)),
        covered=_strings(data.get("covered")),
        missed=_strings(data.get("missed")),
        feedback=str(data.get("feedback", "")).strip()[:1200],
        model_answer=model_answer[:6000],
    )
