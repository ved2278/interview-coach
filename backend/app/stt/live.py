"""Deepgram live streaming for the meeting audio: words while the interviewer talks.

One WebSocket per capture session. Audio goes up as 16 kHz mono linear16; Deepgram sends
interim words (shown as the live caption), final words, and end-of-speech signals:
- `speech_final` (after ENDPOINTING_MS of silence) ends an utterance;
- `UtteranceEnd` (UTTERANCE_END_MS without words) ends it too when no `speech_final` came,
  and is the "pause" that lets a question without a "?" be answered straight away.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import ssl
from collections.abc import Awaitable, Callable
from typing import Any, Protocol
from urllib.parse import urlencode

import numpy as np

from .base import AuthFailed, NotConfigured, RateLimited, SttError

log = logging.getLogger(__name__)

URL = "wss://api.deepgram.com/v1/listen"
ENDPOINTING_MS = 400
UTTERANCE_END_MS = 1000  # Deepgram's minimum useful value; needs interim_results
PARAMS = {
    "model": "nova-3",
    "language": "en",
    "encoding": "linear16",
    "sample_rate": "16000",
    "channels": "1",
    "interim_results": "true",
    "punctuate": "true",
    "smart_format": "true",
    "endpointing": str(ENDPOINTING_MS),
    "utterance_end_ms": str(UTTERANCE_END_MS),
    "vad_events": "true",
}
KEEPALIVE_S = 4.0  # Deepgram closes a stream after ~12 s without audio or KeepAlive
CONNECT_TIMEOUT_S = 8.0
QUEUE_CHUNKS = 400  # ~40 s of 100 ms chunks if the network stalls
CLOSE_WAIT_S = 3.0

Event = dict[str, Any]
OnEvent = Callable[[Event], Awaitable[None]]


class Conn(Protocol):
    async def send(self, message: str | bytes) -> None: ...
    async def recv(self) -> str | bytes: ...
    async def close(self) -> None: ...


Connect = Callable[[str, dict[str, str]], Awaitable[Conn]]


def tls_context() -> ssl.SSLContext:
    """Verify servers against certifi's CA list (the same list httpx uses).

    The packaged app's Python has no system CA list configured, so the default context
    would reject every certificate (SSLCertVerificationError).
    """
    import certifi

    return ssl.create_default_context(cafile=certifi.where())


async def websocket_connect(url: str, headers: dict[str, str]) -> Conn:
    from websockets.asyncio.client import connect
    from websockets.exceptions import InvalidStatus

    try:
        return await connect(
            url,
            additional_headers=headers,
            open_timeout=CONNECT_TIMEOUT_S,
            ssl=tls_context(),
        )
    except InvalidStatus as exc:
        status = exc.response.status_code
        if status in (401, 403):
            raise AuthFailed("Deepgram rejected the API key") from exc
        if status == 402:
            raise AuthFailed("Deepgram account is out of credit") from exc
        if status == 429:
            raise RateLimited("Deepgram live streaming is busy", 30.0) from exc
        raise SttError(f"Deepgram live streaming refused the connection (HTTP {status})") from exc
    except (OSError, TimeoutError) as exc:
        raise SttError(f"Deepgram live streaming unreachable: {exc.__class__.__name__}") from exc


def pcm16(chunk: np.ndarray) -> bytes:
    """float32 [-1, 1] mono -> little-endian 16-bit PCM."""
    return (np.clip(chunk, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


class LiveTranscriber:
    """Streams one audio source to Deepgram and reports events to `on_event`.

    Events: {"kind": "interim", "text"} · {"kind": "final", "text", "start", "duration"}
    (one per utterance) · {"kind": "pause"} (≥1 s without words) · {"kind": "error", "message"}
    (the stream broke; the caller falls back to segment transcription).
    """

    def __init__(
        self,
        get_key: Callable[[], str | None],
        on_event: OnEvent,
        connect: Connect = websocket_connect,
        keepalive_s: float = KEEPALIVE_S,
    ) -> None:
        self._get_key = get_key
        self._on_event = on_event
        self._connect = connect
        self._keepalive_s = keepalive_s
        self._ws: Conn | None = None
        self._audio: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=QUEUE_CHUNKS)
        self._sender: asyncio.Task[None] | None = None
        self._receiver: asyncio.Task[None] | None = None
        self._finals: list[str] = []
        self._utt_start: float | None = None
        self._utt_end = 0.0
        self._ended = True  # the last utterance was already reported
        self._closing = False
        self.speaking = False
        self.dropped_chunks = 0

    async def start(self) -> None:
        key = self._get_key()
        if not key:
            raise NotConfigured("no Deepgram API key")
        url = f"{URL}?{urlencode(PARAMS)}"
        self._ws = await self._connect(url, {"Authorization": f"Token {key}"})
        self._sender = asyncio.create_task(self._send_loop())
        self._receiver = asyncio.create_task(self._recv_loop())

    def send(self, chunk: np.ndarray) -> None:
        if self._closing:
            return
        try:
            self._audio.put_nowait(pcm16(chunk))
        except asyncio.QueueFull:
            self.dropped_chunks += 1

    async def close(self) -> None:
        """Send the remaining audio, ask Deepgram to finish, report the last words."""
        if self._ws is None or self._closing:
            return
        self._closing = True
        with contextlib.suppress(asyncio.QueueFull):
            self._audio.put_nowait(None)
        if self._sender is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._sender, CLOSE_WAIT_S)
        if self._receiver is not None:
            try:
                await asyncio.wait_for(self._receiver, CLOSE_WAIT_S)
            except (TimeoutError, asyncio.CancelledError, Exception):  # noqa: BLE001
                self._receiver.cancel()
        await self._end_utterance()
        with contextlib.suppress(Exception):
            await self._ws.close()

    # ---- loops --------------------------------------------------------------
    async def _send_loop(self) -> None:
        assert self._ws is not None
        try:
            while True:
                try:
                    data = await asyncio.wait_for(self._audio.get(), self._keepalive_s)
                except TimeoutError:
                    await self._ws.send(json.dumps({"type": "KeepAlive"}))
                    continue
                if data is None:
                    await self._ws.send(json.dumps({"type": "CloseStream"}))
                    return
                await self._ws.send(data)
        except Exception as exc:  # noqa: BLE001 - connection dropped while sending
            if not self._closing:
                await self._fail(f"Deepgram live stream dropped: {exc.__class__.__name__}")

    async def _recv_loop(self) -> None:
        assert self._ws is not None
        try:
            while True:
                raw = await self._ws.recv()
                if isinstance(raw, bytes):
                    continue
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                await self._handle(msg)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - closed by the server or the network
            if not self._closing:
                await self._fail(f"Deepgram live stream closed: {exc.__class__.__name__}")

    async def _handle(self, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "Results":
            alts = (msg.get("channel") or {}).get("alternatives") or [{}]
            text = str(alts[0].get("transcript") or "").strip()
            start = float(msg.get("start") or 0.0)
            end = start + float(msg.get("duration") or 0.0)
            if msg.get("is_final"):
                if text:
                    if self._utt_start is None:
                        self._utt_start = start
                    self._finals.append(text)
                    self._utt_end = end
                    self._ended = False
                if msg.get("speech_final"):
                    await self._end_utterance()
                elif self._finals:
                    await self._emit({"kind": "interim", "text": " ".join(self._finals)})
            elif text:
                self.speaking = True
                caption = " ".join([*self._finals, text])
                await self._emit({"kind": "interim", "text": caption})
        elif kind == "UtteranceEnd":
            await self._end_utterance()  # no-op when speech_final already reported it
            await self._emit({"kind": "pause"})
        elif kind == "SpeechStarted":
            self.speaking = True
        elif kind == "Error" or msg.get("err_code"):
            await self._fail(str(msg.get("description") or msg.get("err_msg") or "Deepgram error"))

    async def _end_utterance(self) -> None:
        self.speaking = False
        if self._ended or not self._finals:
            return
        text = " ".join(self._finals)
        start = self._utt_start or 0.0
        self._finals, self._utt_start, self._ended = [], None, True
        await self._emit(
            {
                "kind": "final",
                "text": text,
                "start": round(start, 3),
                "duration": round(max(0.0, self._utt_end - start), 3),
            }
        )

    async def _fail(self, message: str) -> None:
        self._closing = True
        await self._end_utterance()
        await self._emit({"kind": "error", "message": message})

    async def _emit(self, event: Event) -> None:
        try:
            await self._on_event(event)
        except Exception:  # noqa: BLE001 - a handler bug must not kill the stream
            log.exception("live transcript handler failed")
