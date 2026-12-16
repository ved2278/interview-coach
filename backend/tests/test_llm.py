import asyncio
import json

import httpx
import pytest

from app.llm.base import ChatRequest
from app.llm.engines import ClaudeEngine, groq, mistral
from app.llm.router import LlmRouter, NoModelAvailable
from app.stt.base import AuthFailed, RateLimited, SttError
from tests.fakes import KEY_A, FakeLlm

REQ = ChatRequest("sys", "user", max_tokens=100)
CODE_REQ = ChatRequest("sys", "user", max_tokens=100, coding=True)


def run(coro):
    return asyncio.run(coro)


def chat_reply(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def test_mistral_uses_json_mode_and_codestral_for_coding():
    seen = []

    def handler(req):
        seen.append((req.headers["authorization"], json.loads(req.content)))
        return chat_reply('{"ok": 1}')

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            eng = mistral(lambda: KEY_A, c)
            return await eng.complete(REQ), await eng.complete(CODE_REQ)

    assert run(go()) == ('{"ok": 1}', '{"ok": 1}')
    auth, body = seen[0]
    assert auth == f"Bearer {KEY_A}"
    assert body["model"] == "mistral-medium-latest"
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0] == {"role": "system", "content": "sys"}
    assert seen[1][1]["model"] == "codestral-latest"


def test_retries_without_json_mode_on_400():
    bodies = []

    def handler(req):
        body = json.loads(req.content)
        bodies.append(body)
        return httpx.Response(400) if "response_format" in body else chat_reply("plain")

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await groq(lambda: KEY_A, c).complete(REQ)

    assert run(go()) == "plain"
    assert len(bodies) == 2 and bodies[0]["model"] == "openai/gpt-oss-120b"


@pytest.mark.parametrize(
    ("status", "exc"), [(401, AuthFailed), (402, RateLimited), (429, RateLimited), (503, SttError)]
)
def test_chat_errors(status, exc):
    async def go():
        transport = httpx.MockTransport(lambda r: httpx.Response(status))
        async with httpx.AsyncClient(transport=transport) as c:
            await mistral(lambda: KEY_A, c).complete(ChatRequest("s", "u", want_json=False))

    with pytest.raises(exc):
        run(go())


def test_claude_headers_models_and_text_blocks():
    seen = []

    def handler(req):
        seen.append((req.headers, json.loads(req.content)))
        return httpx.Response(
            200,
            json={
                "content": [
                    {"type": "text", "text": '{"score": '},
                    {"type": "text", "text": "5}"},
                ]
            },
        )

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            eng = ClaudeEngine(lambda: KEY_A, c)
            return await eng.complete(REQ), await eng.complete(CODE_REQ)

    assert run(go()) == ('{"score": 5}', '{"score": 5}')
    headers, body = seen[0]
    assert headers["x-api-key"] == KEY_A and headers["anthropic-version"] == "2023-06-01"
    assert body["model"] == "claude-haiku-5-5" and "JSON object" in body["system"]
    assert seen[1][1]["model"] == "claude-sonnet-5-5"


def test_router_falls_back_and_explains():
    first = FakeLlm("mistral", error=RateLimited("Mistral limit reached", 60))
    second = FakeLlm("groq", reply="from groq")
    router = LlmRouter([first, second])
    assert run(router.complete(REQ)) == ("from groq", "groq")
    assert run(router.complete(REQ)) == ("from groq", "groq")
    assert len(first.requests) == 1
    with pytest.raises(NoModelAvailable, match="Settings"):
        run(LlmRouter([FakeLlm("mistral", configured=False)]).complete(REQ))


IMG_REQ = ChatRequest("sys", "user", max_tokens=100, coding=True, image=b"\xff\xd8jpg")
DATA_URI = "data:image/jpeg;base64,/9hqcGc="


def capture_bodies(factory, statuses=(200,)):
    seen = []
    codes = list(statuses)

    def handler(req):
        seen.append(json.loads(req.content))
        code = codes.pop(0) if codes else 200
        if code != 200:
            return httpx.Response(code, json={"error": "no"})
        if "anthropic" in str(req.url):
            return httpx.Response(200, json={"content": [{"type": "text", "text": "{}"}]})
        return chat_reply("{}")

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await factory(c).complete(IMG_REQ)

    run(go())
    return seen


def test_mistral_sends_screenshot_to_vision_model_as_data_uri_string():
    body = capture_bodies(lambda c: mistral(lambda: KEY_A, c))[0]
    assert body["model"] == "mistral-medium-2508"
    text, image = body["messages"][1]["content"]
    assert text == {"type": "text", "text": "user"}
    assert image == {"type": "image_url", "image_url": DATA_URI}


def test_groq_sends_screenshot_as_url_object():
    body = capture_bodies(lambda c: groq(lambda: KEY_A, c))[0]
    assert body["model"] == "qwen/qwen3.8-27b"
    assert body["messages"][1]["content"][1]["image_url"] == {"url": DATA_URI}


