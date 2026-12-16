"""Mistral and Groq (OpenAI-compatible chat) and Claude (Anthropic Messages API)."""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx

from ..stt.base import retry_after_seconds
from .base import AuthFailed, ChatRequest, LlmError, NotConfigured, RateLimited

TIMEOUT = 60.0
STREAM_TIMEOUT = httpx.Timeout(60.0, connect=10.0, read=30.0)
VISION_REFUSED = (400, 404, 413, 422)


def _raise_for(status: int, headers: httpx.Headers, label: str) -> None:
    if status in (401, 403):
        raise AuthFailed(f"{label} rejected the API key")
    if status in (402, 429):
        raise RateLimited(f"{label} limit reached", retry_after_seconds(headers.get("retry-after")))
    if status >= 400:
        raise LlmError(f"{label} error {status}")


class OpenAICompatible:
    """Chat Completions shape, shared by Mistral and Groq."""

    def __init__(
        self,
        name: str,
        label: str,
        url: str,
        model: str,
        get_key: Callable[[], str | None],
        client: httpx.AsyncClient,
        coding_model: str | None = None,
        vision_model: str | None = None,
        image_as_object: bool = True,
    ) -> None:
        self.name = name
        self.vision_model = vision_model
        # OpenAI/Groq take {"url": ...}; Mistral documents a plain data-URI string.
        self.image_as_object = image_as_object
        self.label = label
        self.url = url
        self.model = model
        self.coding_model = coding_model
        self._get_key = get_key
        self._client = client

    def configured(self) -> bool:
        return bool(self._get_key())

    async def complete(self, req: ChatRequest) -> str:
        key = self._get_key()
        if not key:
            raise NotConfigured(f"no {self.label} API key")
        use_image = bool(req.image and self.vision_model)
        r = await self._send(key, req, use_image)
        if use_image and r.status_code in (400, 404, 413, 422):
            # Vision model unavailable or image refused: answer from the OCR text alone.
            r = await self._send(key, req, False)
        _raise_for(r.status_code, r.headers, self.label)
        try:
            return str(r.json()["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LlmError(f"unexpected {self.label} response") from exc

    async def _send(self, key: str, req: ChatRequest, use_image: bool) -> httpx.Response:
        body = self._body(req, use_image)
        r = await self._post(key, body)
        if r.status_code == 400 and "response_format" in body:
            # Some models reject JSON mode; the prompt still asks for JSON.
            body.pop("response_format")
            r = await self._post(key, body)
        return r

    async def stream(self, req: ChatRequest) -> AsyncIterator[str]:
        """Server-sent events: yields the answer a few words at a time."""
        key = self._get_key()
        if not key:
            raise NotConfigured(f"no {self.label} API key")
        use_image = bool(req.image and self.vision_model)
        for attempt_image in (True, False) if use_image else (False,):
            body = self._body(req, attempt_image)
            body["stream"] = True
            body.pop("response_format", None)  # plain text while streaming
            try:
                async with self._client.stream(
                    "POST",
                    self.url,
                    headers={"Authorization": f"Bearer {key}"},
                    json=body,
                    timeout=STREAM_TIMEOUT,
                ) as r:
                    if r.status_code != 200:
                        await r.aread()
                        if attempt_image and r.status_code in VISION_REFUSED:
                            continue  # retry with the OCR text alone
                        _raise_for(r.status_code, r.headers, self.label)
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            return
                        try:
                            delta = json.loads(data)["choices"][0].get("delta") or {}
                        except (ValueError, KeyError, IndexError, TypeError):
                            continue
                        text = delta.get("content")
                        if isinstance(text, str) and text:
                            yield text
                    return
            except httpx.HTTPError as exc:
                raise LlmError(f"{self.label} network error: {exc.__class__.__name__}") from exc

    def _body(self, req: ChatRequest, use_image: bool) -> dict[str, Any]:
        if use_image and req.image:
            url = f"data:{req.image_mime};base64,{base64.b64encode(req.image).decode()}"
            image = {"url": url} if self.image_as_object else url
            user: Any = [
                {"type": "text", "text": req.user},
                {"type": "image_url", "image_url": image},
            ]
            model = self.vision_model
        else:
            user = req.user
            model = self.coding_model if req.coding and self.coding_model else self.model
        body: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": req.system},
                {"role": "user", "content": user},
            ],
            "max_tokens": req.max_tokens,
            "temperature": 0.2,
        }
        if req.want_json:
            body["response_format"] = {"type": "json_object"}
        return body

    async def _post(self, key: str, body: dict[str, Any]) -> httpx.Response:
        try:
            return await self._client.post(
                self.url, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=TIMEOUT
            )
        except httpx.HTTPError as exc:
            raise LlmError(f"{self.label} network error: {exc.__class__.__name__}") from exc


