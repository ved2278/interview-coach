"""API keys in the macOS Keychain (via `keyring`). Keys never leave this process."""

from __future__ import annotations

import re
from typing import Any, Protocol

SERVICE = "io.github.ved2278.interviewcoach"
PROVIDERS = ("deepgram", "groq", "mistral", "anthropic")
_KEY_RE = re.compile(r"^[A-Za-z0-9_\-.]{16,256}$")


class KeyringBackend(Protocol):
    def get_password(self, service: str, username: str) -> str | None: ...

    def set_password(self, service: str, username: str, password: str) -> None: ...

    def delete_password(self, service: str, username: str) -> None: ...


class InvalidKey(ValueError):
    pass


class KeyStore:
    def __init__(self, backend: Any | None = None) -> None:
        if backend is None:
            import keyring

            backend = keyring
        self._kr = backend
        self._cache: dict[str, str | None] = {}

    @staticmethod
    def _check_provider(provider: str) -> None:
        if provider not in PROVIDERS:
            raise InvalidKey(f"unknown provider {provider!r}")

    def get(self, provider: str) -> str | None:
        self._check_provider(provider)
        if provider not in self._cache:
            try:
                self._cache[provider] = self._kr.get_password(SERVICE, provider)
            except Exception:  # noqa: BLE001 - locked/unavailable keychain = no key
                self._cache[provider] = None
        return self._cache[provider]

    def set(self, provider: str, key: str) -> None:
        self._check_provider(provider)
        key = key.strip()
        if not _KEY_RE.match(key):
            raise InvalidKey("that doesn't look like an API key (16-256 letters, digits, - _ .)")
        self._kr.set_password(SERVICE, provider, key)
        self._cache[provider] = key

    def delete(self, provider: str) -> None:
        self._check_provider(provider)
        try:
            self._kr.delete_password(SERVICE, provider)
        except Exception:  # noqa: BLE001, S110 - already absent
            pass
        self._cache[provider] = None

    def configured(self) -> dict[str, bool]:
        return {p: bool(self.get(p)) for p in PROVIDERS}
