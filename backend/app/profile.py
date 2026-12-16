"""Your resume and the job description, kept only on this Mac (owner-only file)."""

from __future__ import annotations

import json
import os
from pathlib import Path

MAX_CHARS = 20_000
# What goes into each prompt: about 1,500 words in total.
PROMPT_RESUME_CHARS = 6_000
PROMPT_JOB_CHARS = 3_000


class ProfileStore:
    def __init__(self, path: Path | None) -> None:
        self.path = path  # None = memory only (tests)
        self.resume = ""
        self.job = ""
        if path is not None and path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                self.resume = str(data.get("resume", ""))[:MAX_CHARS]
                self.job = str(data.get("job", ""))[:MAX_CHARS]
            except (OSError, ValueError):
                pass

    def set(self, resume: str, job: str) -> None:
        if len(resume) > MAX_CHARS or len(job) > MAX_CHARS:
            raise ValueError("Resume and job description are limited to 20,000 characters each.")
        self.resume, self.job = resume.strip(), job.strip()
        if self.path is None:
            return
        if not self.resume and not self.job:
            self.path.unlink(missing_ok=True)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"resume": self.resume, "job": self.job}, f)
        os.replace(tmp, self.path)
        os.chmod(self.path, 0o600)

    def message(self) -> dict[str, str]:
        return {"type": "profile", "resume": self.resume, "job": self.job}

    def prompt_text(self) -> str:
        parts = []
        if self.resume:
            parts.append("Resume:\n" + self.resume[:PROMPT_RESUME_CHARS])
        if self.job:
            parts.append("Job description:\n" + self.job[:PROMPT_JOB_CHARS])
        return "\n\n".join(parts)
