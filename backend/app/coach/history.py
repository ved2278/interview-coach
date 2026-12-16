"""Practice history in a local SQLite file (owner-only permissions)."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at REAL NOT NULL,
  question_id TEXT,
  topic TEXT NOT NULL,
  question TEXT NOT NULL,
  answer TEXT NOT NULL,
  mode TEXT NOT NULL,
  score INTEGER NOT NULL,
  result TEXT NOT NULL,
  engine TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS attempts_at ON attempts(at);
"""


def default_data_dir() -> Path:
    env = os.environ.get("IC_DATA_DIR")
    if env:
        return Path(env)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "InterviewCoach"
    return Path.home() / ".local" / "share" / "interview-coach"


class History:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
            os.chmod(self.path.parent, 0o700)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.executescript(SCHEMA)
        if str(path) != ":memory:":
            os.chmod(self.path, 0o600)

    @property
    def connection(self) -> sqlite3.Connection:
        """Shared with the interview session store (same owner-only file)."""
        return self._db

    def add(
        self,
        *,
        question_id: str | None,
        topic: str,
        question: str,
        answer: str,
        mode: str,
        result: dict[str, Any],
        engine: str,
        at: float | None = None,
    ) -> int:
        cur = self._db.execute(
            "INSERT INTO attempts (at, question_id, topic, question, answer, mode, score, result, "
            "engine) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                at if at is not None else time.time(),
                question_id,
                topic,
                question,
                answer,
                mode,
                int(result["score"]),
                json.dumps(result),
                engine,
            ),
        )
        self._db.commit()
        return int(cur.lastrowid)

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "SELECT id, at, topic, question, score, mode, engine FROM attempts "
            "ORDER BY at DESC, id DESC LIMIT ?",
            (max(1, min(limit, 500)),),
        ).fetchall()
        keys = ("id", "at", "topic", "question", "score", "mode", "engine")
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def get(self, attempt_id: int) -> dict[str, Any] | None:
        row = self._db.execute(
            "SELECT id, at, question_id, topic, question, answer, mode, result, engine "
            "FROM attempts WHERE id = ?",
            (attempt_id,),
        ).fetchone()
        if row is None:
            return None
        keys = (
            "id",
            "at",
            "question_id",
            "topic",
            "question",
            "answer",
            "mode",
            "result",
            "engine",
        )
        item = dict(zip(keys, row, strict=True))
        item["result"] = json.loads(item["result"])
        return item

    def stats(self) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "SELECT topic, COUNT(*), AVG(score) FROM attempts GROUP BY topic ORDER BY topic"
        ).fetchall()
        return [{"topic": t, "count": c, "average": round(a, 1)} for t, c, a in rows]

    def delete(self, attempt_id: int | None = None) -> None:
        if attempt_id is None:
            self._db.execute("DELETE FROM attempts")
        else:
            self._db.execute("DELETE FROM attempts WHERE id = ?", (attempt_id,))
        self._db.commit()
        self._db.execute("VACUUM")  # really remove deleted text from the file

    def close(self) -> None:
        self._db.close()
