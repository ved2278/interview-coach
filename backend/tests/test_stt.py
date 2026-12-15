import asyncio

import httpx
import pytest

from app.stt.base import AuthFailed, NotConfigured, RateLimited, SttError
from app.stt.deepgram import DeepgramStt
from app.stt.groq import GroqStt
from app.stt.router import NoEngineAvailable, SttRouter
from tests.fakes import KEY_A, FakeEngine, tone


def run(coro):
    return asyncio.run(coro)


def client_for(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_deepgram_success_sends_wav_with_token():
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"] = req.headers["authorization"]
        seen["ctype"] = req.headers["content-type"]
        seen["model"] = req.url.params["model"]
        seen["body"] = req.content[:4]
        return httpx.Response(
            200, json={"results": {"channels": [{"alternatives": [{"transcript": " Hi there "}]}]}}
        )

    async def go():
        async with client_for(handler) as c:
            return await DeepgramStt(lambda: KEY_A, c).transcribe(tone(1))

    assert run(go()) == "Hi there"
    assert seen == {
        "auth": f"Token {KEY_A}",
        "ctype": "audio/wav",
        "model": "nova-3",
        "body": b"RIFF",
    }


@pytest.mark.parametrize(
    ("status", "headers", "exc"),
    [
        (401, {}, AuthFailed),
        (403, {}, AuthFailed),
        (402, {}, RateLimited),
        (429, {"retry-after": "7"}, RateLimited),
        (500, {}, SttError),
    ],
)
def test_deepgram_errors(status, headers, exc):
    async def go():
        async with client_for(lambda r: httpx.Response(status, headers=headers)) as c:
            await DeepgramStt(lambda: KEY_A, c).transcribe(tone(1))

    with pytest.raises(exc) as info:
        run(go())
    if status == 429:
        assert info.value.retry_after == 7


def test_deepgram_bad_json_network_and_missing_key():
    async def bad():
        async with client_for(lambda r: httpx.Response(200, json={"oops": 1})) as c:
            await DeepgramStt(lambda: KEY_A, c).transcribe(tone(1))

    def boom(req):
        raise httpx.ConnectError("down")

    async def offline():
        async with client_for(boom) as c:
            await DeepgramStt(lambda: KEY_A, c).transcribe(tone(1))

    async def nokey():
        async with client_for(lambda r: httpx.Response(200)) as c:
            await DeepgramStt(lambda: None, c).transcribe(tone(1))

    for coro, exc in [(bad(), SttError), (offline(), SttError), (nokey(), NotConfigured)]:
        with pytest.raises(exc):
            run(coro)


def test_groq_multipart_and_errors():
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"] = req.headers["authorization"]
        body = req.content
        seen["has_model"] = b"whisper-large-v3-turbo" in body
        seen["has_wav"] = b"RIFF" in body
        return httpx.Response(200, json={"text": " What is a pod? "})

    async def go():
        async with client_for(handler) as c:
            return await GroqStt(lambda: KEY_A, c).transcribe(tone(1))

    assert run(go()) == "What is a pod?"
    assert seen == {"auth": f"Bearer {KEY_A}", "has_model": True, "has_wav": True}

    async def limited():
        async with client_for(lambda r: httpx.Response(429, headers={"retry-after": "30"})) as c:
            await GroqStt(lambda: KEY_A, c).transcribe(tone(1))

    with pytest.raises(RateLimited) as info:
        run(limited())
    assert info.value.retry_after == 30


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def test_router_priority_fallback_and_recovery():
    clock = Clock()
    a = FakeEngine("deepgram", "from a", error=RateLimited("limit", retry_after=60))
    b = FakeEngine("groq", "from b")
    router = SttRouter([a, b], clock=clock)
    assert run(router.transcribe(tone(1))) == ("from b", "groq")
    assert run(router.transcribe(tone(1))) == ("from b", "groq")
    assert a.calls == 1  # parked, not retried while cooling down
    status = {s["name"]: s for s in router.status()}
    assert (
        status["deepgram"]["cooling_down_s"] == 60 and "limit" in status["deepgram"]["last_error"]
    )
    a.error = None
    clock.t = 61
    assert run(router.transcribe(tone(1))) == ("from a", "deepgram")


def test_router_skips_unconfigured_and_reports():
    off = FakeEngine("deepgram", configured=False)
    bad = FakeEngine("groq", error=AuthFailed("Groq rejected the API key"))
    with pytest.raises(NoEngineAvailable, match="Settings"):
        run(SttRouter([off]).transcribe(tone(1)))
    router = SttRouter([off, bad])
    with pytest.raises(NoEngineAvailable, match="rejected"):
        run(router.transcribe(tone(1)))
    assert off.calls == 0
    router.clear_cooldown("groq")
    bad.error = None
    assert run(router.transcribe(tone(1)))[1] == "groq"