def test_claude_sends_base64_image_block():
    body = capture_bodies(lambda c: ClaudeEngine(lambda: KEY_A, c))[0]
    assert body["model"] == "claude-sonnet-5-5"
    image, text = body["messages"][0]["content"]
    assert image["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "/9hqcGc="}
    assert text == {"type": "text", "text": "user"}


@pytest.mark.parametrize("code", [400, 404, 422])
def test_vision_refused_falls_back_to_text_only(code):
    # first call (vision, JSON mode) and its JSON-mode retry are refused -> text-only request
    statuses = (code, code) if code == 400 else (code,)
    seen = capture_bodies(lambda c: mistral(lambda: KEY_A, c), statuses)
    last = seen[-1]
    assert last["model"] == "codestral-latest"
    assert last["messages"][1]["content"] == "user"


def test_claude_vision_refused_falls_back_to_text_only():
    seen = capture_bodies(lambda c: ClaudeEngine(lambda: KEY_A, c), (400,))
    assert seen[-1]["messages"][0]["content"] == "user"


# ---- streaming --------------------------------------------------------------------
def sse(*chunks, done=True):
    lines = ["data: " + json.dumps({"choices": [{"delta": {"content": c}}]}) for c in chunks]
    lines.insert(0, ": keep-alive")
    lines.append("data: " + json.dumps({"choices": [{"delta": {}}]}))
    if done:
        lines.append("data: [DONE]")
    return httpx.Response(200, content="\n\n".join(lines).encode())


def collect(factory, handler, req=REQ):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return [chunk async for chunk in factory(c).stream(req)]

    return run(go())


def test_openai_compatible_stream_yields_text_chunks():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return sse("Docker ", "builds ", "containers.")

    chunks = collect(lambda c: groq(lambda: KEY_A, c), handler)
    assert chunks == ["Docker ", "builds ", "containers."]
    assert seen[0]["stream"] is True and "response_format" not in seen[0]


def test_stream_vision_refused_retries_text_only():
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body)
        if isinstance(body["messages"][1]["content"], list):
            return httpx.Response(400, json={"error": "no images"})
        return sse("ok")

    assert collect(lambda c: mistral(lambda: KEY_A, c), handler, IMG_REQ) == ["ok"]
    assert seen[0]["model"] == "mistral-medium-2508" and seen[1]["model"] == "codestral-latest"


def test_claude_stream_parses_events():
    events = [
        {"type": "message_start"},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hello "}},
        {"type": "ping"},
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "there"}},
        {"type": "message_stop"},
    ]
    body = "\n\n".join(f"event: {e['type']}\ndata: {json.dumps(e)}" for e in events)
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, content=body.encode())

    assert collect(lambda c: ClaudeEngine(lambda: KEY_A, c), handler) == ["Hello ", "there"]
    assert seen[0]["stream"] is True


def test_stream_status_errors_map_to_router_errors():
    def handler(req):
        return httpx.Response(429, headers={"retry-after": "7"})

    with pytest.raises(RateLimited):
        collect(lambda c: groq(lambda: KEY_A, c), handler)


class StreamingFake:
    def __init__(self, name, chunks=(), fail_after=None, error=None):
        self.name, self.chunks, self.fail_after, self.error = name, chunks, fail_after, error

    def configured(self):
        return True

    async def complete(self, req):
        return "".join(self.chunks)

    async def stream(self, req):
        if self.error and self.fail_after is None:
            raise self.error
        for i, c in enumerate(self.chunks):
            if self.fail_after is not None and i == self.fail_after:
                raise self.error
            yield c


def drain(router, req=REQ):
    async def go():
        return [x async for x in router.stream(req)]

    return run(go())


def test_router_stream_falls_back_before_first_words():
    router = LlmRouter(
        [StreamingFake("mistral", error=RateLimited("busy", 30)), StreamingFake("groq", ["a", "b"])]
    )
    assert drain(router) == [("groq", "a"), ("groq", "b")]
    assert router.status()[0]["cooling_down_s"] == 30


def test_router_stream_keeps_words_and_raises_after_start():
    router = LlmRouter(
        [
            StreamingFake("mistral", ["a", "b", "c"], fail_after=2, error=SttError("dropped")),
            StreamingFake("groq", ["x"]),
        ]
    )
    got = []

    async def go():
        async for item in router.stream(REQ):
            got.append(item)

    with pytest.raises(SttError):
        run(go())
    assert got == [("mistral", "a"), ("mistral", "b")]  # no switch mid-answer


def test_router_stream_uses_complete_for_engines_without_streaming():
    router = LlmRouter([FakeLlm("mistral", reply="whole answer")])
    assert drain(router) == [("mistral", "whole answer")]
    with pytest.raises(NoModelAvailable, match="No AI model"):
        drain(LlmRouter([FakeLlm("mistral", configured=False)]))
