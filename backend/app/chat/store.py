"""Interview sessions (chat messages + full transcript) in the local SQLite file."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started REAL NOT NULL,
  updated REAL NOT NULL,
  title TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS chat_messages (
  session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  msg_id INTEGER NOT NULL,
  role TEXT NOT NULL,
  text TEXT NOT NULL,
  at REAL NOT NULL,
  data TEXT NOT NULL DEFAULT '{}',
  PRIMARY KEY (session_id, msg_id)
);
CREATE TABLE IF NOT EXISTS transcript (
  session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  at REAL NOT NULL,
  source TEXT NOT NULL,
  text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS transcript_session ON transcript(session_id, at);
"""

# Keys that are kept with a message besides id/role/text/at.
EXTRA_KEYS = (
    "reply_to",
    "status",
    "engine",
    "ms",
    "error",
    "title",
    "solution",
    "score",
    "practice",
)
TITLE_ROLES = ("interviewer", "user", "screen", "practice")


class SessionStore:
    def __init__(self, db: sqlite3.Connection, clock=time.time) -> None:
        self._db = db
        self._clock = clock
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)

    def start(self) -> int:
        now = self._clock()
        cur = self._db.execute("INSERT INTO sessions(started, updated) VALUES (?, ?)", (now, now))
        self._db.commit()
        return int(cur.lastrowid or 0)

    def save_message(self, session_id: int, msg: dict[str, Any]) -> None:
        data = {k: msg[k] for k in EXTRA_KEYS if msg.get(k) not in (None, "")}
        self._db.execute(
            "INSERT OR REPLACE INTO chat_messages(session_id, msg_id, role, text, at, data) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, msg["id"], msg["role"], msg["text"], msg["at"], json.dumps(data)),
        )
        if msg["role"] in TITLE_ROLES:
            title = str(msg.get("title") or msg["text"]).strip()[:120]
            self._db.execute(
                "UPDATE sessions SET title = ? WHERE id = ? AND title = ''", (title, session_id)
            )
        self._touch(session_id)

    def add_transcript(self, session_id: int, source: str, text: str, at: float) -> None:
        self._db.execute(
            "INSERT INTO transcript(session_id, at, source, text) VALUES (?, ?, ?, ?)",
            (session_id, at, source, text[:2000]),
        )
        self._touch(session_id)

    def _touch(self, session_id: int) -> None:
        self._db.execute(
            "UPDATE sessions SET updated = ? WHERE id = ?", (self._clock(), session_id)
        )
        self._db.commit()

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "SELECT s.id, s.started, s.updated, s.title, "
            "(SELECT COUNT(*) FROM chat_messages m WHERE m.session_id = s.id AND m.role != "
            "'assistant') FROM sessions s ORDER BY s.updated DESC LIMIT ?",
            (max(1, min(limit, 200)),),
        ).fetchall()
        return [
            {
                "id": r[0],
                "started": r[1],
                "updated": r[2],
                "title": r[3] or "Untitled",
                "questions": r[4],
            }
            for r in rows
        ]

    def get(self, session_id: int) -> dict[str, Any] | None:
        row = self._db.execute(
            "SELECT id, started, updated, title FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            return None
        messages = []
        for msg_id, role, text, at, data in self._db.execute(
            "SELECT msg_id, role, text, at, data FROM chat_messages WHERE session_id = ? "
            "ORDER BY msg_id",
            (session_id,),
        ):
            messages.append(
                {"id": msg_id, "role": role, "text": text, "at": at, **json.loads(data)}
            )
        transcript = [
            {"at": at, "source": source, "text": text}
            for at, source, text in self._db.execute(
                "SELECT at, source, text FROM transcript WHERE session_id = ? ORDER BY at",
                (session_id,),
            )
        ]
        return {
            "id": row[0],
            "started": row[1],
            "updated": row[2],
            "title": row[3] or "Untitled",
            "messages": messages,
            "transcript": transcript,
        }

    def delete(self, session_id: int | None = None) -> None:
        if session_id is None:
            self._db.execute("DELETE FROM transcript")
            self._db.execute("DELETE FROM chat_messages")
            self._db.execute("DELETE FROM sessions")
        else:
            self._db.execute("DELETE FROM transcript WHERE session_id = ?", (session_id,))
            self._db.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
            self._db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        self._db.commit()
        self._db.execute("VACUUM")  # really remove deleted text from the file
