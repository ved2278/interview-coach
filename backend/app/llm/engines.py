"""Mistral and Groq (OpenAI-compatible chat) and Claude (Anthropic Messages API)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from ..stt.base import retry_after_seconds
from .base import AuthFailed, ChatRequest, LlmError, NotConfigured, RateLimited

TIMEOUT = 60.0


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
    ) -> None:
        self.name = name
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
        body: dict[str, Any] = {
            "model": self.coding_model if req.coding and self.coding_model else self.model,
            "messages": [
                {"role": "system", "content": req.system},
                {"role": "user", "content": req.user},
            ],
            "max_tokens": req.max_tokens,
            "temperature": 0.2,
        }
        if req.want_json:
            body["response_format"] = {"type": "json_object"}
        r = await self._post(key, body)
        if r.status_code == 400 and "response_format" in body:
            # Some models reject JSON mode; the prompt still asks for JSON.
            body.pop("response_format")
            r = await self._post(key, body)
        _raise_for(r.status_code, r.headers, self.label)
        try:
            return str(r.json()["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LlmError(f"unexpected {self.label} response") from exc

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
    )


def groq(get_key: Callable[[], str | None], client: httpx.AsyncClient) -> OpenAICompatible:
    return OpenAICompatible(
        "groq",
        "Groq",
        "https://api.groq.com/openai/v1/chat/completions",
        "openai/gpt-oss-120b",
        get_key,
        client,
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
        system = req.system + ("\nRespond with a single JSON object only." if req.want_json else "")
        try:
            r = await self._client.post(
                self.url,
                headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                json={
                    "model": self.coding_model if req.coding else self.model,
                    "max_tokens": req.max_tokens,
                    "system": system,
                    "messages": [{"role": "user", "content": req.user}],
                },
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            raise LlmError(f"Claude network error: {exc.__class__.__name__}") from exc
        _raise_for(r.status_code, r.headers, "Claude")
        try:
            blocks = r.json()["content"]
            return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        except (KeyError, TypeError, ValueError) as exc:
            raise LlmError("unexpected Claude response") from exc
