"""FastAPI app: /health over HTTP, /ws for the desktop UI (token required)."""

from __future__ import annotations

import hmac
import json
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .config import Settings
from .session import Action, InvalidTransition, Mode, Session

# Close codes in the 4000-4999 private range.
CLOSE_UNAUTHORIZED = 4401
MAX_MESSAGE_BYTES = 64 * 1024

# Origins the Tauri webview and the Vite dev server use.
ALLOWED_ORIGINS = [
    "tauri://localhost",
    "http://tauri.localhost",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(
        title="Interview Coach backend",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["GET"],
        allow_headers=[],
    )
    session = Session()
    app.state.session = session

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "state": session.state.value}

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        supplied = websocket.query_params.get("token", "")
        if not hmac.compare_digest(supplied.encode(), settings.token.encode()):
            await websocket.close(code=CLOSE_UNAUTHORIZED)
            return
        await websocket.accept()
        await websocket.send_json(session.snapshot())
        try:
            while True:
                raw = await websocket.receive_text()
                reply = handle_message(session, raw)
                await websocket.send_json(reply)
        except WebSocketDisconnect:
            return

    return app


def _error(message: str) -> dict[str, Any]:
    return {"type": "error", "message": message}


def handle_message(session: Session, raw: str) -> dict[str, Any]:
    """Apply one client message and return the reply to send back."""
    if len(raw.encode()) > MAX_MESSAGE_BYTES:
        return _error("message too large")
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError:
        return _error("invalid JSON")
    if not isinstance(msg, dict):
        return _error("message must be a JSON object")

    kind = msg.get("type")
    if kind == "ping":
        return {"type": "pong"}
    if kind == "get_state":
        return session.snapshot()
    if kind == "control":
        try:
            action = Action(msg.get("action"))
        except ValueError:
            return _error("unknown action; use start, pause, resume or stop")
        try:
            session.apply(action)
        except InvalidTransition as exc:
            return _error(str(exc))
        return session.snapshot()
    if kind == "set_mode":
        try:
            mode = Mode(msg.get("mode"))
        except ValueError:
            return _error("unknown mode; use short, detailed or coding")
        session.set_mode(mode)
        return session.snapshot()
    return _error(f"unknown message type: {kind!r}")