def mistral(get_key: Callable[[], str | None], client: httpx.AsyncClient) -> OpenAICompatible:
    return OpenAICompatible(
        "mistral",
        "Mistral",
        "https://api.mistral.ai/v1/chat/completions",
        "mistral-medium-latest",
        get_key,
        client,
        coding_model="codestral-latest",
        vision_model="mistral-medium-2508",
        image_as_object=False,
    )


def groq(get_key: Callable[[], str | None], client: httpx.AsyncClient) -> OpenAICompatible:
    return OpenAICompatible(
        "groq",
        "Groq",
        "https://api.groq.com/openai/v1/chat/completions",
        "openai/gpt-oss-120b",
        get_key,
        client,
        vision_model="qwen/qwen3.8-27b",
    )


class ClaudeEngine:
    name = "anthropic"
    label = "Claude"
    url = "https://api.anthropic.com/v1/messages"

    def __init__(
        self,
        get_key: Callable[[], str | None],
        client: httpx.AsyncClient,
        model: str = "claude-haiku-5-5",
        coding_model: str = "claude-sonnet-5-5",
    ) -> None:
        self._get_key = get_key
        self._client = client
        self.model = model
        self.coding_model = coding_model

    def configured(self) -> bool:
        return bool(self._get_key())

    async def complete(self, req: ChatRequest) -> str:
        key = self._get_key()
        if not key:
            raise NotConfigured("no Claude API key")
        r = await self._send(key, req, bool(req.image))
        if req.image and r.status_code in (400, 413, 422):
            r = await self._send(key, req, False)
        _raise_for(r.status_code, r.headers, "Claude")
        try:
            blocks = r.json()["content"]
            return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        except (KeyError, TypeError, ValueError) as exc:
            raise LlmError("unexpected Claude response") from exc

    async def stream(self, req: ChatRequest) -> AsyncIterator[str]:
        key = self._get_key()
        if not key:
            raise NotConfigured("no Claude API key")
        for attempt_image in (True, False) if req.image else (False,):
            body = self._body(req, attempt_image)
            body["stream"] = True
            try:
                async with self._client.stream(
                    "POST",
                    self.url,
                    headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                    json=body,
                    timeout=STREAM_TIMEOUT,
                ) as r:
                    if r.status_code != 200:
                        await r.aread()
                        if attempt_image and r.status_code in (400, 413, 422):
                            continue
                        _raise_for(r.status_code, r.headers, "Claude")
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        try:
                            event = json.loads(line[5:].strip())
                        except ValueError:
                            continue
                        kind = event.get("type")
                        if kind == "content_block_delta":
                            text = (event.get("delta") or {}).get("text")
                            if isinstance(text, str) and text:
                                yield text
                        elif kind == "message_stop":
                            return
                        elif kind == "error":
                            raise LlmError("Claude stream error")
                    return
            except httpx.HTTPError as exc:
                raise LlmError(f"Claude network error: {exc.__class__.__name__}") from exc

    def _body(self, req: ChatRequest, use_image: bool) -> dict[str, Any]:
        system = req.system + ("\nRespond with a single JSON object only." if req.want_json else "")
        content: Any = req.user
        if use_image and req.image:
            content = [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": req.image_mime,
                        "data": base64.b64encode(req.image).decode(),
                    },
                },
                {"type": "text", "text": req.user},
            ]
        return {
            "model": self.coding_model if req.coding else self.model,
            "max_tokens": req.max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": content}],
        }

    async def _send(self, key: str, req: ChatRequest, use_image: bool) -> httpx.Response:
        try:
            return await self._client.post(
                self.url,
                headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                json=self._body(req, use_image),
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            raise LlmError(f"Claude network error: {exc.__class__.__name__}") from exc
