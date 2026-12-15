"""Rule-based question detection on interviewer speech (no model call, ~microseconds).

Deepgram's smart formatting adds '?' to most spoken questions; the rules below also
catch imperative prompts ("Tell me about...", "Walk me through...") and unpunctuated
questions. Ambiguous cases get a final check from the answering model.
"""

from __future__ import annotations

import re

INTERROGATIVES = (
    "what",
    "what's",
    "whats",
    "how",
    "how's",
    "why",
    "when",
    "where",
    "which",
    "who",
    "can you",
    "could you",
    "would you",
    "will you",
    "should you",
    "do you",
    "did you",
    "have you",
    "has your",
    "are you",
    "were you",
    "is there",
    "is it",
    "are there",
    "can we",
    "could we",
    "how would",
    "how do",
    "how does",
    "how did",
)
PROMPTS = (
    "tell me",
    "tell us",
    "explain",
    "describe",
    "walk me through",
    "walk us through",
    "talk me through",
    "talk about",
    "give me",
    "give us",
    "define",
    "compare",
    "differentiate",
    "share",
    "let's say",
    "suppose",
    "imagine",
)
FILLER = {
    "okay",
    "ok",
    "great",
    "cool",
    "right",
    "thanks",
    "thank you",
    "sure",
    "yeah",
    "yes",
    "no",
    "alright",
    "all right",
    "perfect",
    "nice",
    "good",
    "hmm",
    "got it",
    "makes sense",
}
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_WORDS = re.compile(r"[a-z0-9']+")
MIN_WORDS = 4


def words(text: str) -> list[str]:
    return _WORDS.findall(text.lower())


def is_question(text: str) -> bool:
    t = text.strip()
    w = words(t)
    if len(w) < MIN_WORDS or " ".join(w) in FILLER:
        return False
    if "?" in t:
        return True
    for sentence in _SENTENCE.split(t.lower()):
        s = " ".join(words(sentence))
        if any(s == p or s.startswith(p + " ") for p in INTERROGATIVES + PROMPTS):
            return True
    return False


def similar(a: str, b: str, threshold: float = 0.8) -> bool:
    """Same question asked twice (e.g. repeated or re-transcribed)?"""
    wa, wb = set(words(a)), set(words(b))
    if not wa or not wb:
        return False
    return len(wa & wb) / len(wa | wb) >= threshold


class Assembler:
    """Joins consecutive interviewer segments into one utterance.

    An utterance is complete when the interviewer has stopped (not speaking and no
    transcription in flight) and either it ends with '?' or `gap_s` has passed since
    the last piece arrived.
    """

    def __init__(self, gap_s: float = 1.2, max_chars: int = 800) -> None:
        self.gap_s = gap_s
        self.max_chars = max_chars
        self._parts: list[str] = []
        self._last = 0.0

    @property
    def pending(self) -> str:
        return " ".join(self._parts).strip()

    def add(self, text: str, now: float) -> None:
        text = text.strip()
        if not text:
            return
        self._parts.append(text)
        self._last = now
        while len(self.pending) > self.max_chars and len(self._parts) > 1:
            self._parts.pop(0)  # keep the most recent words; the question is usually last

    def ready(self, now: float, busy: bool, force: bool = False) -> bool:
        if not self._parts:
            return False
        if force:
            return True
        if busy:
            return False
        return self._parts[-1].rstrip().endswith("?") or now - self._last >= self.gap_s

    def take(self) -> str:
        text = self.pending
        self._parts = []
        return text
