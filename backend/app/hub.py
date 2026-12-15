"""Connected UI clients; server-initiated events go to all of them."""

from __future__ import annotations

from typing import Any

from fastapi import WebSocket


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def broadcast(self, msg: dict[str, Any], exclude: WebSocket | None = None) -> None:
        for ws in list(self.clients):
            if ws is exclude:
                continue
            try:
                await ws.send_json(msg)
            except Exception:  # noqa: BLE001 - client went away
                self.clients.discard(ws)
