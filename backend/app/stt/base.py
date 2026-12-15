"""Common interface and errors for speech-to-text engines."""

from __future__ import annotations

from typing import Protocol

import numpy as np


class SttError(Exception):
    """Engine failed for this request (network, server, bad response)."""


class NotConfigured(SttError):
    """Engine has no API key / is not installed."""


class AuthFailed(SttError):
    """The provider rejected the API key."""


class RateLimited(SttError):
    """Free-tier or credit limit reached; try another engine for a while."""

    def __init__(self, message: str, retry_after: float = 60.0) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class SttEngine(Protocol):
    name: str

    def configured(self) -> bool: ...

    async def transcribe(self, samples: np.ndarray) -> str: ...


def retry_after_seconds(value: str | None, default: float = 60.0) -> float:
    try:
        return max(1.0, float(value)) if value else default
    except ValueError:
        return default
