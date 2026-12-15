"""Deepgram Nova-3 (pre-recorded endpoint, one request per speech segment)."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import numpy as np

from ..audio.pcm import wav_bytes
from .base import AuthFailed, NotConfigured, RateLimited, SttError, retry_after_seconds

URL = "https://api.deepgram.com/v1/listen"
PARAMS = {"model": "nova-3", "smart_format": "true", "language": "en"}


class DeepgramStt:
    name = "deepgram"

    def __init__(self, get_key: Callable[[], str | None], client: httpx.AsyncClient) -> None:
        self._get_key = get_key
        self._client = client

    def configured(self) -> bool:
        return bool(self._get_key())

    async def transcribe(self, samples: np.ndarray) -> str:
        key = self._get_key()
        if not key:
            raise NotConfigured("no Deepgram API key")
        try:
            r = await self._client.post(
                URL,
                params=PARAMS,
                headers={"Authorization": f"Token {key}", "Content-Type": "audio/wav"},
                content=wav_bytes(samples),
                timeout=30,
            )
        except httpx.HTTPError as exc:
            raise SttError(f"Deepgram network error: {exc.__class__.__name__}") from exc
        if r.status_code in (401, 403):
            raise AuthFailed("Deepgram rejected the API key")
        if r.status_code == 402:
            raise RateLimited("Deepgram credit used up", retry_after=3600)
        if r.status_code == 429:
            raise RateLimited(
                "Deepgram rate limit", retry_after_seconds(r.headers.get("retry-after"))
            )
        if r.status_code >= 400:
            raise SttError(f"Deepgram error {r.status_code}")
        try:
            alts = r.json()["results"]["channels"][0]["alternatives"]
            return str(alts[0].get("transcript", "")).strip() if alts else ""
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise SttError("unexpected Deepgram response") from exc
