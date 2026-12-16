import asyncio
import json
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest

from app.stt.base import AuthFailed, NotConfigured
from app.stt.live import LiveTranscriber, pcm16


class FakeConn:
    """Scripted Deepgram: replies are queued; everything sent is recorded."""

    def __init__(self):
        self.sent = []
        self.inbox = asyncio.Queue()
        self.closed = False

    async def send(self, message):
        self.sent.append(message)
        if message == json.dumps({"type": "CloseStream"}):
            await self.inbox.put(None)

    async def recv(self):
        item = await self.inbox.get()
        if item is None:
            raise ConnectionError("closed")
        if isinstance(item, Exception):
            raise item
        return json.dumps(item)

    async def close(self):
        self.closed = True

    def push(self, *msgs):
        for m in msgs:
            self.inbox.put_nowait(m)


def results(text, final=False, speech_final=False, start=0.0, duration=1.0):
    return {
        "type": "Results",
        "is_final": final,
        "speech_final": speech_final,
        "start": start,
        "duration": duration,
        "channel": {"alternatives": [{"transcript": text}]},
    }


def make(keepalive_s=5.0, key="dg_key"):
    conn = FakeConn()
    seen = {}
    events = []

    async def connect(url, headers):
        seen["url"], seen["headers"] = url, headers
        return conn

    async def on_event(ev):
        events.append(ev)

    live = LiveTranscriber(lambda: key, on_event, connect=connect, keepalive_s=keepalive_s)
    return live, conn, events, seen


async def settle():
    for _ in range(10):
        await asyncio.sleep(0)


def test_connects_with_streaming_options_and_sends_pcm16():
    async def go():
        live, conn, _, seen = make()
        await live.start()
        live.send(np.array([0.0, 0.5, -1.0, 2.0], dtype=np.float32))
        await settle()
        await live.close()
        return conn, seen

    conn, seen = asyncio.run(go())
    q = parse_qs(urlparse(seen["url"]).query)
    assert seen["url"].startswith("wss://api.deepgram.com/v1/listen?")
    assert (
        q["model"] == ["nova-3"] and q["encoding"] == ["linear16"] and q["sample_rate"] == ["16000"]
    )
    assert q["interim_results"] == ["true"] and q["utterance_end_ms"] == ["1000"]
    assert q["endpointing"] == ["400"] and q["smart_format"] == ["true"]
    assert seen["headers"] == {"Authorization": "Token dg_key"}
    audio = conn.sent[0]
    assert np.frombuffer(audio, "<i2").tolist() == [0, 16383, -32767, 32767]
    assert conn.sent[-1] == json.dumps({"type": "CloseStream"}) and conn.closed


def test_interim_caption_then_one_final_per_utterance():
    async def go():
        live, conn, events, _ = make()
        await live.start()
        conn.push(
            {"type": "SpeechStarted", "timestamp": 0.4},
            results("How would you"),
            results("How would you roll back", final=True, start=0.4, duration=1.4),
            results("a failed upgrade"),
            results("a failed upgrade?", final=True, speech_final=True, start=1.8, duration=0.9),
            {"type": "UtteranceEnd", "last_word_end": 2.7},  # after speech_final: no 2nd final
        )
        await settle()
        speaking_after = live.speaking
        await live.close()
        return events, speaking_after

    events, speaking_after = asyncio.run(go())
    assert events[0] == {"kind": "interim", "text": "How would you"}
    assert {"kind": "interim", "text": "How would you roll back a failed upgrade"} in events
    finals = [e for e in events if e["kind"] == "final"]
    assert finals == [
        {
            "kind": "final",
            "text": "How would you roll back a failed upgrade?",
            "start": 0.4,
            "duration": 2.3,
        }
    ]
    assert events[-1] == {"kind": "pause"} and speaking_after is False


def test_utterance_end_without_speech_final_reports_the_words():
    async def go():
        live, conn, events, _ = make()
        await live.start()
        conn.push(
            results("Tell me about your last project", final=True, start=3.0, duration=2.0),
            {"type": "UtteranceEnd", "last_word_end": 5.0},
        )
        await settle()
        await live.close()
        return events

    events = asyncio.run(go())
    kinds = [e["kind"] for e in events]
    assert kinds == ["interim", "final", "pause"]
    assert events[1]["text"] == "Tell me about your last project"


def test_close_flushes_unfinished_words():
    async def go():
        live, conn, events, _ = make()
        await live.start()
        conn.push(results("And one more thing", final=True))
        await settle()
        await live.close()
        return events

    assert asyncio.run(go())[-1]["text"] == "And one more thing"


def test_keepalive_when_no_audio():
    async def go():
        live, conn, _, _ = make(keepalive_s=0.02)
        await live.start()
        await asyncio.sleep(0.07)
        await live.close()
        return conn

    conn = asyncio.run(go())
    assert conn.sent.count(json.dumps({"type": "KeepAlive"})) >= 2


def test_dropped_stream_reports_an_error():
    async def go():
        live, conn, events, _ = make()
        await live.start()
        conn.push(results("half a question", final=True), ConnectionResetError("gone"))
        await settle()
        await live.close()
        return events

    events = asyncio.run(go())
    assert events[-2] == {"kind": "final", "text": "half a question", "start": 0.0, "duration": 1.0}
    assert events[-1]["kind"] == "error" and "ConnectionResetError" in events[-1]["message"]


def test_no_key_and_rejected_key():
    async def go_no_key():
        live, *_ = make(key=None)
        await live.start()

    with pytest.raises(NotConfigured):
        asyncio.run(go_no_key())

    async def refuse(url, headers):
        raise AuthFailed("Deepgram rejected the API key")

    async def go_bad():
        async def on_event(ev):
            pass

        await LiveTranscriber(lambda: "k", on_event, connect=refuse).start()

    with pytest.raises(AuthFailed):
        asyncio.run(go_bad())


def test_pcm16_clips():
    assert np.frombuffer(pcm16(np.array([1.5, -1.5], np.float32)), "<i2").tolist() == [
        32767,
        -32767,
    ]


def test_websocket_uses_certifi_ca_list(monkeypatch):
    """The packaged app has no system CA list: the live WebSocket must bring its own."""
    import ssl

    import websockets.asyncio.client as ws_client

    from app.stt import live as live_mod

    captured = {}

    async def fake_connect(url, **kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(ws_client, "connect", fake_connect)
    asyncio.run(live_mod.websocket_connect("wss://api.deepgram.com/v1/listen", {"a": "b"}))
    ctx = captured["ssl"]
    assert isinstance(ctx, ssl.SSLContext) and ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname and ctx.cert_store_stats()["x509_ca"] > 50
    assert captured["additional_headers"] == {"a": "b"}
