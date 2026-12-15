"""Groq Whisper (OpenAI-compatible transcription endpoint)."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import numpy as np

from ..audio.pcm import wav_bytes
from .base import AuthFailed, NotConfigured, RateLimited, SttError, retry_after_seconds

URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MODEL = "whisper-large-v3-turbo"


class GroqStt:
    name = "groq"

    def __init__(self, get_key: Callable[[], str | None], client: httpx.AsyncClient) -> None:
        self._get_key = get_key
        self._client = client

    def configured(self) -> bool:
        return bool(self._get_key())

    async def transcribe(self, samples: np.ndarray) -> str:
        key = self._get_key()
        if not key:
            raise NotConfigured("no Groq API key")
        try:
            r = await self._client.post(
                URL,
                headers={"Authorization": f"Bearer {key}"},
                files={"file": ("speech.wav", wav_bytes(samples), "audio/wav")},
                data={
                    "model": MODEL,
                    "language": "en",
                    "response_format": "json",
                    "temperature": "0",
                },
                timeout=30,
            )
        except httpx.HTTPError as exc:
            raise SttError(f"Groq network error: {exc.__class__.__name__}") from exc
        if r.status_code in (401, 403):
            raise AuthFailed("Groq rejected the API key")
        if r.status_code == 429:
            raise RateLimited(
                "Groq free-tier limit reached", retry_after_seconds(r.headers.get("retry-after"))
            )
        if r.status_code >= 400:
            raise SttError(f"Groq error {r.status_code}")
        try:
            return str(r.json().get("text", "")).strip()
        except ValueError as exc:
            raise SttError("unexpected Groq response") from exc
