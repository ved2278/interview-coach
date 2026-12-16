"""Common interface for chat models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..stt.base import AuthFailed, NotConfigured, RateLimited, SttError

# Same error family as speech-to-text, so both routers behave alike.
LlmError = SttError
__all__ = ["AuthFailed", "ChatRequest", "LlmEngine", "LlmError", "NotConfigured", "RateLimited"]


@dataclass(frozen=True)
class ChatRequest:
    system: str
    user: str
    max_tokens: int = 1200
    want_json: bool = True
    coding: bool = False  # lets an engine pick a code-specialised model
    image: bytes | None = None  # optional screenshot for vision-capable models
    image_mime: str = "image/jpeg"


class LlmEngine(Protocol):
    name: str

    def configured(self) -> bool: ...

    async def complete(self, req: ChatRequest) -> str: ...
