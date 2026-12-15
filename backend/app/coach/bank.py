"""Question bank loaded from app/knowledge/questions/*.json, with full-text search."""

from __future__ import annotations

import json
import random
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DIR = Path(__file__).resolve().parent.parent / "knowledge" / "questions"
LEVELS = ("mid", "senior")
_WORD = re.compile(r"[A-Za-z0-9]{2,}")
_STOP = {
    "the",
    "and",
    "how",
    "what",
    "you",
    "your",
    "would",
    "with",
    "for",
    "do",
    "does",
    "is",
    "are",
    "of",
    "to",
    "in",
    "on",
    "an",
    "it",
    "me",
    "about",
    "when",
    "why",
    "between",
    "this",
}


@dataclass(frozen=True)
class Question:
    id: str
    topic: str
    topic_name: str
    level: str
    text: str
    points: tuple[str, ...]

    def to_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "topic": self.topic,
            "topic_name": self.topic_name,
            "level": self.level,
            "text": self.text,
        }


class BankError(ValueError):
    pass


def _terms(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text) if w.lower() not in _STOP]


class QuestionBank:
    def __init__(self, questions: list[Question], topics: dict[str, str]) -> None:
        self.questions = questions
        self.topics = topics  # id -> display name, in file order
        self._by_id = {q.id: q for q in questions}
        self._fts = self._build_index()

    @classmethod
    def load(cls, directory: Path = DEFAULT_DIR) -> QuestionBank:
        questions: list[Question] = []
        topics: dict[str, str] = {}
        for path in sorted(directory.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            topic, name = data["topic"], data["name"]
            topics[topic] = name
            for item in data["questions"]:
                if item["level"] not in LEVELS or not item["points"]:
                    raise BankError(f"{path.name}: bad question {item.get('id')}")
                questions.append(
                    Question(
                        item["id"], topic, name, item["level"], item["q"], tuple(item["points"])
                    )
                )
        if len({q.id for q in questions}) != len(questions):
            raise BankError("duplicate question ids")
        return cls(questions, topics)

    def _build_index(self) -> sqlite3.Connection | None:
        try:
            db = sqlite3.connect(":memory:", check_same_thread=False)
            db.execute(
                "CREATE VIRTUAL TABLE q USING fts5(id UNINDEXED, question, points, "
                "tokenize='porter unicode61')"
            )
        except sqlite3.OperationalError:
            return None  # FTS5 missing: fall back to word overlap
        db.executemany(
            "INSERT INTO q VALUES (?, ?, ?)",
            [(q.id, q.text, " ".join(q.points)) for q in self.questions],
        )
        return db

    def get(self, qid: str) -> Question | None:
        return self._by_id.get(qid)

    def topic_counts(self) -> list[dict[str, object]]:
        return [
            {"id": t, "name": n, "count": sum(1 for q in self.questions if q.topic == t)}
            for t, n in self.topics.items()
        ]

    def pick(
        self,
        topic: str | None = None,
        level: str | None = None,
        exclude: set[str] | frozenset[str] = frozenset(),
        rng: random.Random | None = None,
    ) -> Question:
        pool = [
            q
            for q in self.questions
            if (topic is None or q.topic == topic) and (level is None or q.level == level)
        ]
        if not pool:
            raise BankError("no questions match that topic and level")
        fresh = [q for q in pool if q.id not in exclude] or pool
        return (rng or random).choice(fresh)

    def search(self, text: str, limit: int = 3) -> list[Question]:
        """Questions most related to free text (used as reference notes)."""
        terms = _terms(text)
        if not terms:
            return []
        if self._fts is not None:
            query = " OR ".join(f'"{t}"' for t in dict.fromkeys(terms))
            rows = self._fts.execute(
                # Matches in the question count 3x more than in its key points.
                "SELECT id FROM q WHERE q MATCH ? ORDER BY bm25(q, 0, 3.0, 1.0) LIMIT ?",
                (query, limit),
            ).fetchall()
            return [self._by_id[r[0]] for r in rows]
        wanted = set(terms)
        scored = sorted(
            self.questions,
            key=lambda q: -len(wanted & set(_terms(q.text + " " + " ".join(q.points)))),
        )
        return [
            q for q in scored[:limit] if wanted & set(_terms(q.text + " " + " ".join(q.points)))
        ]
