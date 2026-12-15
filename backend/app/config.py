"""Runtime configuration, read from environment variables set by the desktop shell."""

from __future__ import annotations

import os
from dataclasses import dataclass

LOOPBACK_HOST = "127.0.0.1"
MIN_TOKEN_LENGTH = 16


class ConfigError(ValueError):
    """Raised when the environment does not describe a safe configuration."""


@dataclass(frozen=True)
class Settings:
    token: str
    port: int
    host: str = LOOPBACK_HOST

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        env = dict(os.environ if env is None else env)
        token = env.get("IC_TOKEN", "")
        if len(token) < MIN_TOKEN_LENGTH:
            raise ConfigError(
                f"IC_TOKEN must be set to at least {MIN_TOKEN_LENGTH} characters; "
                "the desktop app generates one per launch."
            )
        raw_port = env.get("IC_PORT", "8765")
        try:
            port = int(raw_port)
        except ValueError as exc:
            raise ConfigError(f"IC_PORT must be an integer, got {raw_port!r}") from exc
        if not 1024 <= port <= 65535:
            raise ConfigError(f"IC_PORT must be between 1024 and 65535, got {port}")
        return cls(token=token, port=port)
